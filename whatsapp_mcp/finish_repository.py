"""Persist queued owner replies, transfer their exact lease and reconcile worker receipts."""
from contextlib import closing
from dataclasses import dataclass
import hmac
import json
import secrets
from typing import Optional

from accounts import account_is_current
from invocation_identity import fenced_action
from automation_state import AUTOMATION_RECORD_BYTES, digest, encode
from invocation_timing import FINISH_RECEIPT_RETENTION_SECONDS


JOB_ID_BYTES = 24
JOB_ID_HEX_LENGTH = JOB_ID_BYTES * 2


def install(db):
    import voice_window
    voice_window.install(db)
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_delivery (
        action TEXT PRIMARY KEY, automation TEXT, epoch INTEGER, state TEXT,
        ack TEXT, quote TEXT, final_hash TEXT, receipt TEXT)""")
    if 'language' not in {row[1] for row in db.execute('PRAGMA table_info(invocation_delivery)')}:
        db.execute('ALTER TABLE invocation_delivery ADD COLUMN language TEXT')
    if 'trigger_changed' not in {row[1] for row in db.execute('PRAGMA table_info(invocation_delivery)')}:
        db.execute('ALTER TABLE invocation_delivery ADD COLUMN trigger_changed INTEGER NOT NULL DEFAULT 0')
    if 'image_allowed' not in {row[1] for row in db.execute('PRAGMA table_info(invocation_delivery)')}:
        db.execute('ALTER TABLE invocation_delivery ADD COLUMN image_allowed INTEGER NOT NULL DEFAULT 0')
    if 'audio_binding' not in {row[1] for row in db.execute('PRAGMA table_info(invocation_delivery)')}:
        db.execute('ALTER TABLE invocation_delivery ADD COLUMN audio_binding TEXT')
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_outbox (
        job TEXT PRIMARY KEY, account TEXT, generation TEXT, chat TEXT, message TEXT, epoch INTEGER,
        holder TEXT, action TEXT UNIQUE, runtime TEXT, fingerprint TEXT, payload TEXT,
        state TEXT NOT NULL, receipt TEXT, created INTEGER DEFAULT (unixepoch()), finished_at INTEGER, worker_owner TEXT)""")
    columns = {row[1] for row in db.execute('PRAGMA table_info(invocation_outbox)')}
    if 'worker_owner' not in columns:
        db.execute('ALTER TABLE invocation_outbox ADD COLUMN worker_owner TEXT')
    if 'finished_at' not in columns:
        db.execute('ALTER TABLE invocation_outbox ADD COLUMN finished_at INTEGER')
    # Older workers recorded no completion time. Give their terminal receipts
    # a full retention window from the first startup that observes them.
    db.execute("""UPDATE invocation_outbox SET finished_at=unixepoch()
        WHERE finished_at IS NULL AND payload IS NULL AND state NOT IN ('queued','processing')""")
    db.execute("CREATE INDEX IF NOT EXISTS invocation_outbox_pending ON invocation_outbox(account,state,created)")
    db.execute("""CREATE INDEX IF NOT EXISTS invocation_outbox_retention
        ON invocation_outbox(finished_at) WHERE payload IS NULL""")


def prepare_delivery(db, runtime, action, epoch, may_execute):
    """Create the starting record inside the transaction that reserves the action and lease."""
    if may_execute:
        inserted = db.execute("""INSERT INTO invocation_delivery(action,automation,epoch,state)
            VALUES(?,?,?,'starting') ON CONFLICT(action) DO NOTHING""", (action, runtime, epoch)).rowcount
        if not inserted:
            raise ValueError('Invocation delivery already recorded')
        return None
    return db.execute('SELECT state,ack FROM invocation_delivery WHERE action=? AND automation=? AND epoch=?',
                      (action, runtime, epoch)).fetchone() or ('reconcile', None)


def worker_token(secret, job):
    return hmac.digest(secret.encode(), ('invocation-outbox-v1:'+job).encode(), 'sha256').hex()


