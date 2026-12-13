"""Durable invocation action keys and lookup under the original executor fence."""
import json

from automation_state import digest


# Only HA creates hashed sub-action keys inside private per-chat lanes.
# A fresh parent reply can proceed; child reservations still use the full journal barrier.
LANE_CHILD_ACTION = """length(a.action)=68
    AND substr(a.action,1,4)='sub.' AND substr(a.action,5) NOT GLOB '*[^0-9a-f]*'"""
UNCERTAIN_LANE_CHILD = "a.state='uncertain' AND " + LANE_CHILD_ACTION


# A journal action is unique within its automation. A queue entry can own a
# record in the original responder journal or its exact per-chat successor.
QUEUE_ACTION_MATCH = """a.action=q.action AND a.key IN (q.responder,
    (SELECT l.lane FROM invocation_lanes l WHERE l.responder=q.responder
     AND l.account=q.account AND l.generation=q.generation AND l.chat=q.chat))"""


def invocation_action_key(ref, generation, chat, source_id, event=None):
    identity = [ref,generation,chat,source_id]
    if event and event[0] in ('edit','reaction'):
        identity.extend(event)
    return 'invoke.' + digest(json.dumps(identity, separators=(',', ':')))


def fenced_action(db, ref, generation, chat, source_id, token, epoch):
    base = invocation_action_key(ref,generation,chat,source_id)
    row = db.execute('SELECT action FROM invocation_edit_fences WHERE source=? AND owner=? AND epoch=?',
                     (base,digest(token),epoch)).fetchone()
    return row[0] if row else base


def requester_identity(account, generation, chat, kind, subject, name, event_ref):
    # The account generation separates relinks; the member grant separates reapprovals.
    scope = json.dumps([account, generation, chat, kind, subject], separators=(',', ':'))
    return dict(account_ref=account, chat_id=chat, caller_kind=kind,
                requester_id=digest(scope),
                requester_name=name or None, event_ref=event_ref)


def require_active_owner(db, ref, generation, responder, args):
    """Check the current owner reservation on the exact responder or its same-chat lane."""
    chat, mid = args['chat_jid'], args['message_id']
    token, epoch = args['executor_token'], args['epoch']
    action = fenced_action(db,ref,generation,chat,mid,token,epoch)
    active = db.execute("""
        SELECT 1 FROM invocation_delivery d JOIN automation_runtime r ON r.key=d.automation
        JOIN accounts s ON s.ref=? AND s.request_key=?
        WHERE d.action=? AND (d.automation=? OR d.automation IN (SELECT lane FROM invocation_lanes
            WHERE responder=? AND account=? AND generation=? AND chat=?)) AND d.state='preparing'
        AND d.epoch=? AND r.epoch=d.epoch AND r.expires>unixepoch()
        AND r.owner=? AND s.ref NOT IN (SELECT ref FROM deleting)
    """, (ref,generation,action,responder,responder,ref,generation,chat,epoch,digest(token))).fetchone()
    participant = db.execute('SELECT 1 FROM participant_sources WHERE '
        'account=? AND generation=? AND chat=? AND message_id=?',(ref,generation,chat,mid)).fetchone()
    if not active or participant:
        raise ValueError('Active requesting account required')
    return action
