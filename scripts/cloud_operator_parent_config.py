"""Private saved parent endpoints paired with operator callback credentials.

Construction is offline. Only the separate identity bootstrap performs reads.
"""
import json

from cloud_account_observation import ROLES, _decode, _hex
from cloud_maintenance_provision import _write
from cloud_observation_service import _private_directory, _private_file
from cloud_operator_callback_config import _root, _config
from cloud_standby_transport import StandbyClient, StandbyTransport

FILES=('parent-ca.pem','parent.json')


def _parent(raw,ca,role):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'version','account','url','profile_digest'}
            or type(value['version']) is not int or value['version']!=1 or value['account']!=role
            or not _hex(value['profile_digest'],64) or type(value['url']) is not str):raise ValueError()
    return value,StandbyTransport(value['url'],ca.decode('ascii'))


def initialize_operator_parent(directory,account,*,url,profile_digest,ca_pem):
    """Add one reviewed endpoint exclusively to an existing callback role folder."""
    try:
        root,identity=_root(directory)
        if account not in ROLES:raise ValueError()
        target=root/account;target_identity=_private_directory(target)
        callback=_private_file(target/'callback.json');_config(callback[0],account)
        if type(ca_pem) is not bytes or not 0<len(ca_pem)<=1024*1024:raise ValueError()
        raw=json.dumps(dict(version=1,account=account,url=url,profile_digest=profile_digest),
                       sort_keys=True,separators=(',',':')).encode()
        _parent(raw,ca_pem,account)
        for name in FILES:
            try:(target/name).lstat()
            except FileNotFoundError:continue
            raise ValueError()
        _write(target/'parent-ca.pem',ca_pem)
        if (_root(root)[1]!=identity or _private_directory(target)!=target_identity
                or _private_file(target/'callback.json')!=callback
                or _private_file(target/'parent-ca.pem')[0]!=ca_pem):raise ValueError()
        _write(target/'parent.json',raw)
    except Exception:
        raise ValueError('Operator parent provisioning failed; existing state requires review') from None


def load_operator_parents(directory,callbacks):
    """Build clients for all roles without reading identity or starting listeners."""
    try:
        root,identity=_root(directory)
        if type(callbacks) is not dict or set(callbacks)!=set(ROLES):raise ValueError()
        loaded={};identities={};clients={}
        for role in ROLES:
            target=root/role;identities[role]=_private_directory(target)
            files={name:_private_file(target/name) for name in FILES+('callback.json',)};loaded[role]=files
            config=_config(files['callback.json'][0],role)
            for key in ('host','port','callback_token','parent_control_token','observation_token'):
                if callbacks[role][key]!=config[key]:raise ValueError()
            value,transport=_parent(files['parent.json'][0],files['parent-ca.pem'][0],role)
            clients[role]=StandbyClient(role,value['profile_digest'],config['parent_control_token'],transport)
        if _root(root)[1]!=identity:raise ValueError()
        for role in ROLES:
            if (_private_directory(root/role)!=identities[role]
                    or any(_private_file(root/role/name)!=loaded[role][name] for name in loaded[role])):raise ValueError()
        return clients
    except Exception:
        raise ValueError('Private operator parent configuration unavailable') from None
