"""Bounded read-only transactions on the private operator consent journal."""
from contextlib import closing, contextmanager
import fcntl
import hashlib
import os
from pathlib import Path
import sqlite3
import stat

from cloud_account_observation import ROLES
from cloud_consent_policy import valid_clock


MAX_DATABASE_BYTES = 16 * 1024 * 1024
MAX_READ_SECONDS = 0.5
LOCK_TIMEOUT_SECONDS = 0.05
PROGRESS_INSTRUCTIONS = 100
MAX_PLAN_CHARS = 65_536
REQUIRED_FILES = ('rollout.sqlite3', 'owner.lock')
SQLITE_SIDECARS = ('rollout.sqlite3-journal', 'rollout.sqlite3-wal', 'rollout.sqlite3-shm')


def checked_time(clock):
    value = clock()
    if not valid_clock(value):
        raise ValueError('Invalid journal clock')
    return value


def plan_matches(spec, fingerprint):
    return (type(spec) is str and len(spec) <= MAX_PLAN_CHARS
            and hashlib.sha256(spec.encode()).hexdigest() == fingerprint)


def steps_match(db, allowed_states):
    rows = db.execute('SELECT role,state FROM steps').fetchall()
    return (len(rows) == len(ROLES) and {row['role'] for row in rows} == set(ROLES)
            and all(row['state'] in allowed_states for row in rows))


class ConsentJournal:
    def __init__(self, directory, clock, monotonic):
        if not callable(clock) or not callable(monotonic):
            raise ValueError('Invalid journal clock')
        self.directory = Path(directory)
        self.clock = clock
        self.monotonic = monotonic
        self.owner = os.geteuid()
        self.identity = self._file_identity()

    def _file_identity(self):
        root = self.directory
        info = root.lstat()
        if (not root.is_absolute() or root != root.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
                or info.st_uid != self.owner or stat.S_IMODE(info.st_mode) != 0o700):
            raise ValueError('Invalid journal directory')
        identities = {'.': (info.st_dev, info.st_ino)}
        for name in REQUIRED_FILES + SQLITE_SIDECARS:
            try:
                item = (root / name).lstat()
            except FileNotFoundError:
                if name in REQUIRED_FILES:
                    raise
                continue
            if (not stat.S_ISREG(item.st_mode) or item.st_uid != self.owner
                    or stat.S_IMODE(item.st_mode) != 0o600 or item.st_nlink != 1
                    or not 0 <= item.st_size <= MAX_DATABASE_BYTES):
                raise ValueError('Invalid journal file')
            if name in REQUIRED_FILES:
                identities[name] = (item.st_dev, item.st_ino)
        return identities

    def _has_active_owner(self):
        if self._file_identity() != self.identity:
            return False
        fd = os.open(self.directory / 'owner.lock', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != self.identity['owner.lock']:
                return False
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        finally:
            os.close(fd)

    def same_binding(self, other):
        return (self.directory == other.directory and self.owner == other.owner
                and self.identity == other.identity)

    @contextmanager
    def read(self, starts, expires):
        started = checked_time(self.monotonic)
        now = checked_time(self.clock)
        if not starts <= now < expires or not self._has_active_owner():
            raise ValueError('Consent journal unavailable')

        def timed_out():
            return not 0 <= checked_time(self.monotonic) - started <= MAX_READ_SECONDS

        uri = (self.directory / 'rollout.sqlite3').as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=LOCK_TIMEOUT_SECONDS)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            db.set_progress_handler(timed_out, PROGRESS_INSTRUCTIONS)
            db.execute('BEGIN')
            yield db, now
            if not now <= checked_time(self.clock) < expires or timed_out() or not self._has_active_owner():
                raise ValueError('Consent journal changed during read')