def summary(job, state, receipt):
    return dict(job_id=job,state=state,receipt=receipt)


def read_status(accounts, account, generation, job, holder):
    with closing(accounts.connect()) as db:
        row = db.execute("""SELECT j.state,j.receipt FROM invocation_outbox j JOIN accounts a
            ON a.ref=j.account AND a.request_key=j.generation WHERE j.job=? AND j.account=?
            AND j.generation=? AND j.holder=? AND a.ref NOT IN (SELECT ref FROM deleting)""",
            (job,account,generation,holder)).fetchone()
    if not row:
        raise ValueError('Finish job unavailable')
    return row


def enqueue(library, ref, generation, key, args, secret, *, steer_guard=None):
    chat, mid, epoch = args['chat_jid'], args['message_id'], args['epoch']
    token = args['executor_token']
    if not args['text'].startswith('🤖') or not args['text'][1:].strip():
        raise ValueError('Expected AI-identified final response')
    encode(args['checkpoint'],AUTOMATION_RECORD_BYTES)
    payload = json.dumps({k:args[k] for k in ('text','checkpoint','checkpoint_revision')},sort_keys=True,allow_nan=False)
    fingerprint = digest(payload)
    with closing(library.accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation):
            raise ValueError('Account unavailable')
        old = db.execute("""SELECT job,state,receipt,fingerprint FROM invocation_outbox WHERE account=?
            AND generation=? AND chat=? AND message=? AND holder=? AND epoch=?""",
            (ref,generation,chat,mid,digest(token),epoch)).fetchone()
        if old:
            if old[3]!=fingerprint:
                raise ValueError('Finish job already exists')
            return summary(*old[:3])
        action = fenced_action(db,ref,generation,chat,mid,token,epoch)
        runtime = library.delivery_key(db,key,action)
        valid = db.execute("""SELECT 1 FROM invocation_delivery d JOIN automation_runtime r ON r.key=d.automation
            JOIN automation_actions a ON a.key=r.key AND a.action=d.action
            WHERE d.action=? AND r.key=? AND d.state='preparing' AND a.state='reserved' AND d.epoch=r.epoch
            AND d.final_hash IS NULL AND d.receipt IS NULL
            AND r.epoch=? AND r.owner=? AND r.revision=? AND r.expires>unixepoch()""",
            (action,runtime,epoch,digest(token),args['checkpoint_revision'])).fetchone()
        if not valid:
            raise ValueError('Stale finish reservation or checkpoint')
        if steer_guard:
            steer_guard(db)
        job = secrets.token_hex(JOB_ID_BYTES)
        new_owner = digest(worker_token(secret,job))
        db.execute('UPDATE automation_runtime SET owner=? WHERE key=? AND epoch=?',(new_owner,runtime,epoch))
        db.execute('UPDATE invocation_edit_fences SET owner=? WHERE action=? AND epoch=?',(new_owner,action,epoch))
        db.execute("""INSERT INTO invocation_outbox(job,account,generation,chat,message,epoch,holder,action,runtime,
            fingerprint,payload,worker_owner,state) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'queued')""",
            (job,ref,generation,chat,mid,epoch,digest(token),action,runtime,fingerprint,payload,new_owner))
        db.execute("DELETE FROM invocation_outbox WHERE payload IS NULL AND finished_at<unixepoch()-?",
                   (FINISH_RECEIPT_RETENTION_SECONDS,))
        return summary(job,'queued',None)


@dataclass(frozen=True, repr=False)
class FinishJob:
    job_id: str
    generation: Optional[str]
    chat: Optional[str]
    message: Optional[str]
    epoch: Optional[int]
    action: Optional[str]
    runtime: Optional[str]
    payload: Optional[str]
    fingerprint: Optional[str]
    worker_owner: Optional[str]


@dataclass(frozen=True, repr=False)
class FinishClaim:
    job: FinishJob
    executor_token: Optional[str]
    owner_digest: str


