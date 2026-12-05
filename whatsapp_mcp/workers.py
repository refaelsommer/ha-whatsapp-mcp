"""Account-local workers for the single-app pairing stage (Linux container)."""
from dataclasses import dataclass
from pathlib import Path
import os
import secrets
import subprocess
import sys
import time

from accounts import SLOTS
from worker_policy import provision


@dataclass
class Worker:
    process: subprocess.Popen
    token: str
    port: int
    started: float


class Workers:
    """One supervisor owns the children. Call reconcile from its main loop."""

    def __init__(self, accounts, storage, binary='/usr/local/bin/whatsapp-mcp', profiles=None):
        self.accounts = accounts
        self.storage = Path(storage).resolve()
        self.storage.mkdir(mode=0o711, parents=True, exist_ok=True)
        self.profiles = profiles or {}
        self.binary = binary
        self.running = {}
        self.retry_at = {}
        self.failures = {}

    def _start(self, ref):
        index = SLOTS.index(ref)
        uid = 63000 + index
        store = self.storage / ref
        store.mkdir(mode=0o700, exist_ok=True)
        os.chown(store, uid, uid)
        port = 18100 + index
        token = secrets.token_urlsafe(48)
        # The process starts inside its own private cwd. Its UID cannot traverse
        # the parent registry or a sibling's cwd. No HA or tunnel secrets inherited.
        cwd = str(store)
        env = {
            'PATH': '/usr/local/bin:/usr/bin:/bin',
            'HOME': cwd, 'TMPDIR': str(store / 'media-tmp'),
            'DATABASE_URL': 'sqlite://' + cwd + '/whatsapp.db',
            'WHATSAPP_MCP_ADDR': f'127.0.0.1:{port}',
            'WHATSAPP_MCP_TOKEN': token,
            'WHATSAPP_MCP_READ_ONLY': 'true',
            'WHATSAPP_MCP_EXPIRE_DISAPPEARING': 'true',
            'HA_DOT_SINGLE_APP_ACCOUNT': ref,
            'WHATSAPP_MCP_ENABLE_GROUP_ADMIN': 'false',
            'WHATSAPP_MCP_ALLOW_INVITE_LINKS': 'false',
            'WHATSAPP_MCP_ALLOW_STATUS': 'false',
            'WHATSAPP_MCP_LOG_LEVEL': 'warn',
        }
        provision(self.profiles, self.storage.parent / 'account-config', ref, uid, env)
        launcher = Path(__file__).resolve().with_name('worker_entry.py')
        process = subprocess.Popen([sys.executable, str(launcher), self.binary], cwd=store, env=env,
                                   user=uid, group=uid, extra_groups=[], umask=0o077,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        return Worker(process, token, port, time.monotonic())

    def reconcile(self):
        now = time.monotonic()
        for ref, _ in self.accounts.list():
            worker = self.running.get(ref)
            if worker and worker.process.poll() is None:
                if now - worker.started > 60:
                    self.failures.pop(ref, None)
                continue
            if worker:
                del self.running[ref]
                self._backoff(ref, now)
            if now >= self.retry_at.get(ref, 0):
                try:
                    self.running[ref] = self._start(ref)
                except OSError:
                    self._backoff(ref, now)

    def _backoff(self, ref, now):
        self.failures[ref] = min(self.failures.get(ref, 0) + 1, 6)
        self.retry_at[ref] = now + 2 ** self.failures[ref]

    def close(self):
        children = [w.process for w in self.running.values()]
        for child in children:
            child.terminate()
        deadline = time.monotonic() + 10
        for child in children:
            try:
                child.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        self.running.clear()
