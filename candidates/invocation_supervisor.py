"""Explicit private publisher launch; no auto-restart or HA activation.

Success transfers ownership of the parent's event socket to the child. Failure
leaves the parent's socket open for cleanup, and must not trigger a fallback.
"""
import json
import os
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

    def _input(self,raw,deadline):
        fd=self.process.stdin.fileno();os.set_blocking(fd,False)
        offset=0
        with selectors.DefaultSelector() as selector:
            selector.register(fd,selectors.EVENT_WRITE)
            while offset<len(raw):
                remaining=deadline-time.monotonic()
                if remaining<=0 or self.process.poll() is not None or not selector.select(remaining):
                    raise MaintenanceError('Private publisher input unavailable')
                try:count=os.write(fd,raw[offset:offset+4096])
                except BlockingIOError:continue
                if count<=0:raise MaintenanceError('Private publisher input unavailable')
                offset+=count
