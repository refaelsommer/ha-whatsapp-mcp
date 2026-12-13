"""Administrator ingress only. Inspect managed SELF storage without exporting content."""
from contextlib import closing
import sqlite3
from urllib.parse import parse_qs

from assignments import default_responder
from context_repository import awaiting_activation, busy

MAX_SECONDS = 3600
MAX_ROWS = 120


def selection(accounts,db,ref,*,write=False):
    service = getattr(getattr(accounts,'context_sync',None),'service',None)
    owners = getattr(getattr(service,'scopes',None),'owners',{})
    if ref not in owners:
        raise ValueError('No linked SELF')
    chat = owners[ref]

    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    if awaiting_activation(db) or busy(db):
        raise ValueError('Selection pending')
    bot = default_responder(db)
    return chat,bot,service.selected(db,bot,ref,chat)


def self_audit(accounts, query):
    params = parse_qs(query, strict_parsing=True, keep_blank_values=True, max_num_fields=3)
    if set(params) != {'account','start','end'}:
        raise ValueError('Invalid audit window')
    ref = params['account'][0]
    start, end = (int(params[key][0]) for key in ('start','end'))
    if not 0 <= start < end <= 253402300799 or end-start > MAX_SECONDS:
        raise ValueError('Invalid audit window')
    with closing(accounts.connect()) as db:
        chat,bot,path = selection(accounts,db,ref)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
        reader.execute('PRAGMA trusted_schema=OFF')
        rows = reader.execute("""SELECT CAST(ts_epoch AS INTEGER),role,source_bot,status,truncated
            FROM turns WHERE account=? AND chat_id=? AND caller_kind='owner'
            AND ts_epoch>=? AND ts_epoch<? ORDER BY ts_epoch,id LIMIT ?""",
            (ref,chat,start,end,MAX_ROWS+1)).fetchall()
    with closing(accounts.connect()) as db:
        if selection(accounts,db,ref)!=(chat,bot,path):
            raise ValueError('Selection changed')
    result = []
    for ts,role,source,status,truncated in rows[:MAX_ROWS]:
        if role not in ('user','assistant') or source not in ('dot','grok') or status not in ('ok','deleted','redacted','missing_text'):
            raise ValueError('Unexpected metadata')
        result.append(dict(epoch=ts,role=role,source_bot=source,status=status,truncated=bool(truncated)))
    return dict(active=bot,rows=result,more=len(rows)>MAX_ROWS)
