"""Explicit v2 configuration parser; v1 provisioning does not select it yet."""
from dataclasses import dataclass, fields
import json

from media_admission import MediaAdmissionPolicy
from media_ledger import TransferError
from media_rpc import unique_object


@dataclass(frozen=True, repr=False)
class MediaAdmissionConfiguration:
    policy: MediaAdmissionPolicy
    quota: int
    reserve: int

    @property
    def scope(self): return self.policy

    @property
    def protocol(self): return 'v2'


def parse_media_admission_config(raw, account):
    try:
        if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
            raise ValueError()
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(value) is not dict or set(value) != {'version', 'policy', 'quota', 'reserve'}:
            raise ValueError()
        if type(value['version']) is not int or value['version'] != 2:
            raise ValueError()
        scope = value['policy']
        if (type(scope) is not dict or set(scope) != {field.name for field in fields(MediaAdmissionPolicy)}
                or type(scope['recipients']) is not list):
            raise ValueError()
        policy = MediaAdmissionPolicy(**dict(scope, recipients=tuple(scope['recipients'])))
        quota, reserve = value['quota'], value['reserve']
        if (policy.account != account or type(quota) is not int or not policy.max_file_bytes <= quota <= 2_000_000_000
                or type(reserve) is not int or not 64*1024*1024 <= reserve <= 2_000_000_000):
            raise ValueError()
        return MediaAdmissionConfiguration(policy, quota, reserve)
    except (ValueError, TypeError, KeyError, RecursionError):
        raise TransferError('Invalid media admission configuration') from None
