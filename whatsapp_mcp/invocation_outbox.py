"""Opt-in owner reply jobs. The original executor token never enters the outbox."""
from contextlib import closing
import fcntl
import hmac
import json
import secrets
import sqlite3
import time

from accounts import account_is_current
from runtime_config import SLOTS
from invocation_timing import (
    FINISH_RECEIPT_RETENTION_SECONDS, FINISH_STATUS_POLL_SECONDS,
    FINISH_STATUS_WAIT_MAX_SECONDS, FINISH_WORKER_POLL_SECONDS,
)
from automation_library import fenced_action
from automation_state import AUTOMATION_RECORD_BYTES, digest, encode


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_outbox (
        job TEXT PRIMARY KEY, account TEXT, generation TEXT, chat TEXT, message TEXT, epoch INTEGER,
        holder TEXT, action TEXT UNIQUE, runtime TEXT, fingerprint TEXT, payload TEXT,
        state TEXT NOT NULL, receipt TEXT, created INTEGER DEFAULT (unixepoch()), finished_at INTEGER)""")
    if 'finished_at' not in {row[1] for row in db.execute('PRAGMA table_info(invocation_outbox)')}:
        db.execute('ALTER TABLE invocation_outbox ADD COLUMN finished_at INTEGER')
    # Older workers recorded no completion time. Give their terminal receipts
    # a full retention window from the first startup that observes them.
    db.execute("""UPDATE invocation_outbox SET finished_at=unixepoch()
        WHERE finished_at IS NULL AND payload IS NULL AND state NOT IN ('queued','processing')""")
    db.execute("CREATE INDEX IF NOT EXISTS invocation_outbox_pending ON invocation_outbox(account,state,created)")
    db.execute("""CREATE INDEX IF NOT EXISTS invocation_outbox_retention
        ON invocation_outbox(finished_at) WHERE payload IS NULL""")


def worker_token(secret, job):
    return hmac.digest(secret.encode(), ('invocation-outbox-v1:'+job).encode(), 'sha256').hex()


def summary(job, state, receipt):
    return dict(job_id=job,state=state,receipt=receipt)


def status(accounts, account, generation, job, token, wait_seconds=0):
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= FINISH_STATUS_WAIT_MAX_SECONDS:
        raise ValueError(f'wait_seconds must be an integer from 0 to {FINISH_STATUS_WAIT_MAX_SECONDS}')
    deadline = time.monotonic() + wait_seconds
    holder = digest(token)
    while True:
        with closing(accounts.connect()) as db:
            row = db.execute("""SELECT j.state,j.receipt FROM invocation_outbox j JOIN accounts a
                ON a.ref=j.account AND a.request_key=j.generation WHERE j.job=? AND j.account=?
                AND j.generation=? AND j.holder=? AND a.ref NOT IN (SELECT ref FROM deleting)""",
                (job,account,generation,holder)).fetchone()
        if not row:
            raise ValueError('Finish job unavailable')
        remaining = deadline - time.monotonic()
        if row[0] not in ('queued','processing') or remaining <= 0:
            return summary(job,*row)
        time.sleep(min(FINISH_STATUS_POLL_SECONDS, remaining))


def enqueue(library, ref, generation, key, args, secret):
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
            AND r.epoch=? AND r.owner=? AND r.revision=? AND r.expires>unixepoch()""",
            (action,runtime,epoch,digest(token),args['checkpoint_revision'])).fetchone()
        if not valid:
            raise ValueError('Stale finish reservation or checkpoint')
        job = secrets.token_hex(24)
        new_owner = digest(worker_token(secret,job))
        db.execute('UPDATE automation_runtime SET owner=? WHERE key=? AND epoch=?',(new_owner,runtime,epoch))
        db.execute('UPDATE invocation_edit_fences SET owner=? WHERE action=? AND epoch=?',(new_owner,action,epoch))
        db.execute("""INSERT INTO invocation_outbox(job,account,generation,chat,message,epoch,holder,action,runtime,
            fingerprint,payload,state) VALUES(?,?,?,?,?,?,?,?,?,?,?,'queued')""",
            (job,ref,generation,chat,mid,epoch,digest(token),action,runtime,fingerprint,payload))
        db.execute("DELETE FROM invocation_outbox WHERE payload IS NULL AND finished_at<unixepoch()-?",
                   (FINISH_RECEIPT_RETENTION_SECONDS,))
        return summary(job,'queued',None)


