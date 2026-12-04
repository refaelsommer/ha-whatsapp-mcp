"""Load only a fixed private participant file; no provisioning or admin access.

Trusted startup supplies account, directory and exact required roles. The socket
is always controller.sock in that same directory; JSON cannot select a URL/path.
"""
import json
import os
from pathlib import Path
import re
import stat

from cloud_maintenance_client import MaintenanceClient
from cloud_maintenance_gate import MaintenanceError, _id

ROLES = frozenset(('upload', 'provider', 'reconciliation', 'original', 'download', 'invocation'))


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result: raise ValueError()
        result[key] = value
    return result


def _load_tokens(directory, account, roles):
    root = fd = None
    try:
        _id(account)
        if (type(roles) not in (tuple, list) or not roles
                or any(type(role) is not str or role not in ROLES for role in roles)
                or len(set(roles)) != len(roles)): raise ValueError()
        path = os.fspath(directory)
        if type(path) is not str or not os.path.isabs(path) or os.path.normpath(path) != path:
            raise ValueError()
        root = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        info = os.fstat(root)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700: raise ValueError()
        fd = os.open('participants.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or not 0 < info.st_size <= 8192): raise ValueError()
        raw = os.read(fd, 8193)
        after = os.fstat(fd)
        if (len(raw) != info.st_size or (after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                != (info.st_size, info.st_mtime_ns, info.st_ctime_ns)): raise ValueError()
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if (type(value) is not dict or set(value) != {'version', 'account', 'participants'}
                or type(value['version']) is not int or value['version'] != 1
                or value['account'] != account or type(value['participants']) is not dict
                or set(value['participants']) != set(roles)): raise ValueError()
        tokens = list(value['participants'].values())
        if (any(type(token) is not str or re.fullmatch(r'[\x21-\x7e]{32,256}', token) is None for token in tokens)
                or len(set(tokens)) != len(tokens)): raise ValueError()
        return value['participants']
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise MaintenanceError('Maintenance configuration unavailable') from None
    finally:
        if fd is not None: os.close(fd)
        if root is not None: os.close(root)


def load_participants(directory, account, roles):
    tokens = _load_tokens(directory, account, roles)
    return {role: MaintenanceClient(Path(directory)/'controller.sock', tokens[role]) for role in roles}
