"""Private review and maintenance startup records; no execution or consent.

The review bootstrap contains paths and pins, never credentials or approval.
Separate maintenance records contain private credentials and an exact proposal.
Missing/invalid files fail without discovery; neither loader renews consent.
"""
import json
import stat
from pathlib import Path

from cloud_account_observation import _decode
from cloud_maintenance_provision import _write, _sync
from cloud_observation_service import _private_directory, _private_file
from cloud_operator_inspection_config import load_inspection_configuration
from cloud_operator_saved_plan import load_saved_plan
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import identifier

DIRECTORY='whatsapp_cloud_setup_private'
FIELDS={'version','entry_unique_id','journal_directory','staging_directory','platform',
        'inspection_directory','inspection_digest'}
TARGET_FIELDS={'inspection_target_directory','inspection_target_digest'}


def _selected_bindings(value, root, entry_unique_id, platform):
    import hashlib
    if (type(value) is not dict or set(value)!={'version','bootstrap_digest','maintenance_directory','maintenance_digest'}
            or type(value['version']) is not int or value['version']!=1):raise ValueError()
    loaded=_private_file(root/'bootstrap.json')
    if hashlib.sha256(loaded[0]).hexdigest()!=value['bootstrap_digest']:raise ValueError()
    review=load_review_bootstrap(root,entry_unique_id,platform=platform)
    result=load_maintenance_configuration(value['maintenance_directory'],value['maintenance_digest'],review_bindings=review)
    if _private_file(root/'bootstrap.json')!=loaded:raise ValueError()
    return result


def initialize_maintenance_selection(directory, *, entry_unique_id, platform,
                                     maintenance_directory, maintenance_digest):
    """Trusted exclusive selection, not consent; existing selections need review."""
    try:
        root=Path(directory);identity=_private_directory(root)
        pin=review_bootstrap_identity(root,platform=platform)
        if pin['unique_id']!=entry_unique_id:raise ValueError()
        value=dict(version=1,bootstrap_digest=pin['bootstrap_digest'],
                   maintenance_directory=str(maintenance_directory),maintenance_digest=maintenance_digest)
        _selected_bindings(value,root,entry_unique_id,platform)
        if _private_directory(root)!=identity:raise ValueError()
        _write(root/'maintenance-selection.json',json.dumps(value,sort_keys=True,separators=(',',':')).encode())
    except Exception:
        raise ValueError('Private maintenance selection failed; retained state requires review') from None


def load_entry_bootstrap(directory,entry_unique_id,*,platform):
    """Fixed private selection only. Absence means disabled review, not consent."""
    try:
        root=Path(directory);identity=_private_directory(root)
        selection=root/'maintenance-selection.json'
        try:selection.lstat()
        except FileNotFoundError:
            result=load_review_bootstrap(root,entry_unique_id,platform=platform)
            # Do not silently miss a concurrent explicit activation.
            try:selection.lstat()
            except FileNotFoundError:pass
            else:raise ValueError()
        else:
            loaded=_private_file(selection)
            result=_selected_bindings(_decode(loaded[0]),root,entry_unique_id,platform)
            if _private_file(selection)!=loaded:raise ValueError()
        if _private_directory(root)!=identity:raise ValueError()
        return result
    except Exception:
        raise ValueError('Private entry bootstrap unavailable') from None


