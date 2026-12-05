"""Private operator client bindings and preservation collector construction.

Only trusted installer/startup code calls these functions. No discovery, network
calls during construction, runtime image attestation or approval is implied.
Expected software profiles must be supplied independently of this credential file.
"""
import ipaddress
import json
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit

from cloud_account_observation import AccountObservationClient,AccountObservationError,_decode,_hex,_token
from cloud_artifact_check import COMPONENTS
from cloud_maintenance_provision import _write,_sync
from cloud_observation_service import _private_directory,_private_file
from cloud_observation_transport import ObservationTransport
from cloud_remote_preservation import RemotePreservationCollector


FILES=('clients.json','preservation.key')


def _bindings(value):
    if type(value) is not dict or set(value)!=set(COMPONENTS):raise ValueError()
    endpoints=set();tokens=set();result={}
    for role in COMPONENTS:
        item=value[role]
        if (type(item) is not dict or set(item)!={'url','ca_pem','token'}
                or type(item['url']) is not str or type(item['ca_pem']) is not str
                or not _token(item['token'])):raise ValueError()
        parsed=urlsplit(item['url']);ip=ipaddress.ip_address(parsed.hostname)
        if (not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast
                or parsed.port is None or not 1<=parsed.port<=65535):raise ValueError()
        endpoint=(str(ip),parsed.port)
        if endpoint in endpoints or item['token'] in tokens:raise ValueError()
        endpoints.add(endpoint);tokens.add(item['token'])
        # Strict URL/CA parsing without opening a socket.
        ObservationTransport(item['url'],item['ca_pem'])
        result[role]=dict(item)
    return result


def initialize_client_bindings(directory,bindings):
    """Exclusively write a new root-private binding directory; no returned secrets."""
    try:
        if os.geteuid()!=0:raise ValueError()
        value=dict(version=1,accounts=_bindings(bindings))
        raw=json.dumps(value,sort_keys=True,separators=(',',':')).encode()
        _decode(raw)  # Enforce the same 16 KiB bound used by the loader.
        root=Path(directory);_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        _write(root/'preservation.key',secrets.token_bytes(32))
        _write(root/'clients.json',raw)
    except Exception:
        raise AccountObservationError('Private observation client provisioning failed; existing state requires review') from None


def open_preservation_collector(directory,request,host_bindings,expected_profiles):
    """Load exact private files and construct clients; perform no remote reads."""
    try:
        if (os.geteuid()!=0 or type(expected_profiles) is not dict or set(expected_profiles)!=set(COMPONENTS)
                or any(not _hex(value,64) for value in expected_profiles.values())):raise ValueError()
        profiles=dict(expected_profiles)
        root=Path(directory);identity=_private_directory(root)
        loaded={name:_private_file(root/name) for name in FILES}
        value=_decode(loaded['clients.json'][0]);key=loaded['preservation.key'][0]
        if (type(value) is not dict or set(value)!={'version','accounts'}
                or type(value['version']) is not int or value['version']!=1 or len(key)!=32):raise ValueError()
        bindings=_bindings(value['accounts'])
        clients={role:AccountObservationClient(role,profiles[role],item['token'],
            ObservationTransport(item['url'],item['ca_pem'])) for role,item in bindings.items()}
        if _private_directory(root)!=identity or any(_private_file(root/name)!=loaded[name] for name in FILES):raise ValueError()
        return RemotePreservationCollector(request,host_bindings,clients,key)
    except Exception:
        raise AccountObservationError('Private observation client bindings unavailable') from None
