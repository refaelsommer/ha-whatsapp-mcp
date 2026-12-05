"""Separate Linux read-only maintenance-owner IPC; never participant admission.

Explicit private socket/token/account and peer UID bindings. No provisioning,
SQLite reopen, recovery, status-file cache, administrative mutation or retries.
"""
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import socketserver
import stat
import struct
import threading
import time

from cloud_account_observation import AccountObservationError, _decode, _hex, _maintenance, _token
from cloud_maintenance_gate import MaintenanceGate
from cloud_observation_server import _Handler

ROUTE='/internal/maintenance-status'
FIELDS=('phase','active','supervision_active','unknown','completed')


def _peer(sock,uid):
    if not hasattr(socket,'SO_PEERCRED'):raise ValueError()
    pid,actual_uid,gid=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if actual_uid!=uid or pid<=0:raise ValueError()


class MaintenanceStatusRPC:
    def __init__(self,gate,token):
        if type(gate) is not MaintenanceGate or gate.account not in ('person-a','person-b','gateway') or not _token(token):
            raise AccountObservationError('Invalid maintenance status binding')
        self._gate,self._token,self.account=gate,token,gate.account

    def call(self,token,raw):
        try:
            if not _token(token) or not hmac.compare_digest(token,self._token):raise ValueError()
            value=_decode(raw)
            if (type(value) is not dict or set(value)!={'operation','nonce'}
                    or value['operation']!='status' or not _hex(value['nonce'],32)):raise ValueError()
            if not self._gate.lock.acquire(timeout=.5):raise ValueError()
            try:
                if self._gate.owner is None or self._gate.db is None or self._gate.account!=self.account:raise ValueError()
                state=self._gate.status()
                cycle=json.dumps([self.account,state['maintenance_id']],separators=(',',':')).encode()
                cycle_fingerprint=hmac.new(self._token.encode(),b'wa-maintenance-cycle-v1\0'+cycle,hashlib.sha256).hexdigest()
                state=_maintenance({k:state[k] for k in FIELDS})
            finally:self._gate.lock.release()
            return json.dumps(dict(protocol=3,account=self.account,nonce=value['nonce'],maintenance=state,cycle_fingerprint=cycle_fingerprint,
                execution_authorized=False,live_barrier_verified=False),separators=(',',':')).encode()
        except Exception:
            raise AccountObservationError('Maintenance status unavailable or denied') from None


class _UnixServer(socketserver.UnixStreamServer):
    allow_reuse_address=False
    request_queue_size=4
    timeout=.05
    def handle_error(self,*args):pass
    def get_request(self):
        sock,address=super().get_request()
        try:
            _peer(sock,self.client_uid)
            sock.settimeout(1)
            with self.guard:
                if self.stopping.is_set():raise ValueError()
                self.current=sock
                self.timer=threading.Timer(1,self.abort_socket,args=(sock,));self.timer.daemon=True;self.timer.start()
            return sock,address
        except Exception:
            sock.close();raise OSError('Status peer denied') from None
    @staticmethod
    def abort_socket(sock):
        try:sock.shutdown(socket.SHUT_RDWR)
        except OSError:pass
    def shutdown_request(self,sock):
        with self.guard:
            if self.timer:self.timer.cancel()
            self.timer=None;self.current=None
        super().shutdown_request(sock)


