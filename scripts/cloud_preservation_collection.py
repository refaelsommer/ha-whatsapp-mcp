"""Collect account-bound configuration fingerprints through trusted injected I/O.

The provider must supply complete, authenticated snapshots, including protected
files and verified absence. This helper neither discovers credentials nor claims
that provider completeness/authenticity follows from a matching digest. Two passes
reject observed drift; they are not an atomic snapshot or a maintenance barrier.
"""
import json
import math
import time

from cloud_artifact_check import COMPONENTS
from cloud_configuration_digest import configuration_digest
from cloud_rollout_journal import identifier


class PreservationCollectionError(ValueError):
    pass


def collect_configuration_digests(read_snapshot,bindings,key,*,clock=time.time,monotonic=time.monotonic):
    try:
        if (type(bindings) is not dict or set(bindings)!=set(COMPONENTS)
                or type(key) is not bytes or not 32<=len(key)<=64):raise ValueError()
        bound={}
        for role,item in bindings.items():
            if (type(item) is not dict or set(item)!={'slug','repository'}
                    or any(not identifier(value) for value in item.values())):raise ValueError()
            bound[role]=dict(item)
        if len({item['slug'] for item in bound.values()})!=len(COMPONENTS):raise ValueError()
        def now(timer):
            value=timer()
            if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError()
            return value
        start,wall=now(monotonic),now(clock)
        def within():
            elapsed=now(monotonic)-start
            observed=now(clock)
            if not 0<=elapsed<=30 or not 0<=observed-wall<=30:raise ValueError()
            return observed
        def observe(role):
            within()
            raw=read_snapshot(role,bound[role]['slug'])
            within()
            digest=configuration_digest(raw,key)
            # The digest parser has already rejected duplicate keys, excessive
            # depth/size and ambiguous values. Never return the private object.
            value=json.loads(raw)
            if any(value[field]!=expected for field,expected in
                   {'component':role,**bound[role]}.items()):raise ValueError()
            within()
            return digest
        first={role:observe(role) for role in COMPONENTS}
        for role in COMPONENTS:
            if observe(role)!=first[role]:raise ValueError()
        observed=within()
        return dict(observed_at=int(observed),components={role:dict(configuration_digest=first[role])
            for role in COMPONENTS},stable_across_reads=True,source_authenticated=False,
            snapshot_complete=False,maintenance_barrier_verified=False,execution_authorized=False)
    except Exception:
        raise PreservationCollectionError('Bound configuration preservation unavailable or changed') from None