def _maintenance_bindings(document, review):
    """Validate a private proposal without recording consent or network I/O."""
    import copy
    from dataclasses import asdict
    from supervisor_transport import SupervisorBackupReviewTransport
    value=copy.deepcopy(document)
    fields={'version','plan_fingerprint','approval','standby_private_directory',
            'recovery_setup_directory','recovery_other_tokens','backup'}
    if (type(value) is not dict or set(value)!=fields or type(value['version']) is not int or value['version']!=1
            or type(review) is not dict or not TARGET_FIELDS<=set(review)
            or type(review.get('approval')) is not MaintenanceApproval or review['approval'].enabled):raise ValueError()
    saved=load_saved_plan(review['journal_directory'],platform=review['platform'])
    if value['plan_fingerprint']!=saved['plan_fingerprint']:raise ValueError()
    approval=value['approval']
    if type(approval) is not dict or set(approval)!=set(asdict(review['approval'])):raise ValueError()
    proposal=MaintenanceApproval(**approval)
    if proposal.plan_fingerprint!=saved['plan_fingerprint']:raise ValueError()
    descriptor=load_inspection_configuration(review['inspection_directory'],review['inspection_digest'],
        snapshot=saved['snapshot'],bindings=saved['bindings'],platform=review['platform'])
    from cloud_operator_inspection_config import review_inspection_pair
    target=load_inspection_configuration(review['inspection_target_directory'],review['inspection_target_digest'],
        snapshot=saved['snapshot'],bindings=saved['bindings'],platform=review['platform'])
    review_inspection_pair(descriptor,target,snapshot=saved['snapshot'],bindings=saved['bindings'],platform=review['platform'])
    for name in ('standby_private_directory','recovery_setup_directory'):
        if type(value[name]) is not str:raise ValueError()
        path=Path(value[name])
        if not path.is_absolute() or path!=path.resolve(strict=True):raise ValueError()
        _private_directory(path)
    from cloud_account_observation import _token
    tokens=value['recovery_other_tokens']
    if type(tokens) is not list or len(tokens)>128 or any(not _token(t) for t in tokens):raise ValueError()
    backup=value['backup']
    if (type(backup) is not dict or set(backup)!={'token','password','backup_slug','location','created_after','created_before'}
            or backup['backup_slug']!=proposal.recovery_reference
            or type(backup['password']) is not str or not 0<len(backup['password'])<=4096
            or type(backup['created_after']) is not int or type(backup['created_before']) is not int
            or not 0<=backup['created_after']<=backup['created_before']<=253402300799
            or backup['location'] is not None and backup['location']!='.local' and not identifier(backup['location'])):raise ValueError()
    SupervisorBackupReviewTransport(backup['token'],backup['backup_slug'])
    versions={r:dict(slug=b['slug'],version=saved['snapshot']['components'][r]['installed_version']) for r,b in saved['bindings'].items()}
    if any(type(v['version']) is not str for v in versions.values()):raise ValueError()
    return dict(review,approval=proposal,request=None,observe=None,preflight=None,maintenance_executor=True,
        supervisor_directory=descriptor['supervisor_directory'],
        standby_private_directory=value['standby_private_directory'],recovery_setup_directory=value['recovery_setup_directory'],
        recovery_other_tokens=tokens,backup_configuration=dict(backup,bindings=versions))


def initialize_maintenance_configuration(directory, document, *, review_bindings):
    """Exclusive private proposal write; return only its separate SHA-256 pin."""
    import hashlib
    try:
        raw=json.dumps(document,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        _maintenance_bindings(_decode(raw),review_bindings)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent=_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        identity=_private_directory(root)
        if _private_directory(root.parent)!=parent or _private_directory(root)!=identity:raise ValueError()
        _write(root/'maintenance.json',raw)
        return hashlib.sha256(raw).hexdigest()
    except Exception:
        raise ValueError('Private maintenance provisioning failed; retained state requires review') from None


def load_maintenance_configuration(directory, expected_digest, *, review_bindings):
    """Private initializer kwargs only; never print returned credentials.

    Preserves the exact stored window. Does not refresh or record consent,
    start listeners, send standby or advance the executor.
    """
    import hashlib
    from cloud_account_observation import _hex
    try:
        if not _hex(expected_digest,64):raise ValueError()
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'maintenance.json')
        if hashlib.sha256(loaded[0]).hexdigest()!=expected_digest:raise ValueError()
        result=_maintenance_bindings(_decode(loaded[0]),review_bindings)
        if _private_directory(root)!=identity or _private_file(root/'maintenance.json')!=loaded:raise ValueError()
        return result
    except Exception:
        raise ValueError('Private maintenance configuration unavailable') from None


def _parent(path, *, owner=0):
    info=path.lstat()
    if (path!=path.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid!=owner or info.st_mode&0o022):raise ValueError()
    return info.st_dev,info.st_ino,info.st_uid,info.st_mode


def _unavailable(*args,**kwargs):
    raise ValueError('Review bootstrap cannot execute maintenance operations')


