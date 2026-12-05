"""Fixed account-local recovery source for future private operator wiring.

No listener or grant. Startup supplies reviewed software/features and private
status/HMAC bindings. Each call uses fresh owner status and an owned child worker.
"""
import hashlib
import hmac
import json
import math
from pathlib import Path
import time
import threading
from cloud_account_observation import ROLES,_hex,_token
from cloud_maintenance_status import MaintenanceStatusClient
from cloud_recovery_inventory import recovery_inventory
from cloud_recovery_worker import collect_recovery_in_worker


class AccountRecoveryError(ValueError):
    pass


class AccountRecoverySource:
    def __init__(self,root,account,features,artifact_digest,expected_profile,key,status_token,*,
                 wall_seconds=120,clock=time.time,monotonic=time.monotonic):
        try:
            if (account not in ROLES or type(key) is not bytes or not 32<=len(key)<=64
                    or not _token(status_token) or not _hex(expected_profile,64)
                    or type(wall_seconds) not in (int,float) or not math.isfinite(wall_seconds)
                    or not 1<=wall_seconds<=120 or not callable(clock) or not callable(monotonic)):raise ValueError()
            path=Path(root)
            if not path.is_absolute() or '..' in path.parts:raise ValueError()
            catalog=recovery_inventory(account,features,artifact_digest,root_owner=0)
            if catalog['profile_digest']!=expected_profile:raise ValueError()
            self._root,self._account,self._catalog=path,account,catalog
            self._key,self._token=key,status_token
            self._wall,self._clock,self._monotonic=wall_seconds,clock,monotonic
        except Exception:
            raise AccountRecoveryError('Invalid account recovery source binding') from None

    def __call__(self, *, stop=None):
        try:
            if stop is not None and type(stop) is not threading.Event:raise ValueError()
            start=self._monotonic();wall_start=self._clock()
            def valid(v):return type(v) in (int,float) and math.isfinite(v) and v>=0
            if not valid(start) or not valid(wall_start):raise ValueError()
            last_tick,last_wall=start,wall_start
            def check():
                nonlocal last_tick,last_wall
                if stop is not None and stop.is_set():raise ValueError()
                tick,wall=self._monotonic(),self._clock()
                if (not valid(tick) or not valid(wall) or not last_tick<=tick<=start+self._wall
                        or not last_wall<=wall<=wall_start+self._wall):raise ValueError()
                last_tick,last_wall=tick,wall
                return self._wall-(tick-start)
            check()
            binding=dict(path=str(self._root/'cloud-maintenance/observation/status.sock'),token=self._token,owner_uid=65532)
            status=MaintenanceStatusClient(binding['path'],self._account,self._token,owner_uid=65532)
            before=status.status();remaining=check()
            if (before['phase']!='held' or any(before[k]!=0 for k in ('active','supervision_active','unknown'))
                    or not _hex(before['cycle_fingerprint'],64) or remaining<=0):raise ValueError()
            value=collect_recovery_in_worker(self._root,self._account,self._catalog['inventory'],binding,
                before['cycle_fingerprint'],root_owner=0,wall_seconds=remaining,stop=stop,socket_inventory=self._catalog['socket_inventory'])
            if value.get('regular_file_coverage_verified') is not True:raise ValueError()
            check()
            if status.status()!=before:raise ValueError()
            check()
            cycle=json.dumps([self._account,before['cycle_fingerprint']],separators=(',',':')).encode()
            digest=hmac.new(self._key,b'wa-account-maintenance-cycle-v1\0'+cycle,hashlib.sha256).hexdigest()
            return dict(account=self._account,profile_digest=self._catalog['profile_digest'],
                inventory_digest=self._catalog['inventory_digest'],regular_file_coverage_verified=True,
                maintenance_cycle_digest=digest,observed_at=int(last_wall),required_files=value['required_files'],required_directories=value['required_directories'],
                stable_across_reads=True,inventory_complete=False,recovery_verified=False,execution_authorized=False)
        except Exception:
            raise AccountRecoveryError('Account recovery source unavailable or changed') from None
