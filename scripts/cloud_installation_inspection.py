"""Trusted remote installation inspection provider; no approval or mutation."""
import copy
from cloud_observation_clients import open_preservation_collector
from cloud_rollout_review import collect_rollout_review


class RemoteInstallationInspection:
    def __init__(self,directory,request,docker,bindings,image_bindings,*,platform,
                 expected_profiles,expected_bundles,target_bundle,account_health=None):
        # Construct in the integration's executor, using server-owned bindings.
        self._bindings,self._images,self._expected=copy.deepcopy((bindings,image_bindings,expected_bundles))
        self._preservation=open_preservation_collector(directory,request,self._bindings,expected_profiles)
        self._request,self._docker=request,docker
        self._platform,self._target=platform,target_bundle
        if account_health is not None and (type(account_health) is not dict
                or set(account_health)!={'person-a','person-b'}
                or any(not callable(v) for v in account_health.values())):raise ValueError('Invalid inspection health providers')
        self._health=None if account_health is None else dict(account_health)

    def __call__(self):
        return collect_rollout_review(self._request,self._docker,self._bindings,self._images,
            platform=self._platform,expected_bundles=self._expected,target_bundle=self._target,
            preservation=self._preservation,account_health=self._health)
