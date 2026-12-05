"""Explicit private status-credential provisioning/loading; never auto-enable."""
import json
import os
from pathlib import Path
import secrets
import stat

from cloud_account_observation import AccountObservationError, ROLES, _decode, _token
from cloud_maintenance_provision import _sync, _write
from cloud_maintenance_status import MaintenanceStatusRPC, MaintenanceStatusSocket


def _directory(path,owner):
    info=path.lstat()
    if (not path.is_absolute() or path!=path.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid!=owner or stat.S_IMODE(info.st_mode)!=0o700):raise ValueError()
    return info.st_dev,info.st_ino


def initialize_status(directory,account,*,client_uid):
    """Claim a new directory, generate a separate token, return no credentials.

    Caller runs as the intended maintenance owner. Existing/partial directories
    are neither overwritten nor repaired. This does not initialize a gate.
    """
    try:
        if account not in ROLES or type(client_uid) is not int or not 0<=client_uid<=2147483647:raise ValueError()
        path=Path(directory);_directory(path.parent,os.geteuid())
        path.mkdir(mode=0o700);_directory(path,os.geteuid());_sync(path.parent)
        value=dict(version=1,account=account,client_uid=client_uid,token=secrets.token_hex(32))
        _write(path/'credentials.json',json.dumps(value,sort_keys=True,separators=(',',':')).encode())
    except Exception:
        raise AccountObservationError('Status provisioning failed; existing state requires review') from None


def load_status(directory,account,*,owner_uid):
    """Return private binding to trusted caller only; never log or expose it."""
    fd=None
    try:
        if account not in ROLES or type(owner_uid) is not int or not 0<=owner_uid<=2147483647:raise ValueError()
        path=Path(directory);identity=_directory(path,owner_uid)
        target=path/'credentials.json'
        fd=os.open(target,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        def stamp(info):return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,info.st_mode,info.st_uid,info.st_nlink)
        before=os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid!=owner_uid or stat.S_IMODE(before.st_mode)!=0o600
                or before.st_nlink!=1 or not 0<before.st_size<=4096):raise ValueError()
        raw=os.read(fd,4097)
        if (len(raw)!=before.st_size or stamp(before)!=stamp(os.fstat(fd))
                or stamp(before)!=stamp(target.lstat()) or _directory(path,owner_uid)!=identity):raise ValueError()
        value=_decode(raw)
        if (type(value) is not dict or set(value)!={'version','account','client_uid','token'}
                or type(value['version']) is not int or value['version']!=1 or value['account']!=account
                or type(value['client_uid']) is not int or not 0<=value['client_uid']<=2147483647
                or not _token(value['token'])):raise ValueError()
        return value
    except Exception:
        raise AccountObservationError('Private status binding unavailable') from None
    finally:
        if fd is not None:os.close(fd)


def open_status(directory,account,gate):
    """Start only explicitly provisioned status service owned by this process."""
    server=None
    try:
        value=load_status(directory,account,owner_uid=os.geteuid())
        if gate.account!=account:raise ValueError()
        server=MaintenanceStatusSocket(Path(directory)/'status.sock',MaintenanceStatusRPC(gate,value['token']),
                                       client_uid=value['client_uid'])
        server.start()
        return server
    except Exception:
        if server is not None:server.close()
        raise AccountObservationError('Provisioned status listener unavailable') from None
