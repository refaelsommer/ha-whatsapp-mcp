"""Account-local file/maintenance observation; no host metadata or activation.

Trusted startup supplies an owned gate or bound private status client, data root, reviewed
artifact/profile and preservation key. Never opens another process's gate or
loads credentials. Two equal file passes detect observed drift, not atomicity,
recovery validity or completeness of the declared source-layout inventory.
"""
import hashlib
import hmac
import json
from contextlib import contextmanager
from pathlib import Path
import stat
import time

from cloud_account_observation import AccountObservationError, _facts, _hex
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_status import MaintenanceStatusClient
from cloud_protected_inventory import observation_profile
from cloud_protected_files import fingerprint_files


class AccountStateReader:
    def __init__(self, account, root, features, artifact_digest, key, gate, *, root_owner,
                 traversable_directories=False, monotonic=time.monotonic):
        try:
            if (type(gate) not in (MaintenanceGate, MaintenanceStatusClient) or gate.account != account
                    or not _hex(artifact_digest,64) or type(key) is not bytes or not 32 <= len(key) <= 64
                    or type(root_owner) is not int or root_owner < 0
                    or type(traversable_directories) is not bool):
                raise ValueError()
            binding = observation_profile(account,features,artifact_digest,root_owner=root_owner,
                traversable_directories=traversable_directories)
            inventory = binding['inventory']
            path = Path(root)
            if not path.is_absolute() or path != path.resolve(strict=True):
                raise ValueError()
            info = path.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != root_owner
                    or stat.S_IMODE(info.st_mode) & (0o022 if traversable_directories else 0o077)):
                raise ValueError()
            self._profile_digest = binding['profile_digest']
            self._inventory_digest = binding['inventory_digest']
            self._account, self._root, self._inventory = account, path, inventory
            self._key, self._gate, self._owner = key, gate, root_owner
            self._identity = (info.st_dev, info.st_ino)
            self._traversable, self._monotonic = traversable_directories, monotonic
        except Exception:
            raise AccountObservationError('Invalid account-local reader binding') from None

    @property
    def profile_digest(self):
        return self._profile_digest

    @property
    def inventory_digest(self):
        return self._inventory_digest

    @contextmanager
    def _locked_gate(self):
        if type(self._gate) is MaintenanceStatusClient:
            # Different UID/process: bracket file reads with fresh owner status,
            # never open its SQLite store or claim a cross-process atomic lock.
            yield
            return
        if not self._gate.lock.acquire(timeout=1.5):
            raise ValueError()
        try:
            yield
        finally:
            self._gate.lock.release()

    def __call__(self):
        try:
            started = self._monotonic()
            def within():
                now = self._monotonic()
                if type(now) not in (int,float) or not 0 <= now - started <= 1.5:
                    raise ValueError()
                return now
            def fingerprint():
                within()
                info = self._root.lstat()
                if (self._root != self._root.resolve(strict=True)
                        or (info.st_dev, info.st_ino) != self._identity):
                    raise ValueError()
                result = fingerprint_files(self._root,self._account,self._inventory,self._key,
                    root_owner=self._owner,traversable_directories=self._traversable,monotonic=within)
                within()
                return result
            # Direct owners use their lock. Separate-UID readers use nonce-bound
            # owner status before/after files; equal observations are not atomic.
            with self._locked_gate():
                if self._gate.account != self._account or (type(self._gate) is MaintenanceGate
                        and (self._gate.owner is None or self._gate.db is None)):
                    raise ValueError()
                before = self._gate.status()
                first = fingerprint()
                if fingerprint() != first:
                    raise ValueError()
                after = self._gate.status()
                fields = ('phase','active','supervision_active','unknown','completed')
                cycle_field='cycle_fingerprint' if type(self._gate) is MaintenanceStatusClient else 'maintenance_id'
                if before[cycle_field]!=after[cycle_field] or any(before[k] != after[k] for k in fields):
                    raise ValueError()
                encoded = json.dumps(dict(account=self._account,inventory_digest=self.inventory_digest,
                    protected_state=first),sort_keys=True,separators=(',',':')).encode()
                digest = hmac.new(self._key,b'ha-whatsapp-mcp/account-protected-state/v2\0'+encoded,
                                  hashlib.sha256).hexdigest()
                within()
                cycle=json.dumps([self._account,after[cycle_field]],separators=(',',':')).encode()
                cycle_digest=hmac.new(self._key,b'wa-account-maintenance-cycle-v1\0'+cycle,hashlib.sha256).hexdigest()
                return _facts(dict(protected_state_digest=digest,inventory_digest=self.inventory_digest,
                    maintenance_cycle_digest=cycle_digest,maintenance={k:after[k] for k in fields}))
        except Exception:
            raise AccountObservationError('Account-local protected state unavailable or changed') from None
