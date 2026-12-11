"""Compile account-local identity and archive read grants from a reviewed message scope."""
from datetime import datetime
import re


MAX_ARCHIVE_TARGETS = 256
MAX_HISTORY_WAIT_SECONDS = 30
MAX_SEARCH_CHARS = 256


def aware_timestamp(value):
    if not isinstance(value, str):
        raise ValueError('Expected a timestamp string')
    stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if stamp.utcoffset() is None:
        raise ValueError('Expected a timezone-aware timestamp')
    return stamp


def archive_source(grants, error):
    if not isinstance(grants, list) or not all(isinstance(grant, dict) and 'tool' in grant for grant in grants):
        raise ValueError(error)
    matches = [grant for grant in grants if grant['tool'] == 'list_messages']
    if len(matches) != 1 or matches[0].get('argument_scope') != 'constrained':
        raise ValueError(error)
    source = matches[0]
    scope = source.get('arguments')
    if not isinstance(scope, dict) or scope.keys() != {'chat_jid', 'limit'}:
        raise ValueError(error)
    chats, limits = scope['chat_jid'], scope['limit']
    if not isinstance(chats, list) or not chats or not all(isinstance(chat, str) and chat for chat in chats):
        raise ValueError(error)
    if not isinstance(limits, list) or not limits or not all(type(limit) is int and limit > 0 for limit in limits):
        raise ValueError(error)
    return source


def add_identity_reads(manifest, selections):
    supported = {'contact_info', 'get_profile_picture', 'check_number', 'resolve_chat_reference'}
    if not isinstance(selections, dict) or not selections or selections.keys() - supported:
        raise ValueError('Expected explicit identity read operations')
    source = archive_source(manifest['grants'], 'Identity reads require a bounded archive source')
    for tool, jids in selections.items():
        if (not isinstance(jids, list) or not 1 <= len(jids) <= MAX_ARCHIVE_TARGETS
                or not all(isinstance(jid, str) and jid in source['arguments']['chat_jid'] for jid in jids)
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
        manifest['grants'].append(dict(source, tool=tool, arguments=arguments))


def add_archive_queries(manifest, requests):
    if not isinstance(requests, dict) or not requests or requests.keys() - {'search_messages', 'recent_messages', 'fetch_older_messages'}:
        raise ValueError('Expected explicit archive query grants')
    source = archive_source(manifest['grants'], 'Archive queries require a bounded archive source')
    scope = source['arguments']
    for tool, arguments in requests.items():
        fields = {
            'search_messages': {'chat_jid', 'limit', 'query'},
            'recent_messages': {'chat_jid', 'limit', 'since', 'until', 'include_from_me'},
            'fetch_older_messages': {'chat_jid', 'count', 'wait_seconds'},
        }[tool]
        if not isinstance(arguments, dict) or set(arguments) != fields or any(
                not isinstance(values, list) or not 1 <= len(values) <= MAX_ARCHIVE_TARGETS for values in arguments.values()):
            raise ValueError('Expected exact archive query arguments')
        if (not all(isinstance(jid, str) and jid in scope['chat_jid'] for jid in arguments['chat_jid'])
                or not all(type(n) is int and n > 0 and n in scope['limit'] for n in arguments['count' if tool == 'fetch_older_messages' else 'limit'])
                or any(g['tool'] == tool for g in manifest['grants'])):
            raise ValueError('Archive query exceeds account scope')
        if tool == 'fetch_older_messages':
            if not all(type(n) is int and 1 <= n <= MAX_HISTORY_WAIT_SECONDS for n in arguments['wait_seconds']):
                raise ValueError('Expected a bounded history wait')
        elif tool == 'search_messages':
            if not all(isinstance(q, str) and q.strip() and len(q) <= MAX_SEARCH_CHARS for q in arguments['query']):
                raise ValueError('Expected nonempty search terms')
        else:
            if any(type(value) is not bool for value in arguments['include_from_me']):
                raise ValueError('Expected explicit sender scope')
            if len(arguments['since']) != 1 or len(arguments['until']) != 1:
                raise ValueError('Expected one exact archive window')
            stamps = [aware_timestamp(arguments[k][0]) for k in ('since', 'until')]
            if stamps[0] >= stamps[1]:
                raise ValueError('Invalid archive time window')
        manifest['grants'].append(dict(source, tool=tool, arguments=arguments))
