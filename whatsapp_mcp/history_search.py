"""Direct standing-grant search. Bind every continuation to filters, account and current scope."""
import message_options
import base64
from copy import deepcopy
import hashlib
import hmac
import json
import subprocess
import sqlite3

from active_chats import STAMP, _seconds
from chat_payloads import result
from search_scope import resolve_scope
from tool_failures import failure
from search_sql import MAX_SQL_CHARS, parse_sql, search_fold

NAME = 'search_history'
PAGE = 50
MAX_CHATS = 100
MAX_QUERY = 512
MAX_TERMS = 16
MAX_CURSOR = 1024
IDENTIFIER = dict(type='string',minLength=1,maxLength=128)
FIELDS = dict(**message_options.FIELDS, chats=dict(type='array',minItems=1,maxItems=MAX_CHATS,items=IDENTIFIER),
              thread_id=IDENTIFIER, reply_to=IDENTIFIER,
              query=dict(type='string',minLength=1,maxLength=MAX_QUERY),
              mode=dict(type='string',enum=['contains','all','words']),
              exclude=dict(type='array',maxItems=MAX_TERMS,items=IDENTIFIER),
              sql=dict(type='string',minLength=1,maxLength=MAX_SQL_CHARS),
              since=STAMP,until=STAMP,sender_jid=IDENTIFIER,media_type=dict(type='string',maxLength=32),
              from_me=dict(type='boolean'),limit=dict(type='integer',minimum=1,maximum=PAGE),
              cursor=dict(type='string',minLength=1,maxLength=MAX_CURSOR))


def schema():
    return dict(name=NAME, annotations={'readOnlyHint':True}, description=(
        "Search all retained visible messages before pagination. Direct standing Read/Write only. "
        "chats: exact JIDs or resolved CHAT_ aliases; omit only for all authorized chats. "
        "query defaults to Hebrew niqqud-insensitive substring; all requires every substring, words uses FTS tokens. "
        "Or sql: SELECT * FROM messages WHERE text LIKE '%שלום%' ORDER BY timestamp DESC. "
        "Columns chat_jid,sender_jid,day (UTC),timestamp (Unix),id,reply_to,text,media_type,from_me. "
        "reply_to is the same-chat quoted ID or empty. Use reply_to or SQL WHERE reply_to = 'ID' for direct replies. "
        "thread_id with exactly one chat returns the connected visible thread from any message ID, including parents and sibling branches. "
        "COUNT(*) or key,COUNT(*) GROUP BY chat_jid, sender_jid or day. No joins or writes. "
        "since inclusive, until exclusive (Unix or RFC3339). Read rows and repeat same filters with next_cursor. "
        "Text previews may truncate. Archive coverage only."),
        inputSchema=dict(type='object',properties=deepcopy(FIELDS),additionalProperties=False,required=[]))


def _string(value, maximum):
    return isinstance(value,str) and 0 < len(value) <= maximum and '\0' not in value and value.isprintable()


