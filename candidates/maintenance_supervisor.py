"""Explicit controller child ownership; parent integration remains opt-in.

No implicit restart, provisioning or release. Call check() during parent operation
and stop() only as part of coordinated worker shutdown. Readiness is transport
readiness, never proof of permission or complete maintenance coverage.
"""
import math
import os
import selectors
import subprocess
import threading
import time

from cloud_maintenance_gate import MaintenanceError, _id
from maintenance_daemon import READY, component_roles


def _timeout(value, maximum, *, zero=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not (0 <= value <= maximum if zero else 0 < value <= maximum)):
        raise MaintenanceError('Invalid controller process deadline')
    return value


class MaintenanceChild:
    def __init__(self, account, uid, gid, *, cloud=False, download=False, media=False,
                 archive=False, publisher=False, startup_timeout=10):
        _id(account)
        _timeout(startup_timeout,30)
        if any(type(value) is not int or not 0 <= value <= 2147483647 for value in (uid,gid)):
            raise MaintenanceError('Invalid controller process identity')
        component_roles(cloud=cloud,download=download,media=media,archive=archive,publisher=publisher)
        flags = {'cloud':cloud,'download':download,'media':media,'archive':archive,'publisher':publisher}
        self.process = None
        self._lock = threading.RLock()
        self._stopped = False
        self._clean = False
        command = ['su-exec',f'{uid}:{gid}','python3','/maintenance_daemon.py','--account',account]
        command += ['--'+name for name,enabled in flags.items() if enabled]
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={'PATH':os.environ.get('PATH','/usr/local/bin:/usr/bin:/bin'),'PYTHONUNBUFFERED':'1'})
            self._ready(startup_timeout)
        except Exception:
            # No backend should be started after this constructor fails. Reap
            # the child rather than leaving a controller owned by a failed setup.
            if self.process is not None: self.stop(timeout=2)
            raise MaintenanceError('Maintenance controller startup not confirmed') from None
        finally:
            if self.process is not None and self.process.stdout is not None:
                self.process.stdout.close()

    def _ready(self, timeout):
        expected = (READY+'\n').encode()
        deadline = time.monotonic()+timeout
        data = b''
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout,selectors.EVENT_READ)
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0 or self.process.poll() is not None:
                    raise MaintenanceError('Controller readiness unavailable')
                if not selector.select(remaining):
                    raise MaintenanceError('Controller readiness unavailable')
                part = os.read(self.process.stdout.fileno(),len(expected)+1-len(data))
                data += part
                if not part or len(data)>len(expected) or not expected.startswith(data):
                    raise MaintenanceError('Controller readiness unavailable')
                if data == expected:
                    if self.process.poll() is not None: raise MaintenanceError('Controller already exited')
                    return

    def check(self):
        with self._lock:
            if self._stopped or self.process is None or self.process.poll() is not None:
                raise MaintenanceError('Maintenance controller unavailable; stop dependent work')

    def stop(self, timeout=45):
        _timeout(timeout,65,zero=True)
        with self._lock:
            if self._stopped: return self._clean
            forced = False
            if self.process is not None:
                if self.process.poll() is None:
                    self.process.terminate()
                    try: self.process.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        forced = True
                        self.process.kill(); self.process.wait(timeout=5)
                self._clean = not forced and self.process.returncode == 0
            self._stopped = True
            return self._clean
