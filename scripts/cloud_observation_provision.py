"""Explicit root-only observation material initialization; never starts a listener.

A failed/partial directory is retained for review, never overwritten or repaired.
Credentials are written privately and are never returned. The installer supplies
reviewed TLS material and later distributes the private connection binding.
"""
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import stat

from cloud_account_observation import AccountObservationError, ROLES
from cloud_maintenance_provision import _sync, _write


def _verify_tls(directory,certificate,host):
    server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.minimum_version=ssl.TLSVersion.TLSv1_2
    server.load_cert_chain(directory/'tls-cert.pem',directory/'tls-key.pem',password=lambda:b'')
    client=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.minimum_version=ssl.TLSVersion.TLSv1_2
    client.load_verify_locations(cadata=certificate.decode('ascii'))
    incoming=[ssl.MemoryBIO(),ssl.MemoryBIO()];outgoing=[ssl.MemoryBIO(),ssl.MemoryBIO()]
    peers=[client.wrap_bio(incoming[0],outgoing[0],server_hostname=host),
           server.wrap_bio(incoming[1],outgoing[1],server_side=True)]
    done=[False,False];total=0
    for _ in range(32):
        for index,peer in enumerate(peers):
            if not done[index]:
                try:peer.do_handshake();done[index]=True
                except ssl.SSLWantReadError:pass
            while outgoing[index].pending:
                chunk=outgoing[index].read(65536);total+=len(chunk)
                if total>4*1024*1024:raise ValueError()
                incoming[1-index].write(chunk)
        if all(done):return
    raise ValueError()


def initialize_observation(data_root,account,*,bind_host,bind_port,certificate,private_key):
    """Exclusively create fixed private files; no sockets, grants or gate changes."""
    try:
        if os.geteuid()!=0 or account not in ROLES:raise ValueError()
        ip=ipaddress.ip_address(bind_host)
        if (type(bind_host) is not str or not (ip.is_private or ip.is_loopback)
                or ip.is_unspecified or ip.is_multicast or type(bind_port) is not int
                or not 1<=bind_port<=65535):raise ValueError()
        if any(type(value) is not bytes or not 0<len(value)<=1024*1024 for value in (certificate,private_key)):raise ValueError()
        root=Path(data_root);before=root.lstat()
        if (not root.is_absolute() or root!=root.resolve(strict=True) or not stat.S_ISDIR(before.st_mode)
                or before.st_uid!=0 or stat.S_IMODE(before.st_mode)&0o022):raise ValueError()
        directory=root/'cloud-observation'
        directory.mkdir(mode=0o700);_sync(root)
        _write(directory/'tls-cert.pem',certificate)
        _write(directory/'tls-key.pem',private_key)
        # Match the key, chain, validity and exact IP identity without networking.
        _verify_tls(directory,certificate,str(ip))
        _write(directory/'preservation.key',secrets.token_bytes(32))
        after=root.lstat()
        if ((before.st_dev,before.st_ino)!=(after.st_dev,after.st_ino) or root!=root.resolve(strict=True)
                or after.st_uid!=0 or stat.S_IMODE(after.st_mode)&0o022):raise ValueError()
        # Last file is the startup configuration; failed validation cannot look ready.
        value=dict(version=1,account=account,bind_host=str(ip),bind_port=bind_port,token=secrets.token_hex(32))
        _write(directory/'service.json',json.dumps(value,sort_keys=True,separators=(',',':')).encode())
    except Exception:
        raise AccountObservationError('Observation provisioning failed; existing state requires review') from None
