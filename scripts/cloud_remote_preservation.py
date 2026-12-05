"""Compose private account observations with exact host-owned settings reads.

No credential discovery, provider deployment, approval or completeness claim.
Trusted startup must establish endpoint/profile and Supervisor identity bindings.
Local files remain inside each account. Only their keyed digest crosses HTTPS.
"""
import time

from cloud_account_observation import AccountObservationClient, _hex, _time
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


    def observe_held(self, expected_cycles, supervised_roles=()):
        """Observe exact held cycles without certifying an approved barrier.

        A replacement may retain one supervision ticket while admission stays
        held. The caller supplies the reviewed phase per role; work tickets and
        unknown outcomes are never accepted. No network retries or mutations.
        """
        try:
            if (type(expected_cycles) is not dict or set(expected_cycles)!=set(COMPONENTS)
                    or any(not _hex(v,64) for v in expected_cycles.values())
                    or type(supervised_roles) not in (tuple,list)
                    or any(type(r) is not str or r not in COMPONENTS for r in supervised_roles)
                    or len(set(supervised_roles))!=len(supervised_roles)):
                raise ValueError()
            cycles=dict(expected_cycles);supervised=set(supervised_roles)
            start,tick=_time(self._clock),_time(self._monotonic)
            last_wall,last_tick=start,tick
            def check():
                nonlocal last_wall,last_tick
                wall,now=_time(self._clock),_time(self._monotonic)
                if not last_wall<=wall<=start+30 or not last_tick<=now<=tick+30:raise ValueError()
                last_wall,last_tick=wall,now
                return wall
            passes=[]
            for _ in range(2):
                values={}
                for role in COMPONENTS:
                    requested=check();observed=self._clients[role].observe();finished=check()
                    state=observed['maintenance'];count=int(role in supervised)
                    if (not int(requested)<=observed['observed_at']<=finished
                            or observed['maintenance_cycle_digest']!=cycles[role]
                            or state['phase']!='held' or state['unknown']!=0
                            or state['active']!=count or state['supervision_active']!=count):
                        raise ValueError()
                    values[role]={key:observed[key] for key in ('profile_digest',
                        'maintenance_cycle_digest','protected_state_digest','inventory_digest','maintenance')}
                passes.append(values)
            if passes[0]!=passes[1]:raise ValueError()
            return dict(observed_at=int(check()),components=passes[1],
                stable_across_reads=True,live_barrier_verified=False,execution_authorized=False)
        except Exception:
            raise RemotePreservationError('Held account observations unavailable or changed') from None


    def observe_approved_holds(self, dispatches):
        """Bind newly observed cycles to the exact approved old-parent holds.

        This acquires read-only evidence; it neither dispatches standby nor grants
        rollout. Replacement runs use the retained cycle bindings separately.
        """
        try:
            from cloud_standby_dispatch import StandbyDispatch
            if type(dispatches) is not dict or set(dispatches)!=set(COMPONENTS):raise ValueError()
            bound=dict(dispatches)
            first=bound[COMPONENTS[0]]
            for role,sender in bound.items():
                if (type(sender) is not StandbyDispatch or sender.account!=role
                        or sender.profile!=self._clients[role].profile_digest
                        or sender.journal is not first.journal or sender.consent is not first.consent
                        or sender.approval!=first.approval):raise ValueError()
            start,tick=_time(self._clock),_time(self._monotonic)
            last_wall,last_tick=start,tick
            def check():
                nonlocal last_wall,last_tick
                now,elapsed=_time(self._clock),_time(self._monotonic)
                if not last_wall<=now<=start+30 or not last_tick<=elapsed<=tick+30:raise ValueError()
                last_wall,last_tick=now,elapsed
                return now
            def holds():
                result={}
                for role in COMPONENTS:
                    check();result[role]=bound[role].observe_approved_hold();check()
                return result
            before=holds();observed={}
            for role in COMPONENTS:
                requested=check();value=self._clients[role].observe();finished=check()
                if not int(requested)<=value['observed_at']<=finished:raise ValueError()
                observed[role]={k:value[k] for k in ('profile_digest','maintenance_cycle_digest',
                    'protected_state_digest','inventory_digest','maintenance')}
            cycles={role:value['maintenance_cycle_digest'] for role,value in observed.items()}
            evidence=self.observe_held(cycles)
            check()
            if observed!=evidence['components'] or before!=holds():raise ValueError()
            return dict(observed_at=int(check()),components=evidence['components'],
                parent_holds=before,stable_across_reads=True,
                live_barrier_verified=False,execution_authorized=False)
        except Exception:
            raise RemotePreservationError('Approved held account observations unavailable or changed') from None
