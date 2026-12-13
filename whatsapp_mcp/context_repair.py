"""Admin-only repair for explicitly reviewed legacy SELF false positives."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

import archive_client
from context_audit import MAX_SECONDS, selection
from context_merge import TEXT_LIMIT
from context_service import digest

MAX_REPAIR = 20


def candidates(db, ref, chat, plan):
    result = []
    for epoch, role, bot in plan:
        rows = db.execute("""SELECT event_ref,message_id,reply_to_event_ref,status,text IS NULL,
                redaction_reason IS NULL,ts_epoch FROM turns
            WHERE account=? AND chat_id=? AND caller_kind='owner' AND source_bot=? AND role=?
            AND ts_epoch>=? AND ts_epoch<? LIMIT 2""",(ref,chat,bot,role,epoch,epoch+1)).fetchall()
        if len(rows)!=1:
            continue
        event,mid,parent,status,empty,unmarked,stamp = rows[0]
        if status!='redacted' or not empty or not unmarked or not mid:
            continue
        if role=='assistant' and (not parent or event!=digest(f'reply:{bot}:{parent}:0')[:32]):
            continue
        if db.execute('SELECT count(*) FROM turns WHERE account=? AND chat_id=? AND message_id=?',
                      (ref,chat,mid)).fetchone()[0]!=1:
            continue
        # Reaction targets use the archive timestamp at whole-second precision.
        # Unlike a later invocation observation, require that second exactly.
        result.append((event,mid,epoch,stamp==epoch))
    return result


def repair(accounts,storage,ref,manifest):
    plan = json.loads(manifest)
    if (not isinstance(plan,list) or not 1<=len(plan)<=MAX_REPAIR or
        any(not isinstance(r,list) or len(r)!=3 or type(r[0])!=int or not 0<r[0]<253402300799
            or r[1] not in ('user','assistant') or r[2] not in ('dot','grok') for r in plan)):
        raise ValueError('Invalid repair')
    times = {r[0] for r in plan}
    if len(times)!=len(plan) or max(times)-min(times)>=MAX_SECONDS:
        raise ValueError('Ambiguous window')
    with closing(accounts.connect()) as registry:
        chat,bot,path = selection(accounts,registry,ref)
    if archive_client.paired_identity(storage,ref)!=chat:
        raise ValueError('Identity changed')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN')
        original = candidates(db,ref,chat,plan)
    if not original:
        return dict(restored=0,skipped=len(plan))
    texts = archive_client.query(storage,ref,dict(operation='self_repair',jid=chat,
                                items=[[mid,ts,exact] for _,mid,ts,exact in original]))
    if not isinstance(texts,list) or len(texts)!=len(original):
        raise ValueError('Incomplete archive result')
    count = 0
    now = datetime.now(timezone.utc).isoformat()
    with closing(accounts.connect()) as registry, registry:
        if selection(accounts,registry,ref,write=True)!=(chat,bot,path):
            raise ValueError('Selection changed')
        with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if candidates(db,ref,chat,plan)!=original:
                raise ValueError('Rows changed')
            for (event,mid,_,_),text in zip(original,texts):
                if not isinstance(text,str) or not text.strip():
                    continue
                changed = db.execute("""UPDATE turns SET text=?,status='ok',truncated=?,updated_at_utc=?
                    WHERE account=? AND chat_id=? AND event_ref=? AND message_id=?
                    AND status='redacted' AND text IS NULL AND redaction_reason IS NULL""",
                    (text[:TEXT_LIMIT],int(len(text)>TEXT_LIMIT),now,ref,chat,event,mid))
                if changed.rowcount!=1:
                    raise ValueError('Row changed')
                count += 1
            if count:
                db.execute('UPDATE chats SET revision=revision+1,updated_at_utc=? WHERE account=? AND chat_id=?',
                           (now,ref,chat))
                # Imported null-text rows already have FTS docsize entries. Reconcile
                # the derived index before checking it against the content table.
                db.execute("INSERT INTO turns_fts(turns_fts) VALUES('rebuild')")
                db.execute("INSERT INTO turns_fts(turns_fts,rank) VALUES('integrity-check',1)")
    return dict(restored=count,skipped=len(plan)-count)
