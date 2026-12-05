"""Root-private operator health bindings; no environment discovery or activation."""
import ipaddress
import json
from pathlib import Path
from urllib.parse import urlsplit

from cloud_account_observation import _decode
from cloud_maintenance_provision import _write, _sync
from cloud_observation_service import _private_directory, _private_file
from cloud_operator_health import OperatorHealthClient

ACCOUNTS=('person-a','person-b')


def _clients(raw):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'version','accounts'}
            or type(value['version']) is not int or value['version']!=1
            or type(value['accounts']) is not dict or set(value['accounts'])!=set(ACCOUNTS)):
        raise ValueError()
    clients={};tokens=set();endpoints=set()
    for account in ACCOUNTS:
        item=value['accounts'][account]
        if (type(item) is not dict or set(item)!={'url','ca_pem','token'}
                or any(type(v) is not str for v in item.values())):raise ValueError()
        client=OperatorHealthClient(account,**item)
        parsed=urlsplit(item['url'])
        endpoint=(str(ipaddress.ip_address(parsed.hostname)),parsed.port or 443)
        if item['token'] in tokens or endpoint in endpoints:raise ValueError()
        tokens.add(item['token']);endpoints.add(endpoint);clients[account]=client
    return value,clients


def initialize_operator_health(directory,accounts):
    """Exclusive provisioning; keep existing/partial state for explicit review."""
    try:
        raw=json.dumps(dict(version=1,accounts=accounts),sort_keys=True,separators=(',',':')).encode()
        _clients(raw)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent=_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        identity=_private_directory(root)
        if _private_directory(root.parent)!=parent or _private_directory(root)!=identity:raise ValueError()
        _write(root/'health.json',raw)
    except Exception:
        raise ValueError('Private health provisioning failed; existing state requires review') from None


def load_operator_health(directory,expected_urls):
    """Load both accounts against separately reviewed URLs, without network I/O."""
    try:
        if (type(expected_urls) is not dict or set(expected_urls)!=set(ACCOUNTS)
                or any(type(value) is not str for value in expected_urls.values())):raise ValueError()
        expected=dict(expected_urls)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'health.json')
        config,clients=_clients(loaded[0])
        if {role:item['url'] for role,item in config['accounts'].items()}!=expected:raise ValueError()
        if _private_directory(root)!=identity or _private_file(root/'health.json')!=loaded:raise ValueError()
        return clients
    except Exception:
        raise ValueError('Private operator health configuration unavailable') from None
