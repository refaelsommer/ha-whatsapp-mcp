"""Private restart bootstrap for the setup review, never rollout execution.

A trusted installer explicitly provisions this file. It contains local paths and
pins, not credentials or approval. Missing/invalid files fail without discovery.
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
