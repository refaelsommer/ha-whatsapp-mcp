"""Private participant-only maintenance IPC; no runtime or admin wiring.

Trusted controller provisions immutable participant identities, credentials and
work kinds. Callers can only admit/finish their own tickets. No drain, release,
reconcile, account selection, status inventory or execution-approval operation.
"""
import hashlib
import errno
import hmac
import http.server
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import threading

from cloud_protocol_json import decode_protocol_json
from cloud_maintenance_gate import MaintenanceError, MaintenanceGate, _id
from cloud_maintenance_protocol import (
    MAX_BODY_BYTES, PARTICIPANT_ROUTE, REQUEST_DEADLINE_SECONDS, valid_participant_token,
)


class ParticipantRPC:
    def __init__(self,gate,participants):
        if type(participants) is not dict or not 1<=len(participants)<=32:raise MaintenanceError('Invalid maintenance participants')
        configured=[];tokens=set()
        for name,entry in participants.items():
            _id(name)
            if type(entry) is not dict or set(entry)!={'token','kinds'}:raise MaintenanceError('Invalid maintenance participants')
            token,kinds=entry['token'],entry['kinds']
            if (not valid_participant_token(token)
                    or token in tokens or type(kinds) not in (tuple,list) or not kinds
                    or any(type(k) is not str or k not in MaintenanceGate.KINDS for k in kinds)
                    or len(set(kinds))!=len(kinds)):
                raise MaintenanceError('Invalid maintenance participants')
            tokens.add(token);configured.append((name,token.encode('ascii'),frozenset(kinds)))
        self._participants=tuple(configured);self.gate=gate

    def call(self,token,value):
        if not valid_participant_token(token):
            raise MaintenanceError('Maintenance request denied')
        matches=[(name,kinds) for name,secret,kinds in self._participants if hmac.compare_digest(secret,token.encode('ascii'))]
        if len(matches)!=1:raise MaintenanceError('Maintenance request denied')
        actor,kinds=matches[0]
        if type(value) is not dict:raise MaintenanceError('Maintenance request denied')
        operation=value.get('operation')
        fields={'admit':{'operation','work_id','kind'},'finish':{'operation','work_id','outcome'}}
        if type(operation) is not str or operation not in fields or set(value)!=fields[operation]:raise MaintenanceError('Maintenance request denied')
        local=_id(value['work_id'])
        # Server-selected namespace: another participant's same local ID cannot
        # finish or reuse this participant's work. No caller-selected account.
        ticket=hashlib.sha256((actor+'\0'+local).encode()).hexdigest()
        if operation=='admit':
            if type(value['kind']) is not str or value['kind'] not in kinds:raise MaintenanceError('Maintenance request denied')
            self.gate.admit(ticket,value['kind'],participant=actor,local_id=local)
            return {'admitted':True}
        if value['outcome'] not in ('known','unknown'):raise MaintenanceError('Maintenance request denied')
        self.gate.finish(ticket,unknown=value['outcome']=='unknown')
        return {'outcome_recorded':True}


class _Server(socketserver.UnixStreamServer):
    allow_reuse_address=False
    def handle_error(self,*args):pass


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def __init__(self,request,*args):
        request.settimeout(REQUEST_DEADLINE_SECONDS)
        def abort():
            try:request.shutdown(socket.SHUT_RDWR)
            except OSError:pass
        timer = threading.Timer(REQUEST_DEADLINE_SECONDS, abort)
        timer.daemon = True
        timer.start()
        try:super().__init__(request,*args)
        finally:timer.cancel()
    def log_message(self,*args):pass
    def do_POST(self):
        try:
            lengths=self.headers.get_all('Content-Length',[])
            auth=self.headers.get_all('Authorization',[])
            if (len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdigit()
                    or self.headers.get('Transfer-Encoding') is not None
                    or self.headers.get('Content-Type')!='application/json'):
                return self.respond(400,{'error':'Maintenance request denied'})
            size=int(lengths[0])
            if not 0 < size <= MAX_BODY_BYTES:
                return self.respond(413, {'error': 'Maintenance request denied'})
            raw=self.rfile.read(size)
            if (len(raw) != size or self.path != PARTICIPANT_ROUTE or len(auth) != 1
                    or not auth[0].startswith('Bearer ')):
                raise ValueError()
            value=decode_protocol_json(raw)
            result=self.server.rpc.call(auth[0][7:],value)
            self.respond(200,{'result':result})
        except (ValueError,TypeError,RecursionError):self.respond(400,{'error':'Maintenance request denied'})
        except Exception:self.respond(503,{'error':'Maintenance controller unavailable'})
    def respond(self,status,value):
        data=json.dumps(value,separators=(',',':')).encode()
        self.send_response(status);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
        self.end_headers();self.wfile.write(data)


def _recover_stale_socket_locked(path,gate):
    # Only the trusted owner of an already closed account ledger may request
    # recovery. A dead socket is not evidence that unknown work is resolved.
    if gate.owner is None or gate.db is None or gate.status()['phase']=='open':
        raise MaintenanceError('Socket recovery requires closed owned maintenance state')
    try:entry=path.lstat()
    except FileNotFoundError:return
    if (not stat.S_ISSOCK(entry.st_mode) or entry.st_uid!=os.geteuid()
            or stat.S_IMODE(entry.st_mode)!=0o600 or entry.st_nlink!=1):
        raise MaintenanceError('Stale maintenance socket requires review')
    probe=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        probe.settimeout(.2)
        try:probe.connect(str(path))
        except OSError as exc:
            if exc.errno!=errno.ECONNREFUSED:
                raise MaintenanceError('Maintenance socket liveness is uncertain') from None
        else:raise MaintenanceError('Maintenance socket still has a listener')
    finally:probe.close()
    current=path.lstat()
    if (not stat.S_ISSOCK(current.st_mode) or current.st_uid!=entry.st_uid
            or current.st_mode!=entry.st_mode or current.st_nlink!=1
            or (current.st_dev,current.st_ino)!=(entry.st_dev,entry.st_ino)):
        raise MaintenanceError('Maintenance socket changed during review')
    path.unlink()


def _recover_stale_socket(path,gate):
    with gate.lock:
        _recover_stale_socket_locked(path,gate)


class MaintenanceSocket:
    def __init__(self,path,gate,participants,*,recover_stale=False):
        if type(recover_stale) is not bool:raise MaintenanceError('Invalid socket recovery request')
        rpc=ParticipantRPC(gate,participants)
        self.path=Path(path);self.thread=None;self.inode=None
        parent=self.path.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid() or stat.S_IMODE(parent.st_mode)!=0o700:
            raise MaintenanceError('Private maintenance socket directory required')
        if recover_stale:_recover_stale_socket(self.path,gate)
        self.server=_Server(str(self.path),_Handler,bind_and_activate=False)
        try:
            self.server.server_bind();self.inode=self.path.lstat().st_ino
            os.chmod(self.path,0o600);self.server.rpc=rpc;self.server.server_activate()
        except Exception:
            self.close()
            raise MaintenanceError('Maintenance socket unavailable') from None
    def start(self):
        if self.thread is not None:raise MaintenanceError('Maintenance socket already started')
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':.05},daemon=True)
        self.thread.start()
    def close(self):
        if self.thread is not None:self.server.shutdown();self.thread.join();self.thread=None
        self.server.server_close()
        try:
            entry=self.path.lstat()
            if self.inode is not None and stat.S_ISSOCK(entry.st_mode) and entry.st_ino==self.inode:self.path.unlink()
        except FileNotFoundError:pass
