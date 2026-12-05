"""Parent-only optional private health activation; never provisions or repairs."""
import ipaddress
import os
from pathlib import Path
import stat
from urllib.parse import urlsplit

from cloud_account_observation import _decode, _token
from cloud_observation_service import _private_directory, _private_file
from cloud_observation_provision import _verify_tls
from cloud_protected_inventory import observation_profile


def backend_health_ready(data_root,account,artifact,features,*,uid,gid,legacy_token):
    """Absence disables; valid private material plus bound managed startup enables.

    Existing partial/invalid material fails startup. The backend independently
    revalidates its own files and credential separation before opening a socket.
    """
    try:
        root=Path(data_root)
        if not root.is_absolute() or root!=root.resolve(strict=True):raise ValueError()
        directory=root/'cloud-operator-health'
        try:directory.lstat()
        except FileNotFoundError:return False
        info=root.lstat()
        if os.geteuid()!=0 or not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or stat.S_IMODE(info.st_mode)&0o022:raise ValueError()
        if (account not in ('person-a','person-b') or type(uid) is not int or uid<=0
                or type(gid) is not int or gid<=0 or features.get('managed') is not True
                or not _token(legacy_token)):raise ValueError()
        observation_profile(account,features,artifact,root_owner=0,traversable_directories=True)
        identity=_private_directory(directory,owner=uid)
        if directory.stat().st_gid!=gid:raise ValueError()
        files={name:_private_file(directory/name,owner=uid) for name in ('health.json','tls-cert.pem','tls-key.pem')}
        if any((directory/name).stat().st_gid!=gid for name in files):raise ValueError()
        value=_decode(files['health.json'][0])
        if (type(value) is not dict or set(value)!={'version','account','address','token'}
                or type(value['version']) is not int or value['version']!=1 or value['account']!=account
                or type(value['address']) is not str or not _token(value['token'])
                or value['token']==legacy_token):raise ValueError()
        parsed=urlsplit('https://'+value['address']);ip=ipaddress.ip_address(parsed.hostname)
        if (not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast
                or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password
                or parsed.port is None or not 1<=parsed.port<=65535):raise ValueError()
        cloud=None
        if features['cloud']:
            cloud=_private_file(root/'cloud/token',owner=uid)
            if cloud[0].decode('ascii')==value['token']:raise ValueError()
        _verify_tls(directory,files['tls-cert.pem'][0],str(ip))
        if (_private_directory(directory,owner=uid)!=identity
                or any(_private_file(directory/name,owner=uid)!=loaded for name,loaded in files.items())
                or (cloud is not None and _private_file(root/'cloud/token',owner=uid)!=cloud)):
            raise ValueError()
        return True
    except Exception:
        raise ValueError('Private backend health startup unavailable') from None
