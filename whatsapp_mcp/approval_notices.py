"""A verified owner source can receive a fixed notice but no general write grant."""
from contextlib import closing
from threading import Lock

from approval_notice_client import post_notice
from invocation_identity import invocation_action_key


class ApprovalNotices:
    def __init__(self, accounts, directory, uid):
        self.accounts = accounts
        self.path = directory / 'approval-notice.sock'
        self.uid = uid
        self.lock = Lock()
        with closing(accounts.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS invocation_approval_notices (
                action TEXT, phase TEXT, outcome TEXT, PRIMARY KEY(action,phase))""")

    def mark(self, ref, generation, chat, source, event, phase, language='en'):
        kind, stamp, seconds = event
        action = invocation_action_key(ref,generation,chat,source,(kind,stamp))
        # Serialize the three short phases per account; commit reservations before IPC.
        with self.lock:
            with closing(self.accounts.connect()) as db, db:
                if not db.execute("INSERT OR IGNORE INTO invocation_approval_notices VALUES(?,?,'uncertain')",
                                  (action,phase)).rowcount:
                    return db.execute("SELECT outcome FROM invocation_approval_notices WHERE action=? AND phase=?",
                                      (action,phase)).fetchone()[0]
            outcome = 'uncertain'
            try:
                payload = dict(Chat=chat,Source=source,Stamp=seconds,Kind=kind,Phase=phase,Language=language)
                if post_notice(self.path, self.uid, payload):
                    outcome = 'accepted'
            except (OSError, ValueError, RecursionError):
                pass
            with closing(self.accounts.connect()) as db, db:
                db.execute("UPDATE invocation_approval_notices SET outcome=? WHERE action=? AND phase=?",
                           (outcome,action,phase))
            return outcome
