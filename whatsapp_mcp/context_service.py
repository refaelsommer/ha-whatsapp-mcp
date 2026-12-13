"""Optional private SQLite service for responders without a persistent mount.

Managed Dot can use internal verification and accepted owner starts. External
readers require a separate authenticated deployment. The assignment controller cannot obtain a canary through the transfer API.
"""
from contextlib import closing
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import os
import re
import secrets
import sqlite3
from zoneinfo import ZoneInfo

from accounts import account_is_current
from account_inventory import stamp
from assignments import default_responder, effective_owner, RESPONDER
from automation_schema import tool, validate
from context_handoff import check_file, online_backup
from context_merge import merge_v5, scope_validator, TEXT_LIMIT, TURN_LIMIT, DAYS
from context_sync import ID
from context_transport import file_stamp
from context_repository import awaiting_activation, current, stop
from invocation_identity import requester_identity
from member_roster import PERSON, GROUP

PROBE = tool('context_db_preflight','Trusted standby responder only. Verify the current staged read path without WhatsApp traffic.',dict(switch_id=ID))
READY = tool('context_db_ready','Commit only after successful responder preflight on this exact deployment.',
             dict(switch_id=ID,sha256=ID,source_revision=dict(type='integer',minimum=0),canary=ID))
LOCAL = ZoneInfo('Asia/Jerusalem')
RECALL_LIMIT = 5
RECALL_TEXT_LIMIT = 400
SENSITIVE = re.compile(r'(?i)(?:\b(?:pin|password|passcode|otp|token|secret|bearer|bgn|code|api[_ -]?key)\b|קוד|סיסמ|(?:\d[ -]?){4,}|[A-Za-z0-9_-]{32,}|https?://\S+[?&#])')


HEBREW_SEQUENCE = re.compile(r'(?:[א-ת]+\s+){5}[א-ת]+')


def sensitive(text, names):
    # Only a verified account invocation prefix can be excluded from the
    # six-word heuristic. Check explicit secret indicators on the entire text.
    if SENSITIVE.search(text):
        return True
    body = text.lstrip()
    for name in names:
        if body.startswith(name) and body[len(name):len(name)+1].isspace():
            body = body[len(name):]
            break
    return bool(HEBREW_SEQUENCE.search(body))


def digest(value):
    return sha256(value.encode()).hexdigest()


def cutoff():
    return (datetime.now(LOCAL).date()-timedelta(days=DAYS-1)).isoformat()


def read_rows(db, account, chat, event, names=()):
    """Bound recall to the accepted turn, even after delayed or concurrent activity."""
    scope = (account,chat)
    if event is None:  # Storage preflight only, before any invocation exists.
        boundary = (float('inf'),0,'')
    else:
        boundary = db.execute("""SELECT ts_epoch,accepted_at_ms,event_ref FROM turns
            WHERE account=? AND chat_id=? AND event_ref=? AND caller_kind='owner'
            AND role='user'""",(*scope,event)).fetchone()
        if not boundary:
            raise ValueError('Current turn unavailable')
    rows = db.execute("""SELECT role,text,requester_name,status,truncated FROM turns
        WHERE account=? AND chat_id=? AND caller_kind='owner' AND israel_date>=?
        AND (ts_epoch,accepted_at_ms,event_ref)<(?,?,?)
        ORDER BY ts_epoch DESC,accepted_at_ms DESC,event_ref DESC LIMIT ?""",
        (*scope,cutoff(),*boundary,RECALL_LIMIT))
    turns = []
    previous = None
    for role,text,name,state,truncated in rows:
        if state=='ok':
            if not text:
                state = 'missing_text'
            elif sensitive(text,names if role=='user' else ()):
                state = 'redacted'
            elif truncated or len(text)>RECALL_TEXT_LIMIT:
                state = 'truncated'
        item = dict(role=role,state=state)
        if state in ('ok','truncated') and text:
            item['text'] = text[:RECALL_TEXT_LIMIT]
            if name and not sensitive(name,()):
                item['sender_name'] = name[:128]
            turns.append(item)
        if role=='user' and previous is None:
            # Never substitute an older visible answer for a withheld previous turn.
            previous = item
    return dict(turns=turns[::-1],answer_previous=previous)


