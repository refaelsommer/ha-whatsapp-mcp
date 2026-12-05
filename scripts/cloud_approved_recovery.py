"""Bind backup source collection to fresh owner-approved stopped-parent evidence."""
import copy
import threading

from cloud_account_observation import ROLES
from cloud_remote_preservation import RemotePreservationCollector
from cloud_recovery_transport import RecoveryClient
from cloud_recovery_collection import RecoveryCollection, RecoveryCollectionError
from cloud_standby_dispatch import StandbyDispatch


class ApprovedRecoveryCollection:
    def __init__(self, clients, preservation, dispatches):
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
        self._clients, self._dispatches = dict(clients), dict(dispatches)
        self._preservation = preservation
        self._lock = threading.Lock()

    def __call__(self, *, stop=None):
        if not self._lock.acquire(blocking=False):
            raise RecoveryCollectionError('Approved recovery collection already active')
        first = None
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
            return RecoveryCollection(self._clients, cycles)(stop=stop)
        except Exception:
            raise RecoveryCollectionError('Approved recovery source unavailable or changed') from None
        finally:
            self._lock.release()
