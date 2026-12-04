"""HA parent process helpers; no credentials passed to the media child."""
import os
import subprocess
import threading


class MediaChild:
    def __init__(self, owner, account, uid, gid, *, archive_enabled=False, maintenance_enabled=False):
        self.process = None
        self.stopping = threading.Event()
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
            print('Media coordinator unavailable; existing WhatsApp service retained.',flush=True)

    def _monitor(self):
        while not self.stopping.wait(0.5):
            if self.process.poll() is not None:
                print('Media coordinator exited; media jobs unavailable. Existing WhatsApp service retained.',flush=True)
                return

    def stop(self):
        self.stopping.set()
        if self.process is None or self.process.poll() is not None:return
        self.process.terminate()
        try:self.process.wait(timeout=35)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)


def finish_media_children(child, backend, owner):
    """Release supervisor ownership only after both subprocesses have exited."""
    try:
        if child is not None:child.stop()
    finally:
        if backend is not None and backend.poll() is None:
            backend.terminate()
            try:backend.wait(timeout=10)
            except subprocess.TimeoutExpired:
                backend.kill();backend.wait(timeout=5)
    # An exception above leaves ownership held until this parent exits; do not
    # deliberately release it while a failed cleanup may still have a child.
    if owner is not None:owner.close()
