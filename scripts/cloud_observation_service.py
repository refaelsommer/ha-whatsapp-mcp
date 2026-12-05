"""Explicit root observation service setup; fixed private paths, no provisioning.

Trusted startup supplies account/artifact/feature bindings. No HA option defaults,
credential generation, permission repair, environment discovery or live grants.
"""
import os
from pathlib import Path
import ssl
import stat

from cloud_account_observation import AccountObservationError, AccountObservationRPC, ROLES, _decode, _token
from cloud_account_state_reader import AccountStateReader
from cloud_maintenance_status import MaintenanceStatusClient
from cloud_maintenance_status_config import load_status
from cloud_observation_server import ObservationServer


FILES=('service.json','tls-cert.pem','tls-key.pem','preservation.key')


def _private_file(path, *, owner=0):
    fd=None
    try:
        if type(owner) is not int or owner<0:raise ValueError()
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        def stamp(info):return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,info.st_mode,info.st_uid,info.st_nlink)
        before=os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid!=owner or stat.S_IMODE(before.st_mode)!=0o600
                or before.st_nlink!=1 or not 0<before.st_size<=1024*1024):raise ValueError()
        chunks=[];size=0
        while size<=before.st_size:
            chunk=os.read(fd,min(65536,before.st_size+1-size))
            if not chunk:break
            chunks.append(chunk);size+=len(chunk)
        if size!=before.st_size or stamp(before)!=stamp(os.fstat(fd)) or stamp(before)!=stamp(path.lstat()):raise ValueError()
        return b''.join(chunks),stamp(before)
    finally:
        if fd is not None:os.close(fd)


def _private_directory(path, *, owner=0):
    if type(owner) is not int or owner<0:raise ValueError()
    info=path.lstat()
    if (path!=path.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid!=owner or stat.S_IMODE(info.st_mode)!=0o700):raise ValueError()
    return info.st_dev,info.st_ino


class ObservationService:
    def __init__(self,server,profile):
        self._server,self._profile=server,profile
    @property
    def profile_digest(self):return self._profile
    @property
    def address(self):return self._server.address
    def check(self):self._server.check()
    def close(self):self._server.close()


def open_observation(data_root,account,artifact_digest,features):
    """Validate existing private material and status owner before opening HTTPS.

    Status owner is UID 65532, reader UID 0. All roots remain explicitly bound.
    Returned profile is a binding, not artifact attestation or rollout approval.
    """
    server=None
    try:
        root=Path(data_root)
        if os.geteuid()!=0 or account not in ROLES or not root.is_absolute() or root!=root.resolve(strict=True):raise ValueError()
        directory=root/'cloud-observation';identity=_private_directory(directory)
        loaded={name:_private_file(directory/name) for name in FILES}
        config=_decode(loaded['service.json'][0])
        if (type(config) is not dict or set(config)!={'version','account','bind_host','bind_port','token'}
                or type(config['version']) is not int or config['version']!=1 or config['account']!=account
                or type(config['bind_port']) is not int or not 1<=config['bind_port']<=65535
                or type(config['bind_host']) is not str or not _token(config['token'])
                or len(loaded['preservation.key'][0])!=32):raise ValueError()
        status_directory=root/'cloud-maintenance/observation'
        status=load_status(status_directory,account,owner_uid=65532)
        if status['client_uid']!=0 or status['token']==config['token']:raise ValueError()
        client=MaintenanceStatusClient(status_directory/'status.sock',account,status['token'],owner_uid=65532)
        reader=AccountStateReader(account,root,features,artifact_digest,loaded['preservation.key'][0],client,
                                  root_owner=0,traversable_directories=True)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        # Never let OpenSSL prompt on stdin for a misconfigured encrypted key.
        context.load_cert_chain(directory/'tls-cert.pem',directory/'tls-key.pem',password=lambda:b'')
        if _private_directory(directory)!=identity:raise ValueError()
        if any(_private_file(directory/name)!=loaded[name] for name in FILES):raise ValueError()
        # Ensure this profile can actually read its declared files and owner.
        # Counter values remain observations, never a requirement to be idle.
        reader()
        server=ObservationServer(config['bind_host'],config['bind_port'],context,
            AccountObservationRPC(account,reader.profile_digest,config['token'],reader))
        server.start()
        return ObservationService(server,reader.profile_digest)
    except Exception:
        if server is not None:server.close()
        raise AccountObservationError('Provisioned root observation service unavailable') from None
