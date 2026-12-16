"""Durable, single-flight context handoff. Only a responder receipt changes ownership."""
from contextlib import closing
import time
import secrets
import re
import sqlite3

import snapshot_history
from automation_schema import tool, validate
from responder_context import caller
from context_handoff import HistoryScopeError, SCHEMA_VERSION, READABLE_SCHEMAS, snapshot_version, LIMIT
from context_repository import backup_hours, busy, current, stop, verification_evidence
from runtime_config import CONTEXT_PHASE_SECONDS, CONTEXT_BACKUP_POLL_SECONDS, CONTEXT_REQUEST_RETENTION_SECONDS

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
GROK_RESTORE = tool('context_db_restore_complete',
    'Confirm the downloaded manifest and separately pin the verified merged file digest.',
    dict(PROOF,integrity_ok=dict(type='boolean',enum=[True]),staged_sha256=ID))
GROK_READY = tool('context_db_grok_ready',
    'Grok only. Commit after a fresh responder process reopens the pinned stage and passes SQLite integrity_check.',
    dict(switch_id=ID,source_revision=dict(type='integer',minimum=0),sha256=ID,
         staged_sha256=ID,integrity_ok=dict(type='boolean',enum=[True]),reopened=dict(type='boolean',enum=[True])))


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
        from context_transport import ContextTransport
        self.accounts = accounts
        self.transport = ContextTransport(self,verify_snapshot,ID['pattern'],SCOPE_REVIEW)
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
             (SELECT max(revision) FROM assignment_wakes),'',0)""",(sid,bot,bot,CONTEXT_PHASE_SECONDS,int(not notify)))
        db.execute('INSERT OR REPLACE INTO context_backup_clock VALUES(1,unixepoch())')
        return sid

    def request_backup(self,reviewed):
        """Queue one owner-requested export using the same HA wake as the timer."""
        from responder import ResponderStatus
        if not self.service or 'grok' in self.service.managed or not reviewed:
            raise ValueError('External backup unavailable')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            ResponderStatus.read(db).check_review(reviewed)
            sid = self._backup_job(db,'grok',notify=True)
            if not sid:
                raise ValueError('Waiting for responder activation')
            return sid

    def schedule_backup(self):
        from assignments import default_responder
        if not self.service:
            return
        with closing(self.accounts.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            hours = backup_hours(db,self.service)
            if not hours:
                return
            # Only a completed, verified export creates a slot. A failed first
            # attempt or simply saving a schedule must never bootstrap uploads.
            if busy(db) or not db.execute("""SELECT 1 FROM context_slot s
                    JOIN context_evidence e USING(sid)
                    LEFT JOIN context_backup_clock c ON c.id=s.id
                    WHERE s.id=1 AND e.version IS NOT NULL AND
                    max(coalesce(c.last_attempt,0),s.updated)+?<=unixepoch()""",
                    (hours*3600,)).fetchone():
                return
            bot = default_responder(db)
            # Managed history is already written in HA. Keep the last verified
            # slot intact until an explicit handoff takes its fresh snapshot.
            if bot=='grok' and bot not in self.service.managed:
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
            if self.service.handles_phase(db,'grok','backup'):
                raise ValueError('HA owns the active backup')
            sid = self._backup_job(db,'grok',notify=False)
            db.execute('DELETE FROM context_backup_requests WHERE created<unixepoch()-?',(CONTEXT_REQUEST_RETENTION_SECONDS,))
            db.execute('INSERT INTO context_backup_requests VALUES(?,?,unixepoch())',(args['request_id'],sid))
            return dict(switch_id=sid,phase='backup')

    def call(self,name,args):
        report = caller.get()=='grok' and getattr(self.service,'grok_mcp_readback',False)
        if name==GROK_READY['name']:
            if not report:
                raise ValueError('Grok MCP readback disabled')
            validate(args,GROK_READY['inputSchema'],name)
            return self.service.verify_grok_report(args)
        grok_restore = report and name==GROK_RESTORE['name']
        validate(args,GROK_RESTORE['inputSchema'] if grok_restore else SCHEMAS[name],name)
        if name=='context_db_status':
            with closing(self.accounts.connect()) as db:
                db.execute('BEGIN')
                s = current(db)
                if not s or s['sid']!=args['switch_id'] or caller.get() not in (s['source'],s['target']):
                    raise ValueError('Unknown handoff')
                transferred,revision = db.execute('SELECT transferred,revision FROM context_switch').fetchone()
                evidence = verification_evidence(db,s['sid'])
                if (report and s['phase']=='restore' and s['target']=='grok'
                        and db.execute('SELECT 1 FROM context_grok_readback WHERE sid=?',(s['sid'],)).fetchone()):
                    evidence['verification'] = 'grok_mcp'
                return dict(**evidence, **({'reason':'scope_review'} if s['reason']==SCOPE_REVIEW else {}),
                            switch_id=s['sid'],phase=s['phase'],source=s['source'],target=s['target'],expires=s['deadline'],
                            schema_version=s['schema_version'],source_revision=revision,transferred=transferred==1,bytes=s['bytes'],sha256=s['digest'])
        if name=='context_db_backup_complete':
            with closing(self.accounts.connect()) as db:
                db.execute('BEGIN')
                snapshot = self.check(db,args['switch_id'],caller.get())
                if snapshot['phase']!='backup':
                    raise ValueError('Wrong context phase')
                if db.execute('SELECT transferred FROM context_switch').fetchone()[0]!=1:
                    raise ValueError('Transfer incomplete')
            stamp = self.transport.verify_upload(snapshot)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            s = self.check(db,args['switch_id'],caller.get())
            sid,phase = s['sid'],s['phase']
            if (self.service and self.service.managed_return and self.service.handles_phase(db,caller.get(),phase)
                    or name!='context_db_failed' and (phase=='verify' or self.service and caller.get() in self.service.managed)):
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
            elif phase=='backup' and (not stamp or stamp!=self.transport.upload_stamp(sid)):
                stop(db,'Checksum mismatch')
            else:
                if self.service:
                    self.service.check(db)
                if grok_restore:
                    if (not re.fullmatch(ID['pattern'],args['staged_sha256'])
                            or not db.execute('SELECT 1 FROM context_grok_readback WHERE sid=?',(sid,)).fetchone()):
                        raise ValueError('Invalid Grok restore binding')
                    db.execute('UPDATE context_evidence SET staged_digest=? WHERE sid=?',
                               (args['staged_sha256'],sid))
                self.advance(db,phase)
            return dict(phase=current(db)['phase'])

    def advance(self,db,phase):
        if phase=='backup':
            if getattr(self.service,'managed_return',False) and db.execute('SELECT 1 FROM context_switch WHERE source<>target').fetchone():
                db.execute('INSERT OR REPLACE INTO context_prior_slot SELECT * FROM context_slot')
            source, transferred = db.execute('SELECT source,transferred FROM context_switch').fetchone()
            local = transferred == 0 and self.service and self.service.handles_phase(db, source, 'backup')
            snapshot_history.publish(db, snapshot_history.policy_stamp(self.service) if local else None)
            if db.execute("""UPDATE context_switch SET phase='backed_up',updated=unixepoch(),
                    ticket=NULL WHERE source=target""").rowcount:
                return
        next_phase = 'restore' if phase=='backup' else 'verify'
        db.execute("""UPDATE context_switch SET phase=?,updated=unixepoch(),deadline=unixepoch()+?,
                      notified=0,progress=0,transferred=0,ticket=NULL""",(next_phase,CONTEXT_PHASE_SECONDS))

    def ready(self,db,s):
        from assignments import changed
        if not db.execute("""UPDATE responder SET mode=? WHERE id=1 AND mode=?
            AND (SELECT revision FROM context_switch)=(SELECT max(revision) FROM assignment_wakes)""",
            (s['target'],s['source'])).rowcount:
            raise ValueError('Assignments changed')
        db.execute("UPDATE context_switch SET phase='complete',updated=unixepoch(),ticket=NULL")
        changed(db)

    def stream(self,h):
        self.transport.stream(h)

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
            keep = {r[0] for r in db.execute('SELECT sid FROM context_slot UNION SELECT sid FROM context_prior_slot')}
            if busy(db):
                keep.add(s['sid'])
            if self.service:
                self.service.cleanup(db,keep)
            # Only exports live in the snapshot directory. Retaining their IDs in the
            # managed reader directory would also retain stale, writable context files.
            keep.update(r[0] for r in db.execute('SELECT sid FROM context_snapshots'))
            db.execute('''DELETE FROM context_evidence WHERE sid NOT IN
                (SELECT sid FROM context_switch UNION SELECT sid FROM context_slot
                 UNION SELECT sid FROM context_prior_slot UNION SELECT sid FROM context_snapshots)''')
            for path in self.root.iterdir():
                if path.name not in keep and len(path.name)==64:
                    path.unlink(missing_ok=True)
            if not busy(db) or not db.execute('UPDATE context_switch SET notified=1 WHERE notified=0').rowcount:
                return
            webhook = db.execute('SELECT url,secret FROM responder WHERE id=1').fetchone()
            bot = s['source'] if s['phase']=='backup' else s['target']
        managed_verify = s['phase']=='verify' and self.service and self.service.owner_reader(bot)
        try:
            if managed_verify:
                self.service.verify_managed(bot,s['sid'])
                return
            if self.service and s['phase']!='verify':
                with closing(self.accounts.connect()) as guard:
                    local = self.service.handles_phase(guard,bot,s['phase'])
                if local:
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
                    failure = 'Restore verification failed' if managed_verify else 'Notification failed'
                    stop(db,SCOPE_REVIEW if isinstance(exc,HistoryScopeError) else failure)

    def monitor(self,profiles,event):
        next_check = 0
        while not event.wait(1):
            if time.monotonic()>=next_check:
                next_check = time.monotonic()+CONTEXT_BACKUP_POLL_SECONDS
                try:
                    self.schedule_backup()
                except (ValueError,OSError,sqlite3.Error):
                    print('Scheduled context backup unavailable',flush=True)
            try:
                self.tick(profiles)
            except (OSError,sqlite3.Error):
                continue
