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
from runtime_config import MAX_BACKUP_HOURS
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
from responder_context import caller

PROBE = tool('context_db_preflight','Trusted standby responder only. Verify the current staged read path without WhatsApp traffic.',dict(switch_id=ID))
READY = tool('context_db_ready','Commit only after successful responder preflight on this exact deployment.',
             dict(switch_id=ID,sha256=ID,source_revision=dict(type='integer',minimum=0),canary=ID))
LOCAL = ZoneInfo('Asia/Jerusalem')
RECALL_LIMIT = 5
RECALL_TEXT_LIMIT = 400


def digest(value):
    return sha256(value.encode()).hexdigest()


def cutoff():
    return (datetime.now(LOCAL).date()-timedelta(days=DAYS-1)).isoformat()


SEARCH_NAME = 'context_db_search'
OWNER_HISTORY_HINT = (
    'Recent window only. Before answering about earlier exchanges, another bot’s replies or a day summary, '
    'call context_db_search using this start’s account_ref, chat_jid, message_id, event_ref, executor_token and epoch. '
    'For a timeline omit query, start at offset 0 and follow next_offset until the requested period is covered '
    'or exhausted. Include assistant replies by source_bot and ts_utc. Report gaps if coverage is incomplete.'
)
MAX_QUERY_CHARS = 200
MAX_OFFSET = 2**31-1


def search_schema():
    from scoped_invocation import COMMON
    schema = tool(SEARCH_NAME, 'Search earlier turns in this accepted owner invocation’s chat, including both bots’ replies. '
                  'Copy all required fields including event_ref from the accepted start. For a timeline omit query, '
                  'page with next_offset and use role, source_bot and ts_utc. has_hidden_turns signals gaps in unfiltered history. Never claim completeness.',
                  dict(COMMON,account_ref=dict(type='string',pattern='^person-[a-j]$'),
                       event_ref=dict(type='string',pattern='^[0-9a-f]{32}$')))
    schema['inputSchema']['properties'].update(query=dict(type='string',minLength=1,maxLength=MAX_QUERY_CHARS),
                                              offset=dict(type='integer',minimum=0,maximum=MAX_OFFSET))
    schema['annotations'] = {'readOnlyHint':True}
    return schema


