"""Durable, single-flight context handoff. Only a responder receipt changes ownership."""
from contextlib import closing
import hashlib
import time
import os
import secrets
import re
import sqlite3


from automation_schema import tool, validate
from responder_context import caller
from context_handoff import HistoryScopeError, SCHEMA_VERSION, READABLE_SCHEMAS, snapshot_version

LIMIT = 200 * 1024 * 1024
BLOCK = 256 * 1024
TTL = 300
BACKUP_POLL_SECONDS = 60
ACTIVE = ('backup','restore','verify')
ID = dict(type='string', pattern='^[0-9a-f]{64}$')
PROOF = dict(switch_id=ID, sha256=ID, bytes=dict(type='integer', minimum=1, maximum=LIMIT),
             schema_version=dict(type='integer', enum=list(READABLE_SCHEMAS)))
STATUS = tool('context_db_status','Read the current handoff by trusted notice reference.',dict(switch_id=ID))
STATUS['annotations'] = {'readOnlyHint':True}
BACKUP_START = tool('context_db_backup_start',
    'Active Grok private scheduler only. Start a standalone backup without switching. Reuse the same 64-hex request_id per scheduled occurrence.',
    dict(request_id=ID))
SCOPE_REVIEW = 'Review approved history scope'
FAILED = tool('context_db_failed','Abort the current phase without changing ownership. Use scope_review only for rejected history scope.',dict(switch_id=ID))
FAILED['inputSchema']['properties']['reason'] = dict(type='string',enum=['scope_review'])
TOOLS = [
    STATUS,
    tool('context_db_transfer','Private control worker only. Exchange current trusted notice for one scoped binary transfer using the private helper challenge.',dict(switch_id=ID,challenge=ID)),
    tool('context_db_backup_complete','Confirm a consistent SQLite v5 export (v4 legacy input) after upload.',PROOF),
    tool('context_db_restore_complete','Confirm verified staged merge and integrity before activation.',dict(PROOF,integrity_ok=dict(type='boolean',enum=[True]))),
    FAILED,
]
SCHEMAS = {t['name']:t['inputSchema'] for t in TOOLS}


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS context_switch(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, target TEXT, phase TEXT,
        updated INTEGER, deadline INTEGER, notified INTEGER, ticket TEXT, transferred INTEGER,
        bytes INTEGER, digest TEXT, revision INTEGER, reason TEXT, progress INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_backup_clock(
        id INTEGER PRIMARY KEY CHECK(id=1), last_attempt INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_backup_requests(
        request_id TEXT PRIMARY KEY, sid TEXT UNIQUE, created INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_slot(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, bytes INTEGER, digest TEXT, updated INTEGER)""")


    db.execute("""CREATE TABLE IF NOT EXISTS context_evidence(
        sid TEXT PRIMARY KEY, version INTEGER, canary_digest TEXT, staged_digest TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_active(bot TEXT PRIMARY KEY,sid TEXT,policy TEXT)""")


def current(db):
    row = db.execute('SELECT sid,source,target,phase,updated,deadline,bytes,digest,reason,progress FROM context_switch').fetchone()
    if not row:
        return {}
    version = db.execute('SELECT version FROM context_evidence WHERE sid=?',(row[0],)).fetchone()
    return dict(zip('sid source target phase updated deadline bytes digest reason progress'.split(),row),
                schema_version=version[0] if version else None)


def busy(db):
    return current(db).get('phase') in ACTIVE


def awaiting_activation(db):
    """Preserve the handoff until the target acknowledges its new assignment."""
    return db.execute("""SELECT 1 FROM context_switch c
        LEFT JOIN assignment_sync a ON a.bot=c.target
        WHERE c.phase='complete' AND coalesce(a.ack_revision,-1)<=c.revision""").fetchone() is not None


def controls_locked(db):
    return busy(db) or awaiting_activation(db)


def dashboard_state(db):
    state = current(db)
    if state.get('phase')=='complete' and awaiting_activation(db):
        state['phase'] = 'activating'
    return state


def stop(db, reason, phase='failed'):
    db.execute("UPDATE context_switch SET phase=?,reason=?,updated=unixepoch(),ticket=NULL WHERE phase IN ('backup','restore','verify')",
               (phase,reason))


def cancel(accounts,sid):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not busy(db) or current(db)['sid'] != sid:
            raise ValueError('Switch changed')
        stop(db,'Cancelled','cancelled')


def start(db,source,target,revision):
    if controls_locked(db):
        raise ValueError('Switch already in progress')
    from assignments import RESPONDER, effective_owner
    if effective_owner(db,RESPONDER,source)!=source or effective_owner(db,RESPONDER,target)!=target:
        from responder import FormError
        raise FormError('Direct responder is pinned. No assignments changed.')
    if db.execute("""SELECT 1 FROM invocation_delivery d JOIN automation_runtime r ON d.automation=r.key
                     WHERE r.epoch=d.epoch AND r.expires>unixepoch()
                     UNION ALL SELECT 1 FROM deleting
                     UNION ALL SELECT 1 FROM invocation_queue WHERE deadline>unixepoch()
                     UNION ALL SELECT 1 FROM member_invocations WHERE expires>unixepoch()
                     AND state IN ('pending','preparing','dispatching') LIMIT 1""").fetchone():
        from responder import FormError
        raise FormError('Wait for active requests to finish.')
    db.execute("""INSERT OR REPLACE INTO context_switch VALUES
        (1,?,?,?,'backup',unixepoch(),unixepoch()+?,0,NULL,0,0,'',?,'',0)""",
        (secrets.token_hex(32),source,target,TTL,revision))


def verify_snapshot(path):
    """Read the standalone online backup without enabling database-provided SQL."""
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        end = time.monotonic()+20
        db.set_progress_handler(lambda: int(time.monotonic()>end),10000)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if (not {'schema_meta','chats','turns','dedupe_refs','dropped_counts'} <= tables
                or db.execute("SELECT 1 FROM sqlite_schema WHERE type='view' LIMIT 1").fetchone()
                or db.execute('PRAGMA quick_check(1)').fetchone()!=('ok',)
                ):
            raise ValueError('Invalid SQLite snapshot')
        if any(row[1]=='requester_id' for row in db.execute('PRAGMA table_info(turns)')):
            if db.execute("SELECT 1 FROM turns WHERE requester_id IS NOT NULL LIMIT 1").fetchone():
                raise ValueError('Invalid identity field')
        return snapshot_version(db)


class Sync:
    def __init__(self,accounts):
        self.accounts = accounts
        self.service = None
        self.cleanup_needed = False
        self.root = accounts.root / 'context-snapshots'
        self.root.mkdir(mode=0o700,exist_ok=True)
        with closing(accounts.connect()) as db, db:
            stop(db,'App restarted')
            # Do not silently lose a turn that arrives after the outgoing export.
            guards = [(table,'INSERT') for table in
                      ('invocation_queue','invocation_delivery','member_invocations','deleting')]
            for table in ('accounts','account_chat_access','invocation_participants','invocation_topics',
                          'invocation_member_rules','member_defaults','automation_assignments'):
                guards.extend((table,event) for event in ('INSERT','UPDATE','DELETE'))
            for table,event in guards:
                # Online backup tolerates concurrent turns. Scope changes still invalidate it.
                guard = ' AND source<>target' if table in ('invocation_queue','invocation_delivery','member_invocations') else ''
                db.execute(f'DROP TRIGGER IF EXISTS sync_abort_{table}_{event}')
                db.execute(f"""CREATE TRIGGER sync_abort_{table}_{event}
                    AFTER {event} ON {table} BEGIN
                    UPDATE context_switch SET phase='failed',reason='Activity changed',ticket=NULL,updated=unixepoch()
                    WHERE phase IN ('backup','restore','verify'){guard}; END""")

            db.execute("DROP TRIGGER IF EXISTS sync_revision_change")
            db.execute("""CREATE TRIGGER sync_revision_change AFTER UPDATE OF revision ON assignment_wakes
                BEGIN UPDATE context_switch SET phase='failed',reason='Assignments changed',ticket=NULL,updated=unixepoch()
                WHERE phase IN ('backup','restore','verify') AND revision!=NEW.revision; END""")

    def check(self,db,sid,bot=None):
        s = current(db)
        if (not busy(db) or s['sid'] != sid or not db.execute(
                'SELECT 1 FROM context_switch WHERE deadline>unixepoch()').fetchone()
                or bot and bot != s['source' if s['phase']=='backup' else 'target']):
            raise ValueError('Inactive context transfer')
        return s

    def _backup_job(self,db,bot,*,notify):
        from assignments import default_responder, effective_owner, RESPONDER
        if (bot!=default_responder(db) or bot!=effective_owner(db,RESPONDER,bot)
                or bot not in self.service.managed and bot!='grok'):
            raise ValueError('Inactive backup source')
        if bot=='grok' and not db.execute("SELECT 1 FROM responder WHERE id=1 AND accepted_id!=''").fetchone():
            raise ValueError('Unverified source')
        if busy(db) or db.execute('SELECT 1 FROM deleting LIMIT 1').fetchone():
            raise ValueError('Context operation in progress')
        # Preserve the completed handoff receipt until the incoming worker
        # acknowledges the assignment after activating its verified database.
        if current(db).get('phase')=='complete' and not db.execute("""SELECT 1
                FROM assignment_sync JOIN assignment_wakes USING(bot)
                WHERE bot=? AND ack_revision=revision""",(bot,)).fetchone():
            if notify:
                return
            raise ValueError('Waiting for responder activation')
        self.service.check(db)
        if bot in self.service.managed and not self.service.path(db,bot):
            raise ValueError('Missing active database')
        sid = secrets.token_hex(32)
        # Equal endpoints are snapshot-only. Only HA-initiated jobs need a wake.
        db.execute("""INSERT OR REPLACE INTO context_switch VALUES
            (1,?,?,?,'backup',unixepoch(),unixepoch()+?,?,NULL,0,0,'',
             (SELECT max(revision) FROM assignment_wakes),'',0)""",(sid,bot,bot,TTL,int(not notify)))
        db.execute('INSERT OR REPLACE INTO context_backup_clock VALUES(1,unixepoch())')
        return sid

    def schedule_backup(self):
        from assignments import default_responder
        hours = getattr(self.service,'backup_hours',0)
        if not hours:
            return
        with closing(self.accounts.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("""INSERT OR IGNORE INTO context_backup_clock VALUES
                (1,coalesce((SELECT updated FROM context_slot),unixepoch()))""")
            if busy(db) or not db.execute("""SELECT 1 FROM context_backup_clock WHERE
                    max(last_attempt,coalesce((SELECT updated FROM context_slot),0))+?<=unixepoch()""",
                    (hours*3600,)).fetchone():
                return
            bot = default_responder(db)
            self._backup_job(db,bot,notify=True)

    def backup_start(self,args):
        validate(args,BACKUP_START['inputSchema'],'context_db_backup_start')
        if caller.get()!='grok' or not self.service or 'grok' in self.service.managed:
            raise ValueError('External Grok backup unavailable')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.service.check(db)
            if not db.execute("SELECT 1 FROM responder WHERE id=1 AND mode='grok' AND accepted_id!=''").fetchone():
                raise ValueError('Inactive backup source')
            prior = db.execute('SELECT sid FROM context_backup_requests WHERE request_id=?',
                               (args['request_id'],)).fetchone()
            if prior:
                if prior[0]!=current(db).get('sid'):
                    raise ValueError('Backup already superseded')
                return dict(switch_id=prior[0],phase=current(db)['phase'])
            sid = self._backup_job(db,'grok',notify=False)
            db.execute('DELETE FROM context_backup_requests WHERE created<unixepoch()-30*86400')
            db.execute('INSERT INTO context_backup_requests VALUES(?,?,unixepoch())',(args['request_id'],sid))
            return dict(switch_id=sid,phase='backup')

    def call(self,name,args):
        validate(args,SCHEMAS[name],name)
        if name=='context_db_status':
            with closing(self.accounts.connect()) as db:
                db.execute('BEGIN')
                s = current(db)
                if not s or s['sid']!=args['switch_id'] or caller.get() not in (s['source'],s['target']):
                    raise ValueError('Unknown handoff')
                transferred,revision = db.execute('SELECT transferred,revision FROM context_switch').fetchone()
                return dict(**({'reason':'scope_review'} if s['reason']==SCOPE_REVIEW else {}),
                            switch_id=s['sid'],phase=s['phase'],source=s['source'],target=s['target'],expires=s['deadline'],
                            schema_version=s['schema_version'],source_revision=revision,transferred=transferred==1,bytes=s['bytes'],sha256=s['digest'])
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            s = self.check(db,args['switch_id'],caller.get())
            sid,phase = s['sid'],s['phase']
            if name!='context_db_failed' and (phase=='verify' or self.service and caller.get() in self.service.managed):
                raise ValueError('Private responder operation required')
            if name=='context_db_failed':
                if args.get('reason')=='scope_review':
                    if phase=='verify':
                        raise ValueError('Wrong context phase')
                    stop(db,SCOPE_REVIEW)
                else:
                    stop(db,'Export failed' if phase=='backup' else 'Import failed')
            elif name=='context_db_transfer':
                challenge = args['challenge']
                if not re.fullmatch(ID['pattern'],challenge):
                    raise ValueError('Invalid transfer challenge')
                db.execute('UPDATE context_switch SET ticket=? WHERE transferred=0 AND ticket IS NULL',
                           (challenge,))
                if not db.execute('SELECT changes()').fetchone()[0]:
                    raise ValueError('Already transferred')
                return dict(phase=phase,method='PUT' if phase=='backup' else 'GET',
                    path='/context-db',expires=s['deadline'],max_bytes=LIMIT,
                    schema_version=s['schema_version'] or SCHEMA_VERSION,source_bot=s['source'],sha256=s['digest'],bytes=s['bytes'])
            elif name != 'context_db_'+phase+'_complete':
                raise ValueError('Wrong context phase')
            elif db.execute('SELECT transferred FROM context_switch').fetchone()[0] != 1:
                raise ValueError('Transfer incomplete')
            elif (args['sha256'],args['bytes'],args['schema_version']) != (s['digest'],s['bytes'],s['schema_version']):
                stop(db,'Checksum mismatch')
            else:
                if self.service:
                    self.service.check(db)
                self.advance(db,phase)
            return dict(phase=current(db)['phase'])

    @staticmethod
    def advance(db,phase):
        if phase=='backup':
            db.execute("""INSERT OR REPLACE INTO context_slot SELECT 1,sid,source,bytes,digest,unixepoch()
                          FROM context_switch""")
            if db.execute("""UPDATE context_switch SET phase='backed_up',updated=unixepoch(),
                    ticket=NULL WHERE source=target""").rowcount:
                return
        next_phase = 'restore' if phase=='backup' else 'verify'
        db.execute("""UPDATE context_switch SET phase=?,updated=unixepoch(),deadline=unixepoch()+?,
                      notified=0,progress=0,transferred=0,ticket=NULL""",(next_phase,TTL))

    def ready(self,db,s):
        from assignments import changed
        if not db.execute("""UPDATE responder SET mode=? WHERE id=1 AND mode=?
            AND (SELECT revision FROM context_switch)=(SELECT max(revision) FROM assignment_wakes)""",
            (s['target'],s['source'])).rowcount:
            raise ValueError('Assignments changed')
        db.execute("UPDATE context_switch SET phase='complete',updated=unixepoch(),ticket=NULL")
        changed(db)

    def stream(self,h):
        """No network IO under the registry lock. Cancel invalidates the next block."""
        auth = h.headers.get('Authorization','')
        if not auth.startswith('Bearer ') or h.headers.get('Origin') or h.headers.get('Transfer-Encoding'):
            raise ValueError('Denied')
        if not re.fullmatch(ID['pattern'],auth[7:]):
            raise ValueError('Denied')
        upload = h.command=='PUT'
        with closing(self.accounts.connect()) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT sid,phase,ticket FROM context_switch WHERE ticket IS NOT NULL').fetchone()
                if not row:
                    raise ValueError('Denied')
                sid,phase,ticket = row
                proof = hashlib.sha256(f'{sid}:{phase}:{auth[7:]}'.encode()).hexdigest()
                if not secrets.compare_digest(proof,ticket):
                    raise ValueError('Denied')
                s = self.check(db,sid)
                if upload != (s['phase']=='backup'):
                    raise ValueError('Wrong direction')
                db.execute("UPDATE context_switch SET ticket=NULL,transferred=-1 WHERE sid=?",(sid,))
            try:
                self._copy(h,db,s,upload)
            except (KeyError,TypeError,ValueError,OSError,sqlite3.Error) as exc:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if current(db).get('sid')==sid:
                        stop(db,SCOPE_REVIEW if isinstance(exc,HistoryScopeError) else 'Transfer failed')
                self.cleanup_needed = True
                raise ValueError('Transfer failed') from None

    def _copy(self,h,db,s,upload):
        sid = s['sid']
        path = self.root / sid
        size = int(h.headers['Content-Length'] or '0') if upload else s['bytes']
        if not 0 < size <= LIMIT:
            raise ValueError('Invalid size')
        h.connection.settimeout(15)
        sha = hashlib.sha256()
        with path.open('xb' if upload else 'rb') as file:
            if not upload:
                h.stream_started = True
                h.send_response(200)
                h.send_header('Cache-Control','no-store')
                h.send_header('Content-Type','application/octet-stream')
                h.send_header('Content-Length',str(size))
                h.end_headers()
            remaining = size
            while remaining:
                self.check(db,sid)
                data = (h.rfile if upload else file).read(min(remaining,BLOCK))
                if not data:
                    raise ValueError('Short transfer')
                if upload and remaining==size and not data.startswith(b'SQLite format 3\0'):
                    raise ValueError('Invalid SQLite')
                sha.update(data)
                (file if upload else h.wfile).write(data)
                remaining -= len(data)
                if not remaining or (size-remaining) % (4*BLOCK)==0:
                    with db:
                        if not db.execute("""UPDATE context_switch SET bytes=?,progress=?,updated=unixepoch()
                            WHERE sid=? AND transferred=-1 AND phase=?""",(size,size-remaining,sid,s['phase'])).rowcount:
                            raise ValueError('Stopped')
            if upload:
                file.flush()
                os.fsync(file.fileno())
        if upload:
            version = verify_snapshot(path)
            if self.service:
                self.service.validate(path)
            directory = os.open(self.root,os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        with db:
            db.execute('BEGIN IMMEDIATE')
            self.check(db,sid)
            if not upload and sha.hexdigest()!=s['digest']:
                stop(db,'Checksum mismatch')
                return
            if upload:
                db.execute('INSERT INTO context_evidence(sid,version) VALUES(?,?)',(sid,version))
            db.execute('UPDATE context_switch SET transferred=1,bytes=?,digest=?,updated=unixepoch()',
                       (size,sha.hexdigest()))
        if upload:
            h.respond(200,dict(bytes=size,sha256=sha.hexdigest()))

    def tick(self,profiles):
        with closing(self.accounts.connect()) as db, db:
            if not busy(db) and getattr(self,'clean',None)==current(db).get('sid','') and not self.cleanup_needed:
                return
            db.execute('BEGIN IMMEDIATE')
            s = current(db)
            self.clean = None if busy(db) else s.get('sid','')
            self.cleanup_needed = False
            if busy(db) and db.execute('SELECT deadline<=unixepoch() FROM context_switch').fetchone()[0]:
                stop(db,'Timed out')
            keep = {r[0] for r in db.execute('SELECT sid FROM context_slot')}
            if busy(db):
                keep.add(s['sid'])
            if self.service:
                self.service.cleanup(db,keep)
            db.execute('DELETE FROM context_evidence WHERE sid NOT IN (SELECT sid FROM context_switch UNION SELECT sid FROM context_slot)')
            for path in self.root.iterdir():
                if path.name not in keep and len(path.name)==64:
                    path.unlink(missing_ok=True)
            if not busy(db) or not db.execute('UPDATE context_switch SET notified=1 WHERE notified=0').rowcount:
                return
            webhook = db.execute('SELECT url,secret FROM responder WHERE id=1').fetchone()
        bot = s['source'] if s['phase']=='backup' else s['target']
        try:
            if self.service and bot in self.service.managed and s['phase']!='verify':
                self.service.stage(s,bot)
                return
            if bot=='grok':
                from responder_transport import post_webhook
                post_webhook(*webhook,dict(kind='context_db_'+s['phase']+'_request',switch_id=s['sid']))
            else:
                from slack_transport import post_signal
                signal = next(p['signal'] for p in profiles.values() if p.get('signal',{}).get('webhook') or p.get('signal',{}).get('bot_token'))
                post_signal(signal.get('webhook',''),'DOT-HA-CONTEXT',signal.get('bot_token',''),
                            signal.get('channel',''),context_notice=(s['phase'],s['sid']))
        except Exception as exc:
            with closing(self.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                now = current(db)
                if (now.get('sid'),now.get('phase'))==(s['sid'],s['phase']):
                    stop(db,SCOPE_REVIEW if isinstance(exc,HistoryScopeError) else 'Notification failed')

    def monitor(self,profiles,event):
        next_check = 0
        while not event.wait(1):
            if time.monotonic()>=next_check:
                next_check = time.monotonic()+BACKUP_POLL_SECONDS
                try:
                    self.schedule_backup()
                except (ValueError,OSError,sqlite3.Error):
                    print('Scheduled context backup unavailable',flush=True)
            try:
                self.tick(profiles)
            except (OSError,sqlite3.Error):
                continue
