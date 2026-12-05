"""Explicit root-owned recovery service; never auto-enabled or publicly exposed."""
import json
import secrets
import ssl

from cloud_observation_service import _private_directory, _private_file
from cloud_standby_service import _root, _config, _observation
from cloud_observation_provision import _verify_tls
from cloud_maintenance_provision import _write, _sync
from cloud_maintenance_status_config import load_status
from cloud_recovery_inventory import recovery_inventory
from cloud_account_recovery import AccountRecoverySource
from cloud_recovery_jobs import RecoveryJobs
from cloud_recovery_rpc import RecoveryRPC, RecoveryRPCError
from cloud_recovery_transport import RecoveryServer
from cloud_account_observation import _token, ROLES

FILES = ('service.json', 'tls-cert.pem', 'tls-key.pem')


def _bindings(root, account, other_tokens):
    if type(other_tokens) not in (tuple, list) or any(not _token(t) for t in other_tokens): raise ValueError()
    observation = _observation(root, account)
    preservation = _private_file(root/'cloud-observation/preservation.key')
    if len(preservation[0]) != 32: raise ValueError()
    status = load_status(root/'cloud-maintenance/observation', account, owner_uid=65532)
    if status['client_uid'] != 0: raise ValueError()
    return observation, preservation, status, tuple(other_tokens)+(observation[2]['token'], status['token'])


def initialize_recovery(data_root, account, *, bind_host, bind_port, certificate, private_key, other_tokens):
    """Exclusive offline initialization. Existing/partial state is never replaced."""
    try:
        root, identity = _root(data_root, account)
        bindings = _bindings(root, account, other_tokens)
        config = dict(version=1, account=account, bind_host=bind_host, bind_port=bind_port, token=secrets.token_hex(32))
        _config(json.dumps(config).encode(), account)
        if config['token'] in bindings[3]: raise ValueError()
        if any(type(v) is not bytes or not 0 < len(v) <= 1024*1024 for v in (certificate, private_key)): raise ValueError()
        directory = root/'cloud-recovery'
        directory.mkdir(mode=0o700); _sync(root)
        _private_directory(directory)
        _write(directory/'tls-cert.pem', certificate); _write(directory/'tls-key.pem', private_key)
        _verify_tls(directory, certificate, bind_host)
        if _root(root, account)[1] != identity or _bindings(root, account, other_tokens) != bindings: raise ValueError()
        _write(directory/'service.json', json.dumps(config, sort_keys=True, separators=(',', ':')).encode())
    except Exception:
        raise RecoveryRPCError('Recovery provisioning failed; existing state requires review') from None


def open_recovery(data_root, account, artifact_digest, features, *, other_tokens):
    """Open only existing validated material. No collection starts until requested.

    The caller owns the returned server through shutdown and must include all
    other service tokens for separation checks. No maintenance hold is acquired.
    """
    server = owner = None
    try:
        root, identity = _root(data_root, account)
        if account != 'gateway' and features.get('managed') is not True: raise ValueError()
        bindings = _bindings(root, account, other_tokens)
        directory = root/'cloud-recovery'; directory_id = _private_directory(directory)
        loaded = {name: _private_file(directory/name) for name in FILES}
        config = _config(loaded['service.json'][0], account)
        if config['token'] in bindings[3]: raise ValueError()
        catalog = recovery_inventory(account, features, artifact_digest)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(directory/'tls-cert.pem', directory/'tls-key.pem', password=lambda:b'')
        _verify_tls(directory, loaded['tls-cert.pem'][0], config['bind_host'])
        if (_root(root, account)[1] != identity or _private_directory(directory) != directory_id
                or _bindings(root, account, other_tokens) != bindings
                or any(_private_file(directory/name) != loaded[name] for name in FILES)): raise ValueError()
        source = AccountRecoverySource(root, account, features, artifact_digest, catalog['profile_digest'],
                                       bindings[1][0], bindings[2]['token'])
        owner = RecoveryJobs(source)
        rpc = RecoveryRPC(owner, config['token'], other_tokens=bindings[3])
        server = RecoveryServer(config['bind_host'], config['bind_port'], context, rpc)
        server.start()
        return server
    except Exception:
        if server is not None: server.close()
        elif owner is not None: owner.close()
        raise RecoveryRPCError('Provisioned recovery service unavailable') from None


def _activation(raw, account):
    from cloud_account_observation import _decode
    value = _decode(raw)
    if (type(value) is not dict or set(value) != {'version','account','enabled','other_tokens'}
            or type(value['version']) is not int or value['version'] != 1
            or value['account'] != account or value['enabled'] is not True
            or type(value['other_tokens']) is not list or len(value['other_tokens']) > 32
            or any(not _token(t) for t in value['other_tokens'])
            or len(set(value['other_tokens'])) != len(value['other_tokens'])):
        raise ValueError()
    return tuple(value['other_tokens'])


def initialize_recovery_activation(data_root, account, *, other_tokens):
    """Explicit exclusive activation marker; no listener or live collection."""
    try:
        root, identity = _root(data_root, account)
        if type(other_tokens) not in (tuple,list): raise ValueError()
        raw = json.dumps(dict(version=1,account=account,enabled=True,other_tokens=list(other_tokens)),
                         sort_keys=True,separators=(',',':')).encode()
        tokens = _activation(raw,account)
        bindings = _bindings(root,account,tokens)
        directory = root/'cloud-recovery'; directory_id = _private_directory(directory)
        loaded = {name:_private_file(directory/name) for name in FILES}
        config = _config(loaded['service.json'][0],account)
        if config['token'] in bindings[3]: raise ValueError()
        _verify_tls(directory,loaded['tls-cert.pem'][0],config['bind_host'])
        if (_root(root,account)[1] != identity or _private_directory(directory) != directory_id
                or _bindings(root,account,tokens) != bindings
                or any(_private_file(directory/name) != loaded[name] for name in FILES)): raise ValueError()
        _write(directory/'activation.json',raw)
    except Exception:
        raise RecoveryRPCError('Recovery activation provisioning failed; existing state requires review') from None


def load_recovery_activation(data_root, account):
    """Absent explicit marker stays disabled; malformed/private state fails closed."""
    from pathlib import Path
    try:
        root = Path(data_root)
        if not root.is_absolute() or account not in ROLES: raise ValueError()
        target = root/'cloud-recovery/activation.json'
        try: target.lstat()
        except FileNotFoundError: return None
        root, identity = _root(root,account)
        directory_id = _private_directory(target.parent)
        loaded = _private_file(target)
        tokens = _activation(loaded[0],account)
        if (_root(root,account)[1] != identity or _private_directory(target.parent) != directory_id
                or _private_file(target) != loaded): raise ValueError()
        return tokens
    except Exception:
        raise RecoveryRPCError('Private recovery activation unavailable') from None