def filters(args):
    if not isinstance(args,dict) or set(args)-FIELDS.keys():
        raise ValueError('Use only documented search_history fields.')
    options = message_options.requested(args)
    selected = dict(args)
    for flag in message_options.FIELDS:
        if not selected.get(flag):
            selected.pop(flag,None)
    limit = selected.pop('limit',20)
    cursor = selected.pop('cursor',None)
    if type(limit) is not int or not 1 <= limit <= PAGE:
        raise ValueError(f'Choose a page size from 1 through {PAGE}.')
    for key, maximum in [('chats',MAX_CHATS),('exclude',MAX_TERMS)]:
        if key in args and (not isinstance(args[key],list) or len(args[key])>maximum
                            or any(not _string(v,128) for v in args[key])):
            raise ValueError(f'Use a list of at most {maximum} short strings for {key}.')
    if any(not search_fold(v).strip() for v in args.get('exclude',[])):
        raise ValueError('Exclude only nonempty terms.')
    for key in ('reply_to', 'thread_id'):
        if key in args and (not _string(args[key],128) or not args[key].strip()):
            raise ValueError('Provide a nonempty message ID for '+key+'.')
    if 'thread_id' in args and len(args.get('chats', [])) != 1:
        raise ValueError('For thread_id select exactly one approved chat in chats.')
    if 'sql' in args:
        columns = parse_sql(args['sql'])['columns']
        if options and columns != ['*'] and not {'chat_jid','id'} <= set(columns):
            raise ValueError('For receipts or poll results select * or include chat_jid and id on individual messages.')
        if 'query' in args:
            raise ValueError('Choose sql or query. Use AND in SQL to combine conditions.')
    if 'query' in args:
        query = args['query']
        if (not isinstance(query,str) or not 1 <= len(query) <= MAX_QUERY or '\0' in query
                or not search_fold(query).strip() or any(0xd800<=ord(c)<=0xdfff for c in query)):
            raise ValueError('Provide 1–512 searchable characters.')
        if args.get('mode','contains') not in ('contains','all','words'):
            raise ValueError('Use contains, all or words.')
        if args.get('mode') in ('all','words') and (len(query.split())>MAX_TERMS or
                any(not any(c.isalnum() for c in word) for word in query.split())):
            raise ValueError('Use up to 16 terms with letters or digits, or choose contains.')
    elif 'mode' in args:
        raise ValueError('Specify query when choosing a search mode.')
    if not (set(selected)-{'exclude'}-message_options.FIELDS.keys()) and not selected.get('exclude'):
        raise ValueError('Provide a query, a SELECT, or a chat or message filter.')
    if 'from_me' in args and type(args['from_me']) is not bool:
        raise ValueError('Use true or false for from_me.')
    if 'sender_jid' in args and not _string(args['sender_jid'],128):
        raise ValueError('Use a verified sender JID.')
    if 'media_type' in args and args['media_type'] != '' and not _string(args['media_type'],32):
        raise ValueError('Use an archived media type or an empty string for text.')
    for key in ('since','until'):
        if key in args:
            try:
                selected[key] = _seconds(args[key])
                if not 0 <= selected[key] <= 253402300799:
                    raise ValueError
            except ValueError:
                raise ValueError('Use Unix seconds or RFC3339 with timezone for '+key+'.') from None
    if selected.get('since',0)>=selected.get('until',253402300800):
        raise ValueError('Use since earlier than until.')
    if 'cursor' in args and (not _string(cursor,MAX_CURSOR) or not cursor.isascii()):
        raise ValueError('Use the exact next_cursor from this search.')
    return selected, limit, cursor


def run(accounts, workers, ref, generation, token, chat_alias, archive, args):
    def worker():
        with workers.account_locks[ref]:
            current = workers.running.get(ref)
            if current is None or current.process.poll() is not None:
                raise RuntimeError
            return current

    try:
        selected, limit, cursor = filters(args)
    except ValueError as exc:
        return failure('INVALID_ARGUMENT', str(exc))
    try:
        def authorize():
            return resolve_scope(accounts,ref,generation,selected.get('chats'),chat_alias,archive=archive,
                                 operations=message_options.requested(selected))
        scope = authorize()
        original = worker()
        binding = json.dumps([NAME,ref,generation,selected,scope],sort_keys=True).encode()
        def sign(encoded):
            return hmac.new(token.encode(),binding+b'\0'+encoded.encode(),hashlib.sha256).hexdigest()
        position = None
        if cursor:
            encoded, _, signature = cursor.partition('.')
            if not hmac.compare_digest(sign(encoded),signature):
                return failure('INVALID_ARGUMENT','Cursor or permissions changed. Restart this search with the same approved scope.')
            position = json.loads(base64.urlsafe_b64decode(encoded))
        page = archive(dict(operation=NAME,filters=selected,scope=scope,limit=limit,position=position))
        if worker() is not original or authorize() != scope:
            raise PermissionError
        if page.get('error_code'):
            return failure('SEARCH_UNAVAILABLE', 'The archive or index could not complete this search. Check worker health or choose contains mode. Coverage unknown.')
        next_cursor = None
        if page['position'] is not None:
            encoded = base64.urlsafe_b64encode(json.dumps(page['position']).encode()).decode()
            next_cursor = encoded+'.'+sign(encoded)
        return result(dict(rows=page['rows'],next_cursor=next_cursor,coverage='observed_archive'))
    except PermissionError:
        return failure('READ_NOT_GRANTED','Current standing Read or Write is required on every selected chat. Check the account and approved scope.')
    except (RuntimeError, subprocess.SubprocessError, OSError, sqlite3.Error, json.JSONDecodeError):
        return failure('SEARCH_UNAVAILABLE','The account reader changed, timed out or could not complete the search. Coverage is unknown. Check the worker or narrow the request.')
    except ValueError:
        return failure('INVALID_ARGUMENT','Use a nonempty list of exact chat IDs or resolved CHAT_ aliases.')
