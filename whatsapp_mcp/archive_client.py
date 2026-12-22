"""Read one worker's private archive in a subprocess running as that account."""
import json
from pathlib import Path
import re
import subprocess
import sys

from runtime_config import worker_uid

ARCHIVE_TIMEOUT_SECONDS = 10
HISTORY_SEARCH_SECONDS = 30
PICKER_TIMEOUT_SECONDS = 8
PAIRED_IDENTITY_TIMEOUT_SECONDS = 8


def _run_reader(storage, ref, script, arguments, timeout, input_text=None):
    uid = worker_uid(ref)
    return subprocess.run(
        [sys.executable, '-I', str(Path(__file__).with_name(script).resolve()), *arguments],
        cwd=storage / ref, user=uid, group=uid, extra_groups=[], env={'PATH': '/usr/bin:/bin'},
        input=input_text, text=True, capture_output=True, timeout=timeout,
    )


def paired_identity(storage, ref):
    result = _run_reader(storage, ref, 'worker_entry.py', ['--paired-self'], PAIRED_IDENTITY_TIMEOUT_SECONDS)
    jid = result.stdout.strip()
    return jid if result.returncode == 0 and re.fullmatch(r'[0-9]+@s\.whatsapp\.net', jid) else None


def query(storage, ref, request, *, timeout=ARCHIVE_TIMEOUT_SECONDS):
    if request.get('operation') == 'search_history' and timeout == ARCHIVE_TIMEOUT_SECONDS:
        timeout = HISTORY_SEARCH_SECONDS
    result = _run_reader(storage, ref, 'named_archive.py', [], timeout, json.dumps(request))
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, 'named_archive.py')
    return json.loads(result.stdout)


def paired_label(storage, ref):
    """Only use a printable display label. The verified JID establishes identity."""
    from accounts import MAX_ACCOUNT_NAME_CHARS
    result = _run_reader(storage, ref, 'worker_entry.py', ['--paired-label'], PAIRED_IDENTITY_TIMEOUT_SECONDS)
    label = result.stdout.strip()
    if result.returncode == 0 and label.isprintable() and 0 < len(label) <= MAX_ACCOUNT_NAME_CHARS:
        return label
    return None
