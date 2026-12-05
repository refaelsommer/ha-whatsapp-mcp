"""Private installer software bindings and effective startup-profile validation.

No implicit initialization, image attestation, listener activation or cloud grant.
The installer must independently verify artifacts and obtain maintenance consent.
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


def replace_startup_binding(data_root, expected, target):
    """Installer-only exact software transition, also usable for reviewed rollback.

    Caller must record owner consent/intent and verify images independently. This
    helper changes no feature flags, service credentials, listeners or grants.
    Interrupted staging is retained for explicit review, never automatically reused.
    A retry observing the exact target only confirms durable local metadata.
    """
    import copy
    import fcntl
    import json
    import os
    from pathlib import Path
    from cloud_account_observation import _decode
    from cloud_observation_service import _private_directory, _private_file
    from cloud_maintenance_provision import _write
    descriptor=None
    try:
        if os.geteuid()!=0:raise ValueError()
        expected,target=copy.deepcopy((expected,target))
        for binding in (expected,target):
            if type(binding) is not dict:raise ValueError()
            validate_startup_binding(binding,binding['account'],binding['features'])
        if (expected['account']!=target['account'] or expected['features']!=target['features']
                or expected['artifact_digest']==target['artifact_digest']):raise ValueError()
        root=Path(data_root)
        if not root.is_absolute() or root!=root.resolve(strict=True):raise ValueError()
        directory=root/'cloud-observation';identity=_private_directory(directory)
        descriptor=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        info=os.fstat(descriptor)
        if (info.st_dev,info.st_ino)!=identity:raise ValueError()
        path=directory/'startup.json';pending=directory/'.startup-next.json'
        try:pending.lstat()
        except FileNotFoundError:pass
        else:raise ValueError()
        loaded=_private_file(path);current=_decode(loaded[0])
        if current is None:raise ValueError()
        validate_startup_binding(current,target['account'],target['features'])
        service=_private_file(directory/'service.json');config=_decode(service[0])
        if (type(config) is not dict or config.get('account')!=target['account']
                or type(config.get('version')) is not int or config['version']!=1):raise ValueError()
        if current not in (expected,target):raise ValueError()
        def unchanged():
            if (_private_directory(directory)!=identity or _private_file(path)!=loaded
                    or _private_file(directory/'service.json')!=service):raise ValueError()
        unchanged()
        if current==target:
            os.fsync(descriptor);unchanged()
            return 'already_target'
        raw=json.dumps(target,sort_keys=True,separators=(',',':')).encode()
        _write(pending,raw)
        unchanged()
        os.replace('.startup-next.json','startup.json',src_dir_fd=descriptor,dst_dir_fd=descriptor)
        os.fsync(descriptor)
        if _private_directory(directory)!=identity or _private_file(path)[0]!=raw:raise ValueError()
        return 'replaced'
    except Exception:
        raise AccountObservationError('Startup binding transition unavailable; inspect state before retrying') from None
    finally:
        if descriptor is not None:os.close(descriptor)