def process_one(accounts, catalog, ref, secret):
    """Return True after recording one outcome under the exclusive account lock."""
    if ref not in SLOTS:
        raise ValueError('Unknown account slot')
    # SQLite transactions remain short while the provider is working. A separate
    # descriptor for each consumer lets the kernel release ownership on exit.
    with (accounts.root / f'finish-{ref}.lock').open('ab') as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return _process_owned(accounts, catalog, ref, secret)


def _process_owned(accounts, catalog, ref, secret):
    with closing(accounts.connect()) as db, db:
        row = db.execute("""SELECT job,generation,chat,message,j.epoch,j.action,runtime,payload,d.state,d.receipt,a.state
            FROM invocation_outbox j
            LEFT JOIN invocation_delivery d ON d.action=j.action AND d.automation=j.runtime AND d.epoch=j.epoch
            LEFT JOIN automation_actions a ON a.key=j.runtime AND a.action=j.action WHERE j.account=?
            AND j.state IN ('queued','processing') ORDER BY created,j.rowid LIMIT 1""",(ref,)).fetchone()
        if not row:
            return False
        job,generation,chat,mid,epoch,action,runtime,payload,phase,receipt,journal = row
        db.execute("UPDATE invocation_outbox SET state='processing' WHERE job=?",(job,))
    token = worker_token(secret,job)
    if (phase == 'preparing' and not receipt and journal == 'reserved' and accounts.generation(ref) == generation
            and ref not in accounts.deleting()):
        try:
            catalog.call_tool(catalog.name(ref,'invocation_finish'),dict(json.loads(payload),
                chat_jid=chat,message_id=mid,epoch=epoch,executor_token=token,release_lease=True))
        except Exception:
            # A transport failure can occur after provider acceptance. Inspect the
            # journal; never attempt the final send a second time after dispatch.
            pass
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        evidence = db.execute("""SELECT d.state,d.receipt,a.state FROM invocation_delivery d
            LEFT JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
            WHERE d.action=? AND d.automation=? AND d.epoch=?""", (action, runtime, epoch)).fetchone()
        phase, receipt, journal = evidence or (None, None, None)
        if journal == 'complete' and phase == 'confirmed' and receipt:
            state = 'sent'
        elif journal == 'complete' and phase == 'cancelled' and not receipt:
            state = 'cancelled'
        elif phase == 'preparing' and journal == 'reserved' and not receipt:
            state = 'failed_before_dispatch'
            db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?",(action,))
            db.execute("UPDATE automation_actions SET state='complete',evidence=? WHERE key=? AND action=?",
                       (json.dumps(dict(outcome=state)),runtime,action))
            db.execute("UPDATE automation_runtime SET expires=0 WHERE key=? AND epoch=? AND owner=?",
                       (runtime,epoch,digest(token)))
        else:
            state = 'needs_reconciliation'
        db.execute('UPDATE invocation_outbox SET state=?,receipt=?,payload=NULL,finished_at=unixepoch() WHERE job=?',
                   (state,receipt,job))
    return True


def consume(accounts,catalog,ref,secret,stop):
    while not stop.wait(FINISH_WORKER_POLL_SECONDS):
        try:
            while not stop.is_set():
                if not process_one(accounts,catalog,ref,secret):
                    break
        except (sqlite3.Error, OSError):
            print('Invocation finish journal unavailable',flush=True)
