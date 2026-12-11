"""Account-local workers for the single-app pairing stage (Linux container)."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import os
import secrets
import shutil
import sqlite3
from threading import RLock
import subprocess
import sys
import time

from accounts import SLOTS
from runtime_config import (
    LEGACY_SLOTS, MEDIA_DRAIN_SECONDS, POLICY_RELOAD_SHUTDOWN_SECONDS, PROCESS_SHUTDOWN_SECONDS,
    PROCESS_STABLE_SECONDS, UNPAIRED_CHECK_SECONDS, WORKER_MAX_BACKOFF_EXPONENT,
    worker_port, worker_uid,
)
from runtime_lifecycle import wait_or_kill
from worker_policy import provision
from worker_signals import SignalPublisher
from worker_media import launch as launch_media


@dataclass
class Worker:
    process: subprocess.Popen
    token: str
    port: int
    started: float
    media: subprocess.Popen | None = None
    stop_deadline: float | None = None


class Workers:
    """One supervisor owns the children. Call reconcile from its main loop."""

    def __init__(self, accounts, storage, binary='/usr/local/bin/whatsapp-mcp', profiles=None):
        self.accounts = accounts
        self.storage = Path(storage).resolve()
        self.storage.mkdir(mode=0o711, parents=True, exist_ok=True)
        self.profiles = profiles or {}
        self.approvals = None
        self.binary = binary
        self.lock = RLock()
        self.bound_routes = set()
        self.publishers = {}
        self.source_handlers = {}
        self.member_providers = {}
        self.running = {}
        self.reaction_observers = set()
        self.reaction_snapshots = {}
        self.signal_lists = None
        self.trigger_snapshots = {}
        self.retry_at = {}
        self.failures = {}

    def _start(self, ref):
        uid = worker_uid(ref)
        store = self.storage / ref
        store.mkdir(mode=0o700, exist_ok=True)
        os.chown(store, uid, uid)
        port = worker_port(ref)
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
            'HA_DOT_WATCH_REGISTRY': str(self.storage.parent / 'account-config' / ref /
                                         'slack-watch-chats.json'),
            'HA_DOT_INVOCATION_SEND': 'false',
            'WHATSAPP_MCP_ENABLE_GROUP_ADMIN': 'false',
            'WHATSAPP_MCP_ALLOW_INVITE_LINKS': 'false',
            'WHATSAPP_MCP_ALLOW_STATUS': 'false',
            'WHATSAPP_MCP_LOG_LEVEL': 'warn',
        }
        profiles = self.profiles
        if self.approvals and ref in profiles:
            profiles = {ref: self.approvals.profile(ref)}
        provision(profiles, self.storage.parent / 'account-config', ref, uid, env)
        if ref in self.reaction_observers:
            scope_path = self.storage.parent / 'account-config' / ref / 'reaction-observation.json'
            self.refresh_reaction_scope(ref, scope_path)
            env['HA_CHAT_REACTION_SCOPE'] = str(scope_path)
        signal_config = self.profiles.get(ref, {}).get('signal')
        if signal_config:
            source_binding = None
            if profiles[ref].get('invocation_source_events') is True:
                from worker_policy import invocation_routes
                routes = invocation_routes(profiles[ref]) if ref in self.source_handlers else {}
                source_binding = (self.accounts, ref, self.accounts.generation(ref), self.source_handlers.get(ref),
                                  {chat:rules['automation'] for chat,rules in routes.items()},
                                  self.member_providers.get(ref))
                env['HA_DOT_SOURCE_EVENTS'] = 'true'
                env['HA_APPROVAL_NOTICES'] = '1'
            publisher = self.publishers.get(ref)
            if not publisher or not publisher.thread.is_alive():
                slot = self.storage.parent / 'account-config' / ref
                publisher = self.publishers[ref] = SignalPublisher(signal_config, slot, uid, source_binding, routing=(self.accounts, ref))
            if self.signal_lists:
                env['HA_INVOCATION_REACTIONS_FILE'] = str(self.refresh_invocation_reactions(ref))
            env['HA_DOT_EVENT_SOCKET'] = str(publisher.path)
            env['HA_DOT_INVOCATION_NAMES'] = signal_config['invocation_names']
        launcher = Path(__file__).resolve().with_name('worker_entry.py')
        media = None
        media_profile = self.profiles.get(ref, {}).get('media')
        if media_profile:
            slot = self.storage.parent / 'account-config' / ref
            media = launch_media(slot, ref, uid, media_profile)
            env.update(HA_DOT_MEDIA_ENABLED='true', HA_DOT_MEDIA_ACCOUNT=ref, HA_DOT_MEDIA_PROTOCOL='v2',
                       HA_DOT_DRIVE_ENABLED='true' if 'drive' in media_profile else 'false')
        try:
            process = subprocess.Popen([sys.executable, str(launcher), self.binary], cwd=store, env=env,
                                       user=uid, group=uid, extra_groups=[], umask=0o077,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        except OSError:
            self._stop_media(media)
            raise
        return Worker(process, token, port, time.monotonic(), media)

    def refresh_reaction_scope(self, ref, path=None):
        from reaction_scope import publish
        path = path or self.storage.parent / 'account-config' / ref / 'reaction-observation.json'
        if path.parent.is_dir():
            self.reaction_snapshots[ref] = publish(self.accounts, ref, path,
                worker_uid(ref), self.reaction_snapshots.get(ref) if path.exists() else None)

    @staticmethod
    def _stop_media(child):
        if child and child.poll() is None:
            child.terminate()
            wait_or_kill(child, MEDIA_DRAIN_SECONDS)

    def removable(self, ref):
        return (ref in SLOTS and ref not in self.profiles and ref not in self.bound_routes
                and not (self.accounts.reserve_legacy and ref in LEGACY_SLOTS))

    def remove(self, ref, generation, unpaired):
        with self.lock:
            if not self.removable(ref) or generation != self.accounts.generation(ref):
                raise ValueError('Account is protected or has changed')
            worker = self.running.get(ref)
            if worker and worker.process.poll() is None:
                worker.process.terminate()
                worker.process.wait(timeout=PROCESS_SHUTDOWN_SECONDS)
            self.running.pop(ref, None)
            if unpaired:
                store = self.storage / ref
                uid = worker_uid(ref)
                if store.exists():
                    script = Path(__file__).resolve().with_name('worker_entry.py')
                    result = subprocess.run([sys.executable, '-I', str(script), '--check-unpaired'],
                        cwd=store, user=uid, group=uid, extra_groups=[], env={},
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, timeout=UNPAIRED_CHECK_SECONDS)
                    if result.returncode:
                        raise ValueError('Pairing state changed or could not be verified')
            self.accounts.begin_delete(ref, generation)
            self._finish_delete(ref)

    def _finish_delete(self, ref):
        # The durable marker prevents a restart or slot reuse until cleanup finishes.
        for path in (self.storage / ref, self.accounts.root / ref,
                     self.storage.parent / 'account-config' / ref):
            if path.exists():
                shutil.rmtree(path)
        self.retry_at.pop(ref, None)
        self.failures.pop(ref, None)
        self.accounts.finish_delete(ref)

    def stop_for_policy_reload(self, ref):
        """Stop this account before replacing its immutable native manifest."""
        worker = self.running.get(ref)
        if worker:
            if worker.process.poll() is None:
                worker.process.terminate()
                worker.process.wait(timeout=POLICY_RELOAD_SHUTDOWN_SECONDS)
            self._stop_media(worker.media)
            del self.running[ref]
        publisher = self.publishers.pop(ref, None)
        if publisher:
            publisher.close()
        self.retry_at.pop(ref, None)

    def refresh_invocation_reactions(self, ref):
        path = self.storage.parent / 'account-config' / ref / 'invocation-reactions.json'
        self.trigger_snapshots[ref] = self.signal_lists.publish_reactions(
            ref, path, worker_uid(ref), self.trigger_snapshots.get(ref))
        return path

    def reconcile(self):
        with self.lock:
            self._reconcile()

    def _reconcile(self):
        now = time.monotonic()
        try:
            deleting = self.accounts.deleting()
            accounts = self.accounts.list()
        except sqlite3.OperationalError as exc:
            # A busy registry must not tear down healthy workers and their transfers.
            code = getattr(exc, 'sqlite_errorcode', None)
            if code is None:  # Python before 3.11 does not expose SQLite result codes.
                if str(exc) in ('database is locked', 'database table is locked'):
                    return
            elif (code & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                return
            raise
        for ref, _ in accounts:
            if ref in deleting:
                try:
                    self._finish_delete(ref)
                except OSError:
                    pass
                continue
            worker = self.running.get(ref)
            if worker and worker.media and worker.media.poll() is not None and worker.process.poll() is None:
                # Poll every account while this process drains. An unresponsive
                # worker must not keep a broken media pipeline alive indefinitely.
                if worker.stop_deadline is None:
                    worker.process.terminate()
                    worker.stop_deadline = now + PROCESS_SHUTDOWN_SECONDS
                elif now >= worker.stop_deadline:
                    worker.process.kill()
            if worker and worker.process.poll() is None:
                if self.signal_lists and ref in self.signal_lists.base:
                    self.refresh_invocation_reactions(ref)
                if now - worker.started > PROCESS_STABLE_SECONDS:
                    self.failures.pop(ref, None)
                continue
            if worker:
                self._stop_media(worker.media)
                del self.running[ref]
                self._backoff(ref, now)
            if now >= self.retry_at.get(ref, 0):
                try:
                    self.running[ref] = self._start(ref)
                except OSError:
                    self._backoff(ref, now)

    def _backoff(self, ref, now):
        self.failures[ref] = min(self.failures.get(ref, 0) + 1, WORKER_MAX_BACKOFF_EXPONENT)
        self.retry_at[ref] = now + 2 ** self.failures[ref]

    def close(self):
        for worker in self.running.values():
            self._stop_media(worker.media)
        children = [w.process for w in self.running.values()]
        for child in children:
            child.terminate()
        deadline = time.monotonic() + PROCESS_SHUTDOWN_SECONDS
        for child in children:
            wait_or_kill(child, max(0, deadline - time.monotonic()))
        self.running.clear()
        for publisher in self.publishers.values():
            publisher.close()
        self.publishers.clear()
