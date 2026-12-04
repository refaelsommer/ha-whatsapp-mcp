"""Build private preservation snapshots from exact Supervisor app-info reads.

Reviewed against Supervisor 0097bc7b2f85e953202f4274b3e033706cc08f64.
No default transport, credentials, file discovery, mutation or completeness claim.
The trusted protected-state provider must cover runtime files and secret material
not resolved by app-info, including explicit verified absence where applicable.
"""
import json

from cloud_artifact_check import COMPONENTS
from cloud_rollout_journal import identifier
from supervisor_job_protocol import _data

BOOL_FIELDS=('auto_update','ingress_panel','watchdog','protected','system_managed')
NULLABLE_FIELDS=('audio_input','audio_output','system_managed_config_entry','log_format')


class SupervisorPreservationError(ValueError):
    pass


class SupervisorSnapshotProvider:
    def __init__(self,request,bindings,protected_snapshot):
        try:
            if type(bindings) is not dict or set(bindings)!=set(COMPONENTS):raise ValueError()
            self._bindings={}
            for role,item in bindings.items():
                if (type(item) is not dict or set(item)!={'slug','repository'} or
                        any(not identifier(value) for value in item.values())):raise ValueError()
                self._bindings[role]=dict(item)
            if len({v['slug'] for v in self._bindings.values()})!=3:raise ValueError()
            if not callable(request) or not callable(protected_snapshot):raise ValueError()
            self._request,self._protected=request,protected_snapshot
        except Exception:
            raise SupervisorPreservationError('Invalid preservation provider binding') from None

    def __call__(self,role,slug):
        try:
            if type(role) is not str or role not in self._bindings:raise ValueError()
            binding=self._bindings[role]
            if slug!=binding['slug']:raise ValueError()
            info=_data(self._request('GET','/addons/'+slug+'/info',None))
            if type(info) is not dict or any(info.get(k)!=v for k,v in binding.items()):raise ValueError()
            options=info.get('options')
            if type(options) is not dict or not options:raise ValueError()
            settings={}
            for name in BOOL_FIELDS:
                if type(info.get(name)) is not bool:raise ValueError()
                settings[name]=info[name]
            for name in NULLABLE_FIELDS:
                if name not in info or (info[name] is not None and type(info[name]) is not str):raise ValueError()
                settings[name]=info[name]
            if type(info.get('boot')) is not str or not info['boot']:raise ValueError()
            if 'network' not in info or (info['network'] is not None and type(info['network']) is not dict):raise ValueError()
            settings.update(boot=info['boot'],network=info['network'])
            protected=self._protected(role,slug)
            if type(protected) is not dict or not protected:raise ValueError()
            result=dict(component=role,**binding,options=options,system_options=settings,protected_state=protected)
            raw=json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
            if len(raw)>1024*1024:raise ValueError()
            return raw
        except Exception:
            raise SupervisorPreservationError('Complete private preservation snapshot unavailable') from None
