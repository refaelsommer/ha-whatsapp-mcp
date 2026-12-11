"""Durable invocation action keys and lookup under the original executor fence."""
import json

from automation_state import digest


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
