"""Bind backup source collection to fresh owner-approved stopped-parent evidence."""
from contextlib import contextmanager
import copy
import threading

from cloud_account_observation import ROLES
from cloud_remote_preservation import RemotePreservationCollector
from cloud_recovery_transport import RecoveryClient
from cloud_recovery_collection import RecoveryCollection, RecoveryCollectionError
from cloud_standby_dispatch import StandbyDispatch
from cloud_recovery_inventory import reviewed_device_bindings


class ApprovedRecoveryCollection:
    def __init__(self, clients, preservation, dispatches, *, expected_device_jids=None):
        if (type(preservation) is not RemotePreservationCollector
                or type(clients) is not dict or set(clients) != set(ROLES)
                or type(dispatches) is not dict or set(dispatches) != set(ROLES)):
            raise RecoveryCollectionError('Invalid approved recovery bindings')
        for role in ROLES:
            client, sender = clients[role], dispatches[role]
            if (type(client) is not RecoveryClient or client.account != role
                    or type(sender) is not StandbyDispatch or sender.account != role
                    or client.profile != sender.profile
                    or client.profile != preservation._clients[role].profile_digest):
                raise RecoveryCollectionError('Recovery and approved observation profiles differ')
        try:self._devices=None if expected_device_jids is None else reviewed_device_bindings(expected_device_jids)
        except ValueError:raise RecoveryCollectionError('Invalid private device bindings') from None
        self._clients, self._dispatches = dict(clients), dict(dispatches)
        self._preservation = preservation
        self._lock = threading.Lock()

    @contextmanager
    def session(self, *, stop=None, include_directories=False):
        if type(include_directories) is not bool:raise RecoveryCollectionError("Invalid directory selection")
        if not self._lock.acquire(blocking=False):
            raise RecoveryCollectionError('Approved recovery collection already active')
        first = None
        active = True
        owner_thread = threading.get_ident()
        try:
            def cycles():
                nonlocal first
                evidence = self._preservation.observe_approved_holds(self._dispatches)
                # Pin the approved parent runtime/intent as well as cycle and
                # protected inventory throughout this source collection.
                stable = {key: evidence[key] for key in ('components','parent_holds')}
                if first is None: first = copy.deepcopy(stable)
                elif stable != first: raise ValueError()
                return {role: evidence['components'][role]['maintenance_cycle_digest'] for role in ROLES}
            def collect():
                if not active or threading.get_ident() != owner_thread:
                    raise RecoveryCollectionError('Recovery session closed')
                return RecoveryCollection(self._clients, cycles, expected_device_jids=self._devices)(stop=stop,include_directories=include_directories)
            yield collect
        except Exception:
            raise RecoveryCollectionError('Approved recovery source unavailable or changed') from None
        finally:
            active = False
            self._lock.release()

    def __call__(self, *, stop=None):
        with self.session(stop=stop) as collect:
            return collect()
