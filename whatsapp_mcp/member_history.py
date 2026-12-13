"""Approved, current group history. The member supplies no storage or chat selector."""
from contextlib import closing
from datetime import datetime, timezone
import sqlite3

from context_repository import awaiting_activation
from context_service import MAX_OFFSET, MAX_QUERY_CHARS, read_rows, sensitive
from member_roster import GROUP

LEVELS = ('off','record-only','recent','group')
PREFIX = '@history:'


def access(policy):
    def level(rules, fallback):
        flags = [r[len(PREFIX):] for r in rules if r.startswith(PREFIX)]
        if not flags:
            return fallback
        return LEVELS.index(flags[0]) if len(flags)==1 and flags[0] in LEVELS else 0
    return LEVELS[min(level(policy['default_rules'],len(LEVELS)-1),level(policy['member_rules'],0))]


def restricts_window(policy):
    rules = policy['default_rules'] + policy['member_rules']
    return any(r.startswith(PREFIX) for r in rules) and access(policy) in ('off','record-only')


def service_for(responder):
    sync = getattr(responder.accounts,'context_sync',None)
    service = getattr(sync,'service',None)
    if (responder.bot=='grok' and getattr(service,'managed_return',False)
            and responder.catalog is service.catalog):
        return service
    return None


def binding(responder,db,event,policy):
    service = service_for(responder)
    if not service or awaiting_activation(db) or access(policy)=='off':
        raise ValueError('Group history unavailable')
    ref,chat = policy['account_ref'],policy['chat_id']
    generation = service.generations.get(ref)
    row = db.execute('SELECT generation,chat,message FROM member_invocations WHERE ref=?',(event,)).fetchone()
    if (not generation or not row or row[:2]!=(generation,chat) or not GROUP.fullmatch(chat)
            or service.catalog.local_generations.get(ref)!=generation):
        raise ValueError('Invalid group history scope')
    path = service.selected(db,responder.bot,ref,chat)
    return service,ref,chat,row[2],path


def capture(responder,db,event,policy,text,receipt=None):
    if not service_for(responder) or access(policy)=='off':
        return 'off'
    try:
        if receipt and responder.lookup(db,event,sent=True)!=policy:
            return 'off'
        service,ref,chat,mid,_ = binding(responder,db,event,policy)
        name = policy.get('requester_name')
        sender = name[:128] if not receipt and name and not sensitive(name,()) else None
        service.write_turn(db,responder.bot,ref,chat,mid,event,text,receipt,
                           datetime.now(timezone.utc),sender,'member')
        return access(policy)
    except (ValueError,OSError,sqlite3.Error):
        # A receipt must survive an unavailable history store.
        return 'off'


def recall(responder,args):
    import member_contract as contract
    event,token = args.get('event_ref'),args.get('policy_token')
    mode = args['history']
    allowed = {'event_ref','policy_token','history'}
    search = None
    if mode=='search':
        allowed.update(('query','offset'))
        query,offset = args.get('query',''),args.get('offset',0)
        if (not isinstance(query,str) or ('query' in args and not query) or len(query)>MAX_QUERY_CHARS or type(offset)!=int
                or not 0<=offset<=MAX_OFFSET):
            raise ValueError('Invalid history query')
        search = query,offset
    if (mode not in ('recent','search') or set(args)-allowed or not contract.valid_event_ref(event)
            or not service_for(responder)):
        raise ValueError('Invalid history request')

    def authorize(db):
        policy,_ = responder.require_current_read(db,event,token)
        if access(policy)!='group' and not (mode=='recent' and access(policy)=='recent'):
            raise ValueError('Group history unavailable')
        responder.verify_chat_read(db,event)
        return binding(responder,db,event,policy)

    with closing(responder.accounts.connect()) as db:
        original = authorize(db)
        service,ref,chat,_,path = original
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('PRAGMA trusted_schema=OFF')
            reader.execute('BEGIN')
            result = read_rows(reader,ref,chat,event,service.invocation_names(db,ref),
                               full=True,search=search,caller_kind='member',group_history=True)
        if authorize(db)!=original:
            raise ValueError('Group selection changed')
        responder._policy_proof(db,event,token)
        return result
