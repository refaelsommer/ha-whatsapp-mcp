"""Private Supervisor credential binding for the explicitly scoped HA operator.

No environment discovery, requests, permission changes or returned credentials.
"""
import json
from pathlib import Path

from cloud_account_observation import ROLES, _decode
from cloud_maintenance_provision import _write, _sync
from cloud_observation_service import _private_directory, _private_file
from supervisor_transport import SupervisorInventoryTransport, SupervisorOperatorTransport, SupervisorTransportError


def _config(raw):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'version','slugs','token'}
            or type(value['version']) is not int or value['version']!=1
            or type(value['slugs']) is not dict or set(value['slugs'])!=set(ROLES)):raise ValueError()
    # The transport validates credential format and exact distinct app slugs offline.
    transport=SupervisorOperatorTransport(value['token'],[value['slugs'][r] for r in ROLES])
    return value,transport


def initialize_operator_supervisor(directory,*,token,slugs):
    """Exclusive private initialization; failure retains partial state for review."""
    try:
        raw=json.dumps(dict(version=1,slugs=slugs,token=token),sort_keys=True,separators=(',',':')).encode()
        _config(raw)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent_identity=_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        identity=_private_directory(root)
        if _private_directory(root.parent)!=parent_identity or _private_directory(root)!=identity:raise ValueError()
        _write(root/'supervisor.json',raw)
    except Exception:
        raise SupervisorTransportError('Operator Supervisor provisioning failed; existing state requires review') from None


def _load(directory,bindings,transport_type):
    """Load against independently supplied role/slug bindings; no network I/O."""
    try:
        if type(bindings) is not dict or set(bindings)!=set(ROLES):raise ValueError()
        expected={role:bindings[role]['slug'] for role in ROLES}
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'supervisor.json')
        value,transport=_config(loaded[0])
        if value['slugs']!=expected:raise ValueError()
        if _private_directory(root)!=identity or _private_file(root/'supervisor.json')!=loaded:raise ValueError()
        return transport_type(value['token'],[value['slugs'][r] for r in ROLES])
    except Exception:
        raise SupervisorTransportError('Private operator Supervisor binding unavailable') from None


def load_operator_supervisor(directory,bindings):
    """Journaled coordinator only: inventory plus bound install/update requests."""
    return _load(directory,bindings,SupervisorOperatorTransport)


def load_operator_inventory(directory,bindings):
    """Inspection only: exact app/store GET routes, no writes or job polling."""
    return _load(directory,bindings,SupervisorInventoryTransport)
