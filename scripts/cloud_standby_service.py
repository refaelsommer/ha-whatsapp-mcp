"""Root-owned standby material and explicit listener ownership.

No option/env discovery, credential output, permission creation or automatic
repair. Trusted startup supplies reviewed software/features and a bounded live
authorization callback; the caller retains this service through parent cleanup.
"""
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import stat

from cloud_account_observation import ROLES, _decode, _token
from cloud_maintenance_provision import _sync, _write
from cloud_observation_provision import _verify_tls
from cloud_observation_service import _private_directory, _private_file
from cloud_protected_inventory import observation_profile
from cloud_standby_request import ParentStandbyRequests, StandbyRequestError
from cloud_standby_transport import StandbyServer

FILES = ('tls-cert.pem', 'tls-key.pem', 'service.json')


def _root(data_root, account):
    root = Path(data_root)
    info = root.lstat()
    if (os.geteuid() != 0 or account not in ROLES or not root.is_absolute()
            or root != root.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o022):
        raise ValueError()
    return root, (info.st_dev, info.st_ino)


def _config(raw, account):
    config = _decode(raw)
    if (type(config) is not dict or set(config) != {'version','account','bind_host','bind_port','token'}
            or type(config['version']) is not int or config['version'] != 1
            or config['account'] != account or not _token(config['token'])
            or type(config['bind_host']) is not str or type(config['bind_port']) is not int
            or not 1 <= config['bind_port'] <= 65535):
        raise ValueError()
    ip = ipaddress.ip_address(config['bind_host'])
    if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast:
        raise ValueError()
    return config


def _observation(root, account):
    directory = root/'cloud-observation'
    identity = _private_directory(directory)
    loaded = _private_file(directory/'service.json')
    config = _config(loaded[0], account)
    return identity, loaded, config


def initialize_standby(data_root, account, *, bind_host, bind_port, certificate, private_key):
    """Exclusive private initialization; no networking or approval side effects."""
    try:
        root, identity = _root(data_root, account)
        observation = _observation(root, account)
        config = dict(version=1, account=account, bind_host=bind_host, bind_port=bind_port,
                      token=secrets.token_hex(32))
        _config(json.dumps(config).encode(), account)
        if config['token'] == observation[2]['token']:raise ValueError()
        if any(type(value) is not bytes or not 0 < len(value) <= 1024*1024
               for value in (certificate, private_key)):raise ValueError()
        directory = root/'cloud-standby'
        directory.mkdir(mode=0o700);_sync(root)
        _private_directory(directory)
        _write(directory/'tls-cert.pem', certificate)
        _write(directory/'tls-key.pem', private_key)
        _verify_tls(directory, certificate, str(ipaddress.ip_address(bind_host)))
        if _root(root, account)[1] != identity or _observation(root, account) != observation:
            raise ValueError()
        _write(directory/'service.json', json.dumps(config,sort_keys=True,separators=(',',':')).encode())
    except Exception:
        raise StandbyRequestError('Standby provisioning failed; existing state requires review') from None


class StandbyService:
    def __init__(self, server, requests):
        self._server, self._requests = server, requests
        self._closed = False

    @property
    def requests(self):return self._requests

    @property
    def address(self):return self._server.address

    def check(self):
        if self._closed:raise StandbyRequestError('Standby service closed')
        self._server.check()

    def close(self):
        if self._closed:return
        # Invalidate status before tearing down the endpoint. Never resume work.
        self._requests.close()
        self._server.close()
        self._closed = True


def open_standby(data_root, account, artifact_digest, features, authorize):
    """Validate immutable private material, then explicitly open the listener.

    Observation must already be provisioned for this account. This does not start
    workers, release admission or obtain consent. The profile is derived from the
    same software/inventory inputs as observation, never from a client request.
    """
    server = requests = None
    try:
        root, identity = _root(data_root, account)
        if not callable(authorize) or (account != 'gateway' and features.get('managed') is not True):
            raise ValueError()
        profile = observation_profile(account, features, artifact_digest,
            root_owner=0, traversable_directories=True)['profile_digest']
        observation = _observation(root, account)
        directory = root/'cloud-standby';directory_identity = _private_directory(directory)
        loaded = {name:_private_file(directory/name) for name in FILES}
        config = _config(loaded['service.json'][0], account)
        if config['token'] == observation[2]['token']:raise ValueError()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(directory/'tls-cert.pem',directory/'tls-key.pem',password=lambda:b'')
        _verify_tls(directory, loaded['tls-cert.pem'][0], str(ipaddress.ip_address(config['bind_host'])))
        if (_root(root, account)[1] != identity or _private_directory(directory) != directory_identity
                or _observation(root, account) != observation
                or any(_private_file(directory/name) != loaded[name] for name in FILES)):
            raise ValueError()
        requests = ParentStandbyRequests(account, profile, config['token'], observation[2]['token'], authorize)
        server = StandbyServer(config['bind_host'],config['bind_port'],context,requests)
        server.start()
        return StandbyService(server, requests)
    except Exception:
        if requests is not None:requests.close()
        if server is not None:
            try:server.close()
            except Exception:
                raise StandbyRequestError('Standby listener cleanup requires review') from None
        raise StandbyRequestError('Provisioned standby service unavailable') from None