def _bindings(value,entry_unique_id,platform):
    if (type(value) is not dict or type(value.get('version')) is not int or value['version'] not in (1,2)
            or set(value)!=(FIELDS if value['version']==1 else FIELDS|TARGET_FIELDS)
            or not identifier(entry_unique_id) or value['entry_unique_id']!=entry_unique_id
            or platform not in ('arm64','amd64') or value['platform']!=platform):raise ValueError()
    for key in ('journal_directory','staging_directory','inspection_directory'):
        if type(value[key]) is not str:raise ValueError()
        path=Path(value[key])
        if not path.is_absolute() or path!=path.resolve(strict=True):raise ValueError()
        _private_directory(path)
    saved=load_saved_plan(value['journal_directory'],platform=platform)
    load_inspection_configuration(value['inspection_directory'],value['inspection_digest'],
        snapshot=saved['snapshot'],bindings=saved['bindings'],platform=platform)
    target={}
    if value['version']==2:
        target={key:value[key] for key in TARGET_FIELDS}
        path=Path(target['inspection_target_directory'])
        if not path.is_absolute() or path!=path.resolve(strict=True):raise ValueError()
        load_inspection_configuration(path,target['inspection_target_digest'],
            snapshot=saved['snapshot'],bindings=saved['bindings'],platform=platform)
    # A stable, deliberately expired and disabled proposal cannot inherit an
    # older journal consent, be approved through the UI, or advance a rollout.
    approval=MaintenanceApproval('review_'+saved['plan_fingerprint'][:32],saved['plan_fingerprint'],
                                'unapproved_review',0,1,False)
    return dict(journal_directory=value['journal_directory'],staging_directory=value['staging_directory'],
        saved_plan_directory=value['journal_directory'],platform=platform,approval=approval,
        request=_unavailable,observe=_unavailable,preflight=_unavailable,
        inspection_directory=value['inspection_directory'],inspection_digest=value['inspection_digest'],**target)


def initialize_review_bootstrap(directory, *, entry_unique_id, journal_directory, staging_directory,
                                platform, inspection_directory, inspection_digest,
                                inspection_target_directory=None, inspection_target_digest=None):
    """Exclusive trusted installation; validate the saved plan and descriptor."""
    try:
        value=dict(version=1,entry_unique_id=entry_unique_id,journal_directory=str(journal_directory),
            staging_directory=str(staging_directory),platform=platform,
            inspection_directory=str(inspection_directory),inspection_digest=inspection_digest)
        if inspection_target_directory is not None or inspection_target_digest is not None:
            if inspection_target_directory is None or inspection_target_digest is None:raise ValueError()
            value.update(version=2,inspection_target_directory=str(inspection_target_directory),
                         inspection_target_digest=inspection_target_digest)
        _bindings(value,entry_unique_id,platform)
        raw=json.dumps(value,sort_keys=True,separators=(',',':')).encode();_decode(raw)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent=_parent(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        identity=_private_directory(root)
        if _parent(root.parent)!=parent or _private_directory(root)!=identity:raise ValueError()
        _write(root/'bootstrap.json',raw)
    except Exception:
        raise ValueError('Review bootstrap provisioning failed; existing state requires review') from None


def load_review_bootstrap(directory,entry_unique_id,*,platform):
    """Read only a fixed trusted installation location, without remote calls."""
    try:
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'bootstrap.json')
        result=_bindings(_decode(loaded[0]),entry_unique_id,platform)
        if _private_directory(root)!=identity or _private_file(root/'bootstrap.json')!=loaded:raise ValueError()
        return result
    except Exception:
        raise ValueError('Private review bootstrap unavailable') from None


def review_bootstrap_identity(directory, *, platform):
    """Validate the fixed bootstrap for entry creation; return no private paths."""
    try:
        import hashlib
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'bootstrap.json')
        value=_decode(loaded[0])
        _bindings(value,value['entry_unique_id'],platform)
        if _private_directory(root)!=identity or _private_file(root/'bootstrap.json')!=loaded:raise ValueError()
        return dict(unique_id=value['entry_unique_id'],bootstrap_digest=hashlib.sha256(loaded[0]).hexdigest())
    except Exception:
        raise ValueError('Private review bootstrap unavailable') from None
