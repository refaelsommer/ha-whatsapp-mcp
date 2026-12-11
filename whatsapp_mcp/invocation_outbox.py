"""Deliver queued owner replies and provide bounded waits for their receipt."""
import fcntl
import json
import sqlite3
import time

from automation_state import digest
from finish_repository import claim_next, read_status, record_outcome, summary
from invocation_timing import FINISH_STATUS_POLL_SECONDS, FINISH_STATUS_WAIT_MAX_SECONDS, FINISH_WORKER_POLL_SECONDS
from runtime_config import SLOTS


def status(accounts, account, generation, job, token, wait_seconds=0):
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= FINISH_STATUS_WAIT_MAX_SECONDS:
        raise ValueError(f'wait_seconds must be an integer from 0 to {FINISH_STATUS_WAIT_MAX_SECONDS}')
    deadline = time.monotonic() + wait_seconds
    holder = digest(token)
    while True:
        row = read_status(accounts, account, generation, job, holder)
        remaining = deadline - time.monotonic()
        if row[0] not in ('queued','processing') or remaining <= 0:
            return summary(job,*row)
        time.sleep(min(FINISH_STATUS_POLL_SECONDS, remaining))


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
        claim = claim_next(accounts, ref, secret)
        if claim is None:
            return False
        if claim.executor_token is not None:
            job = claim.job
            try:
                catalog.call_tool(catalog.name(ref, 'invocation_finish'), dict(json.loads(job.payload),
                    chat_jid=job.chat, message_id=job.message, epoch=job.epoch,
                    executor_token=claim.executor_token, release_lease=True))
            except Exception:
                # A lost provider response can follow acceptance. Consult the durable receipt.
                pass
        record_outcome(accounts, claim)
        return True


def consume(accounts,catalog,ref,secret,stop):
    while not stop.wait(FINISH_WORKER_POLL_SECONDS):
        try:
            while not stop.is_set():
                if not process_one(accounts,catalog,ref,secret):
                    break
        except (sqlite3.Error, OSError):
            print('Invocation finish journal unavailable',flush=True)
