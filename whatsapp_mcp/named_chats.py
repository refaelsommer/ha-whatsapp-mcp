"""Exact-name discovery and separate operator-issued, time-bounded archive reads."""
from contextlib import closing
from datetime import datetime
import json
import re
import subprocess
import time

import named_chat_catalog as catalog
from named_chat_catalog import RANK, REQUEST, RESOLVE, STATUS

import archive_client
import voice_transcription
import legacy_permissions
import read_requests
import chat_permissions

from chat_payloads import MAX_MESSAGE_ID_LENGTH, NATIVE_FIELDS, NATIVE_READS, validate_native_fields
from chat_alias import ALIAS, alias_for_chat
from cloud_catalog import AccountEndpoint, all_chats_binding

STANDING_PAGE_SIZE = 500
STANDING_READ_WINDOW_SECONDS = 60


def result(value, error=False):
    return dict(isError=error, structuredContent=value, content=[dict(type='text', text=json.dumps(value))])


def validate_grants(grants):
    if not isinstance(grants, dict) or len(grants)>256:
        raise ValueError('Invalid named read grants')
    for alias, grant in grants.items():
        if (not re.fullmatch(ALIAS, alias) or not isinstance(grant,dict)
                or set(grant) != {'since','until','expires_at','max_messages'}
                or not all(type(v) is int for v in grant.values())
                or not 0 <= grant['since'] <= grant['until'] <= grant['expires_at']
                or not 1 <= grant['max_messages'] <= read_requests.MAX_MESSAGES):
            raise ValueError('Invalid named read grant')


