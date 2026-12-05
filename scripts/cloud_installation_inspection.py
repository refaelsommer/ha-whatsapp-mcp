"""Trusted remote installation inspection provider; no approval or mutation."""
import copy
import math
import re
import time
from cloud_artifact_check import COMPONENTS
from cloud_running_collection import bind_running_images
from cloud_observation_clients import open_preservation_collector
from cloud_operator_health_config import load_operator_health
from cloud_operator_docker_config import load_operator_docker
from cloud_operator_supervisor_config import load_operator_inventory
from cloud_rollout_review import collect_rollout_review, RolloutReviewError


class RemoteInstallationInspection:
    def __init__(self,directory,request,docker,bindings,image_bindings,*,platform,
                 expected_profiles,expected_bundles,target_bundle,account_health=None,
                 container_names=None,clock=time.time,monotonic=time.monotonic,
                 health_directory=None,health_urls=None,maintenance_cycles=None,supervised_roles=(),approved_holds=None,
                 docker_directory=None,docker_reviewed=None,supervisor_directory=None,maintenance_only=False):
        # Construct in the integration's executor, using server-owned bindings.
        if (type(maintenance_only) is not bool or maintenance_only and
                maintenance_cycles is None and approved_holds is None):
            raise ValueError('Maintenance-only inspection requires explicit hold bindings')
        self._maintenance_only=maintenance_only
        if supervisor_directory is not None:
            if request is not None:
                raise ValueError('Conflicting private Supervisor inspection bindings')
            request=load_operator_inventory(supervisor_directory,bindings)
        if docker_directory is not None or docker_reviewed is not None:
            if docker_directory is None or docker_reviewed is None or docker is not None:
                raise ValueError('Conflicting or missing private Docker bindings')
            docker=load_operator_docker(docker_directory,docker_reviewed)
        if health_directory is not None or health_urls is not None:
            if health_directory is None or health_urls is None or account_health is not None:
                raise ValueError('Conflicting or missing private health bindings')
            clients=load_operator_health(health_directory,health_urls)
            account_health={role:client.connection_status for role,client in clients.items()}
        if approved_holds is not None:
            from cloud_standby_dispatch import StandbyDispatch
            if (maintenance_cycles is not None or supervised_roles
                    or type(approved_holds) is not dict or set(approved_holds)!=set(COMPONENTS)
                    or any(type(v) is not StandbyDispatch or v.account!=r for r,v in approved_holds.items())):
                raise ValueError('Invalid approved hold bindings')
        self._approved_holds=None if approved_holds is None else dict(approved_holds)
        from cloud_account_observation import _hex
        if maintenance_cycles is None:
            if supervised_roles:raise ValueError('Missing maintenance cycle bindings')
        elif (type(maintenance_cycles) is not dict or set(maintenance_cycles)!=set(COMPONENTS)
                or any(not _hex(v,64) for v in maintenance_cycles.values())
                or type(supervised_roles) not in (tuple,list)
                or any(type(r) is not str or r not in COMPONENTS for r in supervised_roles)
                or len(set(supervised_roles))!=len(supervised_roles)):
            raise ValueError('Invalid maintenance cycle bindings')
        self._cycles=None if maintenance_cycles is None else dict(maintenance_cycles)
        self._supervised=tuple(supervised_roles)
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
            held_before=None
            if self._approved_holds is not None:
                held_before=self._preservation.observe_approved_holds(self._approved_holds)
                tick();wall()
            elif self._cycles is not None:
                held_before=self._preservation.observe_held(self._cycles,self._supervised)
                tick();wall()
            images=self._images
            if self._names is not None:
                acquired=bind_running_images(self._docker,self._names,platform=self._platform,
                    expected_bundles=self._expected,wall_clock=lambda:int(wall()*1_000_000_000),
                    monotonic_clock=lambda:int(tick()*1_000_000_000))
                images=acquired['bindings']
            result=collect_rollout_review(self._request,self._docker,self._bindings,images,
                platform=self._platform,expected_bundles=self._expected,target_bundle=self._target,
                preservation=self._preservation,account_health=None if self._maintenance_only else self._health,clock=wall,monotonic=tick)
            if self._approved_holds is not None:
                held_after=self._preservation.observe_approved_holds(self._approved_holds)
                if (held_before['components']!=held_after['components']
                        or held_before['parent_holds']!=held_after['parent_holds']):raise ValueError()
                result['held_account_observations']=held_after
            elif self._cycles is not None:
                held_after=self._preservation.observe_held(self._cycles,self._supervised)
                if held_before['components']!=held_after['components']:raise ValueError()
                result['held_account_observations']=held_after
            if self._maintenance_only:
                result['inspection_mode']='maintenance_held'
                result['account_connection_health_observed']=False
            tick();wall()
            return result
        except Exception:
            raise RolloutReviewError('Bound installation inspection unavailable or inconsistent') from None
