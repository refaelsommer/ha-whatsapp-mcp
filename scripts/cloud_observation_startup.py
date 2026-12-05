"""Validate an explicit trusted launcher binding against effective account state.

No configuration discovery, credential reads, image attestation or activation.
The launcher must independently verify the artifact before supplying this binding.
"""
from cloud_account_observation import AccountObservationError
from cloud_protected_inventory import observation_profile


def validate_startup_binding(binding,account,features):
    if binding is None:return None
    try:
        if (type(binding) is not dict or set(binding)!={'version','account','artifact_digest','features'}
                or type(binding['version']) is not int or binding['version']!=1
                or account not in ('person-a','person-b','gateway') or binding['account']!=account
                or type(binding['features']) is not dict or binding['features']!=features
                or (account!='gateway' and features.get('managed') is not True)):raise ValueError()
        # Validate both dictionaries, since bool/int equality alone is inadequate.
        for profile in (binding['features'],features):
            observation_profile(account,profile,binding['artifact_digest'],root_owner=0,traversable_directories=True)
        return binding['artifact_digest']
    except Exception:
        raise AccountObservationError('Observation startup binding does not match effective account state') from None


def load_startup_binding(data_root, account, features):
    """Load optional installer-owned startup metadata; never create or repair it.

    Absence preserves disabled behavior. Existing invalid state fails closed.
    This file conveys a trusted installer's binding, not runtime image attestation.
    Image provenance must still be independently verified by the operator.
    """
    import os
    from pathlib import Path
    from cloud_account_observation import _decode
    from cloud_observation_service import _private_directory, _private_file
    try:
        root=Path(data_root)
        if not root.is_absolute() or root!=root.resolve(strict=True):raise ValueError()
        directory=root/'cloud-observation';path=directory/'startup.json'
        try:directory.lstat()
        except FileNotFoundError:return None
        if os.geteuid()!=0:raise ValueError()
        identity=_private_directory(directory)
        try:path.lstat()
        except FileNotFoundError:return None
        loaded=_private_file(path);binding=_decode(loaded[0])
        if binding is None:raise ValueError()
        validate_startup_binding(binding,account,features)
        if _private_directory(directory)!=identity or _private_file(path)!=loaded:raise ValueError()
        return binding
    except Exception:
        raise AccountObservationError('Private observation startup binding unavailable') from None


def initialize_startup_binding(data_root, binding):
    """Explicit installer action after artifact verification; exclusive private write.

    Requires already provisioned observation material for the same account.
    Does not start services, attest an image, grant access or overwrite a binding.
    """
    import copy
    import json
    import os
    from pathlib import Path
    from cloud_account_observation import _decode
    from cloud_observation_service import _private_directory, _private_file
    from cloud_maintenance_provision import _write
    try:
        if os.geteuid()!=0 or type(binding) is not dict:raise ValueError()
        binding=copy.deepcopy(binding)
        validate_startup_binding(binding,binding['account'],binding['features'])
        root=Path(data_root)
        if not root.is_absolute() or root!=root.resolve(strict=True):raise ValueError()
        directory=root/'cloud-observation';identity=_private_directory(directory)
        loaded=_private_file(directory/'service.json');service=_decode(loaded[0])
        if (type(service) is not dict or service.get('account')!=binding['account']
                or type(service.get('version')) is not int or service['version']!=1):raise ValueError()
        raw=json.dumps(binding,sort_keys=True,separators=(',',':')).encode()
        if _private_directory(directory)!=identity or _private_file(directory/'service.json')!=loaded:raise ValueError()
        _write(directory/'startup.json',raw)
    except Exception:
        raise AccountObservationError('Startup binding provisioning failed; existing state requires review') from None
