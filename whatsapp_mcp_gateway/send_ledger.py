"""Durable send-intent metadata. Offline candidate; not wired into live tools.

The caller must authorize before reserve/claim. A claim is durable BEFORE any
external send. Ambiguous outcomes are never made retryable. No payload storage.
One process owns the ledger for its lifetime; threads share transactional access.
"""
import fcntl
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time


class LedgerError(ValueError):
    pass


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
        raise LedgerError('Invalid identifier')
    return value


class SendLedger:
    def __init__(self, directory):
        self._mutex = threading.RLock()
        self._db = None
        self._lock_fd = None
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            raise LedgerError('Invalid ledger directory')
        os.chmod(directory, 0o700)
        try:
            self._lock_fd = os.open(directory / 'owner.lock',
                os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            path = directory / 'send.sqlite3'
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            os.fchmod(fd, 0o600)
            os.close(fd)
            self._db = sqlite3.connect(path, check_same_thread=False)
            self._db.row_factory = sqlite3.Row
            self._db.execute('PRAGMA journal_mode=DELETE')
            self._db.execute('PRAGMA synchronous=FULL')
            self._db.execute('''CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY, account TEXT NOT NULL,
                approval TEXT NOT NULL, request_key TEXT NOT NULL,
                fingerprint TEXT NOT NULL, state TEXT NOT NULL,
                message_id TEXT, created REAL NOT NULL, updated REAL NOT NULL,
                UNIQUE(account, approval), UNIQUE(account, request_key))''')
            with self._db:
                self._db.execute("UPDATE jobs SET state='unknown_outcome', updated=? WHERE state='dispatching'", (time.time(),))
        except Exception:
            self.close()
            raise LedgerError('Ledger unavailable') from None

    def close(self):
        with self._mutex:
            if self._db is not None:
                self._db.close()
                self._db = None
            if self._lock_fd is not None:
                os.close(self._lock_fd)
                self._lock_fd = None

    @staticmethod
    def _project(row):
        return {'job_id': row['job_id'], 'state': row['state'],
                'message_id': row['message_id']}

    def _get(self, account, job_id):
        row = self._db.execute('SELECT * FROM jobs WHERE account=? AND job_id=?',
            (identifier(account), identifier(job_id))).fetchone()
        if row is None:
            raise LedgerError('Job unavailable')
        return row

    def reserve(self, account, approval, request_key, fingerprint):
        for value in (account, approval, request_key):
            identifier(value)
        if not isinstance(fingerprint, str) or not re.fullmatch('[0-9a-f]{64}', fingerprint):
            raise LedgerError('Invalid policy fingerprint')
        with self._mutex, self._db:
            rows = self._db.execute('SELECT * FROM jobs WHERE account=? AND (approval=? OR request_key=?)',
                (account, approval, request_key)).fetchall()
            if rows:
                if len(rows) != 1 or any(rows[0][k] != v for k, v in
                    (('approval', approval), ('request_key', request_key), ('fingerprint', fingerprint))):
                    raise LedgerError('Approval or request key already consumed')
                return self._project(rows[0])
            job_id = 'send_' + secrets.token_hex(16)
            now = time.time()
            self._db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?,NULL,?,?)',
                (job_id, account, approval, request_key, fingerprint, 'queued', now, now))
            return self._project(self._get(account, job_id))

    def status(self, account, job_id):
        with self._mutex:
            return self._project(self._get(account, job_id))

    def claim(self, account, job_id, fingerprint):
        """True permits one dispatch, AFTER caller rechecks current authorization."""
        with self._mutex, self._db:
            row = self._get(account, job_id)
            if row['fingerprint'] != fingerprint:
                raise LedgerError('Policy changed')
            if row['state'] != 'queued':
                return False
            self._db.execute("UPDATE jobs SET state='dispatching', updated=? WHERE job_id=?",
                (time.time(), job_id))
            return True

    def finish(self, account, job_id, state, message_id=None):
        # Failure after claiming is ambiguous even if an exception sounds local.
        allowed = {'succeeded': 'dispatching', 'unknown_outcome': 'dispatching',
                   'failed_before_dispatch': 'queued', 'cancelled': 'queued', 'expired': 'queued'}
        if state not in allowed:
            raise LedgerError('Invalid transition')
        if state == 'succeeded':
            identifier(message_id)
        elif message_id is not None:
            raise LedgerError('Unexpected receipt')
        with self._mutex, self._db:
            row = self._get(account, job_id)
            if row['state'] != allowed[state]:
                raise LedgerError('Invalid transition')
            self._db.execute('UPDATE jobs SET state=?, message_id=?, updated=? WHERE job_id=?',
                (state, message_id, time.time(), job_id))
            return self._project(self._get(account, job_id))


    def pending(self, account, fingerprint):
        """Only current-policy queued intents; never recover an ambiguous send."""
        with self._mutex:
            rows = self._db.execute(
                "SELECT job_id FROM jobs WHERE account=? AND fingerprint=? AND state='queued' ORDER BY created LIMIT 1",
                (identifier(account), fingerprint)).fetchall()
            return [row['job_id'] for row in rows]
