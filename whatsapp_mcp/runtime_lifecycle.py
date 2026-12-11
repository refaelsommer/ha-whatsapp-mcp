"""Own acquired services until normal shutdown or a partial startup failure."""
from contextlib import ExitStack
from subprocess import TimeoutExpired
from threading import Thread
import time

MONITOR_JOIN_SECONDS = 2


def wait_or_kill(child, timeout):
    """Reap a terminating child, enforcing the caller’s remaining grace period."""
    try:
        child.wait(timeout=timeout)
    except TimeoutExpired:
        child.kill()
        child.wait()


def stop_processes(children, grace_seconds):
    """Signal the group before waiting, then reap each child within one grace interval."""
    active = [child for child in children if child is not None and child.poll() is None]
    deadline = time.monotonic() + grace_seconds
    for child in active:
        child.terminate()
    for child in active:
        wait_or_kill(child, max(0, deadline - time.monotonic()))


class RuntimeLifecycle(ExitStack):
    def __init__(self, stop):
        super().__init__()
        self.stop = stop

    def __exit__(self, *exc):
        self.stop.set()
        return super().__exit__(*exc)

    def own_listener(self, server):
        # Close bound sockets even if later configuration fails before serve().
        self.callback(server.server_close)
        return server

    def serve(self, server):
        Thread(target=server.serve_forever, daemon=True).start()
        # shutdown() waits for serve_forever(); only register after starting.
        self.callback(server.shutdown)

    def monitor(self, target, *args):
        thread = Thread(target=target, args=args, daemon=True)
        thread.start()
        self.callback(thread.join, MONITOR_JOIN_SECONDS)
