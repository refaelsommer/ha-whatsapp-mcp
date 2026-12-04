"""Private operator key storage; explicit initialization, no automatic recovery.

The caller supplies an existing trusted private directory outside source control.
No CLI, environment discovery, network access or startup wiring is provided.
"""
from contextlib import contextmanager
import fcntl
import os
import secrets
import stat

NAME = 'preservation.key'


class PreservationKeyError(ValueError):
    pass


def _private(fd, *, directory=False):
    info = os.fstat(fd)
    if (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != (0o700 if directory else 0o600)
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (not directory and info.st_nlink != 1)):
        raise ValueError()


@contextmanager
def _locked(directory):
    parent = lock = None
    try:
        parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        _private(parent, directory=True)
        lock = os.open('preservation.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                       0o600, dir_fd=parent)
        _private(lock)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield parent
    except Exception:
        raise PreservationKeyError('Preservation key unavailable; review private storage without regenerating') from None
    finally:
        if lock is not None: os.close(lock)
        if parent is not None: os.close(parent)


def _read(parent):
    fd = os.open(NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    try:
        _private(fd)
        if os.fstat(fd).st_size != 32: raise ValueError()
        value = os.read(fd, 33)
        if len(value) != 32: raise ValueError()
        return value
    finally:
        os.close(fd)


def load_key(directory):
    """Load only. Missing/invalid keys never cause initialization or replacement."""
    with _locked(directory) as parent:
        return _read(parent)


def initialize_key(directory):
    """Explicit first setup only; refuse every existing key, even a valid one.

    Requires a new baseline approval at the caller; this helper grants none.
    Durable atomic publication never overwrites an existing key. An uncertain
    failure must be followed by inspection/load, not automatic reinitialization.
    """
    with _locked(directory) as parent:
        temporary = '.preservation-' + secrets.token_hex(16)
        fd = None
        try:
            try: os.stat(NAME, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError: pass
            else: raise ValueError()
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent)
            value = secrets.token_bytes(32)
            offset = 0
            while offset < len(value):
                count = os.write(fd, value[offset:])
                if count <= 0: raise ValueError()
                offset += count
            os.fsync(fd)
            os.close(fd); fd = None
            os.link(temporary, NAME, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
            os.unlink(temporary, dir_fd=parent)
            os.fsync(parent)
            return _read(parent)
        finally:
            if fd is not None: os.close(fd)
            try: os.unlink(temporary, dir_fd=parent)
            except FileNotFoundError: pass
