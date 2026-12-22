"""Read-only continuation metadata for a freshly accepted direct owner FIFO turn."""
from contextlib import closing
import json
import re
import sqlite3

from context_service import Reader
from invocation_identity import invocation_action_key, require_active_owner
from invocation_timing import INVOCATION_WINDOW_SECONDS
from responder_context import caller


def _previous(db, generation, responder, fence, event):
    ref, chat = fence['account_ref'], fence['chat_jid']
    current = require_active_owner(db, ref, generation, responder, fence)
    # Event refs survive FIFO pruning. Select by publisher insertion order before
    # checking delivery: filtering first would jump over a cancelled or uncertain turn.
    rows = db.execute("""SELECT ref,message_id,kind,source_time,unixepoch(source_time),
            observed,unixepoch() FROM invocation_event_refs
        WHERE account=? AND generation=? AND chat=? AND rowid<=(
            SELECT rowid FROM invocation_event_refs WHERE ref=?)
        ORDER BY rowid DESC LIMIT 2""", (ref,generation,chat,event)).fetchall()
    if len(rows) != 2:
        return None
    now, prior = rows
    if (now[:3] != (event, fence['message_id'], 'new') or prior[2] not in ('new','edit')
            or prior[1] == now[1] or prior[4] > now[4]
            or any(not 0 <= row[6] - ts <= INVOCATION_WINDOW_SECONDS
                   for row in rows for ts in row[4:6])):
        return None
    parent = invocation_action_key(ref,generation,chat,prior[1],prior[2:4])
    receipt = db.execute("""SELECT d.receipt,a.evidence FROM invocation_delivery d
        JOIN invocation_delivery c ON c.action=?
        AND (c.automation=d.automation OR (d.automation=? AND c.automation IN
             (SELECT lane FROM invocation_lanes WHERE responder=? AND account=? AND generation=? AND chat=?)))
        JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
        WHERE d.action=? AND d.state='confirmed' AND a.state='complete'
        AND NOT EXISTS(SELECT 1 FROM participant_sources WHERE account=?
            AND generation=? AND chat=? AND message_id=?)""",
        (current,responder,responder,ref,generation,chat,parent,ref,generation,chat,prior[1])).fetchone()
    if receipt and receipt[0] and json.loads(receipt[1]) == {'receipt': receipt[0]}:
        return prior[0], prior[1], receipt[0]


def _link(accounts, history, generation, responder, value, token):
    bot = caller.get()
    ref, chat, event = value['account_ref'], value['chat_jid'], value['event_ref']
    if (not history or not history.owner_reader(bot) or history.generations.get(ref) != generation
            or history.accounts is not accounts or not event):
        return None
    fence = dict(account_ref=ref, chat_jid=chat, message_id=value['message_id'],
                 epoch=value['epoch'], executor_token=token)
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        previous = _previous(db,generation,responder,fence,event)
    if not previous:
        return None
    # Reuse the managed reader's scope, live permission and activation checks.
    # Never source the previous instruction from the archive or a caller hint.
    recall = Reader(history,bot).recall(fence,expected_event=event,search=('',0))
    first = next((t for t in recall['turns'] if t['role']=='user'), None)
    if not first or first['state'] != 'ok':
        return None
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        if previous != _previous(db,generation,responder,fence,event):
            return None
        path = history.selected(db,bot,ref,chat)
        if path.name != recall['switch_id']:
            return None
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as reader:
            reader.execute('PRAGMA trusted_schema=OFF')
            # Match the exact retained user event and its confirmed assistant receipt.
            row = reader.execute("""SELECT u.text FROM turns u JOIN turns r
                ON r.account=u.account AND r.chat_id=u.chat_id AND r.reply_to_event_ref=u.event_ref
                WHERE u.account=? AND u.chat_id=? AND u.event_ref=? AND u.message_id=?
                AND r.message_id=? AND u.role='user' AND r.role='assistant'
                AND u.caller_kind='owner' AND r.caller_kind='owner'
                AND u.status='ok' AND u.truncated=0 AND r.status='ok'""",
                (ref,chat,*previous)).fetchone()
    if row and row[0] and row[0] == first['text']:
        return dict(previous_event_ref=previous[0],previous_source_text=row[0])


def parse(text, names):
    from trigger_requests import command
    match = re.fullmatch(r'(?:הסט|steer)\s+(.+)', command(text,names), re.I | re.S | re.ASCII)
    return (match[1].strip() or None) if match else None


def attach_steer(accounts, history, names, generation, responder, value, *, token=None):
    """Decorate an accepted start only. Never replace its source or lose its lease."""
    text = value.get('source_text')
    if (value.get('state') != 'preparing' or value.get('caller_kind') != 'owner'
            or value.get('trigger_kind') != 'new' or not isinstance(text,str)
            or value.get('source_media_type') or value.get('owner_reply_scope')):
        return
    instruction = parse(text, names)
    if not instruction:
        return
    steer = value['steer'] = dict(state='no_context',instruction=instruction)
    try:
        previous = _link(accounts,history,generation,responder,value,token or value['executor_token'])
        if previous:
            steer.update(state='linked',**previous)
    except Exception:
        # Reservation already succeeded. A missing context must not cause another start.
        return
