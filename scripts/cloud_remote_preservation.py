"""Compose private account observations with exact host-owned settings reads.

No credential discovery, provider deployment, approval or completeness claim.
Trusted startup must establish endpoint/profile and Supervisor identity bindings.
Local files remain inside each account. Only their keyed digest crosses HTTPS.
"""
import time

from cloud_account_observation import AccountObservationClient
from cloud_artifact_check import COMPONENTS
from cloud_preservation_collection import collect_configuration_digests
from cloud_rollout_journal import identifier
from supervisor_preservation import SupervisorSnapshotProvider


class RemotePreservationError(ValueError):
    pass


class RemotePreservationCollector:
    def __init__(self, request, bindings, clients, key, *, clock=time.time, monotonic=time.monotonic):
        try:
            if (type(bindings) is not dict or set(bindings) != set(COMPONENTS)
                    or type(clients) is not dict or set(clients) != set(COMPONENTS)
                    or not callable(request) or type(key) is not bytes or not 32 <= len(key) <= 64):
                raise ValueError()
            bound = {}
            for role in COMPONENTS:
                binding, client = bindings[role], clients[role]
                if (type(binding) is not dict or set(binding) != {'slug','repository'}
                        or any(not identifier(v) for v in binding.values())
                        or type(client) is not AccountObservationClient or client.account != role):
                    raise ValueError()
                bound[role] = dict(binding)
            if len({value['slug'] for value in bound.values()}) != len(COMPONENTS):
                raise ValueError()
            self._bindings, self._clients = bound, dict(clients)
            self._key, self._clock, self._monotonic = key, clock, monotonic
            self._provider = SupervisorSnapshotProvider(request, bound, self._protected)
        except Exception:
            raise RemotePreservationError('Invalid remote preservation bindings') from None

    def _protected(self, role, slug):
        if role not in self._bindings or slug != self._bindings[role]['slug']:
            raise RemotePreservationError('Remote preservation source mismatch')
        observed = self._clients[role].observe()
        # Only stable preservation material participates in the configuration
        # digest. Fresh nonce/time and changing work counters must not create
        # false configuration drift, nor be treated as a maintenance grant.
        # The software-bound profile was checked by the client; including it
        # here would turn an artifact-only upgrade into false settings drift.
        # Preservation material stays v3 even when observation wire versions
        # change; work-counter and maintenance-cycle fields never enter this
        # configuration fingerprint. Preflight must inspect cycle evidence separately.
        return dict(source='account-observation-v3',inventory_digest=observed['inventory_digest'],
                    protected_state_digest=observed['protected_state_digest'])

    def __call__(self):
        try:
            return collect_configuration_digests(self._provider,self._bindings,self._key,
                clock=self._clock,monotonic=self._monotonic)
        except Exception:
            raise RemotePreservationError('Remote preservation unavailable or changed') from None
