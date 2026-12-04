"""Explicit private-socket maintenance participant client; never retries.

No token discovery, admin methods, execution wrapper or runtime wiring. Admission
success is required before dispatch; an exception can follow a committed ticket.
"""
import http.client
import json
import math
import os
from pathlib import Path
import re
import socket
import stat
import threading
import time

from cloud_maintenance_gate import MaintenanceError, MaintenanceGate, _id


def _pairs(items):
    result={}
    for key,value in items:
        if key in result:raise ValueError()
        result[key]=value
    return result


class MaintenanceClient:
    def __init__(self,path,token,timeout=1.5):
        if type(path) is not str and not isinstance(path,Path):
            raise MaintenanceError('Invalid maintenance client configuration')
        path=Path(path)
        if (not path.is_absolute() or '..' in path.parts
                or type(token) is not str or re.fullmatch(r'[\x21-\x7e]{32,256}',token) is None
                or type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<timeout<=2):
            raise MaintenanceError('Invalid maintenance client configuration')
        self._path,self._token,self._timeout=path,token,timeout

    def admit(self,work_id,kind):
        _id(work_id)
        if type(kind) is not str or kind not in MaintenanceGate.KINDS:raise MaintenanceError('Invalid maintenance work kind')
        self._call({'operation':'admit','work_id':work_id,'kind':kind},'admitted')

    def finish(self,work_id,*,unknown=False):
        _id(work_id)
        if type(unknown) is not bool:raise MaintenanceError('Invalid maintenance outcome')
        self._call({'operation':'finish','work_id':work_id,'outcome':'unknown' if unknown else 'known'},'outcome_recorded')

    def _call(self,value,result_key):
        conn=None;sock=None;timer=None
        try:
            parent=self._path.parent.lstat();entry=self._path.lstat()
            if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid() or stat.S_IMODE(parent.st_mode)!=0o700
                    or not stat.S_ISSOCK(entry.st_mode) or entry.st_uid!=os.geteuid() or stat.S_IMODE(entry.st_mode)!=0o600):raise ValueError()
            sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.settimeout(self._timeout)
            deadline=time.monotonic()+self._timeout
            def abort():
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            timer=threading.Timer(self._timeout,abort);timer.daemon=True;timer.start()
            sock.connect(str(self._path))
            current=self._path.lstat()
            if (current.st_dev,current.st_ino)!=(entry.st_dev,entry.st_ino):raise ValueError()
            conn=http.client.HTTPConnection('maintenance.invalid',timeout=self._timeout)
            conn.sock=sock  # Only this already-connected Unix socket; no TCP/DNS.
            body=json.dumps(value,separators=(',',':')).encode()
            conn.request('POST','/participant',body,{'Authorization':'Bearer '+self._token,'Content-Type':'application/json','Accept':'application/json'})
            response=conn.getresponse()
            headers=response.getheaders()
            def values(name):return [v for k,v in headers if k.lower()==name]
            lengths=values('content-length')
            if (response.status!=200 or len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                    or not 0<int(lengths[0])<=4096 or values('transfer-encoding')
                    or values('content-type')!=['application/json']
                    or values('content-encoding') not in ([],['identity'])):raise ValueError()
            raw=response.read(4097)
            if len(raw)!=int(lengths[0]) or time.monotonic()>=deadline:raise ValueError()
            result=json.loads(raw.decode('utf-8'),object_pairs_hook=_pairs,
                parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
            if (type(result) is not dict or set(result)!={'result'} or type(result['result']) is not dict
                    or set(result['result'])!={result_key} or result['result'][result_key] is not True):raise ValueError()
        except Exception:
            raise MaintenanceError('Maintenance confirmation unavailable; do not dispatch or retry automatically') from None
        finally:
            if timer is not None:timer.cancel()
            if conn is not None:conn.close()
            if sock is not None:sock.close()
