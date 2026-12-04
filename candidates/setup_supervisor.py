"""Explicit presentation child with private pipe and minimal environment.

The optional gateway candidate uses a dedicated unprivileged identity. It receives
only a trusted redacted HTML view and
has no automatic report discovery, credential loading or restart fallback.
"""
import os
from pathlib import Path
import subprocess
import sys
import time

from cloud_maintenance_gate import MaintenanceError
from private_child import PrivateChild, _timeout
from setup_daemon import READY
from setup_ingress import MAX_PAGE_BYTES


class SetupChild(PrivateChild):
    def __init__(self,page,*,host='0.0.0.0',port=8099,startup_timeout=10,drop_privileges=False):
        _timeout(startup_timeout,30)
        if (type(page) is not bytes or not 0<len(page)<=MAX_PAGE_BYTES
                or host not in ('0.0.0.0','127.0.0.1') or type(port) is not int
                or not 0<=port<=65535):raise MaintenanceError('Invalid setup presentation')
        try:page.decode('utf-8')
        except UnicodeError:raise MaintenanceError('Invalid setup presentation') from None
        if type(drop_privileges) is not bool:
            raise MaintenanceError('Invalid presentation identity selection')
        identity={}
        if drop_privileges:
            if sys.platform!='linux' or os.geteuid()!=0:
                raise MaintenanceError('Presentation identity unavailable')
            identity={'user':65531,'group':65531,'extra_groups':(), 'umask':0o077}
        super().__init__()
        deadline=time.monotonic()+startup_timeout
        try:
            command=[sys.executable,str(Path(__file__).with_name('setup_daemon.py')),
                     '--host',host,'--port',str(port)]
            self.process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,bufsize=0,close_fds=True,cwd="/",**identity,
                env={'PATH':os.environ.get('PATH','/usr/local/bin:/usr/bin:/bin'),'PYTHONUNBUFFERED':'1'})
            self._input(page,deadline)
            self.process.stdin.close()
            remaining=deadline-time.monotonic()
            if remaining<=0:raise MaintenanceError('Presentation startup expired')
            self._ready(remaining,READY)
        except Exception:
            if self.process is not None:self.stop(timeout=2)
            raise MaintenanceError('Setup presentation startup not confirmed') from None
        finally:
            if self.process is not None:
                for stream in (self.process.stdin,self.process.stdout):
                    if stream is not None:stream.close()
