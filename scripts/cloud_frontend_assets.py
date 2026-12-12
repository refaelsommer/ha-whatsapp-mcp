"""Read only the four verified public modules from a packaged HA integration.

Returns bounded immutable bytes, not a directory to expose through HTTP. Manifest
hashes detect corruption; trust in the installed source remains external.
"""
import hashlib
import json
import os
from pathlib import Path
import stat

from cloud_artifact_check import unique_pairs

MODULES=('panel.mjs','supervisor-read.mjs','coordinator.mjs','maintenance-panel.mjs')
MAX_MODULE_BYTES=1024*1024


def frontend_revision(modules):
    digest = hashlib.sha256()
    for name, data in sorted(modules.items()):
        digest.update(name.encode() + b"\0")
        digest.update(data)
    return digest.hexdigest()


def _directory(path):
    info=path.lstat()
    if (path!=path.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid!=os.geteuid() or info.st_mode&0o022):raise ValueError()
    return info.st_dev,info.st_ino,info.st_uid,info.st_mode


def _read(path,limit):
    fd=None
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        def stamp(info):
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
                    or info.st_mode&0o022 or info.st_nlink!=1 or not 0<info.st_size<=limit):raise ValueError()
            return info.st_dev,info.st_ino,info.st_uid,info.st_mode,info.st_nlink,info.st_size,info.st_mtime_ns,info.st_ctime_ns
        before=stamp(os.fstat(fd));raw=bytearray()
        while len(raw)<=limit:
            data=os.read(fd,min(65536,limit+1-len(raw)))
            if not data:break
            raw.extend(data)
        if len(raw)!=before[5] or stamp(os.fstat(fd))!=before or stamp(path.lstat())!=before:raise ValueError()
        return bytes(raw),before
    finally:
        if fd is not None:os.close(fd)


def load_frontend_assets(directory):
    """Executor-only local reads; never load credentials, routes or private state."""
    try:
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        root_identity=_directory(root)
        manifest_raw,manifest_identity=_read(root/'frontend-manifest.json',16384)
        value=json.loads(manifest_raw.decode('utf-8'),object_pairs_hook=unique_pairs)
        if (type(value) is not dict or set(value)!={'revision','entrypoint','sha256'}
                or type(value['revision']) is not str or len(value['revision'])!=64
                or any(c not in '0123456789abcdef' for c in value['revision'])
                or value['entrypoint']!='panel.mjs' or type(value['sha256']) is not dict
                or set(value['sha256'])!=set(MODULES)):raise ValueError()
        frontend=root/'frontend';front_identity=_directory(frontend)
        target=frontend/value['revision'];target_identity=_directory(target)
        modules={};identities={}
        for name in MODULES:
            data,identity=_read(target/name,MAX_MODULE_BYTES)
            data.decode('utf-8')
            if hashlib.sha256(data).hexdigest()!=value['sha256'][name]:raise ValueError()
            modules[name]=data;identities[name]=identity
        revision=frontend_revision(modules)
        if revision!=value['revision']:raise ValueError()
        if (_directory(root)!=root_identity or _directory(frontend)!=front_identity
                or _directory(target)!=target_identity
                or _read(root/'frontend-manifest.json',16384)!=(manifest_raw,manifest_identity)):raise ValueError()
        for name in MODULES:
            if _read(target/name,MAX_MODULE_BYTES)!=(modules[name],identities[name]):raise ValueError()
        return dict(revision=revision,modules=modules)
    except Exception:
        raise ValueError('Packaged setup frontend unavailable or inconsistent') from None
