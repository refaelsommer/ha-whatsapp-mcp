"""Private, exact-object Docker inspection bindings for trusted operator startup.

Only local file/socket metadata is inspected during construction. No connections,
permission changes, discovery, rollout authority or credentials are created.
"""
import copy
import json
from pathlib import Path

from cloud_account_observation import _decode
from cloud_docker_inspection import DockerInspectionError, DockerInspectionTransport, NamedDockerInspectionTransport
from cloud_maintenance_provision import _write, _sync
from cloud_observation_service import _private_directory, _private_file


def _transport(value):
    if (type(value) is not dict or set(value) != {'version','mode','socket_path','owner_uid','api_version','bindings'}
            or type(value['version']) is not int or value['version'] != 1
            or value['mode'] not in ('id','name') or type(value['socket_path']) is not str):
        raise ValueError()
    cls = DockerInspectionTransport if value['mode'] == 'id' else NamedDockerInspectionTransport
    return cls(value['socket_path'], value['bindings'], owner_uid=value['owner_uid'],
               api_version=value['api_version'])


def initialize_operator_docker(directory, reviewed):
    """Exclusively save independently reviewed bindings; retain partial failures."""
    try:
        value=copy.deepcopy(reviewed)
        _transport(value)
        raw=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent=_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        identity=_private_directory(root)
        if _private_directory(root.parent)!=parent or _private_directory(root)!=identity:raise ValueError()
        _write(root/'docker.json',raw)
    except Exception:
        raise DockerInspectionError('Operator Docker provisioning failed; existing state requires review') from None


def load_operator_docker(directory, reviewed):
    """Reconstruct read-only transport against a separate trusted review, offline."""
    try:
        expected=copy.deepcopy(reviewed)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'docker.json')
        value=_decode(loaded[0])
        # Validate both shapes: Python equality alone treats bool and int alike.
        _transport(expected)
        transport=_transport(value)
        if value!=expected:raise ValueError()
        if _private_directory(root)!=identity or _private_file(root/'docker.json')!=loaded:raise ValueError()
        return transport
    except Exception:
        raise DockerInspectionError('Private operator Docker binding unavailable') from None
