"""Start the existing Drive coordinator with one worker's UID and private options."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from threading import Event


MEDIA_STARTUP_SECONDS = 10
MEDIA_READY = b'ready\n'


def _configure_child(channel, profile):
    deadline = time.monotonic() + MEDIA_STARTUP_SECONDS
    channel.settimeout(MEDIA_STARTUP_SECONDS)
    channel.sendall(profile)
    channel.shutdown(socket.SHUT_WR)
    received = b''
    while received != MEDIA_READY:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Media configuration timed out')
        channel.settimeout(remaining)
        chunk = channel.recv(len(MEDIA_READY) - len(received))
        received += chunk
        if not chunk or not MEDIA_READY.startswith(received):
            raise OSError('Media configuration unavailable')


def launch(slot, ref, uid, profile):
    directory = slot / 'cloud-media'
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, uid, uid)
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    payload = json.dumps(profile).encode()
    # The child uses stdin/stdout as before. The parent bounds both writes and
    # reads with one deadline, including a reply arriving in separate chunks.
    parent, child = socket.socketpair()
    with parent, child:
        process = subprocess.Popen([sys.executable, '-I', __file__, str(slot), ref],
            user=uid, group=uid, extra_groups=[], umask=0o077,
            env={'PATH':'/usr/local/bin:/usr/bin:/bin'}, stdin=child,
            stdout=child, stderr=subprocess.DEVNULL)
        child.close()
        try:
            _configure_child(parent, payload)
        except BaseException:
            process.kill()
            process.wait()
            raise
    return process


if __name__ == '__main__':
    # These modules come from the pinned account image.
    sys.path.insert(0, '/')
    from media_daemon import run
    from media_provision import configure_media

    slot, ref = Path(sys.argv[1]), sys.argv[2]
    profile = json.load(sys.stdin)
    options = {'cloud_media_enabled': True, 'allow_send': True,
               'cloud_media_config': json.dumps(profile['config']),
               'cloud_drive_config': json.dumps(profile['drive']) if 'drive' in profile else ''}
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    owner = configure_media(options, slot, ref, True, os.getuid(), os.getgid(), {})
    if owner is None:
        sys.exit(1)
    try:
        sys.stdout.buffer.write(MEDIA_READY)
        sys.stdout.buffer.flush()
        # Later coordinator diagnostics must never block on the startup channel.
        with open(os.devnull, 'w') as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        sys.exit(run(slot / 'cloud-media', ref, stop))
    finally:
        owner.close()
