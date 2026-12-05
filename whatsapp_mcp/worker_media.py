"""Start the existing Drive coordinator with one worker's UID and private options."""
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from threading import Event


def launch(slot, ref, uid, profile):
    directory = slot / 'cloud-media'
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, uid, uid)
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    process = subprocess.Popen([sys.executable, '-I', __file__, str(slot), ref],
        user=uid, group=uid, extra_groups=[], umask=0o077,
        env={'PATH':'/usr/local/bin:/usr/bin:/bin'}, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        with process.stdin as stream:
            stream.write(json.dumps(profile).encode())
        with process.stdout as stream:
            if not select.select([stream], [], [], 10)[0] or stream.readline(16) != b'ready\n':
                raise OSError('Media configuration unavailable')
        return process
    except BaseException:
        process.kill()
        process.wait()
        raise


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
        print('ready', flush=True)
        # Later coordinator diagnostics must never block on the startup pipe.
        with open(os.devnull, 'w') as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        sys.exit(run(slot / 'cloud-media', ref, stop))
    finally:
        owner.close()
