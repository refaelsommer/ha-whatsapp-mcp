"""Trusted local controller ownership; not an HA entrypoint or admin API.

Endpoints are separate private component directories. Provisioning, operator
review and coverage verification remain external responsibilities.
"""
import math
import os
from pathlib import Path
import secrets
import stat
import threading
import time

from cloud_maintenance_gate import MaintenanceError, MaintenanceGate
from cloud_maintenance_protocol import CONTROL_SOCKET_NAME
from cloud_maintenance_rpc import MaintenanceSocket, ParticipantRPC


_ROLES = {
    'cloud': ({'original'}, {'original', 'download'}),
    'legacy': ({'original'},),
    'media': ({'upload', 'provider'}, {'upload', 'provider', 'reconciliation'}),
    'publisher': ({'invocation'},),
    'http': ({'download'},),
}


def _configuration(endpoints, *, lifecycle_only=False):
    if type(endpoints) is not dict or (not endpoints and not lifecycle_only) or not set(endpoints) <= set(_ROLES):
        raise MaintenanceError('Invalid controller endpoints')
    result = []; directories = set(); tokens = set()
    for component, config in endpoints.items():
        if type(config) is not dict or set(config) != {'directory', 'participants'}:
            raise MaintenanceError('Invalid controller endpoints')
        roles = config['participants']
        if type(roles) is not dict or set(roles) not in _ROLES[component]:
            raise MaintenanceError('Invalid controller roles')
        try:
            path = Path(config['directory'])
            info = path.lstat()
            if (not path.is_absolute() or path != path.resolve(strict=True)
                    or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o700 or path in directories):
                raise ValueError()
            participants = {}
            for role, token in roles.items():
                # ParticipantRPC performs exact token and work-kind validation.
                entry = {'token': token, 'kinds': ['original_call' if role == 'original' else role]}
                ParticipantRPC(None, {component + '_' + role: entry})
                if token in tokens: raise ValueError()
                tokens.add(token)
                participants[component + '_' + role] = entry
            directories.add(path)
            result.append((component, path / CONTROL_SOCKET_NAME, participants))
        except Exception:
            raise MaintenanceError('Invalid controller endpoint configuration') from None
    return result


class MaintenanceController:
    def __init__(self, directory, account, endpoints, *, recover_stale=False):
        if type(recover_stale) is not bool: raise MaintenanceError('Invalid socket recovery request')
        configured = _configuration(endpoints, lifecycle_only=account == 'gateway')
        self._lock = threading.RLock()
        self._sockets = []
        self._closed = False
        self._supervision = None
        self._workers_stopped = False
        self._components = tuple(item[0] for item in configured)
        # Ordinary startup must never create a fresh ledger or release a gate.
        self.gate = MaintenanceGate(directory, account)
        try:
            for _, path, participants in configured:
                self._sockets.append(MaintenanceSocket(path, self.gate, participants, recover_stale=recover_stale))
            for listener in self._sockets: listener.start()
        except Exception:
            # If startup only partially succeeded, preserve closed admission and
            # durable uncertainty rather than silently reopen on the next run.
            try: self._drain()
            finally:
                for listener in reversed(self._sockets): listener.close()
                self.gate.close()
            raise MaintenanceError('Maintenance controller unavailable') from None

    def _drain(self):
        state = self.gate.status()
        cycle = state['maintenance_id'] if state['phase'] != 'open' else 'shutdown_' + secrets.token_hex(16)
        self.gate.drain(cycle)
        return cycle

    def status(self):
        with self._lock:
            if self._closed:
                return {'closed': True, 'coverage_verified': False}
            return dict(self.gate.status(), closed=False, components=self._components, coverage_verified=False)

    def begin_drain(self):
        """Durably close admission but retain listeners and ownership until close.

        Zero tracked work does not prove that backend/background processes exited.
        """
        with self._lock:
            if self._closed:raise MaintenanceError('Maintenance controller already closed')
            self._drain()
            return self.status()

    def begin_supervision(self):
        """Reserve durable responsibility before any managed child starts."""
        with self._lock:
            if self._closed or self._supervision is not None:
                raise MaintenanceError('Supervision lifecycle already started or closed')
            ticket='runtime_'+secrets.token_hex(16)
            self.gate.begin_supervision(ticket)
            self._supervision=ticket
            return ticket

    def confirm_workers_stopped(self):
        """Trusted parent assertion after confirmed clean dependent exits.

        This does not prove remote outcomes, release admission, or clear other
        active/unknown tickets. Parent protocol wiring is separately required.
        """
        with self._lock:
            if self._closed or self._supervision is None or self.gate.status()['phase']=='open':
                raise MaintenanceError('Closed supervised runtime confirmation required')
            self.gate.finish(self._supervision)
            self._workers_stopped = True
            return self.status()

    def hold_stopped_runtime(self):
        """Hold after the parent confirmation, retaining status and ownership.

        Unknown or active participant work still prevents a hold. No release or
        restart is provided; this is not operator consent or image attestation.
        """
        with self._lock:
            if self._closed or not self._workers_stopped:
                raise MaintenanceError('Stopped runtime confirmation required')
            state=self.gate.status()
            if state['phase']=='open':raise MaintenanceError('Closed admission required')
            self.gate.hold(state['maintenance_id'])
            return self.status()

    def prepare_reviewed_restart(self,maintenance_id,evidence_digest):
        """Trusted parent only: reserve the next run atomically with release.

        Caller must separately establish approval and current evidence. This
        starts no worker and is not reachable through participant IPC.
        """
        with self._lock:
            if self._closed or not self._workers_stopped:
                raise MaintenanceError('Stopped runtime confirmation required')
            ticket='runtime_'+secrets.token_hex(16)
            self.gate.release_for_supervised_restart(maintenance_id,evidence_digest,ticket)
            self._supervision=ticket
            self._workers_stopped=False
            return ticket

    def close(self, timeout=30):
        """Close admission, wait at most timeout for work, then close listeners.

        False leaves sockets and ledger owned so participants can still finish.
        Unknown outcomes require external trusted review, never timeout release.
        Listener teardown adds its existing bounded connection/shutdown latency.
        """
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 <= timeout <= 60:
            raise MaintenanceError('Invalid controller drain deadline')
        with self._lock:
            if self._closed: return True
            cycle = self._drain()
            deadline = time.monotonic() + timeout
            while True:
                state = self.gate.status()
                if not state['active'] and not state['unknown']: break
                remaining = deadline - time.monotonic()
                if remaining <= 0: return False
                time.sleep(min(.02, remaining))
            self.gate.hold(cycle)
            for listener in reversed(self._sockets): listener.close()
            self.gate.close()
            self._closed = True
            return True
