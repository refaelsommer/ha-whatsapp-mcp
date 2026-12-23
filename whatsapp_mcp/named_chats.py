"""Exact-name discovery and separate operator-issued, time-bounded archive reads."""
from contextlib import closing
from datetime import datetime
import json
import re
import subprocess
import time

from chat_registration import ChatRegistration, blocked_read
from named_chat_reads import ApprovedChatReads
from named_chat_writes import ApprovedChatWrites, TARGET_FIELDS
import named_chat_catalog as catalog
from named_chat_catalog import RANK, REQUEST, RESOLVE, STATUS

import archive_client
import active_chats
import history_search
import message_options
from search_scope import resolve_scope
from tool_failures import failure
import voice_service
import legacy_permissions
import read_requests
import video_upload
import chat_permissions

from chat_payloads import result, MAX_MESSAGE_ID_LENGTH, NATIVE_FIELDS, NATIVE_READS
from chat_alias import ALIAS, alias_for_chat
from cloud_catalog import AccountEndpoint, all_chats_binding

STANDING_PAGE_SIZE = 500
STANDING_READ_WINDOW_SECONDS = 60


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

    def archive(args):
        try:
            return archive_client.query(approvals.root / 'workers', ref, args)
        except subprocess.CalledProcessError:
            raise RuntimeError('Archive unavailable') from None

    def chat_alias(generation, jid):
        return alias_for_chat(profile['token'], ref, generation, jid)

    shared = workers is not None and RESOLVE in endpoint.allowed_tools
    def all_access(db, generation, write=False):
        local_role = chat_permissions.account_role(db,ref,generation) if shared else 'individual'
        if local_role == 'write' or (local_role == 'read' and not write):
            return True
        pair = all_chats_binding.get()
        if not pair or pair[1] != ref or pair[3] != generation:
            return False
        row = db.execute("SELECT role FROM account_permissions WHERE source=? AND target=? AND chat_scope='all'",pair[2:]).fetchone()
        return bool(row and (not write or row[0]=='write'))

    registration = ChatRegistration(accounts, ref, bound_generation, archive, chat_alias)
    chat_reads = ApprovedChatReads(accounts, workers, ref, bound_generation, all_access, archive, chat_alias) if shared else None

    write_service = ApprovedChatWrites(accounts, workers, endpoint, bound_generation, profile, all_access, chat_alias) if shared else None
    group_counts = active_chats.GroupCounts()
    can_rank = 'list_messages' in endpoint.allowed_tools
    dashboard_reactions = shared and can_rank
    shared_tools = catalog.shared_schemas(endpoint.allowed_tools, write_service.operations,
        caption_prefix=write_service.caption_prefix) if shared else []
    shared_names = frozenset(tool['name'] for tool in shared_tools)

    def shared_call(name, args, generation):
        alias = args.get('alias')
        if not isinstance(alias,str) or not re.fullmatch(ALIAS,alias):
            raise ValueError('Invalid chat alias')
        if name == catalog.CHAT_WRITE and alias == video_upload.PROBE_ALIAS:
            return video_upload.probe(args)
        binding = (ref,generation,alias)
        if generation != bound_generation:
            raise ValueError('Account unavailable')
        operation = {catalog.CHAT_MEDIA: 'get_media', catalog.PROFILE_PICTURE: 'get_profile_picture',
                     catalog.TEXT_SEND: 'send_message', catalog.PERMISSION_REQUEST: 'list_messages'}.get(name)
        if name == catalog.CHAT_WRITE:
            operation = args.get('operation')
            if not isinstance(operation, str) or operation not in write_service.operations:
                raise ValueError('Invalid shared write')
        field = 'jid' if name == catalog.PROFILE_PICTURE else TARGET_FIELDS.get(operation, 'chat_jid')
        registration.ensure(alias, operation, field)
        with closing(accounts.connect()) as db:
            row = db.execute('SELECT n.jid,l.label FROM named_aliases n JOIN named_read_labels l USING(account,generation,alias) '
                             'WHERE n.account=? AND n.generation=? AND n.alias=?',binding).fetchone()
        if not row or chat_alias(generation,row[0]) != alias:
            if name == catalog.CHAT_MEDIA:
                return result(dict(error_code='CHAT_ALIAS_UNRESOLVED'), True)
            raise ValueError('Resolve the exact chat first')
        jid,label = row
        if name in (catalog.CHAT_MEDIA, catalog.PROFILE_PICTURE):
            return chat_reads.read_media(name, args, binding, jid)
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
            return write_service.write(binding, jid, args)
        fields = {key: value for key, value in args.items() if key != 'alias'}
        return write_service.send_text(binding, jid, fields)

    def call(name, args):
        metadata = ()
        if shared and can_rank and name == 'list_messages' and isinstance(args,dict):
            try:
                metadata = message_options.requested(args)
            except ValueError as exc:
                return failure('INVALID_ARGUMENT', str(exc))
            args = {k:v for k,v in args.items() if k not in message_options.FIELDS}
            if metadata:
                target = args.get('chat_jid')
                if (set(args)-{'chat_jid','limit','before_cursor'} or not isinstance(target,str)
                        or type(args.get('limit')) is not int or not 1<=args['limit']<=message_options.PAGE_LIMIT):
                    return failure('INVALID_ARGUMENT','For message details use chat_jid, limit 1–50 and optional before_cursor.')
                if legacy_permissions.CHAT.fullmatch(target):
                    registration.ensure(target, 'list_messages')
                    args['chat_jid'] = chat_alias(bound_generation,target)
                if not re.fullmatch(ALIAS,args['chat_jid']):
                    return failure('INVALID_ARGUMENT','Choose one exact CHAT_ alias or chat JID.')
        if shared and can_rank and name == history_search.NAME:
            return history_search.run(accounts, workers, ref, bound_generation, profile['token'],
                                      chat_alias, archive, args)
        if shared and can_rank and name == 'transcribe_message':
            target, mid, language = args.get('chat_jid'), args.get('message_id'), args.get('language','auto')
            if (set(args)-{'chat_jid','message_id','language'} or not isinstance(target,str)
                    or not isinstance(mid,str) or not 1<=len(mid)<=MAX_MESSAGE_ID_LENGTH or language not in ('he','en','auto')):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            registration.ensure(target, 'get_media')
            with closing(accounts.connect()) as db:
                if re.fullmatch(ALIAS,target):
                    row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                                     (ref,bound_generation,target)).fetchone()
                    jid = row[0] if row else ''
                    if chat_alias(bound_generation,jid)!=target:
                        return result(dict(error_code='READ_NOT_GRANTED'),True)
                else:
                    jid = target
            value = voice_service.transcribe_authorized(
                accounts, workers, ref, bound_generation, jid, mid, language, lambda: None,
                alias=chat_alias(bound_generation,jid), all_access=all_access)
            return result(value, 'error_code' in value and value.get('state') != 'processing')
        if dashboard_reactions and name == catalog.REACTIONS:
            target, mid, limit = args.get('chat_jid'), args.get('message_id'), args.get('limit', catalog.DEFAULT_REACTION_LIMIT)
            if (set(args)-{'chat_jid','message_id','limit'} or not isinstance(target,str)
                    or not isinstance(mid,str) or not 1<=len(mid)<=MAX_MESSAGE_ID_LENGTH or type(limit) is not int or not 1<=limit<=catalog.MAX_REACTION_LIMIT):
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
            registration.ensure(target, name)
            return chat_reads.read_reactions(target, mid, limit)
        if name in shared_names:
            generation = accounts.generation(ref)
            if not generation or ref in accounts.deleting():
                raise ValueError('Account unavailable')
            return shared_call(name,args,generation)
        if shared and name in endpoint.allowed_tools and name in NATIVE_FIELDS:
            field = TARGET_FIELDS.get(name, 'chat_jid')
            target = args.get(field)
            if (isinstance(target, str) and legacy_permissions.CHAT.fullmatch(target)
                    and (name != 'send_media' or ('data' in args and not args.get('path') and not args.get('source_url')))):
                registration.ensure(target, name, field)
                binding = (ref, bound_generation, chat_alias(bound_generation, target))
                fields = {k: v for k, v in args.items() if k != field}
                if name in NATIVE_READS:
                    response = chat_reads.read_native(name, binding, target, fields, endpoint.call_tool)
                    if name == 'group_info':
                        group_counts.observe(all_chats_binding.get(), target, response)
                    return response
                return write_service.write_native(name, binding, target, fields)
        alias = args.get('chat_jid')
        named_read = name == 'list_messages' and isinstance(alias,str) and alias.startswith('CHAT_')
        if name not in (active_chats.NAME,RANK,RESOLVE,STATUS,REQUEST,'list_chats','search_contacts') and not named_read:
            return endpoint.call_tool(name,args)
        generation = accounts.generation(ref)
        if not generation or ref in accounts.deleting():
            return result(dict(error_code='ACCOUNT_UNAVAILABLE'),True)
        def current():
            return generation == accounts.generation(ref) and ref not in accounts.deleting()
        if name in (active_chats.NAME,RANK,'list_chats', 'search_contacts'):
            query, limit = args.get('query', ''), args.get('limit', 20)
            if name == active_chats.NAME:
                if not can_rank or generation != bound_generation:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                try:
                    activity = active_chats.filters(args)
                except ValueError:
                    return result(dict(error_code='INVALID_ARGUMENT',
                        reason='Invalid activity window, filters or page limit.',
                        next_step=f'Use whole seconds, since < until <= now, at most {active_chats.WINDOW_SECONDS // 86400} days, '
                                  f'at least one chat type and limit 1–{active_chats.PAGE_LIMIT}. Keep the same window across pages.'), True)
            elif name == RANK:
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
                scope = {'limit':[STANDING_PAGE_SIZE]}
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
            if name in (RANK, active_chats.NAME):
                limits = [n for n in scope['limit'] if type(n) is int and 1 <= n <= STANDING_PAGE_SIZE]
                if not limits:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
                if name == active_chats.NAME:
                    def exclusions():
                        with closing(accounts.connect()) as db:
                            db.execute('BEGIN')
                            return (legacy_permissions.revoked_targets(db, ref, generation, 'list_messages', 'chat_jid'),
                                    legacy_permissions.revoked_targets(db, ref, generation, 'named archive read', 'alias'))
                    denied, aliases = exclusions()
                    permitted_chats = [jid for jid in permitted_chats if legacy_permissions.CHAT.fullmatch(jid)
                                       and jid not in denied and chat_alias(generation, jid) not in aliases]
                    try:
                        page = active_chats.page(args, activity, permitted_chats, None if broad else max(limits),
                                                 (ref, generation, all_chats_binding.get()), profile['token'],
                                                 lambda jid: chat_alias(generation, jid), archive)
                    except ValueError:
                        return result(dict(error_code='INVALID_ARGUMENT',
                            reason='The activity page could not be validated.',
                            next_step='Check the cursor, account and original filters. Preserve the checkpoint.'), True)
                    if broad and shared and still_allowed():
                        registration.ensure_page(page['chats'], permitted_chats, name)
                    if broad and catalog.CHAT_MEDIA in shared_names:
                        with closing(accounts.connect()) as db:
                            db.execute('BEGIN')
                            saved = set(db.execute(
                                'SELECT alias,jid FROM named_aliases JOIN named_read_labels USING(account,generation,alias) '
                                'WHERE account=? AND generation=? AND alias IN (SELECT value FROM json_each(?))',
                                (ref, generation, json.dumps([r['alias'] for r in page['chats']]))))
                            for row in page['chats']:
                                row['alias_resolved'] = (row['alias'], row['chat_jid']) in saved
                    if broad and 'group_info' in endpoint.allowed_tools:
                        with closing(accounts.connect()) as db:
                            blocked = legacy_permissions.revoked_targets(db, ref, generation, 'group_info', 'chat_jid')
                        group_counts.project(all_chats_binding.get(), page['chats'], blocked)
                    if not still_allowed() or exclusions() != (denied, aliases):
                        return result(dict(error_code='READ_NOT_GRANTED'), True)
                    return result(page)
                rows = archive(dict(operation=RANK, permitted_jids=permitted_chats, limit=max(limits), **args))
                if not still_allowed():
                    return result(dict(error_code='READ_NOT_GRANTED'),True)
                if shared and broad:
                    registration.ensure_page(rows, permitted_chats, name)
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
                if shared and broad:
                    registration.ensure_page(visible, permitted_chats, name)
                return result(dict(contacts=visible))
            chats = archive(dict(operation='list_approved', permitted_jids=permitted_chats, query=query, limit=limit))
            if not still_allowed():
                return result(dict(error_code='READ_NOT_GRANTED'), True)
            if shared and broad:
                registration.ensure_page(chats, permitted_chats, name)
            return result(dict(chats=chats))
        if name == RESOLVE:
            display = args.get('name')
            if (set(args)-{'name','chat_type','match_mode'} or args.get('match_mode','exact') not in ('exact','smart') or not isinstance(display,str) or not display.strip()
                    or len(display)>256 or args.get('chat_type','group') not in ('group','contact')):
                return result(dict(error_code='INVALID_ARGUMENT'),True)
            if shared and legacy_permissions.CHAT.fullmatch(display):
                # A previously bound alias can outlive the contact's display name.
                # First use requires an exact archive match under the local full grant.
                alias = chat_alias(generation,display)
                binding = (ref,generation,alias)
                group = display.endswith('@g.us')
                if generation == bound_generation and args.get('chat_type','group') == ('group' if group else 'contact'):
                    registration.ensure(display, 'list_messages')
                with closing(accounts.connect()) as db:
                    db.execute('BEGIN')
                    if (generation != bound_generation or not current()
                            or args.get('chat_type','group') != ('group' if group else 'contact')
                            or not chat_reads._can_read(db,binding)
                            or blocked_read(db,binding,display,'list_messages')
                            or not db.execute('SELECT 1 FROM named_aliases JOIN named_read_labels '
                                'USING(account,generation,alias) WHERE account=? AND generation=? AND alias=? AND jid=?',
                                (*binding,display)).fetchone()):
                        return result(dict(error_code='NOT_FOUND'),True)
                return result(dict(alias=alias))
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
        if shared:
            if generation != bound_generation:
                return result(dict(error_code='ACCOUNT_UNAVAILABLE'),True)
            registration.ensure(alias, 'list_messages')
        grant = profile.get('named_read_grants',{}).get(alias)
        with closing(accounts.connect()) as db:
            row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                             (ref,generation,alias)).fetchone()
            if shared and row and blocked_read(db,(ref,generation,alias),row[0],'list_messages'):
                return result(dict(error_code='READ_NOT_GRANTED'),True)
            if legacy_permissions.blocked(db,ref,generation,"named archive read","alias",alias):
                grant = None
            if shared:
                scope = chat_permissions.standing_grant(db, (ref, generation, alias), all_access)
                broad_read, standing = scope == 'account', scope in ('read', 'write')
            else:
                broad_read, standing = all_access(db, generation), False
            dynamic = None if broad_read or standing else read_requests.active(db,ref,generation,alias)
            reaction_allowed = bool(dashboard_reactions and row and (standing or broad_read) and not
                legacy_permissions.blocked(db,ref,generation,catalog.REACTIONS,'chat_jid',row[0]))
        if broad_read or standing:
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
        if metadata:
            def permitted():
                try:
                    current_scope = resolve_scope(accounts,ref,generation,[alias],chat_alias,operations=metadata)
                    return current_scope['allowed'] == [row[0]]
                except PermissionError:
                    return False
            if not paged or not permitted():
                return failure('READ_NOT_GRANTED','Message details require direct standing Read or Write and permitted operations.')
        options = {key:True for key, op in message_options.OPERATIONS.items() if op in metadata}
        messages=archive(dict(operation='read',jid=row[0],since=grant['since'],until=grant['until'],
                              limit=limit+int(paged),cursor=cursor,paged=paged,include_reactions=reaction_allowed,**options))
        next_cursor = messages[limit-1]['cursor'] if len(messages)>limit else None
        messages = messages[:limit]
        for message in messages:
            message.pop('cursor',None)
        if not current() or time.time()>=grant['expires_at']:
            return result(dict(error_code='READ_NOT_GRANTED'),True)
        if shared:
            with closing(accounts.connect()) as db:
                if blocked_read(db,(ref,generation,alias),row[0],'list_messages'):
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
                if chat_permissions.standing_grant(db, (ref, generation, alias), all_access) not in ('read', 'write'):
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
        if metadata and not permitted():
            return failure('READ_NOT_GRANTED','Access changed during the message read. Discard the result.')
        return result(dict(alias=alias,messages=messages,since=grant['since'],until=grant['until'],next_cursor=next_cursor))
    def discover():
        return catalog.discover(endpoint, shared, shared_tools)

    allowed = endpoint.allowed_tools | shared_names
    if can_rank:
        allowed |= {RANK, active_chats.NAME}
        if shared:
            allowed |= {history_search.NAME}
    return AccountEndpoint(ref, allowed, discover, call)
