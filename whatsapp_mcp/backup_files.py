"""File operations for offline backup verification and staging."""
from contextlib import contextmanager
import hashlib
import os
import stat

COPY_CHUNK_BYTES = 1024 * 1024


@contextmanager
def open_regular_backup(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as source:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Regular backup file required')
        yield source


def stream_digest(source, copy_to=None):
    checksum = hashlib.sha256()
    for chunk in iter(lambda: source.read(COPY_CHUNK_BYTES), b''):
        checksum.update(chunk)
        if copy_to is not None:
            copy_to.write(chunk)
    return checksum.hexdigest()


def sync_directory(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
