"""Provision the native worker's account-bound MCP policy from private HA options."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re

from accounts import SLOTS
from worker_signals import validate_signal


def parse_profiles(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('Duplicate worker policy field')
        return result
    profiles = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(profiles, dict) or not profiles.keys() <= set(SLOTS):
        raise ValueError('Invalid worker account references')
    tokens = set()
    labels = set()
    for ref, profile in profiles.items():
        if (not isinstance(profile, dict) or not {'token', 'policy'} <= profile.keys()
                or profile.keys() - {'token', 'policy', 'reaction_chats', 'send_recipients', 'signal', 'media',
                                     'cloud_read_identity', 'cloud_write_preflight', 'attachment_chats', 'attachment_fixture', 'self_attachment_fixture', 'reaction_fixture', 'reaction_write_fixture', 'named_read_grants', 'notice_edit_key', 'notice_fixture', 'reaction_reads', 'poll_results_fixture', 'forward_fixture', 'archive_queries', 'identity_reads', 'send_fixtures', 'delete_fixture', 'invocation_source_events', 'invocation_routes', 'invocation_reactions'}):
            raise ValueError('Invalid worker policy fields')
        token, policy = profile['token'], profile['policy']
        if (not isinstance(token, str) or not re.fullmatch('[A-Za-z0-9_-]{32,512}', token)
                or token in tokens or not isinstance(policy, str)
                or not 0 < len(policy.encode()) <= 65536):
            raise ValueError('Invalid worker policy or credential')
        manifest = json.loads(policy, object_pairs_hook=unique)
        if not isinstance(manifest, dict) or manifest.get('account') != ref:
            raise ValueError('Worker policy account mismatch')
        for field in ('reaction_chats', 'send_recipients', 'attachment_chats'):
            chats = profile.get(field, [])
            if (not isinstance(chats, list) or len(chats) > 256
                    or not all(isinstance(chat, str) and re.fullmatch(
                        r'(?:[0-9]+(?:-[0-9]+)?@g\.us|[0-9]+@(?:s\.whatsapp\.net|lid))', chat)
                               for chat in chats)):
                raise ValueError('Exact account-local chat IDs required for ' + field)
        for flag in ('cloud_read_identity', 'cloud_write_preflight', 'invocation_source_events', 'invocation_reactions'):
            if flag in profile and type(profile[flag]) is not bool:
                raise ValueError('Invalid native cloud check setting')
        if 'media' in profile:
            from media_admission_config import parse_media_admission_config
            media = profile['media']
            if not isinstance(media, dict) or 'config' not in media or media.keys() - {'config', 'drive'}:
                raise ValueError('Invalid account media settings')
            config = parse_media_admission_config(json.dumps(media['config']).encode(), ref)
            if not set(config.scope.recipients) <= set(profile.get('send_recipients', [])):
                raise ValueError('Media recipients exceed account send permissions')
            if 'drive' in media:
                drive = media['drive']
                if (not isinstance(drive, dict) or set(drive) != {'client_id','client_secret','refresh_token','folder_id'}
                        or not all(isinstance(v, str) and 0 < len(v) <= 4096 for v in drive.values())):
                    raise ValueError('Invalid private Drive settings')
        if 'notice_edit_key' in profile and (not isinstance(profile['notice_edit_key'], str)
                or not re.fullmatch('[0-9a-f]{64}', profile['notice_edit_key'])):
            raise ValueError('Invalid notice signing key')
        if 'named_read_grants' in profile:
            from named_chats import validate_grants
            validate_grants(profile['named_read_grants'])
        native_policy(profile)
        if 'signal' in profile:
            signal = profile['signal']
            validate_signal(signal)
            if signal['label'] in labels:
                raise ValueError('Signal labels must identify one account')
            labels.add(signal['label'])
        tokens.add(token)
    return profiles


def attachment_policy(profile):
    """Add only an explicitly configured subset of this generation's archive-read grant."""
    chats = profile.get('attachment_chats', [])
    fixture = profile.get('attachment_fixture')
    self_only = 'self_attachment_fixture' in profile
    if self_only:
        if 'attachment_fixture' in profile:
            raise ValueError('Choose one attachment fixture')
        fixture = profile['self_attachment_fixture']
    if self_only or 'attachment_fixture' in profile:
        fields = {'chat_jid', 'starts_at', 'expires_at'}
        if (chats or not isinstance(fixture, dict)
                or set(fixture) not in (fields | {'message_id'}, fields | {'message_ids'})
                or not all(isinstance(fixture[key], str) and fixture[key].strip() for key in fields)):
            raise ValueError('Expected exact attachment fixture references')
        message_ids = fixture.get('message_ids', [fixture.get('message_id')])
        if (not isinstance(message_ids, list) or not 1 <= len(message_ids) <= 2
                or not all(isinstance(mid, str) and mid.strip() for mid in message_ids)
                or len(set(message_ids)) != len(message_ids)):
            raise ValueError('Expected one or two distinct attachment message IDs')
        chats = [fixture['chat_jid']]
    if not chats:
        return profile['policy']
    manifest = json.loads(profile['policy'])
    grants = manifest['grants']
    sources = [grant for grant in grants if grant['tool'] == 'list_messages']
    if (len(sources) != 1 or sources[0].get('argument_scope') != 'constrained'
            or set(sources[0].get('arguments', {})) != {'chat_jid', 'limit'}
            or (not self_only and not set(chats) <= set(sources[0]['arguments']['chat_jid']))
            or any(grant['tool'] == 'get_media' for grant in grants)):
        raise ValueError('Attachment scope conflicts with existing account policy')
    source = sources[0]
    arguments = {'chat_jid': list(chats)}
    start, end = source['starts_at'], source['expires_at']
    if fixture:
        def parse_time(value):
            stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if stamp.utcoffset() is None:
                raise ValueError('Attachment fixture requires timezone-aware timestamps')
            return stamp
        if self_only and not re.fullmatch(r'[0-9]+@s\.whatsapp\.net', fixture['chat_jid']):
            raise ValueError('Expected a canonical self-chat identity')
        begin, finish = map(parse_time, (fixture['starts_at'], fixture['expires_at']))
        if not (parse_time(start) <= begin < finish <= parse_time(end)
                and finish - begin <= timedelta(hours=1)):
            raise ValueError('Attachment fixture exceeds authorized window')
        start, end = fixture['starts_at'], fixture['expires_at']
        arguments['message_id'] = message_ids
    grants.append({'tool': 'get_media', 'starts_at': start, 'expires_at': end,
                   'argument_scope': 'constrained', 'arguments': arguments})
    return json.dumps(manifest, separators=(',', ':'))