class MaintenanceStatusSocket:
    def __init__(self,path,rpc,*,client_uid):
        try:
            path=Path(path)
            if (not hasattr(socket,'SO_PEERCRED') or not path.is_absolute()
                    or path.parent!=path.parent.resolve(strict=True) or type(rpc) is not MaintenanceStatusRPC
                    or type(client_uid) is not int or not 0<=client_uid<=2147483647):raise ValueError()
            parent=path.parent.lstat()
            if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid() or stat.S_IMODE(parent.st_mode)!=0o700:raise ValueError()
            self._path,self._thread,self._identity=path,None,None
            self._closed=False;self._lock=threading.Lock()
            self._server=_UnixServer(str(path),_Handler,bind_and_activate=False)
            self._server.rpc,self._server.route,self._server.client_uid=rpc,ROUTE,client_uid
            self._server.stopping=threading.Event();self._server.guard=threading.Lock()
            self._server.current=self._server.timer=None
        except Exception:raise AccountObservationError('Invalid maintenance status socket binding') from None
    def start(self):
        with self._lock:
            if self._closed or self._thread is not None:raise AccountObservationError('Status listener cannot start')
            try:
                self._server.server_bind()
                info=self._path.lstat();self._identity=(info.st_dev,info.st_ino)
                os.chmod(self._path,0o600)
                self._server.server_activate()
                def serve():
                    while not self._server.stopping.is_set():self._server.handle_request()
                self._thread=threading.Thread(target=serve,daemon=True);self._thread.start()
            except Exception:
                self._server.server_close();self._unlink_owned();self._closed=True
                raise AccountObservationError('Maintenance status listener unavailable') from None
    def _unlink_owned(self):
        try:info=self._path.lstat()
        except FileNotFoundError:return
        if self._identity is not None and stat.S_ISSOCK(info.st_mode) and (info.st_dev,info.st_ino)==self._identity:self._path.unlink()
    def close(self):
        with self._lock:
            if self._closed:return
            self._server.stopping.set()
            with self._server.guard:
                if self._server.current:self._server.abort_socket(self._server.current)
            if self._thread:
                self._thread.join(2)
                if self._thread.is_alive():raise AccountObservationError('Status reader still running; ownership retained')
            self._server.server_close();self._unlink_owned();self._closed=True


class MaintenanceStatusClient:
    def __init__(self,path,account,token,*,owner_uid):
        try:
            path=Path(path)
            if (not hasattr(socket,'SO_PEERCRED') or not path.is_absolute() or '..' in path.parts
                    or account not in ('person-a','person-b','gateway') or not _token(token)
                    or type(owner_uid) is not int or not 0<=owner_uid<=2147483647):raise ValueError()
            self._path,self._account,self._token,self._uid=path,account,token,owner_uid
        except Exception:raise AccountObservationError('Invalid maintenance status client binding') from None
    @property
    def account(self):return self._account
    def status(self):
        sock=conn=timer=None
        try:
            if self._path.parent!=self._path.parent.resolve(strict=True):raise ValueError()
            parent,entry=self._path.parent.lstat(),self._path.lstat()
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=self._uid or stat.S_IMODE(parent.st_mode)!=0o700
                    or not stat.S_ISSOCK(entry.st_mode) or entry.st_uid!=self._uid
                    or stat.S_IMODE(entry.st_mode)!=0o600 or entry.st_nlink!=1):raise ValueError()
            deadline=time.monotonic()+.75
            sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.settimeout(.75)
            timer=threading.Timer(.75,_UnixServer.abort_socket,args=(sock,));timer.daemon=True;timer.start()
            sock.connect(str(self._path));_peer(sock,self._uid)
            current=self._path.lstat()
            if (current.st_dev,current.st_ino)!=(entry.st_dev,entry.st_ino):raise ValueError()
            nonce=secrets.token_hex(16)
            conn=http.client.HTTPConnection('status.invalid');conn.sock=sock
            conn.request('POST',ROUTE,json.dumps(dict(operation='status',nonce=nonce)).encode(),
                {'Authorization':'Bearer '+self._token,'Content-Type':'application/json','Connection':'close'})
            response=conn.getresponse();headers=response.getheaders()
            def values(name):return [v for k,v in headers if k.lower()==name]
            lengths=values('content-length')
            if (response.status!=200 or len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                    or not 0<int(lengths[0])<=4096 or values('transfer-encoding') or values('content-encoding')
                    or values('content-type')!=['application/json']):raise ValueError()
            raw=response.read(int(lengths[0])+1)
            if len(raw)!=int(lengths[0]) or time.monotonic()>=deadline:raise ValueError()
            value=_decode(raw)
            if (type(value) is not dict or set(value)!={'protocol','account','nonce','maintenance','cycle_fingerprint','execution_authorized','live_barrier_verified'}
                    or type(value['protocol']) is not int or value['protocol']!=3 or value['account']!=self._account
                    or not _hex(value['cycle_fingerprint'],64) or value['nonce']!=nonce or value['execution_authorized'] is not False or value['live_barrier_verified'] is not False):raise ValueError()
            return dict(_maintenance(value['maintenance']),cycle_fingerprint=value['cycle_fingerprint'])
        except Exception:raise AccountObservationError('Bound maintenance status unavailable') from None
        finally:
            if timer:timer.cancel()
            if conn:conn.close()
            if sock:sock.close()