def read_rows(db, account, chat, event, *, full=False, search=None, caller_kind="owner", group_history=False):
    """Bound recall to the accepted turn, even after delayed or concurrent activity."""
    scope = (account,chat)
    if event is None:  # Storage preflight only, before any invocation exists.
        boundary = (float('inf'),0,'')
    else:
        boundary = db.execute("""SELECT ts_epoch,accepted_at_ms,event_ref FROM turns
            WHERE account=? AND chat_id=? AND event_ref=? AND caller_kind=?
            AND role='user'""",(*scope,event,caller_kind)).fetchone()
        if not boundary:
            raise ValueError('Current turn unavailable')
    if caller_kind=='member' and (not group_history or not GROUP.fullmatch(chat)):
        raise ValueError('Member group required')
    include_members = group_history and bool(GROUP.fullmatch(chat))
    needle, skip = search or ('',0)
    limit = RECALL_TEXT_LIMIT if search is None else TEXT_LIMIT
    rows = db.execute("""SELECT role,text,requester_name,status,truncated,ts_utc,source_bot FROM turns
        WHERE account=? AND chat_id=? AND (caller_kind='owner' OR (? AND caller_kind='member')) AND israel_date>=?
        AND (ts_epoch,accepted_at_ms,event_ref)<(?,?,?)
        AND (?='' OR instr(lower(text),lower(?))>0)
        ORDER BY ts_epoch DESC,accepted_at_ms DESC,event_ref DESC LIMIT ?""",
        (*scope,include_members,'' if full else cutoff(),*boundary,needle,needle,RECALL_LIMIT+1 if search is None else -1))
    visibility = {}
    turns = []
    previous = None
    for index,(role,text,name,state,truncated,ts,source_bot) in enumerate(rows):
        if search is None and index==RECALL_LIMIT:
            if caller_kind=='owner':
                visibility['has_earlier_rows'] = True
            break
        if state=='ok':
            if not text:
                state = 'missing_text'
            elif truncated or len(text)>limit:
                state = 'truncated'
        item = dict(role=role,state=state)
        if state in ('ok','truncated') and text:
            if search is not None:
                if skip:
                    skip -= 1
                    continue
                if len(turns)==RECALL_LIMIT:
                    return dict(turns=turns,next_offset=search[1]+RECALL_LIMIT,**visibility)
            if search is not None or caller_kind=='owner':
                item['ts_utc'] = ts
            if caller_kind=='owner' and source_bot in ('dot','grok'):
                # The original processor survives a merge. Never infer it from the current reader.
                item['source_bot'] = source_bot
            item['text'] = text[:limit]
            if name:
                item['sender_name'] = name[:128]
            turns.append(item)
        elif caller_kind=='owner' and not needle:
            visibility['has_hidden_turns'] = True
        if role=='user' and previous is None:
            # Never substitute an older visible answer for a withheld previous turn.
            previous = item
    if search is not None:
        return dict(turns=turns,next_offset=None,**visibility)
    return dict(turns=turns[::-1],answer_previous=previous,**visibility)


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
    def __init__(self, sync, config, *, catalog, resolve_self):
        self.catalog = catalog
        self.sync = sync
        self.accounts = sync.accounts
        self.root = self.accounts.root/'responder-context'
        self.root.mkdir(mode=0o700, exist_ok=True)
        if self.root.is_symlink() or self.root.stat().st_mode & 0o077:
            raise ValueError('Private storage required')
        self.backup_hours = config.get('backup_interval_hours',0)
        if type(self.backup_hours) is not int or not 0 <= self.backup_hours <= MAX_BACKUP_HOURS:
            raise ValueError('Invalid backup interval')
        self.managed = set(config['managed'])
        if not self.managed <= {'dot','grok'}:
            raise ValueError('Unknown managed responder')
        self.dot_start_context = config.get('dot_start_context',False)
        if type(self.dot_start_context) is not bool or (self.dot_start_context and self.managed!={'dot'}):
            raise ValueError('Managed Dot required for owner start context')
        self.grok_mcp_readback = config.get('grok_mcp_readback',False)
        if type(self.grok_mcp_readback) is not bool or (self.grok_mcp_readback and
                (not self.dot_start_context or 'reader_tokens' in config)):
            raise ValueError('Grok MCP readback requires managed Dot and no private reader tokens')
        self.managed_return = config.get('managed_grok_return',False)
        if type(self.managed_return) is not bool or (self.managed_return and (
                not self.dot_start_context or self.grok_mcp_readback or 'reader_tokens' in config
                or 'managed_accounts' not in config)):
            raise ValueError('Managed return requires pinned accounts and HA owner readers only')
        self.auto_include_linked = config.get('auto_include_linked', False)
        if type(self.auto_include_linked) is not bool or (self.auto_include_linked and not self.managed_return):
            raise ValueError('Automatic enrollment requires HA-managed return')
        self.all_linked = config.get('all_linked_chats',False)
        if type(self.all_linked) is not bool:
            raise ValueError('Invalid history mode')
        standalone = {'backup_accounts','backup_scopes'} & config.keys()
        self.full_history = self.all_linked
        if 'managed_accounts' in config:
            from context_accounts import LinkedChats
            if standalone or self.all_linked or 'scopes' in config or not self.dot_start_context:
                raise ValueError('Selected managed accounts require managed Dot owner context only')
            entries = config['managed_accounts']
            self.scopes = LinkedChats.selected(entries,self.accounts,catalog,resolve_self, isolate_missing=True)
            self.generations = self.scopes.generations
            bindings = sorted(entries,key=lambda item:item['account'])
            mode = 'managed-both-v1' if self.managed_return else 'managed-accounts-v1'
            self.policy = digest(json.dumps([mode,bindings],sort_keys=True))
            self.validate = scope_validator(self.scopes.permits)
            self.full_history = True
            if self.auto_include_linked:
                self._include_linked(bindings, resolve_self)
        elif standalone:
            from context_accounts import BackupScope, LinkedChats
            if len(standalone)!=1 or self.managed or self.all_linked or {'scopes','reader_tokens'} & config.keys():
                raise ValueError('Choose one standalone backup policy')
            expected = None
            if 'backup_accounts' in standalone:
                policy = LinkedChats.selected(config['backup_accounts'],self.accounts,catalog,resolve_self)
            else:
                policy = BackupScope(config['backup_scopes'],self.accounts,resolve_self,
                                     getattr(catalog,'paired_phones',{}))
                expected = len(policy.allowed)
            self.generations = policy.generations
            self.scopes = {}
            self.validate = scope_validator(policy.permits,expected_chats=expected)
        elif self.all_linked:
            from context_accounts import LinkedChats
            if 'scopes' in config or not catalog.local_generations:
                raise ValueError('Choose one history policy for linked accounts')
            self.scopes = LinkedChats(self.accounts)
            self.generations = self.scopes.generations
            for ref,gen in catalog.local_generations.items():
                self.scopes.register(ref,gen,resolve_self(ref),self_only=ref in getattr(catalog,'paired_phones',{}))
            self.policy = digest('verified-linked-chats-v1')
            self.validate = scope_validator(self.scopes.permits)
        else:
            self._fixed_scopes(config,resolve_self)
        if getattr(self.scopes, 'unavailable', None):
            print(f'Managed history isolated {len(self.scopes.unavailable)} account(s) without verified linked identity', flush=True)
        with closing(self.accounts.connect()) as db:
            for bot, in db.execute('SELECT bot FROM context_host_selection'):
                from context_repository import activation_reference
                pending = activation_reference(db,bot)
                if self.managed_return and pending and db.execute(
                        'SELECT 1 FROM context_recovery WHERE switch_id=?',(pending['switch_id'],)).fetchone():
                    # Keep recovery available if the fenced candidate was lost.
                    # Selection proof still requires an exact open before ACK.
                    continue
                self.path(db,bot)
        self.deployments = {}
        sync.service = self

    def _include_linked(self, bindings, resolve_self):
        """Migrate only the exact pinned predecessor, without rewriting live files."""
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from context_repository import busy

        base = frozenset(self.generations)
        self.scopes.include_linked(self.catalog, resolve_self)
        expanded = digest(json.dumps(['managed-both-auto-v1', bindings], sort_keys=True))
        validate_base = scope_validator(lambda ref, chat, scope:
                                        ref in base and self.scopes.permits(ref, chat, scope))
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.check(db)
            rows = db.execute('SELECT bot,sid,policy FROM context_active').fetchall()
            anchors = dict(db.execute('SELECT bot,sid FROM context_host_selection'))
            if anchors != {bot:sid for bot,sid,_ in rows}:
                raise ValueError('Missing managed selection')
            if any(policy != expanded for _,_,policy in rows):
                if self.scopes.unavailable:
                    raise ValueError('All linked identities required for history migration')
                if busy(db) or awaiting_activation(db):
                    raise ValueError('Finish pending handoff before migrating history')
                for bot,_,_ in rows:
                    path = self.path(db, bot)
                    with TemporaryDirectory(dir=self.root) as tmp:
                        snapshot = Path(tmp) / 'snapshot'
                        online_backup(path, snapshot)
                        check_file(snapshot)
                        validate_base(snapshot)
                        self.validate(snapshot)
                db.execute('UPDATE context_active SET policy=? WHERE policy=?', (expanded, self.policy))
        self.policy = expanded

    def owner_reader(self,bot):
        return self.dot_start_context and (bot=='dot' or (bot=='grok' and self.managed_return))

    def handles_phase(self,db,bot,phase):
        if bot=='grok':
            # Refuse to fall back to an old external writer after local cutover.
            if self.managed_return:
                return phase!='backup' or self.path(db,bot) is not None
            if db.execute("SELECT 1 FROM context_host_selection WHERE bot='grok'").fetchone():
                raise ValueError('Missing managed Grok reader')
        return bot in self.managed

    def _fixed_scopes(self,config,resolve_self):
        self.scopes = {}
        self.generations = {}
        resolved = []
        for entry in config['scopes']:
            ref,scope = entry['account'],entry['scope']
            gen = self.accounts.generation(ref)
            if not gen or stamp(ref,gen)!=entry.get('generation_stamp'):
                raise ValueError('Unverified account generation')
            chat = entry.get('chat')
            if scope=='owner-self':
                linked = resolve_self(ref)
                if not linked or ('chat' in entry and chat!=linked):
                    raise ValueError('Unverified SELF identity')
                chat = linked
            if ((ref,chat) in self.scopes or scope not in ('owner-self','dm','group')
                    or not isinstance(chat,str) or not (GROUP if scope=='group' else PERSON).fullmatch(chat)):
                raise ValueError('Unverified account scope')
            self.generations[ref] = gen
            self.scopes[ref,chat] = scope
            resolved.append(dict(entry,chat=chat))
        # A replacement phone must not inherit the previous database selection.
        self.policy = digest(json.dumps(resolved,sort_keys=True))
        if len(self.scopes)!=len(config['scopes']):
            raise ValueError('Ambiguous scope')
        if not self.scopes:
            raise ValueError('Empty history scope')
        self.validate = scope_validator(self.scopes)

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
        if any(not account_is_current(db,ref,gen) for ref,gen in tuple(self.generations.items())):
            raise ValueError('Context scope changed')

    def path(self,db,bot):
        self.check(db)
        row = db.execute('SELECT sid,policy FROM context_active WHERE bot=?',(bot,)).fetchone()
        anchor = db.execute('SELECT sid FROM context_host_selection WHERE bot=?',(bot,)).fetchone()
        if anchor and (not self.managed_return or not row or row[0]!=anchor[0]):
            raise ValueError('Missing managed selection')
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
        protected.update(row[0] for row in db.execute('SELECT prior_sid FROM context_recovery'))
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
            if self.grok_mcp_readback and s['phase']=='backup' and s['target']=='grok':
                db.execute('INSERT OR REPLACE INTO context_grok_readback VALUES(1,?)',(sid,))
            self.sync.advance(db,s['phase'])

    def preflight(self,bot,args,commit):
        if bot=='grok' and self.grok_mcp_readback:
            raise ValueError('Grok MCP readback only')
        if self.owner_reader(bot):
            raise ValueError('Managed verification only')
        return self._verify(bot,args,commit,internal=False)

    def verify_grok_report(self,args):
        if not self.grok_mcp_readback or caller.get()!='grok':
            raise ValueError('Grok MCP readback disabled')
        return self._verify('grok',args,True,internal=False,grok_report=True)

    def verify_managed(self,bot,sid):
        if not self.owner_reader(bot):
            raise ValueError('Managed verification disabled')
        return self._verify(bot,dict(switch_id=sid),True,internal=True)

    def _verify(self,bot,args,commit,*,internal,grok_report=False):
        sid = args['switch_id']
        with closing(self.accounts.connect()) as db, db:
            # Hash outside the registry lock so cancellation never waits on I/O.
            initial = self.sync.check(db,sid,bot)
            if initial['phase']!='verify':
                raise ValueError('No pending preflight')
            managed = self.handles_phase(db,bot,'verify')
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
            if managed and self.managed_return:
                from context_readback import cold_read
                cold_read(path,proof['sha256'])
            elif managed:
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
                    reader.execute('PRAGMA trusted_schema=OFF')
                    for ref,chat in reader.execute('SELECT account,chat_id FROM chats'):
                        read_rows(reader,ref,chat,None)
            db.execute('BEGIN IMMEDIATE')
            s = self.sync.check(db,sid,bot)
            self.check(db)
            rev,expected,challenge = db.execute("""SELECT revision,staged_digest,canary_digest
                FROM context_switch JOIN context_evidence USING(sid) WHERE sid=?""",(sid,)).fetchone()
            if stamps()!=before or s['phase']!='verify' or proof['sha256']!=(expected if managed else s['digest']):
                raise ValueError('Preflight mismatch')
            if grok_report:
                if (not db.execute('SELECT 1 FROM context_grok_readback WHERE sid=?',(sid,)).fetchone()
                        or s['source']!='dot' or s['target']!='grok' or default_responder(db)!='dot'
                        or effective_owner(db,RESPONDER,'dot')!='dot'
                        or rev!=args['source_revision'] or expected!=args['staged_sha256']
                        or proof['sha256']!=args['sha256'] or proof['bytes']!=s['bytes']
                        or proof['schema_version']!=s['schema_version']):
                    raise ValueError('Grok readback mismatch')
            elif internal:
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
            if self.managed_return:
                from context_repository import remember_selection
                remember_selection(db,bot,sid)
                db.execute('INSERT OR REPLACE INTO context_host_selection VALUES(?,?)',(bot,sid))
            if managed:
                db.execute('INSERT OR REPLACE INTO context_active VALUES(?,?,?)',(bot,sid,self.policy))
            db.execute('UPDATE context_evidence SET canary_digest=NULL WHERE sid=?',(sid,))
            self.sync.ready(db,s)
            return dict(phase='complete',switch_id=sid)

    def selection_proof(self,bot,sid):
        from context_repository import activation_reference
        from context_readback import cold_read
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            pending = activation_reference(db,bot)
            if not pending or pending['switch_id']!=sid or pending.get('verification')!='ha_managed':
                raise ValueError('Unverified managed activation')
            path = self.path(db,bot)
            if path!=self.root/sid:
                raise ValueError('Managed selection mismatch')
        return cold_read(path,pending['staged_sha256'])

    def search(self,catalog,arguments):
        if not self.owner_reader(caller.get()) or catalog is not self.catalog:
            raise ValueError('Managed owner search unavailable')
        validate(arguments,search_schema()['inputSchema'],SEARCH_NAME)
        args = dict(arguments)
        event = args.pop('event_ref')
        offset = args.pop('offset',0)
        needle = args.pop('query','')
        if not 0<=offset<=MAX_OFFSET or args['account_ref'] not in self.generations:
            raise ValueError('Invalid search scope')
        return Reader(self,caller.get()).recall(args,expected_event=event,search=(needle,offset))

    def attach_owner_context(self, catalog, operation, accepted):
        """Only enrich a fresh server-issued owner reservation. Never accept scope from tool inputs."""
        if not self.owner_reader(caller.get()) or catalog is not self.catalog:
            return
        try:
            ref = accepted['account_ref']
            chat = accepted['chat_jid']
            event = accepted['event_ref']
            if (accepted['caller_kind']!='owner' or accepted['state']!='preparing'
                    or accepted['chat_id']!=chat or not event or (ref,chat) not in self.scopes
                    or (operation!=catalog.name(ref,'invocation_start') and
                        not (operation=='paired_phone__invocation_start' and ref in getattr(catalog,'paired_phones',{})))):
                return
            identity = requester_identity(ref,self.generations[ref],chat,'owner',None,None,event)
            if accepted.get('requester_id')!=identity['requester_id']:
                return
            fence = {key:accepted[key] for key in ('account_ref','chat_jid','message_id','executor_token','epoch')}
            recent = Reader(self,caller.get()).recall(fence,expected_event=event)
            if recent.get('has_earlier_rows') or any(row['state']=='truncated' for row in recent['turns']):
                recent['history_hint'] = OWNER_HISTORY_HINT
            accepted['owner_context'] = recent
        except Exception:
            # A reservation has already succeeded. Never lose its token or retry start.
            print('Owner context unavailable',flush=True)

    def selected(self,db,bot,ref,chat):
        if ((ref,chat) not in self.scopes or not self.handles_phase(db,bot,'backup') or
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
            if isinstance(name,str) and name.strip():
                sender = name.strip()[:128]
            target_time = reaction.get('timestamp')
            if target_time is not None:
                try:
                    when = (datetime.fromtimestamp(target_time,timezone.utc)
                            if type(target_time) in (int,float) else datetime.fromisoformat(target_time))
                    if when.tzinfo is None or when>observed or (not self.full_history and when.astimezone(LOCAL).date().isoformat()<cutoff()):
                        return
                    observed = when.astimezone(timezone.utc)
                except (ValueError,TypeError,OverflowError,OSError):
                    return
        if not text or not event or not re.fullmatch('[a-f0-9]{32}',event) or self.generations.get(ref)!=gen:
            return
        with closing(self.accounts.connect()) as registry,registry:
            registry.execute('BEGIN IMMEDIATE')
            bot = default_responder(registry)
            if (not self.handles_phase(registry,bot,'backup') or (ref,chat) not in self.scopes
                    or (self.managed_return and awaiting_activation(registry))):
                return
            self.write_turn(registry,bot,ref,chat,mid,event,text,receipt,observed,sender,'owner')

    def write_turn(self,registry,bot,ref,chat,mid,event,text,receipt,observed,sender,kind):
        """Shared storage after the owner or member adapter verifies the live event."""
        path = self.selected(registry,bot,ref,chat)
        state = current(registry)
        if state.get('source')!=state.get('target'):
            stop(registry,'Activity changed')
        now = datetime.now(timezone.utc)
        local = observed.astimezone(LOCAL)
        ts = now.isoformat()
        role = 'assistant' if receipt else 'user'
        key = digest(f'reply:{bot}:{event}:0')[:32] if receipt else event
        with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db,db:
            db.execute('PRAGMA secure_delete=ON')
            if receipt and not db.execute("SELECT 1 FROM turns WHERE account=? AND chat_id=? AND event_ref=? AND role='user' AND caller_kind=?",
                    (ref,chat,event,kind)).fetchone():
                return
            if not db.execute('INSERT OR IGNORE INTO dedupe_refs VALUES(?,?,?,?)',(ref,chat,key,ts)).rowcount:
                return
            db.execute("""INSERT INTO chats(account,chat_id,chat_scope,created_at_utc,updated_at_utc)
                VALUES(?,?,?,?,?) ON CONFLICT(account,chat_id) DO UPDATE SET updated_at_utc=excluded.updated_at_utc,revision=revision+1""",
                (ref,chat,self.scopes[ref,chat],ts,ts))
            db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,local_time,
                caller_kind,requester_name,text,status,truncated,updated_at_utc,source_bot,role,reply_to_event_ref)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (ref,chat,key,receipt or mid,observed.isoformat(),observed.timestamp(),local.date().isoformat(),local.time().isoformat(),kind,sender,
                 text[:TEXT_LIMIT],'ok',int(len(text)>TEXT_LIMIT),ts,bot,role,event if receipt else None))
            if self.full_history:
                return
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

    def recall(self,args,*,expected_event=None,search=None):
        ref = args['account_ref']
        service = self.service
        chat = args['chat_jid']
        catalog = service.catalog
        generation = service.generations[ref]
        fence = {k:v for k,v in args.items() if k!='account_ref'}
        def authorize():
            if catalog.local_generations.get(ref)!=generation or ref not in catalog.endpoints:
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
            if search is not None and accepted_event(guard,ref,generation,chat,args)!=expected_event:
                raise ValueError('Invocation changed')
        authorize()
        with closing(service.accounts.connect()) as db,db:
            db.execute('BEGIN')
            path = service.selected(db,self.bot,ref,chat)
            event = accepted_event(db,ref,generation,chat,args)
            if expected_event is not None and event!=expected_event:
                raise ValueError('Invocation changed')
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
                reader.execute('PRAGMA trusted_schema=OFF')
                result = read_rows(reader,ref,chat,event,
                                   full=service.full_history,search=search,group_history=service.managed_return)
        authorize()
        with closing(service.accounts.connect()) as guard:
            guard.execute('BEGIN')
            if (service.selected(guard,self.bot,ref,chat)!=path or
                    expected_event is not None and awaiting_activation(guard)):
                raise ValueError('Selected context changed')
            if expected_event is not None:
                result.update(switch_id=path.name,generation_stamp=stamp(ref,generation))
        return result
