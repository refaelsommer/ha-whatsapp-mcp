"""Consume trusted live owner and member removals on the account's private socket."""
from contextlib import closing
from datetime import datetime, timezone
import re
import time

from accounts import account_is_current
from invocation_identity import invocation_action_key
from invocation_queue import cancel_before_dispatch, was_emptied
from invocation_timing import INVOCATION_WINDOW_SECONDS
from member_admission import current_grant

_REMOVAL = re.compile(rb'CANCEL([12]) ([0-9T:.Z-]{20,30}) ([A-Za-z0-9_-]{1,128}) '
                      rb'([0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|lid|g\.us))(?: ([0-9]+@(?:lid|s\.whatsapp\.net)))?')


def _instant(stamp):
    # SQLite julianday rounds to milliseconds. Preserve the sender's full ordering.
    match = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z', stamp)
    if not match:
        raise ValueError('Invalid signal timestamp')
    seconds = int(datetime.fromisoformat(match[1]).replace(tzinfo=timezone.utc).timestamp())
    return seconds, int((match[2] or '').ljust(9, '0'))


def _cancel_member(db, ref, generation, chat, mid, actor, removed):
    # Retain the row for deduplication. The same transaction lock protects
    # MemberResponder.finish's final proof check and transition to dispatching.
    rows = db.execute("""SELECT ref,kind,source_time,state,receipt,grant_id,topic_revision,rule_revision
        FROM member_invocations WHERE generation=? AND chat=? AND message=? AND participant=?
        AND expires>unixepoch()""", (generation,chat,mid,actor)).fetchall()
    active = [row for row in rows if row[3] in ('pending','preparing')]
    if len(active) != 1:
        return
    event, kind, source, _, receipt, *grant = active[0]
    instant = _instant(source)
    if (kind not in ('new','edit','reaction') or receipt is not None or instant >= removed
            or any(row[0] != event and _instant(row[2]) >= instant for row in rows)
            or current_grant(db,ref,generation,chat,actor,instant[0]) != tuple(grant)):
        return
    db.execute("UPDATE member_invocations SET state='cancelled' WHERE ref=?", (event,))
    db.execute('DELETE FROM member_policy_reads WHERE event_ref=?', (event,))


def consume(accounts, ref, generation, data, queue_routes):
    match = _REMOVAL.fullmatch(data)
    if not match or (match[1] == b'2') != bool(match[5]):
        return
    stamp, mid, chat = (field.decode('ascii') for field in match.groups()[1:4])
    removed = _instant(stamp)
    now = int(time.time())
    if not 0 <= now - removed[0] <= INVOCATION_WINDOW_SECONDS:
        return
    target = (ref, generation, chat, mid)
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation):
            return
        if match[5]:
            _cancel_member(db, *target, match[5].decode('ascii'), removed)
            return  # Member events never touch owner wake or receipt state.
        # SOURCE2 is never an owner event. Never walk backwards past a newer
        # version, even when it has already completed or been cleared.
        sources = db.execute("""SELECT s.kind,s.source_time,e.ref,
            EXISTS(SELECT 1 FROM participant_sources p WHERE p.account=s.account AND p.generation=s.generation
                AND p.chat=s.chat AND p.message_id=s.message_id AND p.kind=s.kind AND p.source_time=s.source_time)
            FROM invocation_sources s LEFT JOIN invocation_event_refs e
            USING(account,generation,chat,message_id,kind,source_time)
            WHERE s.account=? AND s.generation=? AND s.chat=? AND s.message_id=?""", target).fetchall()
        ordered = sorted(((_instant(s[1]), s) for s in sources), key=lambda item: item[0], reverse=True)
        if (not ordered or removed <= ordered[0][0]
                or (len(ordered) > 1 and ordered[0][0] == ordered[1][0])):
            return
        candidate = None
        for instant, (kind, source, event_ref, member) in ordered:
            if member or not event_ref or kind not in ('new','edit','reaction'):
                return
            action = invocation_action_key(*target, (kind, source))
            if was_emptied(db, action):
                continue
            phase = db.execute('SELECT state FROM invocation_delivery WHERE action=?', (action,)).fetchone()
            if phase:
                if phase[0] in ('confirmed', 'cancelled'):
                    continue
                if phase[0] not in ('starting','preparing'):
                    return
            else:
                if now - instant[0] > INVOCATION_WINDOW_SECONDS:
                    continue
                if chat in queue_routes and not db.execute("""SELECT 1 FROM invocation_queue
                    WHERE account=? AND generation=? AND chat=? AND action=? AND event_ref=?""",
                    (ref, generation, chat, action, event_ref)).fetchone():
                    continue
            if candidate or instant != ordered[0][0]:
                return
            candidate = action, event_ref
        if candidate and cancel_before_dispatch(db, candidate[0], now + INVOCATION_WINDOW_SECONDS):
            return chat, mid, candidate[1]
