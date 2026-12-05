"""Bounded private three-account source collection for backup acquisition.

Each call creates fresh read-only jobs, checks maintenance-cycle observations
before/after, and releases every known job. Not approval or recovery attestation.
"""
import secrets
import threading
import time

from cloud_account_observation import ROLES, _hex
from cloud_recovery_inventory import bind_sqlite_checks, bind_owner_checks, bind_device_checks, reviewed_device_bindings
from cloud_recovery_transport import RecoveryClient


class RecoveryCollectionError(ValueError):
    pass


class RecoveryCollection:
    def __init__(self, clients, observe_cycles, *, timeout=150, expected_device_jids=None):
        if (type(clients) is not dict or set(clients) != set(ROLES)
                or any(type(c) is not RecoveryClient or c.account != role for role,c in clients.items())
                or not callable(observe_cycles) or type(timeout) not in (int, float)
                or not 1 <= timeout <= 150):
            raise RecoveryCollectionError('Invalid recovery collection binding')
        try:self._devices=None if expected_device_jids is None else reviewed_device_bindings(expected_device_jids)
        except ValueError:raise RecoveryCollectionError('Invalid private device bindings') from None
        self._clients = dict(clients)
        self._cycles = observe_cycles
        self._timeout = timeout
        self._lock = threading.Lock()

    def __call__(self, *, stop=None, include_directories=False):
        if type(include_directories) is not bool:raise RecoveryCollectionError("Invalid directory selection")
        if stop is not None and type(stop) is not threading.Event:
            raise RecoveryCollectionError('Invalid recovery cancellation binding')
        if not self._lock.acquire(blocking=False):
            raise RecoveryCollectionError('Recovery collection already active')
        jobs = {}; result = None; failed = False
        started = time.monotonic()
        wall_started = int(time.time())
        def check():
            if (stop is not None and stop.is_set()) or not 0 <= time.monotonic()-started < self._timeout:
                raise ValueError()
        def cycles():
            check()
            value = self._cycles()
            check()
            if (type(value) is not dict or set(value) != set(ROLES)
                    or any(not _hex(v, 64) for v in value.values())):
                raise ValueError()
            return dict(value)
        try:
            before = cycles()
            for role in ROLES:
                check()
                # New collection, new key. A previous ready result cannot be
                # silently reused as the post-backup source observation.
                job = self._clients[role].begin(secrets.token_hex(16), before[role])
                jobs[role] = job['job_id']
                if job['state'] not in ('running', 'ready'): raise ValueError()
            pending = set(ROLES); manifests = {}; directories = {}
            while pending:
                check()
                for role in ROLES:
                    if role not in pending: continue
                    check()
                    state = self._clients[role].status(jobs[role])['state']
                    if state == 'ready':
                        value = self._clients[role].result(jobs[role], before[role])['manifest']
                        # A result must have been collected during this call,
                        # not merely satisfy the client's maximum cache age.
                        if not wall_started <= value['observed_at'] <= time.time(): raise ValueError()
                        manifests[role] = value['required_files']
                        directories[role] = value['required_directories']
                        pending.remove(role)
                    elif state != 'running': raise ValueError()
                if pending:
                    if stop is None: time.sleep(.05)
                    else: stop.wait(.05)
            if cycles() != before: raise ValueError()
            result = bind_sqlite_checks(manifests,
                {role: client._sqlite_paths for role,client in self._clients.items()})
            result = bind_owner_checks(result,{role:client._inventory for role,client in self._clients.items()})
            if self._devices is not None:result=bind_device_checks(result,self._devices)
            if include_directories:
                from cloud_backup_archive import _required_directories
                result=dict(required_files=result,required_directories=_required_directories(directories))
            check()
        except Exception:
            failed = True
        finally:
            # Cleanup attempts every known job even if another release fails.
            # Lost begin responses have no known ID; autonomous TTL owns them.
            for role, job in jobs.items():
                try: self._clients[role].release(job)
                except Exception: failed = True
            self._lock.release()
        if failed or result is None:
            raise RecoveryCollectionError('Private source collection incomplete; do not infer recovery readiness')
        return result
