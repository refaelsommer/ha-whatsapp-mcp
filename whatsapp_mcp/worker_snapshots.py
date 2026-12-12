"""Publish replaceable JSON configuration to its account worker."""
import json
import os
from pathlib import Path
import tempfile


def publish_worker_snapshot(path, worker_gid, value):
    path = Path(path)
    temporary = tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False)
    try:
        with temporary:
            json.dump(value, temporary)
            temporary.flush()
            os.fchown(temporary.fileno(), 0, worker_gid)
            os.fchmod(temporary.fileno(), 0o440)
        os.replace(temporary.name, path)
    finally:
        Path(temporary.name).unlink(missing_ok=True)
