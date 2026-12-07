"""Publish per-account reaction observation scope for the native WhatsApp worker."""
from contextlib import closing
import json
import os
from pathlib import Path
import tempfile
import time

from chat_permissions import account_role


def observation_scope(accounts, ref):
    generation = accounts.generation(ref)
    with closing(accounts.connect()) as db:
        if not generation or ref in accounts.deleting():
            return False, {}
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
    if last and (wide, chats) == last[:2] and last[2] > now + 30:
        return last
    expires = now + 90
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as out:
        try:
            json.dump(dict(all=wide, chats=chats, expires=expires), out)
            os.fchown(out.fileno(), 0, uid)
            os.fchmod(out.fileno(), 0o440)
            out.flush()
            os.replace(out.name, path)
        finally:
            Path(out.name).unlink(missing_ok=True)
    return wide, chats, expires