@dataclass(frozen=True)
class DeliveryEvidence:
    phase: Optional[str]
    receipt: Optional[str]
    final_hash: Optional[str]
    journal: Optional[str]
    journal_evidence: Optional[dict]

    @property
    def before_dispatch(self):
        return (self.phase == 'preparing' and self.journal == 'reserved'
                and self.receipt is None and self.final_hash is None and self.journal_evidence == {})


def _evidence(db, job):
    row = db.execute("""SELECT d.state,d.receipt,d.final_hash,a.state,a.evidence FROM invocation_delivery d
        LEFT JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
        WHERE d.action=? AND d.automation=? AND d.epoch=?""", (job.action, job.runtime, job.epoch)).fetchone()
    if not row:
        return DeliveryEvidence(None, None, None, None, None)
    phase, receipt, final_hash, state, encoded = row
    try:
        record = json.loads(encoded) if isinstance(encoded, str) else None
    except ValueError:
        record = None
    return DeliveryEvidence(phase, receipt, final_hash, state, record if isinstance(record, dict) else None)


def claim_next(accounts, ref, secret):
    """Called under the account consumer lock. Release SQLite before contacting the worker."""
    with closing(accounts.connect()) as db, db:
        candidate = db.execute("""SELECT job FROM invocation_outbox WHERE account=?
            AND state IN ('queued','processing') ORDER BY created,rowid LIMIT 1""", (ref,)).fetchone()
        if not candidate:
            return None
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT job,generation,chat,message,epoch,action,runtime,payload,fingerprint,worker_owner
            FROM invocation_outbox WHERE job=? AND account=? AND state IN ('queued','processing')""",
            (candidate[0], ref)).fetchone()
        if not row:
            return None
        job = FinishJob(*row)
        token = worker_token(secret, job.job_id)
        credential_owner = digest(token)
        # Pre-upgrade jobs can still verify their original worker through the active lease.
        expected_owner = job.worker_owner if job.worker_owner is not None else credential_owner
        owns_lease = db.execute("""SELECT 1 FROM automation_runtime WHERE key=? AND epoch=?
            AND owner=? AND expires>unixepoch()""", (job.runtime, job.epoch, credential_owner)).fetchone()
        can_dispatch = (expected_owner == credential_owner and owns_lease
                        and account_is_current(db, ref, job.generation) and _evidence(db, job).before_dispatch
                        and isinstance(job.payload, str) and digest(job.payload) == job.fingerprint)
        db.execute("UPDATE invocation_outbox SET state='processing' WHERE job=?", (job.job_id,))

        return FinishClaim(job, token if can_dispatch else None, expected_owner)


def record_outcome(accounts, claim):
    job = claim.job
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        evidence = _evidence(db, job)
        if (evidence.journal == 'complete' and evidence.phase == 'confirmed' and evidence.receipt
                and evidence.journal_evidence and evidence.journal_evidence.get('receipt') == evidence.receipt):
            state = 'sent'
        elif (evidence.journal == 'complete' and evidence.phase == 'cancelled' and not evidence.receipt
              and evidence.journal_evidence and not evidence.journal_evidence.get('receipt')
              and evidence.journal_evidence.get('outcome') in ('cancelled', 'admin_queue_reset',
                                                               'admin_cancelled_delivery_unknown')):
            state = 'cancelled'
        elif evidence.before_dispatch:
            state = 'failed_before_dispatch'
            db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?", (job.action,))
            db.execute("UPDATE automation_actions SET state='complete',evidence=? WHERE key=? AND action=?",
                       (json.dumps(dict(outcome=state)), job.runtime, job.action))
            db.execute("UPDATE automation_runtime SET expires=0 WHERE key=? AND epoch=? AND owner=?",
                       (job.runtime, job.epoch, claim.owner_digest))
        else:
            state = 'needs_reconciliation'
        db.execute('UPDATE invocation_outbox SET state=?,receipt=?,payload=NULL,finished_at=unixepoch() WHERE job=?',
                   (state, evidence.receipt, job.job_id))
