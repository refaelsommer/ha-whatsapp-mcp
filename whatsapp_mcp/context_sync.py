"""Durable, single-flight context handoff. Only a restore receipt changes ownership."""
from contextlib import closing
import hashlib
import time
import os
import secrets
import re
import sqlite3


from automation_schema import tool, validate
from responder_context import caller

LIMIT = 200 * 1024 * 1024
BLOCK = 256 * 1024
TTL = 300
ACTIVE = ('backup','restore')
ID = dict(type='string', pattern='^[0-9a-f]{64}$')
PROOF = dict(switch_id=ID, sha256=ID, bytes=dict(type='integer', minimum=1, maximum=LIMIT),
             schema_version=dict(type='integer', enum=[4]))
STATUS = tool('context_db_status','Read the current handoff by trusted notice reference.',dict(switch_id=ID))
STATUS['annotations'] = {'readOnlyHint':True}
TOOLS = [
    STATUS,
    tool('context_db_transfer','Private control worker only. Exchange current trusted notice for one scoped binary transfer using the private helper challenge.',dict(switch_id=ID,challenge=ID)),
    tool('context_db_backup_complete','Confirm a consistent SQLite v4 export after upload.',PROOF),
    tool('context_db_restore_complete','Confirm verified staged merge and integrity before activation.',dict(PROOF,integrity_ok=dict(type='boolean',enum=[True]))),
    tool('context_db_failed','Abort the current phase without changing ownership.',dict(switch_id=ID)),
]
SCHEMAS = {t['name']:t['inputSchema'] for t in TOOLS}


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS context_switch(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, target TEXT, phase TEXT,
        updated INTEGER, deadline INTEGER, notified INTEGER, ticket TEXT, transferred INTEGER,
        bytes INTEGER, digest TEXT, revision INTEGER, reason TEXT, progress INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_slot(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, bytes INTEGER, digest TEXT, updated INTEGER)""")


def current(db):
    row = db.execute('SELECT sid,source,target,phase,updated,deadline,bytes,digest,reason,progress FROM context_switch').fetchone()
    return dict(zip('sid source target phase updated deadline bytes digest reason progress'.split(),row)) if row else {}


def busy(db):
    return current(db).get('phase') in ACTIVE


def stop(db, reason, phase='failed'):
    db.execute("UPDATE context_switch SET phase=?,reason=?,updated=unixepoch(),ticket=NULL WHERE phase IN ('backup','restore')",
               (phase,reason))


def cancel(accounts,sid):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not busy(db) or current(db)['sid'] != sid:
            raise ValueError('Switch changed')
        stop(db,'Cancelled','cancelled')


def start(db,source,target,revision):
    if busy(db):
        raise ValueError('Switch already in progress')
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
                or not db.execute("SELECT 1 FROM schema_meta WHERE key IN ('version','schema_version') AND value='4'").fetchone()):
            raise ValueError('Invalid SQLite snapshot')
        if any(row[1]=='requester_id' for row in db.execute('PRAGMA table_info(turns)')):
            if db.execute("SELECT 1 FROM turns WHERE requester_id IS NOT NULL LIMIT 1").fetchone():
                raise ValueError('Invalid identity field')


class Sync:
    def __init__(self,accounts):
        self.accounts = accounts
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
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS sync_abort_{table}_{event}
                    AFTER {event} ON {table} BEGIN
                    UPDATE context_switch SET phase='failed',reason='Activity changed',ticket=NULL,updated=unixepoch()
                    WHERE phase IN ('backup','restore'); END""")

            db.execute("""CREATE TRIGGER IF NOT EXISTS sync_revision_change AFTER UPDATE OF revision ON assignment_wakes
                BEGIN UPDATE context_switch SET phase='failed',reason='Assignments changed',ticket=NULL,updated=unixepoch()
                WHERE phase IN ('backup','restore') AND revision!=NEW.revision; END""")

    def check(self,db,sid,bot=None):
        s = current(db)
        if (not busy(db) or s['sid'] != sid or not db.execute(
                'SELECT 1 FROM context_switch WHERE deadline>unixepoch()').fetchone()
                or bot and bot != s['source' if s['phase']=='backup' else 'target']):
            raise ValueError('Inactive context transfer')
        return s

    def call(self,name,args):
        validate(args,SCHEMAS[name],name)
        if name=='context_db_status':
            with closing(self.accounts.connect()) as db:
                db.execute('BEGIN')
                s = current(db)
                if not s or s['sid']!=args['switch_id'] or caller.get() not in (s['source'],s['target']):
                    raise ValueError('Unknown handoff')
                transferred,revision = db.execute('SELECT transferred,revision FROM context_switch').fetchone()
                return dict(switch_id=s['sid'],phase=s['phase'],source=s['source'],target=s['target'],expires=s['deadline'],
                            source_revision=revision,transferred=transferred==1,bytes=s['bytes'],sha256=s['digest'])
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            s = self.check(db,args['switch_id'],caller.get())
            sid,phase = s['sid'],s['phase']
            if name=='context_db_failed':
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
                    schema_version=4,source_bot=s['source'],sha256=s['digest'],bytes=s['bytes'])
            elif name != 'context_db_'+phase+'_complete':
                raise ValueError('Wrong context phase')
            elif db.execute('SELECT transferred FROM context_switch').fetchone()[0] != 1:
                raise ValueError('Transfer incomplete')
            elif (args['sha256'],args['bytes']) != (s['digest'],s['bytes']):
                stop(db,'Checksum mismatch')
            elif phase=='backup':
                db.execute("""INSERT OR REPLACE INTO context_slot SELECT 1,sid,source,bytes,digest,unixepoch()
                              FROM context_switch""")
                db.execute("""UPDATE context_switch SET phase='restore',updated=unixepoch(),
                    deadline=unixepoch()+?,notified=0,progress=0,transferred=0,ticket=NULL""",(TTL,))
            else:
                from assignments import changed
                if not db.execute("""UPDATE responder SET mode=? WHERE id=1 AND mode=?
                    AND (SELECT revision FROM context_switch)=(SELECT max(revision) FROM assignment_wakes)""",
                    (s['target'],s['source'])).rowcount:
                    stop(db,'Assignments changed')
                else:
                    db.execute("UPDATE context_switch SET phase='complete',updated=unixepoch(),ticket=NULL")
                    changed(db)
            return dict(phase=current(db)['phase'])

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
            except (KeyError,TypeError,ValueError,OSError,sqlite3.Error):
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if current(db).get('sid')==sid:
                        stop(db,'Transfer failed')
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
            verify_snapshot(path)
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
            for path in self.root.iterdir():
                if path.name not in keep and len(path.name)==64:
                    path.unlink(missing_ok=True)
            if not busy(db) or not db.execute('UPDATE context_switch SET notified=1 WHERE notified=0').rowcount:
                return
            webhook = db.execute('SELECT url,secret FROM responder WHERE id=1').fetchone()
        bot = s['source'] if s['phase']=='backup' else s['target']
        try:
            if bot=='grok':
                from responder_transport import post_webhook
                post_webhook(*webhook,dict(kind='context_db_'+s['phase']+'_request',switch_id=s['sid']))
            else:
                from slack_transport import post_signal
                signal = next(p['signal'] for p in profiles.values() if p.get('signal',{}).get('webhook') or p.get('signal',{}).get('bot_token'))
                post_signal(signal.get('webhook',''),'DOT-HA-CONTEXT',signal.get('bot_token',''),
                            signal.get('channel',''),context_notice=(s['phase'],s['sid']))
        except Exception:
            with closing(self.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                now = current(db)
                if (now.get('sid'),now.get('phase'))==(s['sid'],s['phase']):
                    stop(db,'Notification failed')

    def monitor(self,profiles,event):
        while not event.wait(1):
            try:
                self.tick(profiles)
            except (OSError,sqlite3.Error):
                continue