def reaction_policy(profile):
    policy = attachment_policy(profile)
    if 'reaction_fixture' not in profile and 'reaction_reads' not in profile:
        return policy
    original = json.loads(profile['policy'])
    read_grants = [g for g in original['grants'] if g['tool'] == 'list_messages']
    probe = {'policy': json.dumps({'grants': read_grants})}
    if 'reaction_reads' in profile:
        config = profile['reaction_reads']
        if ('reaction_fixture' in profile or not isinstance(config,dict)
                or set(config) != {'chats','catalog_sha256'}):
            raise ValueError('Expected a separate explicit reaction read scope')
        chats = config['chats']
        if (not isinstance(chats,list) or not chats or not all(isinstance(chat,str) for chat in chats)
                or len(chats)!=len(set(chats)) or not set(chats)<=set(profile.get('reaction_chats',[]))):
            raise ValueError('Reaction reads require exact observed chats')
        probe['attachment_chats'] = chats
    else:
        config = profile['reaction_fixture']
        if (not isinstance(config, dict)
                or set(config) != {'chat_jid', 'message_id', 'starts_at', 'expires_at', 'catalog_sha256'}
                or profile.get('reaction_chats') != [config['chat_jid']]):
            raise ValueError('Expected one exact reaction fixture')
        probe['attachment_fixture'] = {k:v for k,v in config.items() if k!='catalog_sha256'}
    digest = config['catalog_sha256']
    if not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest):
        raise ValueError('Expected a reviewed reaction catalog digest')
    grant = json.loads(attachment_policy(probe))['grants'][-1]
    manifest = json.loads(policy)
    if any(g['tool'] == 'message_reactions' for g in manifest['grants']):
        raise ValueError('Reaction fixture conflicts with existing grant')
    grant['tool'] = 'message_reactions'
    grant['arguments']['limit'] = [10]
    manifest['grants'].append(grant)
    manifest['catalog_sha256'] = digest
    return json.dumps(manifest, separators=(',', ':'))