def bind(endpoint, profile, approvals, workers=None):
    accounts, ref = approvals.accounts, endpoint.ref
    bound_generation = accounts.generation(ref)
    with closing(accounts.connect()) as db, db:
        read_requests.tables(db)
        legacy_permissions.initialize(db)
        db.execute('CREATE TABLE IF NOT EXISTS named_aliases '
                   '(account TEXT,generation TEXT,alias TEXT,jid TEXT,PRIMARY KEY(account,generation,alias))')

    def archive(args):
        try:
            return archive_client.query(approvals.root / 'workers', ref, args)
        except subprocess.CalledProcessError:
            raise RuntimeError('Archive unavailable') from None

    def chat_alias(generation, jid):
        return alias_for_chat(profile['token'], ref, generation, jid)

    shared = workers is not None and RESOLVE in endpoint.allowed_tools
    # The destination always comes from the approved binding. Other operations
    # (job IDs, account settings, or group administration) have different scopes.
    targets = {op:'recipient' for op in ('send_message','send_poll','send_media','send_contact','send_location','forward_message','drive_begin')}
    targets.update({op:'chat_jid' for op in ('react','typing','edit_message','delete_message','mark_read','set_chat_state','set_disappearing_timer')})
    writes = set(targets).intersection(endpoint.allowed_tools)
    if ref == 'person-a' and 'send_message' in writes:
        writes.update(('react', 'delete_message'))
    can_rank = 'list_messages' in endpoint.allowed_tools
    dashboard_reactions = shared and can_rank
    shared_tools = catalog.shared_schemas(endpoint.allowed_tools, writes) if shared else []
    shared_names = frozenset(tool['name'] for tool in shared_tools)

    def all_access(db, generation, write=False):
        local_role = chat_permissions.account_role(db,ref,generation) if shared else 'individual'
        if local_role == 'write' or (local_role == 'read' and not write):
            return True
        pair = all_chats_binding.get()
        if not pair or pair[1] != ref or pair[3] != generation:
            return False
        row = db.execute("SELECT role FROM account_permissions WHERE source=? AND target=? AND chat_scope='all'",pair[2:]).fetchone()
        return bool(row and (not write or row[0]=='write'))

    def standing_worker_call(db, op, jid, generation, fields):
        field = targets.get(op, 'chat_jid')
        if bound_generation != generation or accounts.generation(ref) != generation or ref in accounts.deleting():
            raise ValueError('Account unavailable')
        if legacy_permissions.blocked(db, ref, generation, op, field, jid):
            raise ValueError('This account operation was revoked for this chat')
        if op == 'send_media':
            # Older SDK clients serialize the two unused source selectors as empty strings.
            fields = {k:v for k,v in fields.items() if not (k in ('path','source_url') and v == '')}
        validate_native_fields(op, fields)
        worker = workers.running.get(ref)
        if worker is None or worker.process.poll() is not None:
            raise ValueError('Account unavailable')
        from codex_sends import WorkerTextClient
        return WorkerTextClient(ref, worker.token).request('tools/call', dict(
            name=op, arguments={**fields, field: jid}))

    def shared_call(name,args,generation, text_roles=('write','send_text')):
        alias = args.get('alias')
        if not isinstance(alias,str) or not re.fullmatch(ALIAS,alias):
            raise ValueError('Invalid chat alias')
        binding = (ref,generation,alias)
        with closing(accounts.connect()) as db:
            row = db.execute('SELECT n.jid,l.label FROM named_aliases n JOIN named_read_labels l USING(account,generation,alias) '
                             'WHERE n.account=? AND n.generation=? AND n.alias=?',binding).fetchone()
        if not row or chat_alias(generation,row[0]) != alias:
            raise ValueError('Resolve the exact chat first')
        jid,label = row
        if name in (catalog.CHAT_MEDIA, catalog.PROFILE_PICTURE):
            if name == catalog.CHAT_MEDIA:
                mid = args.get('message_id')
                if (set(args)-{'alias','message_id','audio_output'} or not isinstance(mid,str) or not 1 <= len(mid) <= MAX_MESSAGE_ID_LENGTH
                        or args.get('audio_output','native') not in ('native','base64')):
                    raise ValueError('Invalid attachment request')
            elif set(args)-{'alias','preview'} or type(args.get('preview',False)) is not bool:
                raise ValueError('Invalid profile picture request')
            with workers.lock, closing(accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if bound_generation!=generation or accounts.generation(ref)!=generation or ref in accounts.deleting():
                    raise ValueError('Account unavailable')
                if not all_access(db,generation) and not any(chat_permissions.state(db,binding,op)=='approved'
                                                            for op in ('read','write')):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                operation, field = ('get_media','chat_jid') if name == catalog.CHAT_MEDIA else ('get_profile_picture','jid')
                if legacy_permissions.blocked(db,ref,generation,operation,field,jid):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                worker = workers.running.get(ref)
                if worker is None or worker.process.poll() is not None:
                    raise ValueError('Account unavailable')
                from codex_sends import WorkerTextClient
                if name == catalog.CHAT_MEDIA:
                    if not archive(dict(operation='attachment_visible',jid=jid,message_id=mid)):
                        return result(dict(error_code='ATTACHMENT_UNAVAILABLE'),True)
                    client = WorkerTextClient(ref,worker.token).endpoint(ref,{'get_media'})
                    return client.call_tool('get_media',dict(chat_jid=jid,message_id=mid,audio_output=args.get('audio_output','native')))
                return WorkerTextClient(ref,worker.token).request('tools/call',dict(
                    name='get_profile_picture',arguments=dict(jid=jid,preview=args.get('preview',False))))
        if name == catalog.PERMISSION_REQUEST:
            if set(args) != {'alias','operations'}:
                raise ValueError('Invalid request')
            ops = args['operations']
            if isinstance(ops,list) and 'send_text' in ops:
                return result(dict(error_code='INVALID_ARGUMENT',detail='Request Read or Write.'),True)
            if isinstance(ops,list) and any(op in ops for op in ('write','send_text')) and 'send_message' not in endpoint.allowed_tools:
                return result(dict(error_code='WRITE_UNAVAILABLE'),True)
            if (not isinstance(ops,list) or not 1 <= len(ops) <= 2 or
                    any(op not in ('read','write') for op in ops) or len(set(ops))!=len(ops)):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            with closing(accounts.connect()) as db:
                states = {op:'approved' for op in ops if all_access(db,generation,op=='write')}
            missing = [op for op in ops if op not in states]
            if missing:
                states.update(chat_permissions.request(accounts,binding,label,missing))
            response = dict(alias=alias,operations=states)
            if any(op in states for op in ('write','send_text')) and jid not in profile.get('send_recipients',[]):
                response['worker_recipient_status'] = 'NOT_CONFIGURED'
            return result(response)
        if name == catalog.CHAT_WRITE:
            op, fields = args.get('operation'), args.get('arguments')
            if (set(args)!={'alias','operation','arguments'} or not isinstance(op,str) or op not in writes
                    or not isinstance(fields,dict) or any(key != key.lower() for key in fields)
                    or set(fields).intersection({'alias','account','account_ref','chat_jid','recipient'})
                    or ('path' in fields and not (op == 'send_media' and 'data' in fields and fields['path'] == ''))):
                raise ValueError('Invalid shared write')
            if op == 'send_message':
                return shared_call(catalog.TEXT_SEND,dict(fields,alias=alias),generation,('write',))
            with workers.lock, closing(accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if (accounts.generation(ref)!=generation or ref in accounts.deleting()
                        or (not all_access(db,generation,True) and chat_permissions.state(db,binding,'write')!='approved')):
                    raise ValueError('Shared Write permission required')
                payload = {**fields,targets[op]:jid}
                if op == 'forward_message' and fields.get('from_chat_jid') != jid:
                    source = fields.get('from_chat_jid')
                    if not isinstance(source,str) or (not all_access(db,generation) and chat_permissions.state(db,(ref,generation,chat_alias(generation,source)),'read') != 'approved'):
                        raise ValueError('Source chat requires independent read permission')
                if op in NATIVE_FIELDS and (op != 'send_media' or 'data' in fields):
                    return standing_worker_call(db, op, jid, generation, fields)
                return endpoint.call_tool(op,payload)
        fields = {key: value for key, value in args.items() if key != 'alias'}
        validate_native_fields('send_message', fields)
        with workers.lock, closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if (accounts.generation(ref)!=generation or ref in accounts.deleting()
                    or (not all_access(db,generation,True) and not any(chat_permissions.state(db,binding,role)=='approved' for role in text_roles))):
                raise ValueError('Shared text permission required')
            wide = all_access(db,generation,True)
            if wide or chat_permissions.state(db,binding,'write')=='approved':
                if ref == 'person-b' and not wide and not (fields.get('reply_to') and fields['text'].startswith('🤖')):
                    raise ValueError('This route requires an AI-identified quoted reply')
                return standing_worker_call(db, 'send_message', jid, generation, fields)
            send = {**fields, 'recipient': jid}
            if legacy_permissions.blocked(db, ref, generation, 'send_message', 'recipient', jid):
                raise ValueError('This account operation was revoked for this chat')
            if jid not in profile.get('send_recipients', []):
                raise ValueError('Worker recipient unavailable')
            base_sends = [g for g in json.loads(profile['policy'])['grants'] if g['tool']=='send_message']
            if ref != 'person-a' or any(jid in g.get('arguments',{}).get('recipient',[]) for g in base_sends):
                return endpoint.call_tool('send_message',send)
            from codex_sends import WorkerTextClient
            worker = workers.running.get(ref)
            if worker is None or worker.process.poll() is not None:
                raise ValueError('Account unavailable')
            return WorkerTextClient(ref,worker.token).request('tools/call',dict(name='send_message',arguments=send))

    def call(name, args):
        if shared and can_rank and name == 'transcribe_message':
            target, mid, language = args.get('chat_jid'), args.get('message_id'), args.get('language','auto')
            if (set(args)-{'chat_jid','message_id','language'} or not isinstance(target,str)
                    or not isinstance(mid,str) or not 1<=len(mid)<=MAX_MESSAGE_ID_LENGTH or language not in ('he','en','auto')):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            with closing(accounts.connect()) as db:
                if re.fullmatch(ALIAS,target):
                    row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                                     (ref,bound_generation,target)).fetchone()
                    jid = row[0] if row else ''
                    if chat_alias(bound_generation,jid)!=target:
                        return result(dict(error_code='READ_NOT_GRANTED'),True)
                else:
                    jid = target
            binding = (ref,bound_generation,chat_alias(bound_generation,jid))
            def check_access():
                with closing(accounts.connect()) as db:
                    if (bound_generation!=accounts.generation(ref) or ref in accounts.deleting()
                            or not legacy_permissions.CHAT.fullmatch(jid)
                            or legacy_permissions.blocked(db,ref,bound_generation,'get_media','chat_jid',jid)
                            or not (all_access(db,bound_generation) or any(
                                chat_permissions.state(db,binding,op)=='approved' for op in ('read','write')))):
                        return 'READ_NOT_GRANTED'
                if not archive(dict(operation='attachment_visible',jid=jid,message_id=mid)):
                    return 'ATTACHMENT_UNAVAILABLE'
            error = check_access()
            if error:
                return result(dict(error_code=error),True)
            def fetch_and_transcribe():
                worker = workers.running.get(ref)
                if worker is None or worker.process.poll() is not None:
                    raise voice_transcription.TranscriptionError('ACCOUNT_UNAVAILABLE')
                from codex_sends import WorkerTextClient
                client = WorkerTextClient(ref,worker.token).endpoint(ref,{'get_media'})
                try:
                    media = client.call_tool('get_media',dict(chat_jid=jid,message_id=mid))
                except (RuntimeError,OSError):
                    raise voice_transcription.TranscriptionError('MEDIA_FETCH_FAILED')
                if media.get('isError'):
                    raise voice_transcription.TranscriptionError('MEDIA_FETCH_FAILED')
                return voice_transcription.transcribe(media.get('content',[]),language)

            try:
                value = voice_transcription.cached_transcript(accounts, (bound_generation,jid,mid,language), fetch_and_transcribe)
            except voice_transcription.TranscriptionError as exc:
                return result(dict(error_code=str(exc)),True)
            error = check_access()
            return result(dict(error_code=error),True) if error else result(dict(value,message_id=mid))
        if dashboard_reactions and name == catalog.REACTIONS:
            target, mid, limit = args.get('chat_jid'), args.get('message_id'), args.get('limit',100)
            if (set(args)-{'chat_jid','message_id','limit'} or not isinstance(target,str)
                    or not isinstance(mid,str) or not 1<=len(mid)<=MAX_MESSAGE_ID_LENGTH or type(limit) is not int or not 1<=limit<=500):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            if catalog.REACTIONS in endpoint.allowed_tools and not re.fullmatch(ALIAS,target):
                # A route can still name an expired pilot that the worker no longer publishes.
                # Keep canonical calls on a currently published pilot for its configured targets.
                fixture = profile.get('reaction_fixture', {})
                pilot_chat = (target in profile.get('reaction_reads', {}).get('chats', [])
                              or (target == fixture.get('chat_jid') and mid == fixture.get('message_id'))
                              or any(g.get('tool') == catalog.REACTIONS and target in g.get('arguments', {}).get('chat_jid', [])
                                     for g in json.loads(profile['policy']).get('grants', [])))
                if pilot_chat and any(t['name'] == catalog.REACTIONS for t in endpoint.list_tools()):
                    return endpoint.call_tool(name,args)
            with closing(accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if accounts.generation(ref)!=bound_generation or ref in accounts.deleting():
                    return result(dict(error_code='ACCOUNT_UNAVAILABLE'),True)
                if re.fullmatch(ALIAS,target):
                    alias = target
                    row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                                     (ref,bound_generation,alias)).fetchone()
                    jid = row[0] if row else ''
                else:
                    jid = target
                    alias = chat_alias(bound_generation,jid)
                binding = (ref,bound_generation,alias)
                if (not legacy_permissions.CHAT.fullmatch(jid) or alias != chat_alias(bound_generation,jid)
                        or legacy_permissions.blocked(db,ref,bound_generation,catalog.REACTIONS,'chat_jid',jid)
                        or not (all_access(db,bound_generation) or any(
                            chat_permissions.state(db,binding,op)=='approved' for op in ('read','write')))):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                value = archive(dict(operation=catalog.REACTIONS,jid=jid,message_id=mid,limit=limit))
                return result(value,'error_code' in value)
        if name in shared_names:
            generation = accounts.generation(ref)
            if not generation or ref in accounts.deleting():
                raise ValueError('Account unavailable')
            return shared_call(name,args,generation)
        if shared and name in endpoint.allowed_tools and name in NATIVE_FIELDS:
            field = targets.get(name, 'chat_jid')
            target = args.get(field)
            if (isinstance(target, str) and legacy_permissions.CHAT.fullmatch(target)
                    and (name != 'send_media' or ('data' in args and not args.get('path') and not args.get('source_url')))):
                with workers.lock, closing(accounts.connect()) as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    generation = accounts.generation(ref)
                    binding = (ref, generation, chat_alias(generation, target))
                    roles = ('read', 'write') if name in NATIVE_READS else ('write',)
                    if all_access(db, generation, name not in NATIVE_READS) or any(
                            chat_permissions.state(db, binding, role) == 'approved' for role in roles):
                        if name == 'send_message' and ref == 'person-b' and not (
                                args.get('reply_to') and isinstance(args.get('text'), str) and args['text'].startswith('🤖')):
                            raise ValueError('This route requires an AI-identified quoted reply')
                        return standing_worker_call(db, name, target, generation,
                                                   {k: v for k, v in args.items() if k != field})
        alias = args.get('chat_jid')
        named_read = name == 'list_messages' and isinstance(alias,str) and alias.startswith('CHAT_')
        if name not in (RANK,RESOLVE,STATUS,REQUEST,'list_chats','search_contacts') and not named_read:
            return endpoint.call_tool(name,args)
        generation = accounts.generation(ref)
        if not generation or ref in accounts.deleting():
            return result(dict(error_code='ACCOUNT_UNAVAILABLE'),True)
        def current():
            return generation == accounts.generation(ref) and ref not in accounts.deleting()
        if name in (RANK,'list_chats', 'search_contacts'):
            query, limit = args.get('query', ''), args.get('limit', 20)
            if name == RANK:
                if not can_rank or set(args)!=set(catalog.RANK_SCHEMA) or any(type(v) is not int for v in args.values()) or not 0 <= args['since'] < args['until'] <= int(time.time())+1:
                    return result(dict(error_code='INVALID_ARGUMENT'),True)
            elif (set(args) - {'query', 'limit'} or not isinstance(query, str) or len(query) > 256
                    or type(limit) is not int or not 1 <= limit <= 50):
                return result(dict(error_code='INVALID_ARGUMENT'), True)
            with closing(accounts.connect()) as db:
                broad = all_access(db,generation)
            if broad:
                permitted_chats = archive(dict(operation='all_chat_ids'))
                end = float('inf')
                scope = {'limit':[500]}
            else:
                sources = [g for g in json.loads(profile['policy'])['grants'] if g['tool'] == 'list_messages']
                if len(sources) != 1:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                source = sources[0]
                scope = source.get('arguments', {})
                if source.get('argument_scope') != 'constrained' or set(scope) != {'chat_jid', 'limit'}:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                start, end = (datetime.fromisoformat(source[k].replace('Z', '+00:00')).timestamp()
                              for k in ('starts_at', 'expires_at'))
                if not start <= time.time() < end:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                with closing(accounts.connect()) as db:
                    revoked = legacy_permissions.revoked_targets(db, ref, generation, 'list_messages', 'chat_jid')
                    permitted_chats = [jid for jid in scope['chat_jid'] if jid not in revoked]
            def still_allowed():
                if not current() or time.time() >= end:
                    return False
                with closing(accounts.connect()) as db:
                    if broad:
                        return all_access(db, generation)
                    revoked = legacy_permissions.revoked_targets(db, ref, generation, 'list_messages', 'chat_jid')
                    return revoked.isdisjoint(permitted_chats)
            if name == RANK:
                limits = [n for n in scope['limit'] if type(n) is int and 1 <= n <= 500]
                if not limits:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                rows = archive(dict(operation=RANK, permitted_jids=permitted_chats, limit=max(limits), **args))
                if not still_allowed():
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                return result(dict(chats=rows,coverage='observed_archive',**args))
            if name == 'search_contacts':
                if set(args) != {'query'} or not query.strip():
                    return result(dict(error_code='INVALID_ARGUMENT'), True)
                upstream = endpoint.call_tool(name, args)
                payload = upstream.get('structuredContent')
                if upstream.get('isError') or not isinstance(payload, dict) or 'contacts' not in payload:
                    return result(dict(error_code='CONTACT_SEARCH_UNAVAILABLE'), True)
                contacts = payload['contacts']
                if contacts is None:
                    contacts = []
                if not isinstance(contacts, list):
                    return result(dict(error_code='CONTACT_SEARCH_UNAVAILABLE'), True)
                permitted = set(permitted_chats)
                visible = [{k: contact[k] for k in ('jid', 'name', 'push_name') if k in contact}
                           for contact in contacts if isinstance(contact, dict)
                           and isinstance(contact.get('jid'), str) and contact['jid'] in permitted
                           and re.fullmatch(r'[0-9]+@(?:lid|s\.whatsapp\.net)', contact['jid'])]
                if not still_allowed():
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                return result(dict(contacts=visible))
            chats = archive(dict(operation='list_approved', permitted_jids=permitted_chats, query=query, limit=limit))
            if not still_allowed():
                return result(dict(error_code='READ_NOT_GRANTED'), True)
            return result(dict(chats=chats))
        if name == RESOLVE:
            display = args.get('name')
            if (set(args)-{'name','chat_type','match_mode'} or args.get('match_mode','exact') not in ('exact','smart') or not isinstance(display,str) or not display.strip()
                    or len(display)>256 or args.get('chat_type','group') not in ('group','contact')):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            if display.strip().casefold() == 'self' and args.get('chat_type') == 'contact':
                jid = archive_client.paired_identity(approvals.root / 'workers', ref)
                if jid is None:
                    return result(dict(error_code='SELF_IDENTITY_UNAVAILABLE'), True)
                matches = [jid]
            else:
                matches = archive(dict(operation='resolve',**args))
            smart = args.get('match_mode') == 'smart'
            if len(matches) == 1:
                candidates = [(1,display,args.get('chat_type'),matches[0])]
                matched = True
            elif smart:
                candidates = archive(dict(operation='ranked_names',**args))
                if not candidates:
                    return result(dict(error_code='AMBIGUOUS' if matches else 'NOT_FOUND'),True)
                top = candidates[0][0]
                matched = (not matches and top >= 0.90 and
                           (len(candidates)==1 or top-candidates[1][0]>=0.10))
            else:
                return result(dict(error_code='AMBIGUOUS' if matches else 'NOT_FOUND'),True)
            choices = []
            with closing(accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if not current():
                    return result(dict(error_code='ACCOUNT_UNAVAILABLE'),True)
                for _,label,kind,jid in (candidates[:1] if matched else candidates):
                    alias = chat_alias(generation,jid)
                    db.execute('INSERT OR IGNORE INTO named_aliases VALUES(?,?,?,?)',(ref,generation,alias,jid))
                    db.execute('INSERT OR REPLACE INTO named_read_labels VALUES(?,?,?,?)',(ref,generation,alias,label))
                    choices.append(dict(alias=alias,display_name=label,chat_type=kind))
            if not matched:
                return result(dict(status='needs_confirmation',choices=choices))
            if smart and not matches:
                return result(dict(status='matched',**choices[0]))
            return result(dict(alias=choices[0]['alias']))
        if name == REQUEST and shared:
            return result(dict(error_code='USE_STANDING_PERMISSION',tool='request_chat_permissions',operations=['read']),True)
        if name == REQUEST:
            alias = args.get('alias')
            if (set(args) != set(catalog.READ_FIELDS) or not isinstance(alias,str) or not re.fullmatch(ALIAS,alias)
                    or any(type(args[k]) is not int for k in catalog.READ_FIELDS if k != 'alias')):
                return result(dict(error_code='INVALID_ARGUMENT'), True)
            try:
                return result(read_requests.request(accounts,ref,generation,alias,args))
            except ValueError as exc:
                return result(dict(error_code='REQUEST_DENIED',detail=str(exc)),True)
        if name == STATUS:
            alias = args.get('alias')
        if (set(args) - ({'alias'} if name==STATUS else {'chat_jid','limit','before_cursor'})
                or not isinstance(alias,str) or not re.fullmatch(ALIAS,alias)):
            return result(dict(error_code='INVALID_ARGUMENT'),True)
        grant = profile.get('named_read_grants',{}).get(alias)
        with closing(accounts.connect()) as db:
            row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                             (ref,generation,alias)).fetchone()
            if legacy_permissions.blocked(db,ref,generation,"named archive read","alias",alias):
                grant = None
            dynamic = read_requests.active(db,ref,generation,alias)
            standing = shared and any(chat_permissions.state(db,(ref,generation,alias),role) == 'approved' for role in ('read','write'))
            broad_read = all_access(db,generation)
            reaction_allowed = bool(dashboard_reactions and row and (standing or broad_read) and not
                legacy_permissions.blocked(db,ref,generation,catalog.REACTIONS,'chat_jid',row[0]))
        if broad_read or standing:
            standing = standing and not broad_read
            now = int(time.time())
            grant = dict(since=0,until=now,expires_at=now+STANDING_READ_WINDOW_SECONDS,
                         max_messages=STANDING_PAGE_SIZE)
            dynamic = None
        if dynamic:
            grant = dict(zip(('since','until','expires_at','max_messages'),dynamic[1:]))
        if not row or not grant or alias != chat_alias(generation, row[0]) or time.time()>=grant['expires_at']:
            return result(dict(error_code='READ_NOT_GRANTED'),True)
        if name==STATUS:
            if standing or broad_read:
                return result(dict(alias=alias,access='standing',page_size_max=STANDING_PAGE_SIZE,since=0,until=grant['until']))
            return result(dict(alias=alias,**grant))
        limit=args.get('limit')
        if type(limit) is not int or not 1<=limit<=grant['max_messages']:
            return result(dict(error_code='LIMIT_EXCEEDED'),True)
        cursor = args.get('before_cursor')
        if cursor is not None and (not (standing or broad_read) or not isinstance(cursor,str)
                or not re.fullmatch(r'[0-9]{1,18}:[0-9]{1,18}',cursor)):
            return result(dict(error_code='INVALID_ARGUMENT'),True)
        paged = standing or broad_read
        messages=archive(dict(operation='read',jid=row[0],since=grant['since'],until=grant['until'],
                              limit=limit+int(paged),cursor=cursor,paged=paged,include_reactions=reaction_allowed))
        next_cursor = messages[limit-1]['cursor'] if len(messages)>limit else None
        messages = messages[:limit]
        for message in messages:
            message.pop('cursor',None)
        if not current() or time.time()>=grant['expires_at']:
            return result(dict(error_code='READ_NOT_GRANTED'),True)
        if not broad_read and not standing and not dynamic:
            with closing(accounts.connect()) as db:
                if legacy_permissions.blocked(db,ref,generation,"named archive read","alias",alias):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
        if broad_read:
            with closing(accounts.connect()) as db:
                if not all_access(db,generation):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
        if standing:
            with closing(accounts.connect()) as db:
                if not any(chat_permissions.state(db,(ref,generation,alias),role)=='approved' for role in ('read','write')):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
        if reaction_allowed:
            with closing(accounts.connect()) as db:
                if legacy_permissions.blocked(db,ref,generation,catalog.REACTIONS,'chat_jid',row[0]):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
        if dynamic:
            with closing(accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                live = read_requests.active(db,ref,generation,alias)
                if not live or live[0] != dynamic[0] or len(messages)>live[4]:
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                db.execute('UPDATE named_read_requests SET remaining=remaining-? WHERE id=?',(len(messages),live[0]))
                read_requests.audit(db,live[0],'read',len(messages))
        return result(dict(alias=alias,messages=messages,since=grant['since'],until=grant['until'],next_cursor=next_cursor))
    def discover():
        return catalog.discover(endpoint, shared, shared_tools)

    return AccountEndpoint(ref, endpoint.allowed_tools | ({RANK} if can_rank else set()) | shared_names, discover, call)
