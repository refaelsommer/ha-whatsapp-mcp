"""Optional, aggregate-only context warnings to the local Home Assistant receiver."""
from contextlib import closing
from http.client import HTTPConnection, HTTPException
import json
import os
import re
import sqlite3
from tempfile import NamedTemporaryFile

from backup_files import open_regular_backup, sync_directory
from context_handoff import LIMIT
from context_health import LOCK_MS, health
from context_repository import backup_hours, backup_slot, controls_locked, current

CHECK_SECONDS = 15 * 60
GRACE_SECONDS = CHECK_SECONDS
WEBHOOK_TIMEOUT_SECONDS = 5
TRANSIENT = {'busy', 'timeout'}
PROBLEMS = TRANSIENT | {'invalid', 'unavailable', 'overdue', 'missing', 'capacity', 'backup_failed'}
STATES = PROBLEMS | {'ok', 'pending', 'external'}


def _conditions(accounts, report):
    """Only healthy measurements support checking backup and capacity issues."""
    state = report['state']
    if state != 'ok':
        return (state,) if state in PROBLEMS else ()
    with closing(accounts.connect()) as db:
        db.execute(f'PRAGMA busy_timeout={LOCK_MS}')
        db.execute('BEGIN')
        if controls_locked(db):
            report.clear()
            report['state'] = 'pending'
            return ()
        job = current(db)
        slot = backup_slot(db)
        hours = backup_hours(db, accounts.context_sync.service)
    issues = []
    if report['bytes'] >= LIMIT:
        issues.append('capacity')
    if job.get('phase') == 'failed' and job['source'] == job['target'] == report['bot']:
        issues.append('backup_failed')
    if report['bot'] == 'grok' and hours:
        if not slot:
            issues.append('missing')
        elif report['checked'] > slot[2] + hours * 3600 + GRACE_SECONDS:
            issues.append('overdue')
    return tuple(issues)


class ContextAlerts:
    def __init__(self, accounts, webhook=None):
        self.accounts = accounts
        self.enabled = isinstance(webhook, str) and bool(re.fullmatch('[0-9a-f]{64}', webhook))
        self._webhook = webhook if self.enabled else None
        self._path = accounts.root / 'context-alerts.json'
        self._sent = self._load() if self.enabled else set()
        self._previous = None

    def _load(self):
        try:
            with open_regular_backup(self._path) as file:
                values = json.loads(file.read(512))
            if isinstance(values, list) and all(isinstance(value, str) for value in values):
                return PROBLEMS.intersection(values)
        except (OSError, ValueError):
            pass
        return set()

    def _save(self, sent):
        self._sent = sent
        try:
            with NamedTemporaryFile(dir=self._path.parent, delete=False) as file:
                try:
                    file.write(json.dumps(sorted(sent)).encode())
                    file.flush()
                    os.fsync(file.fileno())
                    os.replace(file.name, self._path)
                    sync_directory(self._path.parent)
                finally:
                    if os.path.exists(file.name):
                        os.unlink(file.name)
        except OSError:
            # Keep in-memory deduplication during storage trouble.
            print('Context warning state could not be saved', flush=True)

    def _post(self, kind, state, report):
        if not self.enabled or state not in STATES:
            return False
        payload = {'kind': kind, 'state': state,
                   'messages': report.get('messages', -1), 'bytes': report.get('bytes', -1),
                   'elapsed_ms': round(report.get('elapsed_ms', -1))}
        try:
            with closing(HTTPConnection('homeassistant', 8123, timeout=WEBHOOK_TIMEOUT_SECONDS)) as http:
                http.request('POST', '/api/webhook/' + self._webhook, json.dumps(payload).encode(),
                             headers={'Content-Type': 'application/json'})
                with http.getresponse() as response:
                    return 200 <= response.status < 300
        except (OSError, HTTPException, ValueError):
            return False

    def _sample(self):
        try:
            report = health(self.accounts)
            return report, _conditions(self.accounts, report)
        except sqlite3.Error as error:
            code = getattr(error, 'sqlite_errorcode', 0) & 255
            if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                return {'state': 'busy'}, ('busy',)
        except (OSError, ValueError):
            pass
        return {'state': 'unavailable'}, ('unavailable',)

    def send_test(self):
        if not self.enabled:
            return False
        report, issues = self._sample()
        return self._post('test', issues[0] if issues else report['state'], report)

    def send_probe(self):
        return self._post('probe', 'ok', {})

    def _check(self):
        report, issues = self._sample()
        state = report['state']
        previous, self._previous = self._previous, state
        if state in ('external', 'pending') or (state in TRANSIENT and previous != state):
            return
        # Only a successful sample can prove that other problems have cleared.
        ongoing = set(issues)
        if state != 'ok':
            ongoing.update(self._sent)
        new = ongoing - self._sent
        if ongoing != self._sent:
            # Persist before dispatch. An ambiguous delivery cannot safely be replayed.
            self._save(ongoing)
        for issue in issues:
            if issue in new and not self._post('issue', issue, report):
                print('Context warning delivery unconfirmed', flush=True)

    def monitor(self, stop):
        if not self.enabled:
            return
        while not stop.is_set():
            self._check()
            if stop.wait(CHECK_SECONDS):
                return
