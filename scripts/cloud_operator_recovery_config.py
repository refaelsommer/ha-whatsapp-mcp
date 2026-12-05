"""Root-private recovery clients bound to independently reviewed deployment inputs."""
import hashlib
import hmac
import ipaddress
import re
import json
from pathlib import Path
from urllib.parse import urlsplit

from cloud_account_observation import ROLES, _decode, _token
from cloud_maintenance_provision import _write, _sync
from cloud_observation_service import _private_directory, _private_file
from cloud_recovery_transport import RecoveryClient, RecoveryTransport
from cloud_recovery_inventory import reviewed_device_bindings


def _clients(raw, reviewed, other_tokens):
    value = _decode(raw)
    if (type(value) is not dict or set(value) != {'version','accounts'}
            or type(value['version']) is not int or value['version'] != 1
            or type(value['accounts']) is not dict or set(value['accounts']) != set(ROLES)
            or type(reviewed) is not dict or set(reviewed) != set(ROLES)
            or type(other_tokens) not in (tuple,list) or any(not _token(t) for t in other_tokens)):
        raise ValueError()
    clients = {}; endpoints = set(); tokens = set(other_tokens)
    for role in ROLES:
        item = value['accounts'][role]; expected = reviewed[role]
        if (type(item) is not dict or set(item) != {'url','ca_pem','token'}
                or any(type(v) is not str for v in item.values())
                or type(expected) is not dict or set(expected) != {'url','features','artifact_digest','profile_digest'}
                or item['url'] != expected['url'] or item['token'] in tokens):
            raise ValueError()
        transport = RecoveryTransport(item['url'], item['ca_pem'])
        client = RecoveryClient(role, expected['features'], expected['artifact_digest'],
                                expected['profile_digest'], item['token'], transport)
        parsed = urlsplit(item['url'])
        endpoint = (str(ipaddress.ip_address(parsed.hostname)), parsed.port or 443)
        if endpoint in endpoints: raise ValueError()
        tokens.add(item['token']); endpoints.add(endpoint); clients[role] = client
    return clients


def _configuration(raw, reviewed, other_tokens, expected_digest=None):
    """Version 2 identity bindings require a separately retained exact-file pin."""
    value=_decode(raw)
    if type(value) is not dict or type(value.get('version')) is not int:raise ValueError()
    digest=hashlib.sha256(raw).hexdigest()
    if expected_digest is not None:
        if (type(expected_digest) is not str or re.fullmatch(r'[a-f0-9]{64}',expected_digest) is None
                or not hmac.compare_digest(digest,expected_digest)):raise ValueError()
    devices=None
    if value['version']==2:
        if set(value)!={'version','accounts','device_jids'} or expected_digest is None:raise ValueError()
        devices=reviewed_device_bindings(value['device_jids'])
        legacy=json.dumps(dict(version=1,accounts=value['accounts']),sort_keys=True,separators=(',',':')).encode()
    else:legacy=raw
    clients=_clients(legacy,reviewed,other_tokens)
    return dict(clients=clients,device_jids=devices,configuration_digest=digest)


def initialize_operator_recovery(directory, accounts, reviewed, *, other_tokens, device_jids=None):
    """Exclusive offline provisioning; preserve partial state for explicit review."""
    try:
        value=dict(version=1,accounts=accounts)
        if device_jids is not None:value=dict(version=2,accounts=accounts,device_jids=reviewed_device_bindings(device_jids))
        raw=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
        digest=hashlib.sha256(raw).hexdigest()
        _configuration(raw,reviewed,other_tokens,digest)
        root = Path(directory)
        if not root.is_absolute(): raise ValueError()
        parent = _private_directory(root.parent)
        root.mkdir(mode=0o700); _sync(root.parent)
        identity = _private_directory(root)
        if _private_directory(root.parent) != parent or _private_directory(root) != identity: raise ValueError()
        _write(root/'recovery.json', raw)
        return digest
    except Exception:
        raise ValueError('Private recovery client provisioning failed; existing state requires review') from None


def load_operator_recovery_configuration(directory, reviewed, *, other_tokens, expected_digest=None):
    """Offline clients only. Expected software/profile/URLs never come from this file."""
    try:
        root = Path(directory)
        if not root.is_absolute(): raise ValueError()
        identity = _private_directory(root)
        loaded = _private_file(root/'recovery.json')
        configuration = _configuration(loaded[0], reviewed, other_tokens,expected_digest)
        if _private_directory(root) != identity or _private_file(root/'recovery.json') != loaded: raise ValueError()
        return configuration
    except Exception:
        raise ValueError('Private operator recovery configuration unavailable') from None


def load_operator_recovery(directory, reviewed, *, other_tokens):
    """Legacy version-1 loader; never silently discard persisted device bindings."""
    return load_operator_recovery_configuration(directory,reviewed,other_tokens=other_tokens)['clients']
