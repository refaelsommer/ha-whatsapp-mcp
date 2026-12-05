"""Private operator callback TLS configuration, loaded only by trusted startup.

Explicit directories only; no discovery, credential output, consent or sockets.
The installer supplies independently reviewed tokens and matching certificates.
"""
import ipaddress
import json
from pathlib import Path
import ssl

from cloud_account_observation import ROLES, _decode, _token
from cloud_maintenance_provision import _write, _sync
from cloud_observation_provision import _verify_tls
from cloud_observation_service import _private_directory, _private_file

FILES=('tls-cert.pem','tls-key.pem','callback.json')


def _config(raw,role):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'version','account','host','port',
            'callback_token','parent_control_token','observation_token'}
            or type(value['version']) is not int or value['version']!=1 or value['account']!=role
            or type(value['host']) is not str or type(value['port']) is not int
            or not 1<=value['port']<=65535):raise ValueError()
    ip=ipaddress.ip_address(value['host'])
    if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast:raise ValueError()
    tokens=[value[k] for k in ('callback_token','parent_control_token','observation_token')]
    if any(not _token(t) for t in tokens) or len(set(tokens))!=3:raise ValueError()
    return value


def _root(directory):
    path=Path(directory)
    if not path.is_absolute():raise ValueError()
    return path,_private_directory(path)


def initialize_operator_callback(directory,account,*,host,port,certificate,private_key,
                                 callback_token,parent_control_token,observation_token):
    """Exclusively provision one role below an existing private root; no listener."""
    try:
        root,identity=_root(directory)
        if account not in ROLES:raise ValueError()
        value=dict(version=1,account=account,host=host,port=port,callback_token=callback_token,
                   parent_control_token=parent_control_token,observation_token=observation_token)
        raw=json.dumps(value,sort_keys=True,separators=(',',':')).encode();_config(raw,account)
        if any(type(v) is not bytes or not 0<len(v)<=1024*1024 for v in (certificate,private_key)):raise ValueError()
        target=root/account;target.mkdir(mode=0o700);_sync(root)
        target_identity=_private_directory(target)
        _write(target/'tls-cert.pem',certificate);_write(target/'tls-key.pem',private_key)
        _verify_tls(target,certificate,host)
        if (_root(root)[1]!=identity or _private_directory(target)!=target_identity
                or _private_file(target/'tls-cert.pem')[0]!=certificate
                or _private_file(target/'tls-key.pem')[0]!=private_key):raise ValueError()
        _write(target/'callback.json',raw)
    except Exception:
        raise ValueError('Operator callback provisioning failed; existing state requires review') from None


def load_operator_callbacks(directory):
    """Return exactly three validated server bindings; never start listeners."""
    try:
        root,identity=_root(directory);loaded={};result={};identities={}
        for role in ROLES:
            target=root/role;identities[role]=_private_directory(target)
            material={name:_private_file(target/name) for name in FILES};loaded[role]=material
            value=_config(material['callback.json'][0],role)
            _verify_tls(target,material['tls-cert.pem'][0],value['host'])
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version=ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(target/'tls-cert.pem',target/'tls-key.pem',password=lambda:b'')
            result[role]={k:v for k,v in value.items() if k not in ('version','account')}
            result[role]['tls_context']=context
        if len({v['callback_token'] for v in result.values()})!=len(ROLES):raise ValueError()
        if len({(v['host'],v['port']) for v in result.values()})!=len(ROLES):raise ValueError()
        if _root(root)[1]!=identity:raise ValueError()
        for role in ROLES:
            if (_private_directory(root/role)!=identities[role]
                    or any(_private_file(root/role/name)!=loaded[role][name] for name in FILES)):raise ValueError()
        return result
    except Exception:
        raise ValueError('Private operator callback configuration unavailable') from None
