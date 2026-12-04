"""HA parent process helpers; no credentials passed to the media child."""
import os
import subprocess
import threading


class MediaChild:
    def __init__(self, owner, account, uid, gid, *, archive_enabled=False, maintenance_enabled=False):
        self.process = None
        self.stopping = threading.Event()
        self._required=owner is not None
        self._managed=maintenance_enabled is True
        self._stop_lock=threading.RLock()
        self._clean=None
        self._forced=False
        if owner is None:return
        try:
            self.process = subprocess.Popen(
                ['su-exec',f'{uid}:{gid}','python3','/media_daemon.py','--account',account] +
                (['--archive-reconcile'] if archive_enabled is True else []) +
                (['--maintenance'] if maintenance_enabled is True else []),
                env={'PATH':os.environ.get('PATH','/usr/local/bin:/usr/bin:/bin'),
                     'PYTHONUNBUFFERED':'1'})
            threading.Thread(target=self._monitor,daemon=True).start()
        except OSError:
            print('Media coordinator unavailable; managed parent shutdown required.' if self._managed else
                'Media coordinator unavailable; existing WhatsApp service retained.',flush=True)

    def _monitor(self):
        while not self.stopping.wait(0.5):
            if self.process.poll() is not None:
                print('Media coordinator exited; managed parent shutdown required.' if self._managed else
                    'Media coordinator exited; media jobs unavailable. Existing WhatsApp service retained.',flush=True)
                return

    def check(self):
        """Required-process liveness only, not coordinator readiness or health."""
        with self._stop_lock:
            if self._required and (self.stopping.is_set() or self.process is None or self.process.poll() is not None):
                raise RuntimeError('Required media worker unavailable; stop dependent work')

    def stop(self):
        with self._stop_lock:
            self.stopping.set()
            if self._clean is not None:return self._clean
            if self.process is None:
                self._clean=not self._required
                return self._clean
            if self.process.poll() is None:
                self.process.terminate()
                try:self.process.wait(timeout=35)
                except subprocess.TimeoutExpired:
                    self._forced=True
                    self.process.kill()
                    self.process.wait(timeout=5)
            self._clean=not self._forced and self.process.returncode==0
            return self._clean


def finish_media_children(child, backend, owner, *, require_clean=False):
    """Release ownership after exit; managed callers also require clean outcomes."""
    if type(require_clean) is not bool:raise ValueError('Invalid shutdown policy')
    clean=True
    try:
        if child is not None:clean=child.stop() is True
    finally:
        if backend is not None and backend.poll() is None:
            backend.terminate()
            try:backend.wait(timeout=10)
            except subprocess.TimeoutExpired:
                clean=False
                backend.kill();backend.wait(timeout=5)
        if backend is not None and backend.returncode!=0:clean=False
    # An exception above leaves ownership held until this parent exits; do not
    # deliberately release it while a failed cleanup may still have a child.
    if require_clean and not clean:raise RuntimeError('Media/backend shutdown requires review')
    if owner is not None:owner.close()
