"""Publish per-account reaction observation scope for the native WhatsApp worker."""
from contextlib import closing
import time

from chat_permissions import account_role
from worker_snapshots import publish_worker_snapshot

OBSERVATION_TTL_SECONDS = 90
OBSERVATION_REFRESH_MARGIN_SECONDS = 30


def observation_scope(accounts, ref):
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        current = db.execute("SELECT request_key FROM accounts WHERE ref=? AND ref NOT IN (SELECT ref FROM deleting)",
                             (ref,)).fetchone()
        if current is None:
            return False, {}
        generation, = current
        wide = account_role(db, ref, generation) in ('read', 'write') or bool(db.execute(
            """SELECT 1 FROM account_permissions p JOIN accounts s ON s.request_key=p.source
               WHERE p.target=? AND p.chat_scope='all' AND s.ref NOT IN (SELECT ref FROM deleting)
               LIMIT 1""", (generation,)).fetchone())
        if wide:
            return True, {}
        rows = db.execute("""SELECT DISTINCT n.jid FROM shared_chat_permissions p
            JOIN named_aliases n USING(account,generation,alias)
            WHERE p.account=? AND p.generation=? AND p.operation IN ('read','write')
            AND p.state='approved'""", (ref, generation))
        return False, {jid: True for jid, in rows}


def publish(accounts, ref, path, uid, last):
    # Short lifetime bounds a stale snapshot if the supervisor becomes unavailable.
    wide, chats = observation_scope(accounts, ref)
    now = int(time.time())
    expires = now + OBSERVATION_TTL_SECONDS
    if last and (wide, chats) == last[:2] and now + OBSERVATION_REFRESH_MARGIN_SECONDS < last[2] <= expires:
        return last
    publish_worker_snapshot(path, uid, dict(all=wide, chats=chats, expires=expires))
    return wide, chats, expires
