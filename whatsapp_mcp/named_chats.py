"""Exact-name discovery and separate operator-issued, time-bounded archive reads."""
import base64
from contextlib import closing
from copy import deepcopy
from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import re
import subprocess
import sys
import time

import voice_transcription
import legacy_permissions
import read_requests
import chat_permissions

from runtime_config import worker_uid
from cloud_catalog import AccountEndpoint, all_chats_binding

RANK = 'rank_outgoing_chats'
RANK_SCHEMA = dict(since=dict(type='integer',minimum=0),until=dict(type='integer',minimum=1))
RESOLVE = 'resolve_chat_by_name'
STATUS = 'named_chat_read_status'
ALIAS = r'CHAT_[0-9a-f]{32}'


def schema(name, description, required, properties):
    return dict(name=name, description=description, inputSchema=dict(type='object',
                additionalProperties=False, required=required, properties=properties))


TOOLS = [schema(RESOLVE, 'For this account’s own self-chat use name=SELF and chat_type=contact. Otherwise resolve an exact display name. Set match_mode=smart for typos, reordered names and partial names. A clear match returns alias; needs_confirmation returns up to three choices. Ask the user before using a choice.',
                ['name'], dict(name=dict(type='string', minLength=1, maxLength=256),
                               chat_type=dict(type='string', enum=['group','contact']),match_mode=dict(type='string',enum=['exact','smart']))),
         schema(STATUS, 'Check the current owner-issued read window and limit for a named alias.',
                ['alias'], dict(alias=dict(type='string', pattern='^'+ALIAS+'$')))]

REQUEST = 'request_named_chat_read'
_read_fields = dict(alias=dict(type='string',pattern='^'+ALIAS+'$'),
                    since=dict(type='integer'),until=dict(type='integer'),expires_at=dict(type='integer'),
                    max_messages=dict(type='integer',minimum=1,maximum=20))
TOOLS.append(schema(REQUEST, 'Request HA owner approval for an exact named alias. Unix seconds in UTC. History spans at most 7 days, access expires within one hour, and at most 20 messages may be returned in total. Pending requests confer no access.',list(_read_fields),_read_fields))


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
                or not 1 <= grant['max_messages'] <= 20):
            raise ValueError('Invalid named read grant')


# Fields accepted by the account worker for dashboard-authorized calls. Drive
# jobs and URL/path media have separate admission and lifetime rules.
NATIVE_FIELDS = {
    'send_message': {'text', 'reply_to'},
    'send_poll': {'question', 'options', 'multiple'},
    'typing': {'on'},
    'edit_message': {'message_id', 'text'},
    'delete_message': {'message_id'},
    'react': {'message_id', 'emoji'},
    'send_media': {'kind', 'data', 'mime_type', 'file_name', 'caption'},
    'group_info': set(),
    'message_context': {'message_id', 'before', 'after'},
    'list_messages': {'limit', 'before', 'before_id'},
}
NATIVE_READS = {'group_info', 'message_context', 'list_messages'}