def invocation_routes(profile):
    """Use the configured responder for fresh invocations on already scoped recipients."""
    routes = dict(profile.get('invocation_routes', {}))
    responders = {rules.get('automation') for rules in routes.values()}
    if len(responders) != 1 or None in responders:
        return routes
    approved = set(profile.get('send_recipients', []))
    grants = json.loads(profile['policy'])['grants']
    for operation, field in [('send_message','recipient'), ('message_context','chat_jid'), ('typing','chat_jid')]:
        eligible = set()
        for grant in grants:
            if grant['tool'] == operation and grant.get('argument_scope') == 'constrained':
                eligible.update(grant.get('arguments', {}).get(field, []))
        approved.intersection_update(eligible)
    for chat in approved:
        routes.setdefault(chat, dict(automation=next(iter(responders)), editable=False, quote_required=True))
    return routes


def native_policy(profile):
    raw = reaction_policy(profile)
    if 'send_fixtures' in profile:
        manifest = json.loads(raw)
        fixtures = profile['send_fixtures']
        if not isinstance(fixtures, dict) or not fixtures or fixtures.keys() - {'send_location', 'send_contact'}:
            raise ValueError('Expected exact location or contact approvals')
        for tool, fixture in fixtures.items():
            fields = {'recipient', 'name', 'phone'} if tool == 'send_contact' else {'recipient', 'latitude', 'longitude', 'name', 'address'}
            if (not isinstance(fixture, dict) or set(fixture) != fields | {'starts_at', 'expires_at'}
                    or fixture['recipient'] not in profile.get('send_recipients', [])
                    or any(g['tool'] == tool for g in manifest['grants'])):
                raise ValueError('Invalid payload or recipient for send fixture')
            if not isinstance(fixture['name'], str) or len(fixture['name']) > 256:
                raise ValueError('Invalid approved display name')
            if tool == 'send_contact':
                if not fixture['name'].strip() or not isinstance(fixture['phone'], str) or not re.fullmatch(r'\+[1-9][0-9]{1,14}', fixture['phone']):
                    raise ValueError('Expected an approved international contact card')
            else:
                for key, bound in [('latitude', 90), ('longitude', 180)]:
                    if type(fixture[key]) not in (int,float) or not -bound <= fixture[key] <= bound:
                        raise ValueError('Invalid approved location coordinates')
                if not isinstance(fixture['address'], str) or len(fixture['address']) > 512:
                    raise ValueError('Invalid approved address')
            if not all(isinstance(fixture[k], str) for k in ('starts_at','expires_at')):
                raise ValueError('Expected a bounded send window')
            start, end = [datetime.fromisoformat(fixture[k].replace('Z','+00:00')) for k in ('starts_at','expires_at')]
            if start.utcoffset() is None or end.utcoffset() is None or not timedelta(0) < end-start <= timedelta(hours=1):
                raise ValueError('Expected a bounded send window')
            manifest['grants'].append(dict(tool=tool, argument_scope='constrained',
                    starts_at=fixture['starts_at'], expires_at=fixture['expires_at'],
                    arguments={field: [fixture[field]] for field in sorted(fields)}))
        raw = json.dumps(manifest, separators=(',', ':'))
    if 'identity_reads' in profile:
        manifest = json.loads(raw)
        selections = profile['identity_reads']
        supported = {'contact_info', 'get_profile_picture', 'check_number', 'resolve_chat_reference'}
        if not isinstance(selections, dict) or not selections or selections.keys() - supported:
            raise ValueError('Expected explicit identity read operations')
        sources = [g for g in manifest['grants'] if g['tool'] == 'list_messages']
        if (len(sources) != 1 or sources[0].get('argument_scope') != 'constrained'
                or set(sources[0].get('arguments', {})) != {'chat_jid', 'limit'}):
            raise ValueError('Identity reads require a bounded archive source')
        for tool, jids in selections.items():
            if (not isinstance(jids, list) or not 1 <= len(jids) <= 256
                    or not all(isinstance(jid, str) and jid in sources[0]['arguments']['chat_jid'] for jid in jids)
                    or any(g['tool'] == tool for g in manifest['grants'])):
                raise ValueError('Invalid identity read targets')
            if tool == 'check_number':
                if not all(re.fullmatch(r'[1-9][0-9]{1,14}@s\.whatsapp\.net', jid) for jid in jids):
                    raise ValueError('Number checks require exact international phone JIDs')
                arguments = {'phones': [['+' + jid.split('@')[0]] for jid in jids]}
            elif tool == 'resolve_chat_reference':
                arguments = {'chat_ref': jids}
            else:
                if tool == 'contact_info' and not all(re.fullmatch(r'[0-9]+@(?:lid|s\.whatsapp\.net)', jid) for jid in jids):
                    raise ValueError('Contact details require exact private JIDs')
                arguments = {'jid': jids}
                if tool == 'get_profile_picture':
                    arguments['preview'] = [True]
            manifest['grants'].append(dict(sources[0], tool=tool, arguments=arguments))
        raw = json.dumps(manifest, separators=(',', ':'))
    if 'archive_queries' in profile:
        manifest = json.loads(raw)
        requests = profile['archive_queries']
        if not isinstance(requests, dict) or not requests or requests.keys() - {'search_messages', 'recent_messages', 'fetch_older_messages'}:
            raise ValueError('Expected explicit archive query grants')
        sources = [g for g in manifest['grants'] if g['tool'] == 'list_messages']
        if len(sources) != 1 or sources[0].get('argument_scope') != 'constrained' or set(sources[0].get('arguments', {})) != {'chat_jid', 'limit'}:
            raise ValueError('Archive queries require a bounded archive source')
        scope = sources[0]['arguments']
        for tool, arguments in requests.items():
            fields = {
                'search_messages': {'chat_jid', 'limit', 'query'},
                'recent_messages': {'chat_jid', 'limit', 'since', 'until', 'include_from_me'},
                'fetch_older_messages': {'chat_jid', 'count', 'wait_seconds'},
            }[tool]
            if not isinstance(arguments, dict) or set(arguments) != fields or any(
                    not isinstance(values, list) or not 1 <= len(values) <= 256 for values in arguments.values()):
                raise ValueError('Expected exact archive query arguments')
            if (not all(isinstance(jid, str) and jid in scope['chat_jid'] for jid in arguments['chat_jid'])
                    or not all(type(n) is int and n > 0 and n in scope['limit'] for n in arguments['count' if tool == 'fetch_older_messages' else 'limit'])
                    or any(g['tool'] == tool for g in manifest['grants'])):
                raise ValueError('Archive query exceeds account scope')
            if tool == 'fetch_older_messages':
                if not all(type(n) is int and 1 <= n <= 30 for n in arguments['wait_seconds']):
                    raise ValueError('Expected a bounded history wait')
            elif tool == 'search_messages':
                if not all(isinstance(q, str) and q.strip() and len(q) <= 256 for q in arguments['query']):
                    raise ValueError('Expected nonempty search terms')
            else:
                if any(type(value) is not bool for value in arguments['include_from_me']):
                    raise ValueError('Expected explicit sender scope')
                if len(arguments['since']) != 1 or len(arguments['until']) != 1:
                    raise ValueError('Expected one exact archive window')
                stamps = [datetime.fromisoformat(arguments[k][0].replace('Z', '+00:00')) for k in ('since', 'until')]
                if any(t.utcoffset() is None for t in stamps) or stamps[0] >= stamps[1]:
                    raise ValueError('Invalid archive time window')
            manifest['grants'].append(dict(sources[0], tool=tool, arguments=arguments))
        raw = json.dumps(manifest, separators=(',', ':'))
    for field, tool in (('poll_results_fixture', 'poll_results'), ('delete_fixture', 'delete_message')):
        if field not in profile:
            continue
        manifest = json.loads(raw)
        fixture = profile[field]
        if not isinstance(fixture, dict) or set(fixture) != {'chat_jid', 'message_id', 'starts_at', 'expires_at'}:
            raise ValueError('Expected one exact message for ' + tool)
        if tool == 'delete_message' and (manifest.get('account') != 'person-a' or fixture['chat_jid'] not in profile.get('send_recipients', [])):
            raise ValueError('Deletion requires an approved Person A recipient')
        if any(grant['tool'] == tool for grant in manifest['grants']):
            raise ValueError('Conflicting grant for ' + tool)
        archive = [grant for grant in manifest['grants'] if grant['tool'] == 'list_messages']
        validated = attachment_policy({'policy': json.dumps({'grants': archive}), 'attachment_fixture': fixture})
        grant = json.loads(validated)['grants'][-1]
        grant['tool'] = tool
        manifest['grants'].append(grant)
        raw = json.dumps(manifest, separators=(',', ':'))
    if 'forward_fixture' in profile:
        fixture = profile['forward_fixture']
        fields = {'from_chat_jid', 'message_id', 'recipient', 'starts_at', 'expires_at'}
        if not isinstance(fixture, dict) or set(fixture) != fields:
            raise ValueError('Expected an exact forwarding approval')
        manifest = json.loads(raw)
        if any(g['tool'] == 'forward_message' for g in manifest['grants']):
            raise ValueError('Conflicting forwarding grant')
        archive = [g for g in manifest['grants'] if g['tool'] == 'list_messages']
        source = {k: fixture[k] for k in ('message_id', 'starts_at', 'expires_at')}
        source['chat_jid'] = fixture['from_chat_jid']
        validated = attachment_policy({'policy': json.dumps({'grants': archive}), 'attachment_fixture': source})
        grant = json.loads(validated)['grants'][-1]
        recipient = fixture['recipient']
        if not isinstance(recipient, str) or recipient not in profile.get('send_recipients', []):
            raise ValueError('Forward destination is outside account send permissions')
        grant.update(tool='forward_message', arguments={'from_chat_jid': [source['chat_jid']],
                     'message_id': [source['message_id']], 'recipient': [recipient]})
        manifest['grants'].append(grant)
        raw = json.dumps(manifest, separators=(',', ':'))
    if 'reaction_write_fixture' in profile:
        fixture = profile['reaction_write_fixture']
        fields = {'chat_jid', 'message_id', 'emoji', 'starts_at', 'expires_at'}
        if (not isinstance(fixture, dict) or set(fixture) != fields
                or not all(isinstance(v, str) and v.strip() for v in fixture.values())
                or fixture['chat_jid'] not in profile.get('send_recipients', [])):
            raise ValueError('Expected an exact approved reaction recipient, message and nonempty emoji')
        begin, end = (datetime.fromisoformat(fixture[key].replace('Z', '+00:00'))
                      for key in ('starts_at', 'expires_at'))
        if (begin.utcoffset() is None or end.utcoffset() is None
                or not timedelta(0) < end - begin <= timedelta(hours=1)):
            raise ValueError('Expected a bounded reaction write window')
        manifest = json.loads(raw)
        if any(g['tool'] == 'react' for g in manifest['grants']):
            raise ValueError('Conflicting reaction write grant')
        manifest['grants'].append(dict(tool='react', starts_at=fixture['starts_at'],
            expires_at=fixture['expires_at'], argument_scope='constrained',
            arguments={key: [fixture[key]] for key in ('chat_jid', 'message_id', 'emoji')}))
        raw = json.dumps(manifest, separators=(',', ':'))
    if 'invocation_routes' in profile:
        manifest = json.loads(raw)
        routes = invocation_routes(profile)
        if not isinstance(routes, dict) or not routes or profile.get('cloud_write_preflight') is not True:
            raise ValueError('Invocation routes require native send preflight')
        grants = manifest['grants']
        sends = [grant for grant in grants if grant['tool'] == 'send_message']
        if (len(sends) != 1 or sends[0].get('argument_scope') != 'constrained'
                or set(sends[0].get('arguments', {})) != {'recipient'}
                or not set(routes).issubset(sends[0]['arguments']['recipient'])
                or not set(routes).issubset(profile.get('send_recipients', []))
                or any(grant['tool'] == 'check_text_send' for grant in grants)):
            raise ValueError('Invocation preflight requires matching account send scope')
        # Inherit the send window. The native tool verifies that both JIDs and the
        # archived reply belong to the same approved recipient on each call.
        grants.append(dict(sends[0], tool='check_text_send',
                           arguments={'chat_ref': sorted(routes), 'canonical_jid': sorted(routes)}))
        if profile.get('invocation_reactions') is True:
            if not profile.get('notice_edit_key') or any(g['tool'] == 'set_invocation_reaction' for g in grants):
                raise ValueError('Invocation reactions require an account signing key and a derived grant')
            grants.append(dict(sends[0], tool='set_invocation_reaction',
                               arguments={'chat_jid': sorted(routes), 'emoji': ['👀','🤔','✅','❌']}))
        raw = json.dumps(manifest, separators=(',', ':'))
    if 'notice_fixture' not in profile:
        return raw
    fixture = profile['notice_fixture']
    fields = {'chat_jid','reply_to','request_key','starts_at','expires_at','catalog_sha256'}
    if (not isinstance(fixture,dict) or set(fixture)!=fields
            or not all(isinstance(v,str) and v for v in fixture.values())
            or not re.fullmatch('[a-f0-9]{64}',fixture['catalog_sha256'])
            or not all(re.fullmatch('[A-Za-z0-9_-]{1,128}',fixture[k]) for k in ('reply_to','request_key'))
            or fixture['chat_jid'] not in profile.get('send_recipients',[])
            or not profile.get('notice_edit_key')):
        raise ValueError('Invalid notice fixture')
    manifest = json.loads(raw)
    if ('reaction_fixture' in profile or 'reaction_reads' in profile) and manifest['catalog_sha256']!=fixture['catalog_sha256']:
        raise ValueError('Conflicting catalog reviews')
    send = [g for g in manifest['grants'] if g['tool']=='send_message']
    if (len(send)!=1 or send[0].get('argument_scope')!='constrained'
            or fixture['chat_jid'] not in send[0].get('arguments',{}).get('recipient',[])
            or any(g['tool']=='edit_transfer_notice' for g in manifest['grants'])):
        raise ValueError('Notice fixture requires an existing exact send grant')
    def stamp(text):
        value = datetime.fromisoformat(text.replace('Z','+00:00'))
        if value.utcoffset() is None:
            raise ValueError('Expected timezone-aware notice window')
        return value
    start,end = stamp(fixture['starts_at']),stamp(fixture['expires_at'])
    if not (stamp(send[0]['starts_at'])<=start<end<=stamp(send[0]['expires_at'])
            and end-start<=timedelta(hours=1)):
        raise ValueError('Notice test exceeds authorized window')
    manifest['grants'].append(dict(tool='edit_transfer_notice',argument_scope='constrained',
                                   starts_at=fixture['starts_at'],expires_at=fixture['expires_at'],
                                   arguments=dict(chat_jid=[fixture['chat_jid']],reply_to=[fixture['reply_to']])))
    manifest['catalog_sha256']=fixture['catalog_sha256']
    return json.dumps(manifest,separators=(',',':'))


