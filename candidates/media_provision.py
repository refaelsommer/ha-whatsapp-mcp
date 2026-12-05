"""Opt-in HA media provisioning. Never changes recipient lists or tunnel config."""
import errno
import fcntl
import json
import os
from pathlib import Path
import secrets
import socket
import stat

from media_config import parse_configured_media
from media_ledger import TransferError


class MediaOwner:
    """Supervisor lifetime lock. Keep this open until both child processes exit."""
    def __init__(self, directory):
        self.fd = os.open(Path(directory)/'supervisor.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            info=os.fstat(self.fd)
            if not stat.S_ISREG(info.st_mode):raise ValueError()
            os.fchmod(self.fd,0o600)
            fcntl.flock(self.fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except Exception:
            os.close(self.fd);self.fd=None
            raise TransferError('Media supervisor already active or unavailable') from None

    def close(self):
        if self.fd is not None:os.close(self.fd);self.fd=None


def recover_media_socket(path, uid):
    """Only a supervisor holding MediaOwner may call this before starting children."""
    path=Path(path)
    try:info=path.lstat()
    except FileNotFoundError:return
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=uid or stat.S_IMODE(info.st_mode)!=0o600:
        raise TransferError('Unexpected media socket entry')
    probe=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);probe.settimeout(1)
    try:
        probe.connect(str(path))
    except OSError as error:
        if error.errno!=errno.ECONNREFUSED:
            raise TransferError('Media listener state unavailable') from None
    else:
        raise TransferError('Media listener is already active')
    finally:probe.close()
    current=path.lstat()
    if (current.st_dev,current.st_ino)!=(info.st_dev,info.st_ino):
        raise TransferError('Media socket changed during recovery')
    path.unlink()


def configure_media(options,data_dir,account,cloud_ready,uid,gid,env):
    """Return a held owner lock only after atomic protected config provisioning.

    No disabled/failed path inherits activation from the environment. The caller
    must retain the returned owner until all account/media children have stopped.
    """
    env['HA_DOT_DRIVE_ENABLED']='false'
    env['HA_DOT_MEDIA_ENABLED']='false'
    env['HA_DOT_MEDIA_PROTOCOL']='v1'
    env['HA_DOT_MEDIA_ACCOUNT']=account
    if options.get('cloud_media_enabled',False) is not True:return None
    owner=None
    try:
        if not cloud_ready or options.get('allow_send',False) is not True:raise ValueError()
        value=options.get('cloud_media_config','')
        if not isinstance(value,str):raise ValueError()
        raw=value.encode('utf-8')
        configuration=parse_configured_media(raw,account)
        directory=Path(data_dir)/'cloud-media'
        directory.mkdir(mode=0o700,exist_ok=True)
        root=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fchmod(root,0o700);os.fchown(root,uid,gid)
            owner=MediaOwner(directory)
            for name in ('provider.sock','rpc.sock'):
                recover_media_socket(directory/name,uid)
            drive = options.get('cloud_drive_config','')
            if drive:
                cfg = json.loads(drive)
                if (configuration.protocol != 'v2' or set(cfg) != {'folder_id','client_id','client_secret','refresh_token'}
                        or not all(isinstance(v,str) and v for v in cfg.values())):
                    raise ValueError()
                tmp = '.drive-'+secrets.token_hex(16)
                fd = os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,dir_fd=root)
                try:
                    with os.fdopen(fd,'w') as out:
                        os.fchown(out.fileno(),uid,gid)
                        out.write(drive);out.flush();os.fsync(out.fileno())
                    os.replace(tmp,'drive.json',src_dir_fd=root,dst_dir_fd=root)
                finally:
                    try:os.unlink(tmp,dir_fd=root)
                    except FileNotFoundError:pass
            else:
                try:os.unlink('drive.json',dir_fd=root)
                except FileNotFoundError:pass
            name='.media-config-'+secrets.token_hex(16)
            fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=root)
            try:
                with os.fdopen(fd,'wb') as output:
                    os.fchown(output.fileno(),uid,gid)
                    output.write(raw);output.flush();os.fsync(output.fileno())
                os.replace(name,'media.json',src_dir_fd=root,dst_dir_fd=root)
                os.fsync(root)
            finally:
                try:os.unlink(name,dir_fd=root)
                except FileNotFoundError:pass
        finally:os.close(root)
    except (ValueError,TypeError,OSError,RecursionError):
        if owner is not None:owner.close()
        print('Media jobs disabled: protected configuration unavailable.',flush=True)
        return None
    env['HA_DOT_DRIVE_ENABLED']='true' if drive else 'false'
    env['HA_DOT_MEDIA_ENABLED']='true'
    env['HA_DOT_MEDIA_PROTOCOL']=configuration.protocol
    return owner
