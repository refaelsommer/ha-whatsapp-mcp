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
