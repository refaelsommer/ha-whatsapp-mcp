"""Bound three-app inventory through injected read-only I/O; no live wiring.

Only public version/state facts leave this collector. Options, credentials and
other raw app fields are discarded, not used as preservation/image evidence.
"""
import math
import re
import time

from cloud_artifact_check import COMPONENTS
from supervisor_job_protocol import _data


class InventoryError(ValueError):
    pass


def collect_inventory(request, bindings, clock=time.time):
    """Read exact store identity first, then installed app info when applicable.

    Callers supply authenticated I/O and trusted role/repository bindings. This
    function cannot attest their provenance, image digest, health or permission.
    No missing/error response is interpreted as an uninstalled app.
    """
    try:
        if type(bindings) is not dict or set(bindings) != set(COMPONENTS): raise ValueError()
        bound = {}
        for role, item in bindings.items():
            if type(item) is not dict or set(item) != {'slug', 'repository'}: raise ValueError()
            if any(type(v) is not str or re.fullmatch(r'[A-Za-z0-9_-]{1,128}', v) is None for v in item.values()): raise ValueError()
            bound[role] = dict(item)
        if len({v['slug'] for v in bound.values()}) != 3: raise ValueError()
        def now():
            value=clock()
            if type(value) not in (int,float) or not math.isfinite(value) or value < 0: raise ValueError()
            return value
        def version(value):
            if type(value) is not str or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}',value) is None: raise ValueError()
            return value
        started=now()
        facts={}
        for role in COMPONENTS:
            binding=bound[role]
            def fetch(path):
                if not 0 <= now()-started <= 30: raise ValueError()
                data=_data(request('GET',path,None))
                if not 0 <= now()-started <= 30: raise ValueError()
                if type(data) is not dict or any(data.get(k)!=v for k,v in binding.items()): raise ValueError()
                return data
            store=fetch('/store/addons/'+binding['slug'])
            if type(store.get('installed')) is not bool or type(store.get('available')) is not bool: raise ValueError()
            latest=version(store.get('version_latest'))
            installed_version=None
            state='not_installed'
            auto_update=None
            if store['installed']:
                installed_version=version(store.get('version'))
                info=fetch('/addons/'+binding['slug']+'/info')
                if info.get('version')!=installed_version or info.get('version_latest')!=latest: raise ValueError()
                auto_update=info.get('auto_update')
                if type(auto_update) is not bool:raise ValueError()
                state=info.get('state')
                if state not in ('started','stopped','error','unknown'): raise ValueError()
            facts[role]=dict(installed=store['installed'], installed_version=installed_version,
                store_version=latest, available=store['available'], state=state, auto_update=auto_update)
        return dict(observed_at=int(now()),components=facts,source_authenticated=False,
            immutable_images_verified=False,configuration_preservation_verified=False,
            runtime_health_verified=False,execution_authorized=False)
    except Exception:
        raise InventoryError('Bound app inventory unavailable or inconsistent') from None


def collect_rollout_plan(request, bindings, target_bundle, clock=time.time):
    """Prepare one reviewed rollout directly from fresh bound inventory.

    No operations are submitted. Even a passing plan lacks immutable image,
    preservation, recovery, maintenance and independent cloud acceptance proof.
    """
    from cloud_rollout_plan import plan
    try:
        # Validate target/catalog before any private network request. This
        # deliberately incomplete probe never supplies an executable step.
        plan(dict(target_bundle=target_bundle,components={role:dict(
            installed_version=None,store_version='',available=False) for role in COMPONENTS}))
        inventory=collect_inventory(request,bindings,clock)
        snapshot=dict(target_bundle=target_bundle,components={role:{key:facts[key]
            for key in ('installed_version','store_version','available')}
            for role,facts in inventory['components'].items()})
        prepared=plan(snapshot)
        current=clock()
        if (type(current) not in (int,float) or not math.isfinite(current)
                or not 0 <= current-inventory['observed_at'] <= 30):
            raise ValueError()
        return dict(inventory=inventory,rollout=prepared,execution_authorized=False)
    except Exception:
        raise InventoryError('Bound rollout preparation unavailable') from None
