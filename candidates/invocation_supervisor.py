"""Explicit private publisher launch; no auto-restart or HA activation.

Success transfers ownership of the parent's event socket to the child. Failure
leaves the parent's socket open for cleanup, and must not trigger a fallback.
"""
import json
import os
from pathlib import Path
import stat
import selectors
import socket
import subprocess
import time

from cloud_maintenance_gate import MaintenanceError, _id
from invocation_daemon import READY, _configuration
from private_child import PrivateChild, _timeout


class InvocationChild(PrivateChild):
    def __init__(self, account, uid, gid, configuration, event_socket, *, startup_timeout=10):
        _id(account); _timeout(startup_timeout,30)
        if any(type(value) is not int or not 0 <= value <= 2147483647 for value in (uid,gid)):
            raise MaintenanceError('Invalid publisher process identity')
        _configuration(configuration)
        raw=json.dumps(configuration,separators=(',',':'),ensure_ascii=True).encode()
        if len(raw)>65536: raise MaintenanceError('Publisher configuration exceeds input limit')
        if (event_socket.family!=socket.AF_UNIX
                or event_socket.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_DGRAM):
            raise MaintenanceError('Publisher event socket unavailable')
        super().__init__()
        self._replacement_used=False
        self._replacement_configuration=(account,uid,gid,raw,startup_timeout)
        path=Path(event_socket.getsockname())
        if not path.is_absolute() or path.resolve()!=path:raise MaintenanceError('Publisher socket identity unavailable')
        info=path.lstat();parent=path.parent.stat()
        if not stat.S_ISSOCK(info.st_mode):raise MaintenanceError('Publisher socket identity unavailable')
        self._event_path=path
        self._event_identity=(info.st_dev,info.st_ino,info.st_uid,info.st_gid,stat.S_IMODE(info.st_mode))
        self._event_parent=(parent.st_dev,parent.st_ino,parent.st_uid,parent.st_gid,stat.S_IMODE(parent.st_mode))
        descriptor=event_socket.fileno()
        command=['su-exec',f'{uid}:{gid}','python3','/invocation_daemon.py',
            '--account',account,'--event-fd',str(descriptor)]
        deadline=time.monotonic()+startup_timeout
        try:
            self.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,bufsize=0,pass_fds=(descriptor,),
                env={'PATH':os.environ.get('PATH','/usr/local/bin:/usr/bin:/bin'),'PYTHONUNBUFFERED':'1'})
            self._input(raw,deadline)
            self.process.stdin.close()
            remaining=deadline-time.monotonic()
            if remaining<=0: raise MaintenanceError('Publisher startup deadline expired')
            self._ready(remaining,READY)
            # The parent must not keep another receiver descriptor after handoff.
            event_socket.close()
        except Exception:
            if self.process is not None:self.stop(timeout=2)
            raise MaintenanceError('Durable publisher startup not confirmed') from None
        finally:
            if self.process is not None:
                for stream in (self.process.stdin,self.process.stdout):
                    if stream is not None:stream.close()


    def replacement(self):
        """Explicit factory after clean stop; caller owns resume authorization.

        Never called automatically. Rebind only the exact old socket in the same
        directory, once. A failed replacement retains filesystem state for review.
        """
        with self._lock:
            event=None
            try:
                if (self._replacement_used or not self._stopped or self._clean is not True
                        or self.process is None or self.process.poll()!=0):raise ValueError()
                path=self._event_path
                if path.resolve()!=path:raise ValueError()
                info=path.lstat();parent=path.parent.stat()
                if (not stat.S_ISSOCK(info.st_mode)
                        or (info.st_dev,info.st_ino,info.st_uid,info.st_gid,stat.S_IMODE(info.st_mode))!=self._event_identity
                        or (parent.st_dev,parent.st_ino,parent.st_uid,parent.st_gid,stat.S_IMODE(parent.st_mode))!=self._event_parent):raise ValueError()
                self._replacement_used=True
                path.unlink()
                event=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);event.bind(str(path))
                current=path.lstat()
                if (current.st_uid,current.st_gid)!=(info.st_uid,info.st_gid):os.chown(path,info.st_uid,info.st_gid)
                os.chmod(path,stat.S_IMODE(info.st_mode))
                account,uid,gid,raw,timeout=self._replacement_configuration
                return InvocationChild(account,uid,gid,json.loads(raw),event,startup_timeout=timeout)
            except Exception:
                raise MaintenanceError('Publisher replacement unavailable; retained state requires review') from None
            finally:
                if event is not None:event.close()