def validate_native_fields(op, fields):
    if fields.keys() - NATIVE_FIELDS[op]:
        raise ValueError('Unexpected chat operation fields')
    if op == 'send_message' and (not isinstance(fields.get('text'), str)
            or not fields['text'].strip() or len(fields['text']) > 4096
            or ('reply_to' in fields and (not isinstance(fields['reply_to'], str)
                                          or not 1 <= len(fields['reply_to']) <= 128))):
        raise ValueError('Invalid shared text send')
    if op == 'send_poll':
        options = fields.get('options')
        if (not isinstance(fields.get('question'), str) or not fields['question'].strip()
                or not isinstance(options, list) or not 2 <= len(options) <= 12
                or any(not isinstance(item, str) or not item.strip() for item in options)
                or len(set(options)) != len(options) or type(fields.get('multiple', False)) is not bool):
            raise ValueError('Invalid poll')
    if op == 'delete_message' and (not isinstance(fields.get('message_id'), str)
            or not 1 <= len(fields['message_id'].strip()) <= 128):
        raise ValueError('An exact outgoing message ID is required')
    if op == 'react' and (not isinstance(fields.get('message_id'), str)
            or not 1 <= len(fields['message_id']) <= 128 or not isinstance(fields.get('emoji'), str)
            or len(fields['emoji']) > 32):
        raise ValueError('Invalid reaction')
    if op == 'send_media':
        data = fields.get('data')
        if (fields.get('kind') not in ('image', 'audio', 'video', 'document')
                or not isinstance(data, str) or not 0 < len(data) <= 1024 * 1024
                or any(not isinstance(value, str) for value in fields.values())):
            raise ValueError('Invalid inline media')
        if 'file_name' in fields and (fields['file_name'] in ('', '.', '..')
                or re.search(r'[/\\\x00-\x1f]', fields['file_name'])):
            raise ValueError('Invalid inline filename')
        try:
            decoded = base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise ValueError('Invalid media base64') from exc
        if fields['kind'] == 'image' and (fields.get('mime_type') not in (None, 'image/jpeg', 'image/png')
                or not decoded.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n'))):
            raise ValueError('Expected JPEG or PNG')


def alias_for_chat(token, ref, generation, jid):
    binding = json.dumps([ref, generation, jid]).encode()
    return 'CHAT_' + hmac.new(token.encode(), binding, hashlib.sha256).hexdigest()[:32]


def bind(endpoint, profile, approvals, workers=None):
    accounts, ref = approvals.accounts, endpoint.ref
    bound_generation = accounts.generation(ref)
    uid = worker_uid(ref)
    with closing(accounts.connect()) as db, db:
        read_requests.tables(db)
        legacy_permissions.initialize(db)
        db.execute('CREATE TABLE IF NOT EXISTS named_aliases '
                   '(account TEXT,generation TEXT,alias TEXT,jid TEXT,PRIMARY KEY(account,generation,alias))')

    def archive(args):
        proc = subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('named_archive.py').resolve())],
                              cwd=approvals.root/'workers'/ref, user=uid, group=uid, extra_groups=[],
                              input=json.dumps(args), text=True, capture_output=True, timeout=10,
                              env={'PATH':'/usr/bin:/bin'})
        if proc.returncode:
            raise RuntimeError('Archive unavailable')
        return json.loads(proc.stdout)

    def chat_alias(generation, jid):
        return alias_for_chat(profile['token'], ref, generation, jid)

    shared = workers is not None and RESOLVE in endpoint.allowed_tools
    permissions_tool = 'request_chat_permissions'
    send_tool = 'send_approved_chat_text'
    shared_tools = []
    alias_field = dict(type='string', pattern='^'+ALIAS+'$')
    attachment_tool = 'get_approved_chat_media'
    picture_tool = 'get_approved_chat_profile_picture'
    write_tool = 'write_approved_chat'
    # The destination always comes from the approved binding. Other operations
    # (job IDs, account settings, or group administration) have different scopes.
    targets = {op:'recipient' for op in ('send_message','send_poll','send_media','send_contact','send_location','forward_message','drive_begin')}
    targets.update({op:'chat_jid' for op in ('react','typing','edit_message','delete_message','mark_read','set_chat_state','set_disappearing_timer')})
    writes = set(targets).intersection(endpoint.allowed_tools)
    if ref == 'person-a' and 'send_message' in writes:
        writes.update(('react', 'delete_message'))
    if shared:
        if 'list_messages' in endpoint.allowed_tools:
            shared_tools.append(schema('transcribe_message',
                'Transcribe one archived WhatsApp Ogg/Opus voice note privately on HA. Supply the verified chat JID '
                'or CHAT_ alias plus its exact message ID. For a quoted recording use the reply_to ID from '
                'message_context. Language he, en or auto. Returns transcript text under current chat Read or Write.',
                ['chat_jid','message_id'],dict(chat_jid=dict(type='string',minLength=1,maxLength=256),
                    message_id=dict(type='string',minLength=1,maxLength=128),language=dict(type='string',enum=['he','en','auto']))))
            shared_tools[-1]['annotations'] = {'readOnlyHint': True}
            shared_tools.append(schema(attachment_tool,
                'Retrieve one incoming attachment by its verified chat alias and exact message ID under standing Read or Write. '
                'Returns inline audio for a voice note, image or embedded file. For small recordings up to 64 KiB, '
                'audio_output=base64 supports clients with a separate audio processor. Retrieval does not transcribe.',
                ['alias','message_id'], dict(alias=alias_field,message_id=dict(type='string',minLength=1,maxLength=128),
                                            audio_output=dict(type='string',enum=['native','base64']))))
            shared_tools[-1]['annotations'] = {'readOnlyHint': True}
        shared_tools.append(schema(picture_tool, 'Retrieve the visible WhatsApp profile picture for a resolved contact or group under current Read or Write permission. Returns image content when available.',
            ['alias'], dict(alias=alias_field, preview=dict(type='boolean'))))
        shared_tools[-1]['annotations'] = {'readOnlyHint': True}
        shared_tools.append(schema(permissions_tool, 'Request standing owner approval for one resolved chat. Existing approvals are reused.',
            ['alias','operations'], dict(alias=alias_field,operations=dict(type='array',minItems=1,maxItems=2,uniqueItems=True,
                items=dict(type='string',enum=["read","write"])))))
        if writes:
            shared_tools.append(schema(write_tool,'Use one standing Write grant for this chat. Supply operation-specific fields in arguments; HA supplies the destination. Where listed, delete_message takes the exact outgoing message_id and deletes it for everyone. There is no local-only deletion mode.',
                ['alias','operation','arguments'],dict(alias=alias_field,operation=dict(type='string',enum=sorted(writes)),
                arguments=dict(type='object', properties={'message_id':dict(type='string'), 'emoji':dict(type='string')}, additionalProperties=True))))
        if 'send_message' in endpoint.allowed_tools:
            shared_tools.append(schema(send_tool, 'Send text under a standing shared chat grant. Preserve account quote and signature rules.',
                ['alias','text'], dict(alias=alias_field,text=dict(type='string',minLength=1,maxLength=4096),
                                     reply_to=dict(type='string',minLength=1,maxLength=128))))

    reaction_tool = 'message_reactions'
    dashboard_reactions = shared and 'list_messages' in endpoint.allowed_tools
    if dashboard_reactions:
        entry = schema(reaction_tool,
            'Read observed emoji and counts on one visible message under standing Read or Write. '
            'Use the exact account-local chat_jid or CHAT_ alias and message_id. Empty observed_only '
            'results cannot establish historical absence. Named list_messages includes these counts in bulk.',
            ['chat_jid','message_id'], dict(chat_jid=dict(type='string'),message_id=dict(type='string',minLength=1,maxLength=128),
                                            limit=dict(type='integer',minimum=1,maximum=500)))
        entry['annotations'] = {'readOnlyHint': True}
        shared_tools.append(entry)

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
        if name in (attachment_tool, picture_tool):
            if name == attachment_tool:
                mid = args.get('message_id')
                if (set(args)-{'alias','message_id','audio_output'} or not isinstance(mid,str) or not 1 <= len(mid) <= 128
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
                operation, field = ('get_media','chat_jid') if name == attachment_tool else ('get_profile_picture','jid')
                if legacy_permissions.blocked(db,ref,generation,operation,field,jid):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                worker = workers.running.get(ref)
                if worker is None or worker.process.poll() is not None:
                    raise ValueError('Account unavailable')
                from codex_sends import WorkerTextClient
                if name == attachment_tool:
                    if not archive(dict(operation='attachment_visible',jid=jid,message_id=mid)):
                        return result(dict(error_code='ATTACHMENT_UNAVAILABLE'),True)
                    client = WorkerTextClient(ref,worker.token).endpoint(ref,{'get_media'})
                    return client.call_tool('get_media',dict(chat_jid=jid,message_id=mid,audio_output=args.get('audio_output','native')))
                return WorkerTextClient(ref,worker.token).request('tools/call',dict(
                    name='get_profile_picture',arguments=dict(jid=jid,preview=args.get('preview',False))))
        if name == permissions_tool:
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
        if name == write_tool:
            op, fields = args.get('operation'), args.get('arguments')
            if (set(args)!={'alias','operation','arguments'} or not isinstance(op,str) or op not in writes
                    or not isinstance(fields,dict) or any(key != key.lower() for key in fields)
                    or set(fields).intersection({'alias','account','account_ref','chat_jid','recipient'})
                    or ('path' in fields and not (op == 'send_media' and 'data' in fields and fields['path'] == ''))):
                raise ValueError('Invalid shared write')
            if op == 'send_message':
                return shared_call(send_tool,dict(fields,alias=alias),generation,('write',))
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
        if (set(args)-{'alias','text','reply_to'} or not isinstance(args.get('text'),str)
                or not args['text'].strip() or len(args['text'])>4096
                or ('reply_to' in args and (not isinstance(args['reply_to'],str) or not 1<=len(args['reply_to'])<=128))):
            raise ValueError('Invalid shared text send')
        with workers.lock, closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if (accounts.generation(ref)!=generation or ref in accounts.deleting()
                    or (not all_access(db,generation,True) and not any(chat_permissions.state(db,binding,role)=='approved' for role in text_roles))):
                raise ValueError('Shared text permission required')
            fields = {k:v for k,v in args.items() if k!='alias'}
            wide = all_access(db,generation,True)
            if wide or chat_permissions.state(db,binding,'write')=='approved':
                if ref == 'person-b' and not wide and not (fields.get('reply_to') and fields['text'].startswith('🤖')):
                    raise ValueError('This route requires an AI-identified quoted reply')
                return standing_worker_call(db, 'send_message', jid, generation, fields)
            send = {k:v for k,v in args.items() if k!='alias'}
            send['recipient'] = jid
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

    can_rank = 'list_messages' in endpoint.allowed_tools

    def call(name, args):
        if shared and can_rank and name == 'transcribe_message':
            target, mid, language = args.get('chat_jid'), args.get('message_id'), args.get('language','auto')
            if (set(args)-{'chat_jid','message_id','language'} or not isinstance(target,str)
                    or not isinstance(mid,str) or not 1<=len(mid)<=128 or language not in ('he','en','auto')):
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
        if dashboard_reactions and name == reaction_tool:
            target, mid, limit = args.get('chat_jid'), args.get('message_id'), args.get('limit',100)
            if (set(args)-{'chat_jid','message_id','limit'} or not isinstance(target,str)
                    or not isinstance(mid,str) or not 1<=len(mid)<=128 or type(limit) is not int or not 1<=limit<=500):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            if reaction_tool in endpoint.allowed_tools and not re.fullmatch(ALIAS,target):
                # A route can still name an expired pilot that the worker no longer publishes.
                # Keep canonical calls on a currently published pilot for its configured targets.
                fixture = profile.get('reaction_fixture', {})
                pilot_chat = (target in profile.get('reaction_reads', {}).get('chats', [])
                              or (target == fixture.get('chat_jid') and mid == fixture.get('message_id'))
                              or any(g.get('tool') == reaction_tool and target in g.get('arguments', {}).get('chat_jid', [])
                                     for g in json.loads(profile['policy']).get('grants', [])))
                if pilot_chat and any(t['name'] == reaction_tool for t in endpoint.list_tools()):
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
                        or legacy_permissions.blocked(db,ref,bound_generation,reaction_tool,'chat_jid',jid)
                        or not (all_access(db,bound_generation) or any(
                            chat_permissions.state(db,binding,op)=='approved' for op in ('read','write')))):
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                value = archive(dict(operation=reaction_tool,jid=jid,message_id=mid,limit=limit))
                return result(value,'error_code' in value)
        if name in {t['name'] for t in shared_tools}:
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
                if not can_rank or set(args)!=set(RANK_SCHEMA) or any(type(v) is not int for v in args.values()) or not 0 <= args['since'] < args['until'] <= int(time.time())+1:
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
                    permitted_chats = [jid for jid in scope['chat_jid'] if not legacy_permissions.blocked(
                        db,ref,generation,'list_messages','chat_jid',jid)]
            def still_allowed():
                if not current() or time.time() >= end:
                    return False
                with closing(accounts.connect()) as db:
                    return not broad or all_access(db,generation)
            if name == RANK:
                limits = [n for n in scope['limit'] if type(n) is int and 1 <= n <= 500]
                if not limits:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                rows = archive(dict(operation=RANK, permitted_jids=permitted_chats, limit=max(limits), **args))
                with closing(accounts.connect()) as db:
                    if not still_allowed() or (not broad and any(legacy_permissions.blocked(
                            db,ref,generation,'list_messages','chat_jid',jid) for jid in permitted_chats)):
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
                paired = subprocess.run(
                    [sys.executable, '-I', str(Path(__file__).with_name('worker_entry.py').resolve()), '--paired-self'],
                    cwd=approvals.root/'workers'/ref, user=uid, group=uid, extra_groups=[],
                    text=True, capture_output=True, timeout=8, env={'PATH':'/usr/bin:/bin'})
                jid = paired.stdout.strip()
                if paired.returncode or not re.fullmatch(r'[0-9]+@s\.whatsapp\.net', jid):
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
            if (set(args) != set(_read_fields) or not isinstance(alias,str) or not re.fullmatch(ALIAS,alias)
                    or any(type(args[k]) is not int for k in _read_fields if k != 'alias')):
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
                legacy_permissions.blocked(db,ref,generation,reaction_tool,'chat_jid',row[0]))
        if broad_read:
            grant = dict(since=0,until=int(time.time()),expires_at=int(time.time())+60,max_messages=500)
            dynamic = None
            standing = False
        if standing:
            now = int(time.time())
            grant = dict(since=0,until=now,expires_at=now+60,max_messages=500)
            dynamic = None
        if dynamic:
            grant = dict(zip(('since','until','expires_at','max_messages'),dynamic[1:]))
        if not row or not grant or alias != chat_alias(generation, row[0]) or time.time()>=grant['expires_at']:
            return result(dict(error_code='READ_NOT_GRANTED'),True)
        if name==STATUS:
            if standing or broad_read:
                return result(dict(alias=alias,access='standing',page_size_max=500,since=0,until=grant['until']))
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
                if legacy_permissions.blocked(db,ref,generation,reaction_tool,'chat_jid',row[0]):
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
        tools = deepcopy(endpoint.list_tools())
        if dashboard_reactions:
            tools = [t for t in tools if t['name'] != reaction_tool]
        for tool in tools:
            if tool['name'] != 'list_messages':
                continue
            tool['description'] = tool.get('description', '') + (
                ' For a CHAT_ alias use chat_jid and limit; continue a standing read with before_cursor=next_cursor.'
                ' With standing Read or Write, a CHAT_ alias returns per-message message_id, reactions (emoji and count), reactions_truncated and reaction_coverage. Use the alias path for emoji-marked lists. Empty observed_only is incomplete historical evidence. Named reads return the alias and messages containing Unix timestamp, text, from_me relative to this target account and sender_name when available. since/until bound the observed archive; missing names must not be guessed.')
            properties = tool.get('inputSchema',{}).get('properties',{})
            if 'chat_jid' in properties:
                properties['before_cursor'] = dict(type='string',description='For a standing named-chat read, use the previous next_cursor to fetch older messages.')
            native = tool.get('outputSchema')
            if native:
                named = {'type': 'object', 'additionalProperties': False, 'required': ['alias','messages'],
                         'properties': {'alias': {'type':'string','pattern':'^'+ALIAS+'$'},
                                        'since':{'type':'integer'},'until':{'type':'integer'},'next_cursor':{'type':['string','null']},
                                        'messages': {'type':'array','items': {
                                            'type':'object','additionalProperties':False,
                                            'required':['timestamp','text'], 'properties': {
                                                'from_me':{'type':'boolean'},'sender_name':{'type':'string'},
                                                'message_id':{'type':'string'}, 'media_type':{'type':'string'}, 'reaction_coverage':{'type':'string','enum':['observed_only','unavailable']},
                                                'reactions_truncated':{'type':'boolean'},'reactions':{'type':'array','items':{
                                                    'type':'object','required':['emoji','count'],'properties':{
                                                        'emoji':{'type':'string'},'count':{'type':'integer','minimum':1}}}},
                                                'timestamp':{'type':'integer'},'text':{'type':'string'}}}}}}
                # Keep root-relative native references valid when nesting the original schema.
                root = {key:native.pop(key) for key in ('$schema','$defs','definitions') if key in native}
                tool['outputSchema'] = {**root, 'type':'object', 'anyOf':[native,named]}
        if 'list_chats' in endpoint.allowed_tools:
            tools = [tool for tool in tools if tool['name'] != 'list_chats']
            tools.append(schema('list_chats', 'List names and IDs of account-local chats within the active archive read grant.',
                                [], dict(query=dict(type='string', maxLength=256),
                                         limit=dict(type='integer', minimum=1, maximum=50))))
        if can_rank:
            tools.append(schema(RANK,'Rank outgoing messages among chats in the active archive read scope. UTC Unix seconds [since,until). Counts include automated sends. Rows with limited coverage are lower bounds.',list(RANK_SCHEMA),RANK_SCHEMA))
        return [*tools, *(tool for tool in TOOLS if not shared or tool['name'] != REQUEST), *shared_tools]
    return AccountEndpoint(ref, endpoint.allowed_tools | ({RANK} if can_rank else set()) | {t["name"] for t in shared_tools}, discover, call)
