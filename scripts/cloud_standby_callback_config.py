"""Private parent callback configuration; explicit install, optional startup load.

No credential generation/output, discovery, grant creation or networking. A
trusted installer distributes the operator's reviewed callback URL, CA and token.
"""
import json
import sys

from cloud_account_observation import _decode, _token
from cloud_maintenance_provision import _write
from cloud_observation_service import _private_directory, _private_file
from cloud_protected_inventory import observation_profile
from cloud_standby_service import _root, _config, _observation
from cloud_standby_request import StandbyRequestError
from cloud_standby_authorization import StandbyAuthorizationClient, StandbyAuthorizationTransport

FILES=('callback-ca.pem','callback.json')


def _binding(raw,ca,account,control_token,observation_token):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'version','account','url','token'}
            or type(value['version']) is not int or value['version']!=1 or value['account']!=account
            or type(value['url']) is not str or not _token(value['token'])
            or value['token'] in (control_token,observation_token)):
        raise ValueError()
    # Construction validates the private endpoint and pinned CA without I/O.
    transport=StandbyAuthorizationTransport(value['url'],ca.decode('ascii'))
    return value,transport


def initialize_parent_callback(data_root,account,*,url,ca_pem,callback_token):
    """Write CA then readiness marker exclusively; existing/partial state is retained."""
    try:
        root,identity=_root(data_root,account)
        directory=root/'cloud-standby';directory_identity=_private_directory(directory)
        observation=_observation(root,account)
        control=_private_file(directory/'service.json');service=_config(control[0],account)
        if service['token']==observation[2]['token']:raise ValueError()
        if type(ca_pem) is not bytes or not 0<len(ca_pem)<=1024*1024:raise ValueError()
        raw=json.dumps(dict(version=1,account=account,url=url,token=callback_token),sort_keys=True,separators=(',',':')).encode()
        _binding(raw,ca_pem,account,service['token'],observation[2]['token'])
        for name in FILES:
            try:(directory/name).lstat()
            except FileNotFoundError:continue
            raise ValueError()
        _write(directory/'callback-ca.pem',ca_pem)
        if (_root(root,account)[1]!=identity or _private_directory(directory)!=directory_identity
                or _observation(root,account)!=observation or _private_file(directory/'service.json')!=control
                or _private_file(directory/'callback-ca.pem')[0]!=ca_pem):
            raise ValueError()
        _write(directory/'callback.json',raw)
    except Exception:
        raise StandbyRequestError('Parent callback provisioning failed; existing state requires review') from None


def load_parent_callback(data_root,account,artifact_digest,features):
    """Absent files mean disabled; present invalid/partial files fail closed.

    Called only after the generated parent validates observation startup. The
    resulting callable still requires a fresh server-side committed consent check
    for every new request. Presence of these files does not create permission.
    """
    try:
        root,identity=_root(data_root,account);directory=root/'cloud-standby'
        try:directory.lstat()
        except FileNotFoundError:return None
        directory_identity=_private_directory(directory)
        present=[]
        for name in FILES:
            try:(directory/name).lstat();present.append(name)
            except FileNotFoundError:pass
        if not present:return None
        if len(present)!=len(FILES):raise ValueError()
        if account!='gateway' and (type(features) is not dict or features.get('managed') is not True):raise ValueError()
        profile=observation_profile(account,features,artifact_digest,root_owner=0,traversable_directories=True)['profile_digest']
        observation=_observation(root,account)
        control=_private_file(directory/'service.json');service=_config(control[0],account)
        if service['token']==observation[2]['token']:raise ValueError()
        loaded={name:_private_file(directory/name) for name in FILES}
        value,transport=_binding(loaded['callback.json'][0],loaded['callback-ca.pem'][0],account,
            service['token'],observation[2]['token'])
        if (_root(root,account)[1]!=identity or _private_directory(directory)!=directory_identity
                or _observation(root,account)!=observation or _private_file(directory/'service.json')!=control
                or any(_private_file(directory/name)!=loaded[name] for name in FILES)):
            raise ValueError()
        return StandbyAuthorizationClient(account,profile,value['token'],transport)
    except Exception:
        raise StandbyRequestError('Private parent callback configuration unavailable') from None


def main():
    """Trusted stdin-only installer entry; does not reload or activate a parent."""
    try:
        raw=sys.stdin.buffer.read(65537)
        if not 0<len(raw)<=65536:raise ValueError()
        value=_decode(raw)
        if (type(value) is not dict or set(value)!=
                {'version','data_root','account','url','ca_pem','callback_token'}
                or type(value['version']) is not int or value['version']!=1
                or type(value['data_root']) is not str or type(value['account']) is not str
                or type(value['ca_pem']) is not str):raise ValueError()
        initialize_parent_callback(value['data_root'],value['account'],url=value['url'],
            ca_pem=value['ca_pem'].encode('ascii'),callback_token=value['callback_token'])
        result=dict(result='parent_callback_prepared',parent_restarted=False,
                    execution_authorized=False,live_scope_authorized=False)
        print(json.dumps(result,sort_keys=True));return 0
    except Exception:
        print(json.dumps(dict(result='parent_callback_preparation_unavailable',
            execution_authorized=False,live_scope_authorized=False)))
        return 2


if __name__=='__main__':raise SystemExit(main())