def accepted_event(db, ref, generation, chat, args):
    from invocation_identity import fenced_action, invocation_action_key
    mid = args['message_id']
    action = fenced_action(db,ref,generation,chat,mid,args['executor_token'],args['epoch'])
    rows = db.execute("""SELECT ref,kind,source_time FROM invocation_event_refs
        WHERE account=? AND generation=? AND chat=? AND message_id=?""",
        (ref,generation,chat,mid))
    matches = [event for event,kind,ts in rows if kind in ('new','edit','reaction')
               and invocation_action_key(ref,generation,chat,mid,(kind,ts))==action]
    if len(matches)!=1:
        raise ValueError('Missing or ambiguous invocation')
    return matches[0]


class ContextService:
    def __init__(self, sync, config, *, catalog):
        self.catalog = catalog
        self.sync = sync
        self.accounts = sync.accounts
        self.root = self.accounts.root/'responder-context'
        self.root.mkdir(mode=0o700, exist_ok=True)
        if self.root.is_symlink() or self.root.stat().st_mode & 0o077:
            raise ValueError('Private storage required')
        self.backup_hours = config.get('backup_interval_hours',0)
        if type(self.backup_hours) is not int or not 0 <= self.backup_hours <= 24*365:
            raise ValueError('Invalid backup interval')
        self.managed = set(config['managed'])
        if not self.managed <= {'dot','grok'}:
            raise ValueError('Unknown managed responder')
        self.dot_start_context = config.get('dot_start_context',False)
        if type(self.dot_start_context) is not bool or (self.dot_start_context and self.managed!={'dot'}):
            raise ValueError('Managed Dot required for owner start context')
        self.policy = digest(json.dumps(config['scopes'],sort_keys=True))
        self.scopes = {}
        self.generations = {}
        for entry in config['scopes']:
            ref,chat,scope = (entry[k] for k in ('account','chat','scope'))
            gen = self.accounts.generation(ref)
            if (not gen or stamp(ref,gen)!=entry.get('generation_stamp') or
                    (ref,chat) in self.scopes or scope not in ('owner-self','dm','group')
                    or not (GROUP if scope=='group' else PERSON).fullmatch(chat)):
                raise ValueError('Unverified account scope')
            self.generations[ref] = gen
            self.scopes[ref,chat] = scope
        if len(self.scopes)!=len(config['scopes']):
            raise ValueError('Ambiguous scope')
        if not self.scopes:
            raise ValueError('Empty history scope')
        self.validate = scope_validator(self.scopes)
        self.deployments = {}
        sync.service = self

    def bind(self, bot, listener, token):
        if not isinstance(token,str) or not re.fullmatch('[A-Za-z0-9_-]{43,128}',token):
            raise ValueError('Separate responder credential required')
        key = ('Bearer '+token).encode()
        signature = sha256(key).hexdigest()
        if (key in listener.principals or signature in self.deployments.values()
                or listener.extra_principal and listener.extra_principal[0]==signature):
            raise ValueError('Overlapping responder credentials')
        self.deployments[bot] = signature
        listener.principals[key] = Reader(self,bot)

    def check(self,db):
        if any(not account_is_current(db,ref,gen) for ref,gen in self.generations.items()):
            raise ValueError('Context scope changed')

    def path(self,db,bot):
        self.check(db)
        row = db.execute('SELECT sid,policy FROM context_active WHERE bot=?',(bot,)).fetchone()
        if not row:
            return None
        if row[1]!=self.policy or not re.fullmatch(ID['pattern'],row[0]):
            raise ValueError('History policy changed')
        path = self.root/row[0]
        if not path.is_file() or path.is_symlink():
            raise ValueError('Active context missing')
        return path

    def cleanup(self,db,keep):
        protected = keep | {row[0] for row in db.execute('SELECT sid FROM context_active')}
        for path in self.root.iterdir():
            if re.fullmatch(ID['pattern'],path.name) and path.name not in protected:
                path.unlink(missing_ok=True)

    def stage(self,s,bot):
        sid = s['sid']
        transfer = self.sync.root/sid
        with closing(self.accounts.connect()) as db:
            before = self.path(db,bot)
        if s['phase']=='backup':
            if not before:
                raise ValueError('No active database')
            online_backup(before,transfer)
            self.validate(transfer)
            output = transfer
        else:
            proof = check_file(transfer)
            if (proof['bytes'],proof['sha256'])!=(s['bytes'],s['digest']):
                raise ValueError('Snapshot mismatch')
            output = self.root/sid
            merge_v5(before,bot,self.validate)(transfer,output)
            self.validate(output)
        proof = check_file(output)
        with output.open('rb') as file:
            os.fsync(file.fileno())
        directory = os.open(output.parent,os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.check(db)
            if self.sync.check(db,sid,bot)['phase']!=s['phase']:
                raise ValueError('Stale restore')
            if s['phase']=='backup':
                db.execute('INSERT INTO context_evidence(sid,version) VALUES(?,?)',(sid,proof['schema_version']))
                db.execute('UPDATE context_switch SET digest=?,bytes=?',(proof['sha256'],proof['bytes']))
            else:
                db.execute('UPDATE context_evidence SET staged_digest=? WHERE sid=?',(proof['sha256'],sid))
            self.sync.advance(db,s['phase'])

    def preflight(self,bot,args,commit):
        if bot=='dot' and self.dot_start_context:
            raise ValueError('Managed verification only')
        return self._verify(bot,args,commit,internal=False)

    def verify_managed_dot(self,sid):
        if not self.dot_start_context or self.managed!={'dot'}:
            raise ValueError('Managed verification disabled')
        return self._verify('dot',dict(switch_id=sid),True,internal=True)

    def _verify(self,bot,args,commit,*,internal):
        sid = args['switch_id']
        with closing(self.accounts.connect()) as db, db:
            # Hash outside the registry lock so cancellation never waits on I/O.
            initial = self.sync.check(db,sid,bot)
            if initial['phase']!='verify':
                raise ValueError('No pending preflight')
            managed = bot in self.managed
            path = (self.root if managed else self.sync.root)/sid
            files = [path]
            if internal:
                files.append(self.sync.root/sid)
            def stamps():
                if any(p.is_symlink() or not p.is_file() for p in files):
                    raise ValueError('Invalid snapshot')
                return [file_stamp(p.stat()) for p in files]
            before = stamps()
            if internal:
                transfer = check_file(files[1])
                if transfer!=dict(bytes=initial['bytes'],sha256=initial['digest'],schema_version=initial['schema_version']):
                    raise ValueError('Transfer mismatch')
            proof = check_file(path)
            self.validate(path)
            if managed:
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
                    reader.execute('PRAGMA trusted_schema=OFF')
                    for ref,chat in self.scopes:
                        read_rows(reader,ref,chat,None)
            db.execute('BEGIN IMMEDIATE')
            s = self.sync.check(db,sid,bot)
            self.check(db)
            rev,expected,challenge = db.execute("""SELECT revision,staged_digest,canary_digest
                FROM context_switch JOIN context_evidence USING(sid) WHERE sid=?""",(sid,)).fetchone()
            if stamps()!=before or s['phase']!='verify' or proof['sha256']!=(expected if managed else s['digest']):
                raise ValueError('Preflight mismatch')
            if internal:
                db.execute('INSERT OR REPLACE INTO context_managed_verification VALUES(1,?,?)',
                           (sid,proof['sha256']))
            else:
                binding = dict(switch_id=sid,source_revision=rev,sha256=s['digest'])
                prefix = json.dumps([binding,proof['sha256'],bot,self.deployments[bot],self.policy])
                if not commit:
                    nonce = secrets.token_hex(32)
                    db.execute('UPDATE context_evidence SET canary_digest=? WHERE sid=?',(digest(prefix+nonce),sid))
                    return dict(binding,canary=nonce)
                if (any(args[k]!=v for k,v in binding.items()) or not challenge or
                        not secrets.compare_digest(challenge,digest(prefix+args['canary']))):
                    raise ValueError('Invalid readiness receipt')
            if managed:
                db.execute('INSERT OR REPLACE INTO context_active VALUES(?,?,?)',(bot,sid,self.policy))
            db.execute('UPDATE context_evidence SET canary_digest=NULL WHERE sid=?',(sid,))
            self.sync.ready(db,s)
            return dict(phase='complete',switch_id=sid)

    def attach_owner_context(self, catalog, operation, accepted):
        """Only enrich a fresh, server-issued Dot owner reservation. Never accept scope from tool inputs."""
        if not self.dot_start_context or catalog is not self.catalog:
            return
        try:
            ref = accepted['account_ref']
            chat = accepted['chat_jid']
            event = accepted['event_ref']
            if (accepted['caller_kind']!='owner' or accepted['state']!='preparing'
                    or accepted['chat_id']!=chat or not event or (ref,chat) not in self.scopes
                    or operation!=catalog.name(ref,'invocation_start')):
                return
            identity = requester_identity(ref,self.generations[ref],chat,'owner',None,None,event)
            if accepted.get('requester_id')!=identity['requester_id']:
                return
            fence = {key:accepted[key] for key in ('account_ref','chat_jid','message_id','executor_token','epoch')}
            accepted['owner_context'] = Reader(self,'dot').recall(fence,expected_event=event)
        except Exception:
            # A reservation has already succeeded. Never lose its token or retry start.
            print('Owner context unavailable',flush=True)

    def invocation_names(self,db,ref):
        row = db.execute("SELECT metadata FROM assignment_accounts WHERE ref=? AND stamp=?",
                         (ref,stamp(ref,self.generations[ref]))).fetchone()
        if not row or not row[0]:
            return ()
        return sorted(json.loads(row[0])['invocation_names'],key=len,reverse=True)

    def selected(self,db,bot,ref,chat):
        if ((ref,chat) not in self.scopes or bot not in self.managed or
            bot!=default_responder(db) or effective_owner(db,RESPONDER,bot)!=bot):
            raise ValueError('Context unavailable')
        path = self.path(db,bot)
        if not path:
            raise ValueError('No active context')
        return path

    def record(self,ref,gen,chat,mid,event,text,receipt=None,*,reaction=None):
        sender = None
        observed = datetime.now(timezone.utc)
        if reaction is not None:
            if (receipt or not isinstance(reaction,dict) or reaction.get('deleted') or
                    reaction.get('chat_jid')!=chat or reaction.get('id')!=mid):
                return
            text = reaction.get('text')
            if not isinstance(text,str) or not text.strip():
                return
            name = reaction.get('sender_name')
            if isinstance(name,str) and name.strip() and not sensitive(name,()):
                sender = name.strip()[:128]
            target_time = reaction.get('timestamp')
            if target_time is not None:
                try:
                    when = (datetime.fromtimestamp(target_time,timezone.utc)
                            if type(target_time) in (int,float) else datetime.fromisoformat(target_time))
                    if when.tzinfo is None or when>observed or when.astimezone(LOCAL).date().isoformat()<cutoff():
                        return
                    observed = when.astimezone(timezone.utc)
                except (ValueError,TypeError,OverflowError,OSError):
                    return
        if not text or not event or not re.fullmatch('[a-f0-9]{32}',event) or self.generations.get(ref)!=gen:
            return
        with closing(self.accounts.connect()) as registry,registry:
            registry.execute('BEGIN IMMEDIATE')
            bot = default_responder(registry)
            if bot not in self.managed or (ref,chat) not in self.scopes:
                return
            path = self.selected(registry,bot,ref,chat)
            state = current(registry)
            if state.get('source')!=state.get('target'):
                stop(registry,'Activity changed')
            now = datetime.now(timezone.utc)
            local = observed.astimezone(LOCAL)
            ts = now.isoformat()
            role = 'assistant' if receipt else 'user'
            key = digest(f'reply:{bot}:{event}:0')[:32] if receipt else event
            hidden = sensitive(text,() if receipt else self.invocation_names(registry,ref))
            with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db,db:
                db.execute('PRAGMA secure_delete=ON')
                if receipt and not db.execute("SELECT 1 FROM turns WHERE account=? AND chat_id=? AND event_ref=? AND role='user' AND caller_kind='owner'",
                        (ref,chat,event)).fetchone():
                    return
                if not db.execute('INSERT OR IGNORE INTO dedupe_refs VALUES(?,?,?,?)',(ref,chat,key,ts)).rowcount:
                    return
                db.execute("""INSERT INTO chats(account,chat_id,chat_scope,created_at_utc,updated_at_utc)
                    VALUES(?,?,?,?,?) ON CONFLICT(account,chat_id) DO UPDATE SET updated_at_utc=excluded.updated_at_utc,revision=revision+1""",
                    (ref,chat,self.scopes[ref,chat],ts,ts))
                db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,local_time,
                    caller_kind,requester_name,text,status,truncated,updated_at_utc,source_bot,role,reply_to_event_ref)
                    VALUES(?,?,?,?,?,?,?,?,'owner',?,?,?,?,?,?,?,?)""",
                    (ref,chat,key,receipt or mid,observed.isoformat(),observed.timestamp(),local.date().isoformat(),local.time().isoformat(),sender,
                     None if hidden else text[:TEXT_LIMIT],'redacted' if hidden else 'ok',int(len(text)>TEXT_LIMIT),ts,bot,role,event if receipt else None))
                db.execute("""DELETE FROM turns WHERE israel_date<? OR id IN
                    (SELECT id FROM turns WHERE account=? AND chat_id=? ORDER BY ts_epoch DESC,id DESC LIMIT -1 OFFSET ?)""",
                    (cutoff(),ref,chat,TURN_LIMIT))
                db.execute("""DELETE FROM dedupe_refs WHERE rowid IN (SELECT rowid FROM dedupe_refs
                    WHERE account=? AND chat_id=? ORDER BY seen_at_utc DESC LIMIT -1 OFFSET ?)""",(ref,chat,2*TURN_LIMIT))


class Reader:
    """Responder-only connector. No controller, WhatsApp send or administrative APIs."""
    def __init__(self,service,bot):
        self.service,self.bot = service,bot

    def list_tools(self):
        from scoped_invocation import COMMON
        return [PROBE,READY,tool('context_db_recall','Read recent owner context only for the accepted invocation.',
                dict(COMMON,account_ref=dict(type='string',enum=sorted(self.service.generations))))]

    def call_tool(self,name,args):
        schema = next((t for t in self.list_tools() if t['name']==name),None)
        if not schema:
            raise ValueError('Unknown reader operation')
        validate(args,schema['inputSchema'],name)
        if name=='context_db_recall':
            result = self.recall(args)
        else:
            result = self.service.preflight(self.bot,args,name=='context_db_ready')
        return dict(structuredContent=result,content=[dict(type='text',text=json.dumps(result))])

    def recall(self,args,*,expected_event=None):
        ref = args['account_ref']
        service = self.service
        chat = args['chat_jid']
        catalog = service.catalog
        generation = service.generations[ref]
        fence = {k:v for k,v in args.items() if k!='account_ref'}
        def authorize():
            if catalog.local_generations.get(ref)!=generation:
                raise ValueError('Source changed')
            result = catalog.endpoints[ref].call_tool('account_permissions',fence)
            if result.get('structuredContent',{}).get('requesting_account')!=ref:
                raise ValueError('Lease required')
        # A cached recall schema is not a standby capability. Reject before
        # contacting even the internal account permissions handler.
        with closing(service.accounts.connect()) as guard:
            guard.execute('BEGIN')
            if expected_event is not None and awaiting_activation(guard):
                raise ValueError('Pending activation')
            service.selected(guard,self.bot,ref,chat)
        authorize()
        with closing(service.accounts.connect()) as db,db:
            db.execute('BEGIN')
            path = service.selected(db,self.bot,ref,chat)
            event = accepted_event(db,ref,generation,chat,args)
            if expected_event is not None and event!=expected_event:
                raise ValueError('Invocation changed')
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
                reader.execute('PRAGMA trusted_schema=OFF')
                result = read_rows(reader,ref,chat,event,service.invocation_names(db,ref))
        authorize()
        with closing(service.accounts.connect()) as guard:
            guard.execute('BEGIN')
            if (service.selected(guard,self.bot,ref,chat)!=path or
                    expected_event is not None and awaiting_activation(guard)):
                raise ValueError('Selected context changed')
            if expected_event is not None:
                result.update(switch_id=path.name,generation_stamp=stamp(ref,generation))
        return result
