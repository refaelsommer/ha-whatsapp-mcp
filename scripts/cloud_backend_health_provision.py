"""Explicit backend-UID health provisioning; no listener or grant activation."""
import ipaddress
import json
import os
from pathlib import Path
import stat

from cloud_account_observation import _token
from cloud_maintenance_provision import _write, _sync
from cloud_observation_provision import _verify_tls


def initialize_backend_health(data_root,account,*,uid,gid,host,port,token,
                              forbidden_tokens,certificate,private_key):
    """Create fixed files exclusively; retain failed/partial state for review.

    The trusted installer supplies all existing account credentials to exclude
    reuse. Runtime enablement and private client distribution are separate steps.
    """
    try:
        if (os.geteuid()!=0 or account not in ('person-a','person-b')
                or type(uid) is not int or not 0<uid<2**31
                or type(gid) is not int or not 0<gid<2**31
                or type(host) is not str or type(port) is not int or not 1<=port<=65535
                or not _token(token) or type(forbidden_tokens) not in (list,tuple)
                or not forbidden_tokens or any(not _token(value) for value in forbidden_tokens)
                or token in forbidden_tokens):raise ValueError()
        ip=ipaddress.ip_address(host)
        if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast:raise ValueError()
        if any(type(value) is not bytes or not 0<len(value)<=1024*1024
               for value in (certificate,private_key)):raise ValueError()
        root=Path(data_root);before=root.lstat()
        if (not root.is_absolute() or root!=root.resolve(strict=True) or not stat.S_ISDIR(before.st_mode)
                or before.st_uid!=0 or stat.S_IMODE(before.st_mode)&0o022):raise ValueError()
        directory=root/'cloud-operator-health'
        directory.mkdir(mode=0o700);_sync(root)
        _write(directory/'tls-cert.pem',certificate);_write(directory/'tls-key.pem',private_key)
        _verify_tls(directory,certificate,str(ip))
        address=('['+str(ip)+']' if ip.version==6 else str(ip))+':'+str(port)
        value=dict(version=1,account=account,address=address,token=token)
        _write(directory/'health.json',json.dumps(value,sort_keys=True,separators=(',',':')).encode())
        after=root.lstat()
        if ((before.st_dev,before.st_ino)!=(after.st_dev,after.st_ino) or root!=root.resolve(strict=True)
                or after.st_uid!=0 or stat.S_IMODE(after.st_mode)&0o022):raise ValueError()
        for name in ('tls-cert.pem','tls-key.pem','health.json'):
            path=directory/name;os.chown(path,uid,gid,follow_symlinks=False)
            info=path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=uid or info.st_gid!=gid
                    or info.st_nlink!=1 or stat.S_IMODE(info.st_mode)!=0o600):raise ValueError()
        os.chown(directory,uid,gid,follow_symlinks=False)
        info=directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=uid or info.st_gid!=gid
                or stat.S_IMODE(info.st_mode)!=0o700):raise ValueError()
        _sync(directory);_sync(root)
    except Exception:
        raise ValueError('Backend health provisioning failed; existing state requires review') from None
