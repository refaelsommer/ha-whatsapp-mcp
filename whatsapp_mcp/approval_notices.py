"""A verified owner source can receive a fixed notice but no general write grant."""
from contextlib import closing
import json
import socket
import struct
from threading import Lock

from automation_library import invocation_action_key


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
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                    client.settimeout(15)
                    client.connect(str(self.path))
                    _, peer, _ = struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    if peer != self.uid:
                        return 'uncertain'
                    payload = dict(Chat=chat,Source=source,Stamp=seconds,Kind=kind,Phase=phase,Language=language)
                    client.sendall(json.dumps(payload).encode()+b'\n')
                    with client.makefile('rb') as stream:
                        reply = json.loads(stream.readline(2048))
                    if reply.get('accepted') and (phase!='notice' or reply.get('receipt')):
                        outcome = 'accepted'
            except (OSError, ValueError):
                pass
            with closing(self.accounts.connect()) as db, db:
                db.execute("UPDATE invocation_approval_notices SET outcome=? WHERE action=? AND phase=?",
                           (outcome,action,phase))
            return outcome
