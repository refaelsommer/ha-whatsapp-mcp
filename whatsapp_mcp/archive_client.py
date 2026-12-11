"""Read one worker's private archive in a subprocess running as that account."""
import json
from pathlib import Path
import subprocess
import sys

from runtime_config import worker_uid

ARCHIVE_TIMEOUT_SECONDS = 10
PICKER_TIMEOUT_SECONDS = 8


def query(storage, ref, request, *, timeout=ARCHIVE_TIMEOUT_SECONDS):
    uid = worker_uid(ref)
    result = subprocess.run(
        [sys.executable, '-I', str(Path(__file__).with_name('named_archive.py').resolve())],
        cwd=storage / ref, user=uid, group=uid, extra_groups=[], env={'PATH': '/usr/bin:/bin'},
        input=json.dumps(request), text=True, capture_output=True, timeout=timeout,
    )
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, 'named_archive.py')
    return json.loads(result.stdout)
