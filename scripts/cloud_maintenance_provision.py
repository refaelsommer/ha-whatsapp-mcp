"""Explicit local provisioning; never invoked implicitly by HA or MCP.

Fresh initialization creates closed admission. Existing/partial roots are never
replaced or repaired automatically. Trusted startup supplies the exact component
roles; the completion marker cannot expand that configuration.
"""
import json
import os
from pathlib import Path
import secrets
import stat

from cloud_maintenance_config import _load_tokens
from cloud_maintenance_controller import MaintenanceController, _ROLES
from cloud_maintenance_gate import MaintenanceError, MaintenanceGate, _id


def _manifest(account, components):
    _id(account)
    if type(components) is not dict or (not components and account != 'gateway') or not set(components) <= set(_ROLES):
        raise MaintenanceError('Invalid maintenance provisioning configuration')
    for name, roles in components.items():
        if (type(roles) not in (tuple, list) or any(type(role) is not str for role in roles)
                or len(set(roles)) != len(roles) or set(roles) not in _ROLES[name]):
            raise MaintenanceError('Invalid maintenance provisioning configuration')
    return json.dumps({'version': 1, 'account': account,
        'components': {name: sorted(roles) for name, roles in components.items()}},
        sort_keys=True, separators=(',', ':')).encode()


def _private_directory(path):
    info = path.lstat()
    if (not path.is_absolute() or path != path.resolve(strict=True)
            or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise MaintenanceError('Private maintenance directory required')


def _sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def _write(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb', closefd=False) as stream:
            stream.write(data); stream.flush(); os.fsync(fd)
    finally: os.close(fd)
    _sync(path.parent)


def initialize(directory, account, components):
    """Create a new private tree only. Returns no credentials or authorization."""
    manifest = _manifest(account, components)
    try:
        root = Path(directory)
        _private_directory(root.parent)
        # Atomic exclusive claim. An interrupted tree must be reviewed, never
        # retried as fresh initialization or deleted by this function.
        root.mkdir(mode=0o700)
        _private_directory(root)
        _sync(root.parent)
        gate = MaintenanceGate(root/'gate', account, initialize=True)
        gate.close(); _sync(root/'gate'); _sync(root)
        tokens = set()
        for name, roles in components.items():
            folder = root/name; folder.mkdir(mode=0o700); _sync(root)
            credentials = {}
            for role in roles:
                token = secrets.token_hex(32)
                if token in tokens: raise MaintenanceError('Credential generation failed')
                tokens.add(token); credentials[role] = token
            _write(folder/'participants.json', json.dumps({'version': 1,
                'account': account, 'participants': credentials}, separators=(',', ':')).encode())
        if 'publisher' in components:
            from invocation_queue import InvocationQueue
            queue = InvocationQueue(root/'invocations', account, initialize=True)
            queue.close(); _sync(root/'invocations'); _sync(root)
        # Last write: incomplete initialization cannot be used as ready state.
        _write(root/'complete.json', manifest)
    except Exception:
        raise MaintenanceError('Maintenance initialization failed; existing state requires review') from None


def open_controller(directory, account, components, *, recover_stale=False):
    """Open exact pre-provisioned state; never initialize, repair or release."""
    expected = _manifest(account, components)
    try:
        root = Path(directory); _private_directory(root)
        fd = os.open(root/'complete.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                    or info.st_size != len(expected) or os.read(fd, len(expected)+1) != expected):
                raise ValueError()
        finally: os.close(fd)
        endpoints = {name: {'directory': root/name,
            'participants': _load_tokens(root/name, account, roles)} for name, roles in components.items()}
        return MaintenanceController(root/'gate', account, endpoints, recover_stale=recover_stale)
    except Exception:
        raise MaintenanceError('Provisioned maintenance controller unavailable') from None
