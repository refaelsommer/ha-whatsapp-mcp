"""Shared local child readiness/exit ownership; no automatic process launch."""
import math
import os
import selectors
import subprocess
import threading
import time
from cloud_maintenance_gate import MaintenanceError


def _timeout(value, maximum, *, zero=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not (0 <= value <= maximum if zero else 0 < value <= maximum)):
        raise MaintenanceError('Invalid private process deadline')
    return value


class PrivateChild:
    def __init__(self):
        self.process = None
        self._lock = threading.RLock()
        self._stop_requested = False
        self._stopped = False
        self._clean = False

    def _ready(self, timeout, marker):
        expected = (marker+'\n').encode()
        deadline = time.monotonic()+timeout
        data = b''
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout,selectors.EVENT_READ)
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0 or self.process.poll() is not None:
                    raise MaintenanceError('Private worker readiness unavailable')
                if not selector.select(remaining):
                    raise MaintenanceError('Private worker readiness unavailable')
                part = os.read(self.process.stdout.fileno(),len(expected)+1-len(data))
                data += part
                if not part or len(data)>len(expected) or not expected.startswith(data):
                    raise MaintenanceError('Private worker readiness unavailable')
                if data == expected:
                    if self.process.poll() is not None: raise MaintenanceError('Private worker already exited')
                    return

    def check(self):
        with self._lock:
            if self._stopped or self.process is None or self.process.poll() is not None:
                raise MaintenanceError('Private worker unavailable; stop dependent work')

    def _response_line(self,timeout,maximum):
        """One bounded private response; reject trailing frames and partial exit."""
        _timeout(timeout,10)
        if type(maximum) is not int or not 1<=maximum<=1024:raise MaintenanceError('Invalid private response bound')
        deadline=time.monotonic()+timeout;data=b''
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout,selectors.EVENT_READ)
            while True:
                remaining=deadline-time.monotonic()
                if remaining<=0 or self.process.poll() is not None or not selector.select(remaining):
                    raise MaintenanceError('Private response unavailable')
                part=os.read(self.process.stdout.fileno(),maximum+1-len(data));data+=part
                if not part or len(data)>maximum:raise MaintenanceError('Private response unavailable')
                if b'\n' in data:
                    if not data.endswith(b'\n') or data.count(b'\n')!=1 or self.process.poll() is not None:
                        raise MaintenanceError('Private response unavailable')
                    return data[:-1]

    def request_stop(self):
        """Begin graceful drain without waiting; retain ownership until stop()."""
        with self._lock:
            if not self._stop_requested and not self._stopped and self.process is not None:
                if self.process.poll() is None:self.process.terminate()
                self._stop_requested = True

    def stop(self, timeout=45):
        _timeout(timeout,65,zero=True)
        with self._lock:
            if self._stopped: return self._clean
            forced = False
            if self.process is not None:
                if self.process.poll() is None:
                    self.request_stop()
                    try: self.process.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        forced = True
                        self.process.kill(); self.process.wait(timeout=5)
                self._clean = not forced and self.process.returncode == 0
            self._stopped = True
            return self._clean

    def _input(self,raw,deadline):
        fd=self.process.stdin.fileno();os.set_blocking(fd,False)
        offset=0
        with selectors.DefaultSelector() as selector:
            selector.register(fd,selectors.EVENT_WRITE)
            while offset<len(raw):
                remaining=deadline-time.monotonic()
                if remaining<=0 or self.process.poll() is not None or not selector.select(remaining):
                    raise MaintenanceError('Private process input unavailable')
                try:count=os.write(fd,raw[offset:offset+4096])
                except BlockingIOError:continue
                if count<=0:raise MaintenanceError('Private process input unavailable')
                offset+=count
