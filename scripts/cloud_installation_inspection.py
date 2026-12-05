"""Trusted remote installation inspection provider; no approval or mutation."""
import copy
import math
import re
import time
from cloud_artifact_check import COMPONENTS
from cloud_running_collection import bind_running_images
from cloud_observation_clients import open_preservation_collector
from cloud_operator_health_config import load_operator_health
from cloud_rollout_review import collect_rollout_review, RolloutReviewError


class RemoteInstallationInspection:
    def __init__(self,directory,request,docker,bindings,image_bindings,*,platform,
                 expected_profiles,expected_bundles,target_bundle,account_health=None,
                 container_names=None,clock=time.time,monotonic=time.monotonic,
                 health_directory=None,health_urls=None):
        # Construct in the integration's executor, using server-owned bindings.
        if health_directory is not None or health_urls is not None:
            if health_directory is None or health_urls is None or account_health is not None:
                raise ValueError('Conflicting or missing private health bindings')
            clients=load_operator_health(health_directory,health_urls)
            account_health={role:client.connection_status for role,client in clients.items()}
        self._bindings,self._images,self._expected=copy.deepcopy((bindings,image_bindings,expected_bundles))
        if container_names is not None:
            if (image_bindings is not None or type(container_names) is not dict
                    or set(container_names)!=set(COMPONENTS)
                    or any(type(name) is not str or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',name)
                           for name in container_names.values())
                    or len(set(container_names.values()))!=len(COMPONENTS)):
                raise ValueError('Invalid explicit container names')
        elif image_bindings is None:raise ValueError('Missing image bindings')
        if not callable(clock) or not callable(monotonic):raise ValueError('Invalid inspection clocks')
        self._names=None if container_names is None else dict(container_names)
        self._clock,self._monotonic=clock,monotonic
        self._preservation=open_preservation_collector(directory,request,self._bindings,expected_profiles)
        self._request,self._docker=request,docker
        self._platform,self._target=platform,target_bundle
        if account_health is not None and (type(account_health) is not dict
                or set(account_health)!={'person-a','person-b'}
                or any(not callable(v) for v in account_health.values())):raise ValueError('Invalid inspection health providers')
        self._health=None if account_health is None else dict(account_health)

    def __call__(self):
        # Fresh binding is opt-in, exact-name/target bound and never cached.
        # One budget covers acquisition plus the complete bracketed review.
        try:
            start,wall_start=self._monotonic(),self._clock()
            def valid(value):return type(value) in (int,float) and math.isfinite(value) and value>=0
            if not valid(start) or not valid(wall_start):raise ValueError()
            last_tick,last_wall=start,wall_start
            def tick():
                nonlocal last_tick
                value=self._monotonic()
                if not valid(value) or not last_tick<=value<=start+30:raise ValueError()
                last_tick=value
                return value
            def wall():
                nonlocal last_wall
                value=self._clock()
                if not valid(value) or not last_wall<=value<=wall_start+30:raise ValueError()
                last_wall=value
                return value
            images=self._images
            if self._names is not None:
                acquired=bind_running_images(self._docker,self._names,platform=self._platform,
                    expected_bundles=self._expected,wall_clock=lambda:int(wall()*1_000_000_000),
                    monotonic_clock=lambda:int(tick()*1_000_000_000))
                images=acquired['bindings']
            result=collect_rollout_review(self._request,self._docker,self._bindings,images,
                platform=self._platform,expected_bundles=self._expected,target_bundle=self._target,
                preservation=self._preservation,account_health=self._health,clock=wall,monotonic=tick)
            tick();wall()
            return result
        except Exception:
            raise RolloutReviewError('Bound installation inspection unavailable or inconsistent') from None