def packaged_policy(profile, ref, revision_pair):
    """Rebind a reviewed build pair in the generated worker file only."""
    raw = native_policy(profile)
    if not revision_pair:
        return raw
    previous, separator, replacement = revision_pair.partition(':')
    predecessors = previous.split(',')
    if not separator or not all(re.fullmatch('[a-f0-9]{40}', item) for item in (*predecessors, replacement)):
        raise ValueError('Invalid packaged revision pair')
    manifest = json.loads(raw)
    previous = manifest.get('backend_revision')
    if previous not in predecessors:
        return raw  # An unrelated revision still fails the native worker's own check.
    import hashlib
    from policy_restore import rebind_policy
    data = raw.encode()
    return rebind_policy(data, ref, hashlib.sha256(data).hexdigest(), previous, replacement,
                         manifest['catalog_sha256']).decode()


def provision(profiles, root, ref, uid, env):
    env['WHATSAPP_MCP_READ_ONLY'] = 'true'
    env['WHATSAPP_MCP_ALLOW_RECIPIENTS'] = ''
    profile = profiles.get(ref)
    if profile is None:
        env['HA_DOT_CLOUD_ENABLED'] = 'false'
        return
    # Provided by the pinned native account image; it atomically writes the
    # protected files. The native worker validates the manifest at startup.
    from cloud_provision import configure_cloud
    root = Path(root)
    root.mkdir(mode=0o711, exist_ok=True)
    root.chmod(0o711)
    slot = root / ref
    slot.mkdir(mode=0o710, exist_ok=True)
    os.chown(slot, 0, uid)
    slot.chmod(0o710)
    options = {'cloud_endpoint_enabled': True, 'cloud_endpoint_token': profile['token'],
               'cloud_endpoint_policy': packaged_policy(profile, ref, os.environ.get('WA_PACKAGED_REVISION_PAIR'))}
    if not configure_cloud(options, slot, ref, env['WHATSAPP_MCP_TOKEN'], uid, uid, env):
        raise OSError('Unable to provision account policy')
    for flag in ('cloud_read_identity', 'cloud_write_preflight'):
        env['HA_DOT_' + flag.upper()] = 'true' if profile.get(flag) is True else 'false'
    if profile.get('invocation_reactions') is True:
        env['HA_DOT_INVOCATION_REACTIONS'] = 'true'
    if 'notice_edit_key' in profile:
        env['HA_DOT_NOTICE_EDIT_KEY'] = profile['notice_edit_key']
    if 'self_attachment_fixture' in profile:
        env['HA_DOT_SELF_FIXTURE_JID'] = profile['self_attachment_fixture']['chat_jid']
    chats = profile.get('reaction_chats', [])
    env['HA_DOT_REACTION_CHATS'] = ','.join(chats)
    env['HA_DOT_REACTION_READ'] = 'true' if chats else 'false'
    fixture = profile.get('reaction_fixture')
    for field in ('message_id', 'starts_at', 'expires_at'):
        key = 'HA_DOT_REACTION_FIXTURE_' + field.upper()
        if fixture:
            env[key] = fixture[field]
        else:
            env.pop(key, None)
    recipients = profile.get('send_recipients', [])
    if recipients:
        env['WHATSAPP_MCP_ALLOW_RECIPIENTS'] = ','.join(recipients)
        env['WHATSAPP_MCP_READ_ONLY'] = 'false'
