"""Durable invocation action keys and lookup under the original executor fence."""
import json

from automation_state import digest


# Only HA creates hashed sub-action keys inside private per-chat lanes.
# A fresh parent reply can proceed; child reservations still use the full journal barrier.
LANE_CHILD_ACTION = """length(a.action)=68
    AND substr(a.action,1,4)='sub.' AND substr(a.action,5) NOT GLOB '*[^0-9a-f]*'"""
UNCERTAIN_LANE_CHILD = "a.state='uncertain' AND " + LANE_CHILD_ACTION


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
