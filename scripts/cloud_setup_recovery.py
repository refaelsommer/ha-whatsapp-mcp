"""Offline recovery provisioning for combined setup; no grants or remote I/O."""
import copy
import hashlib
import json
from pathlib import Path

from cloud_account_observation import ROLES, _decode, _hex
from cloud_maintenance_provision import _write
from cloud_observation_service import _private_directory, _private_file
from cloud_operator_recovery_config import (
    _configuration, initialize_operator_recovery, load_operator_recovery_configuration,
)

STARTUP_FILE='recovery-startup.json'


def _profiles(reviewed, expected):
    if (type(expected) is not dict or set(expected)!=set(ROLES)
            or any(not _hex(v,64) for v in expected.values())
            or type(reviewed) is not dict or set(reviewed)!=set(ROLES)
            or any(type(reviewed[r]) is not dict or reviewed[r].get('profile_digest')!=expected[r]
                   for r in ROLES)):raise ValueError()


def reviewed_setup_recovery(value, expected_profiles, other_tokens):
    """Freeze/validate all recovery inputs before combined setup writes anything."""
    result=copy.deepcopy(value)
    if type(result) is not dict or set(result)!={'accounts','reviewed','device_jids'}:raise ValueError()
    _profiles(result['reviewed'],expected_profiles)
    raw=json.dumps(dict(version=2,accounts=result['accounts'],device_jids=result['device_jids']),
                   sort_keys=True,separators=(',',':')).encode()
    _configuration(raw,result['reviewed'],other_tokens,hashlib.sha256(raw).hexdigest())
    return result


def provision_setup_recovery(directory, value, expected_profiles, other_tokens):
    """Use a new private child plus separate startup descriptor; no overwrite."""
    try:
        root=Path(directory);identity=_private_directory(root)
        selected=reviewed_setup_recovery(value,expected_profiles,other_tokens)
        target=root/'recovery'
        try:(root/STARTUP_FILE).lstat()
        except FileNotFoundError:pass
        else:raise ValueError()
        digest=initialize_operator_recovery(target,selected['accounts'],selected['reviewed'],
            other_tokens=other_tokens,device_jids=selected['device_jids'])
        raw=json.dumps(dict(version=1,directory=str(target),reviewed=selected['reviewed'],
            configuration_digest=digest),sort_keys=True,separators=(',',':')).encode()
        _decode(raw)
        if _private_directory(root)!=identity:raise ValueError()
        _write(root/STARTUP_FILE,raw)
    except Exception:
        raise ValueError('Setup recovery provisioning unavailable; retained state requires review') from None


def load_setup_recovery(directory, expected_profiles, other_tokens):
    """Trusted startup only; revalidate pins/profiles, returning no public report.

    The caller supplies independently reviewed profiles and all existing provider
    tokens. Returned clients/device bindings stay in private operator memory.
    This function does not construct approval or activate the review bootstrap.
    """
    try:
        root=Path(directory);identity=_private_directory(root)
        loaded=_private_file(root/STARTUP_FILE);value=_decode(loaded[0])
        if (type(value) is not dict or set(value)!={'version','directory','reviewed','configuration_digest'}
                or type(value['version']) is not int or value['version']!=1
                or value['directory']!=str(root/'recovery')):raise ValueError()
        _profiles(value['reviewed'],expected_profiles)
        result=load_operator_recovery_configuration(root/'recovery',value['reviewed'],
            other_tokens=other_tokens,expected_digest=value['configuration_digest'])
        if result['device_jids'] is None:raise ValueError()
        if _private_directory(root)!=identity or _private_file(root/STARTUP_FILE)!=loaded:raise ValueError()
        return result
    except Exception:
        raise ValueError('Setup recovery configuration unavailable') from None
