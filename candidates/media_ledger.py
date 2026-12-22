"""Unshipped durable transfer metadata, never payloads or provider credentials.

Trusted internal API: caller verifies active account/recipient/operation grants
before begin and again immediately before claim. A claim commits before dispatch.
Unknown outcomes are terminal here and require explicit external reconciliation.
"""
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading
import time

from media_dispatch_identity import planned_message_id


class TransferError(ValueError):
    pass


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
        raise TransferError('Invalid transfer identifier')
    return value


class MediaLedger:
    def __init__(self, directory, clock=time.time, capacity=10000, retained_capacity=100000):
        if type(capacity) is not int or not 1 <= capacity <= 100000:
            raise TransferError('Invalid ledger capacity')
        if type(retained_capacity) is not int or not capacity <= retained_capacity <= 1000000:
            raise TransferError('Invalid retained ledger capacity')
        self.clock, self.capacity = clock, capacity
        self.retained_capacity = retained_capacity
        self.lock, self.db, self.owner = threading.RLock(), None, None
        path = Path(directory)
        try:
            path.mkdir(parents=True, mode=0o700, exist_ok=True)
            info = path.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o700): raise ValueError()
            def private(info):
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                        or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
                    raise ValueError()
            # SQLite may inspect/replay sidecars during connect or the journal
            # mode change. Validate them before SQLite can follow a link or
            # modify another owner's file; never delete recovery state here.
            for name in ('owner.lock','media.sqlite3','media.sqlite3-journal',
                         'media.sqlite3-wal','media.sqlite3-shm'):
                try: info = (path/name).lstat()
                except FileNotFoundError: continue
                private(info)
            flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
            self.owner = os.open(path / 'owner.lock', flags, 0o600)
            private(os.fstat(self.owner))
            fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            database = path / 'media.sqlite3'
            fd = os.open(database, flags, 0o600)
            try: private(os.fstat(fd))
            finally: os.close(fd)
            self.db = sqlite3.connect(database, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.execute('PRAGMA journal_mode=DELETE')
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.execute('''CREATE TABLE IF NOT EXISTS transfers (
                job TEXT PRIMARY KEY, account TEXT NOT NULL, request_key TEXT NOT NULL,
                fingerprint TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
                expires REAL NOT NULL, state TEXT NOT NULL, receipt TEXT,
                UNIQUE(account,request_key))''')
            self.db.execute('''CREATE TABLE IF NOT EXISTS admissions (
                job TEXT PRIMARY KEY, policy_fingerprint TEXT NOT NULL,
                accepted_at INTEGER NOT NULL)''')
            self.db.execute('CREATE TABLE IF NOT EXISTS standing_admissions (job TEXT PRIMARY KEY)')
            self.db.execute('''CREATE TABLE IF NOT EXISTS media_intents (
                job TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)''')
            self.db.execute('''CREATE TABLE IF NOT EXISTS dispatch_identities (
                job TEXT PRIMARY KEY, account TEXT NOT NULL,
                message_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
                UNIQUE(account,message_id))''')
            self.db.execute('''CREATE TABLE IF NOT EXISTS archive_reconciliations (
                job TEXT PRIMARY KEY, previous_state TEXT NOT NULL,
                evidence TEXT NOT NULL, recorded_at INTEGER NOT NULL)''')
            self.db.execute('''CREATE TABLE IF NOT EXISTS retired_transfers (
                job TEXT PRIMARY KEY, retired_at REAL NOT NULL)''')
            with self.db:
                self.db.execute("UPDATE transfers SET state='interrupted' WHERE state IN ('receiving','verified')")
                self.db.execute("UPDATE transfers SET state='unknown_outcome' WHERE state='dispatching'")
        except Exception:
            self.close()
            raise TransferError('Media ledger unavailable') from None

    def close(self):
        with self.lock:
            if self.db is not None: self.db.close(); self.db = None
            if self.owner is not None: os.close(self.owner); self.owner = None

    def compact(self):
        """Trusted offline maintenance; preserve every retry/outcome record.

        Never delete expired keys to gain capacity: that can turn an old intent
        into a fresh send. Compaction only reclaims unused SQLite pages and is
        refused while any transfer is receiving, verified or dispatching.
        """
        with self.lock:
            with self.db:
                self._expire()
            if self.db.execute("SELECT 1 FROM transfers WHERE state IN ('receiving','verified','dispatching') LIMIT 1").fetchone():
                raise TransferError('Ledger maintenance requires quiescent transfers')
            count = self.db.execute('SELECT count(*) FROM transfers').fetchone()[0]
            before = self.db.execute('PRAGMA page_count').fetchone()[0] * self.db.execute('PRAGMA page_size').fetchone()[0]
            try:
                self.db.execute('VACUUM')
            except sqlite3.Error:
                raise TransferError('Ledger compaction unavailable; records retained') from None
            after = self.db.execute('PRAGMA page_count').fetchone()[0] * self.db.execute('PRAGMA page_size').fetchone()[0]
            return dict(records_retained=count, capacity=self.capacity,
                        database_bytes_before=before, database_bytes_after=after)

    def _row(self, account, job):
        row = self.db.execute('SELECT * FROM transfers WHERE account=? AND job=?',
                              (identifier(account), identifier(job))).fetchone()
        if row is None: raise TransferError('Transfer unavailable')
        return row

    @staticmethod
    def _view(row):
        return {key: row[key] for key in ('job', 'state', 'size', 'sha256', 'expires', 'receipt')}

    def _expire(self):
        # Never erase or rewrite evidence of a dispatched/uncertain send.
        self.db.execute("UPDATE transfers SET state='expired' WHERE expires<=? AND state IN ('receiving','verified')", (self.clock(),))

    def begin(self, account, request_key, fingerprint, size, sha256, expires, *, single_use=False, max_seconds=3600):
        identifier(account); identifier(request_key)
        if type(single_use) is not bool or type(max_seconds) is not int or max_seconds not in (3600, 86400):
            raise TransferError('Invalid transfer scope')
        if (any(not isinstance(v, str) or not re.fullmatch(r'[a-f0-9]{64}', v) for v in (fingerprint, sha256))
                or type(size) is not int or not 0 <= size <= 2_000_000_000
                or type(expires) not in (int, float) or not math.isfinite(expires)):
            raise TransferError('Invalid transfer declaration')
        with self.lock, self.db:
            return self._begin_locked(account, request_key, fingerprint, size, sha256, expires, single_use, max_seconds)

    def _begin_locked(self, account, request_key, fingerprint, size, sha256, expires, single_use, max_seconds=3600):
        self._expire()
        old = self.db.execute('SELECT * FROM transfers WHERE account=? AND request_key=?', (account, request_key)).fetchone()
        if old is not None:
            if any(old[k] != v for k, v in [('fingerprint', fingerprint), ('size', size), ('sha256', sha256), ('expires', expires)]):
                raise TransferError('Conflicting transfer retry')
            return self._view(old)
        if single_use and self.db.execute(
                'SELECT 1 FROM transfers WHERE account=? AND fingerprint=? LIMIT 1',
                (account, fingerprint)).fetchone() is not None:
            raise TransferError('Exact-file approval already has a job; reuse its request key')
        if not 0 < expires - self.clock() <= max_seconds:
            raise TransferError('Transfer grant expired or invalid')
        total = self.db.execute('SELECT count(*) FROM transfers').fetchone()[0]
        if total >= self.retained_capacity:
            raise TransferError('Media ledger retained capacity unavailable')
        # Retire only admission accounting; never remove keys or send evidence.
        # Unknown/in-flight outcomes remain counted regardless of age.
        self.db.execute("""INSERT OR IGNORE INTO retired_transfers
            SELECT job, ? FROM transfers WHERE expires<=? AND
            state IN ('succeeded','cancelled','expired','interrupted')""",
            (self.clock(), self.clock() - 30 * 86400))
        counted = self.db.execute("""SELECT count(*) FROM transfers t
            LEFT JOIN retired_transfers r ON r.job=t.job WHERE r.job IS NULL""").fetchone()[0]
        if counted >= self.capacity:
            raise TransferError('Media ledger capacity unavailable')
        job = 'media_' + secrets.token_hex(16)
        self.db.execute('INSERT INTO transfers VALUES (?,?,?,?,?,?,?,?,NULL)',
                        (job, account, request_key, fingerprint, size, sha256, expires, 'receiving'))
        return self._view(self._row(account, job))

    def status(self, account, job):
        with self.lock, self.db:
            self._expire()
            return self._view(self._row(account, job))

    def standing_job(self, job):
        """Keep the peer restriction on terminal jobs across restarts too."""
        with self.lock:
            return self.db.execute('SELECT 1 FROM standing_admissions WHERE job=?', (job,)).fetchone() is not None

    def begin_admitted(self, policy, declaration, *, standing=False):
        """Atomically persist first admission and transfer metadata, no payload.

        Trusted coordinator API. Caller-provided account/clock values are rejected
        by the policy. The companion table preserves the v1 transfer table layout.
        """
        if type(declaration) is not dict:
            raise TransferError('Invalid media declaration')
        key = identifier(declaration.get('request_key'))
        account, policy_hash = policy.account, policy.fingerprint()
        with self.lock, self.db:
            self._expire()
            old = self.db.execute('SELECT * FROM transfers WHERE account=? AND request_key=?', (account, key)).fetchone()
            now = int(self.clock())
            accepted = now
            if old is not None:
                admission = self.db.execute('SELECT * FROM admissions WHERE job=?', (old['job'],)).fetchone()
                if admission is None or admission['policy_fingerprint'] != policy_hash:
                    raise TransferError('Transfer policy changed')
                accepted = admission['accepted_at']
            grant = policy.admit(declaration, accepted_at=accepted, now=now, standing=standing)
            intent = self._intent(grant)
            if old is None:
                if self._uncertain_intent(account, intent):
                    raise TransferError('An uncertain send requires reconciliation before a replacement intent')
                active = self.db.execute("SELECT count(*) FROM transfers WHERE account=? AND state IN ('receiving','verified','dispatching')", (account,)).fetchone()[0]
                if active >= policy.max_active_jobs:
                    raise TransferError('Active media job capacity unavailable')
            status = self._begin_locked(account, key, grant.fingerprint(), grant.size, grant.sha256, grant.expires, False, grant.MAX_SECONDS)
            if old is None:
                self.db.execute('INSERT INTO admissions VALUES (?,?,?)', (status['job'], policy_hash, accepted))
                if standing:
                    self.db.execute('INSERT INTO standing_admissions VALUES (?)', (status['job'],))
                self.db.execute('INSERT INTO media_intents VALUES (?,?)', (status['job'], intent))
            return status, grant

    @staticmethod
    def _intent(grant):
        # Filename/caption/policy changes must not turn the same uncertain file
        # delivery into a fresh send. No plaintext recipient is persisted.
        fields = dict(account=grant.account, recipient=grant.recipient,
                      size=grant.size, sha256=grant.sha256)
        return hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def _uncertain_intent(self, account, fingerprint):
        # Old ledger entries lack a target binding. Conservatively require
        # reconciliation rather than guess that a different file is unrelated.
        return self.db.execute('''SELECT 1 FROM transfers t
            LEFT JOIN media_intents i ON i.job=t.job
            WHERE t.account=? AND t.state='unknown_outcome'
            AND (i.fingerprint=? OR i.fingerprint IS NULL) LIMIT 1''',
            (account, fingerprint)).fetchone() is not None

    def admitted_status(self, account, job, policy_fingerprint):
        with self.lock, self.db:
            self._expire()
            row = self._row(account, job)
            admission = self.db.execute('SELECT policy_fingerprint FROM admissions WHERE job=?', (job,)).fetchone()
            if admission is None or admission['policy_fingerprint'] != policy_fingerprint:
                raise TransferError('Transfer policy changed')
            return self._view(row)

    def bound_status(self, account, job, fingerprint):
        with self.lock, self.db:
            self._expire()
            row = self._row(account, job)
            if row['fingerprint'] != fingerprint:
                raise TransferError('Transfer policy changed')
            return self._view(row)

    def pending(self, account, fingerprint):
        with self.lock, self.db:
            self._expire()
            rows = self.db.execute("SELECT job FROM transfers WHERE account=? AND fingerprint=? AND state='verified' ORDER BY rowid LIMIT 64",
                                   (identifier(account), fingerprint)).fetchall()
            return [row['job'] for row in rows]

    def verified(self, account, job, size, sha256):
        with self.lock, self.db:
            self._expire(); row = self._row(account, job)
            if row['state'] not in ('receiving', 'verified') or (row['size'], row['sha256']) != (size, sha256):
                raise TransferError('Payload is not eligible for verification')
            self.db.execute("UPDATE transfers SET state='verified' WHERE job=?", (job,))

    def dispatch_identity(self, account, job, fingerprint):
        """Trusted metadata lookup, not delivery evidence or permission to read.

        Historical jobs return None. Never derive or backfill their identity.
        This API is not exposed through MCP or the coordinator RPC.
        """
        with self.lock:
            row = self._row(account, job)
            if row['fingerprint'] != fingerprint:
                raise TransferError('Transfer policy changed')
            identity = self.db.execute('SELECT * FROM dispatch_identities WHERE job=? AND account=?',
                                       (job, account)).fetchone()
            if identity is None:
                return None
            if identity['fingerprint'] != fingerprint:
                raise TransferError('Dispatch binding changed')
            return identity['message_id']

    def claim(self, account, job, fingerprint, *, bind_dispatch_identity=False):
        # Opt-in is reserved for a provider that actually uses and verifies this
        # message ID. The v2 provider advertises that contract; v1 stays unchanged.
        if type(bind_dispatch_identity) is not bool:
            raise TransferError('Invalid dispatch binding mode')
        with self.lock, self.db:
            self._expire(); row = self._row(account, job)
            if row['fingerprint'] != fingerprint: raise TransferError('Transfer policy changed')
            if row['state'] != 'verified': return False
            intent = self.db.execute('SELECT fingerprint FROM media_intents WHERE job=?', (job,)).fetchone()
            if intent is not None and self._uncertain_intent(account, intent['fingerprint']):
                self.db.execute("UPDATE transfers SET state='cancelled' WHERE job=?", (job,))
                return False
            if intent is not None and self.db.execute('''SELECT 1 FROM transfers t
                LEFT JOIN media_intents i ON i.job=t.job
                WHERE t.account=? AND t.state='dispatching'
                AND (i.fingerprint=? OR i.fingerprint IS NULL) LIMIT 1''',
                (account, intent['fingerprint'])).fetchone() is not None:
                return False
            if bind_dispatch_identity:
                if intent is None or self.db.execute('SELECT 1 FROM admissions WHERE job=?', (job,)).fetchone() is None:
                    raise TransferError('Dispatch binding requires admitted job')
                message_id = planned_message_id(fingerprint)
                try:
                    self.db.execute('INSERT INTO dispatch_identities VALUES (?,?,?,?)',
                                    (job, account, message_id, fingerprint))
                except sqlite3.IntegrityError:
                    raise TransferError('Dispatch identity already reserved') from None
            self.db.execute("UPDATE transfers SET state='dispatching' WHERE job=?", (job,))
            return True

    def record_archive_send(self, account, job, fingerprint, evidence):
        """Trusted internal result from a separately authorized archive verifier.

        Never accept this dictionary from MCP/tool callers or operator guesses.
        The default-off private archive verifier supplies this result. It records
        an archived outgoing attempt, not delivery, and cannot authorize a resend.
        """
        fields = {'account', 'approval', 'grant_fingerprint', 'message_id', 'sent_at', 'observed_at'}
        if type(evidence) is not dict or set(evidence) != fields:
            raise TransferError('Invalid archive evidence')
        identifier(evidence['approval'])
        if (evidence['account'] != account or evidence['grant_fingerprint'] != fingerprint
                or type(evidence['sent_at']) is not int or type(evidence['observed_at']) is not int):
            raise TransferError('Archive evidence binding mismatch')
        encoded = json.dumps(evidence, sort_keys=True, separators=(',', ':'))
        with self.lock, self.db:
            row = self._row(account, job)
            identity = self.dispatch_identity(account, job, fingerprint)
            if identity is None or identity != evidence['message_id']:
                raise TransferError('Archive evidence requires original dispatch identity')
            previous = self.db.execute('SELECT evidence FROM archive_reconciliations WHERE job=?', (job,)).fetchone()
            if previous is not None:
                if previous['evidence'] != encoded or row['state'] != 'succeeded' or row['receipt'] != identity:
                    raise TransferError('Conflicting archive reconciliation')
                return self._view(row)
            admission = self.db.execute('SELECT accepted_at FROM admissions WHERE job=?', (job,)).fetchone()
            now = int(self.clock())
            if (row['state'] != 'unknown_outcome' or admission is None
                    or not admission['accepted_at'] <= evidence['sent_at'] <= row['expires']
                    or not now - 60 <= evidence['observed_at'] <= now
                    or evidence['sent_at'] > evidence['observed_at']):
                raise TransferError('Archive evidence stale or ineligible')
            self.db.execute('INSERT INTO archive_reconciliations VALUES (?,?,?,?)',
                            (job, row['state'], encoded, now))
            self.db.execute("UPDATE transfers SET state='succeeded',receipt=? WHERE job=?", (identity, job))
            return self._view(self._row(account, job))

    def finish(self, account, job, receipt=None):
        if receipt is not None: identifier(receipt)
        with self.lock, self.db:
            row = self._row(account, job)
            state = 'succeeded' if receipt is not None else 'unknown_outcome'
            if row['state'] == state and row['receipt'] == receipt: return self._view(row)
            if row['state'] != 'dispatching': raise TransferError('Transfer outcome cannot be replaced')
            self.db.execute('UPDATE transfers SET state=?,receipt=? WHERE job=?', (state, receipt, job))
            return self._view(self._row(account, job))

    def cancel(self, account, job):
        with self.lock, self.db:
            self._expire(); row = self._row(account, job)
            if row['state'] in ('receiving', 'verified'):
                self.db.execute("UPDATE transfers SET state='cancelled' WHERE job=?", (job,))
            # A dispatched send cannot be undone by cancelling the local job.
            return self._view(self._row(account, job))
