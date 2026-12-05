"""Recover a closed operator journal's plan, never its consent or execution rights.

The trusted installer supplies the private directory and host platform. No browser
paths, journal initialization, SQLite recovery, network calls or rollout occur.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

from cloud_artifact_check import unique_pairs
from cloud_rollout_journal import canonical, rollout_spec, validate_saved_steps

MAX_JOURNAL_BYTES = 64 * 1024 * 1024


def load_saved_plan(directory, *, platform):
    root_fd = owner_fd = data_fd = database = None
    try:
        root = Path(directory)
        if (platform not in ('arm64','amd64') or not root.is_absolute()
                or root != root.resolve(strict=True) or not hasattr(sqlite3.Connection,'deserialize')):
            raise ValueError()
        def identity(info):
            return (info.st_dev,info.st_ino,info.st_mode,info.st_uid,info.st_nlink,
                    info.st_size,info.st_mtime_ns,info.st_ctime_ns)
        def private(info):
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):raise ValueError()
            return identity(info)
        root_fd = os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        root_info = os.fstat(root_fd)
        if (root_info.st_uid != os.geteuid() or stat.S_IMODE(root_info.st_mode) != 0o700):raise ValueError()
        root_identity = identity(root_info)
        flags = os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
        owner_fd = os.open('owner.lock',flags,dir_fd=root_fd)
        owner_identity = private(os.fstat(owner_fd))
        fcntl.flock(owner_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        def unchanged():
            if (identity(root.lstat()) != root_identity
                    or private(os.stat('owner.lock',dir_fd=root_fd,follow_symlinks=False)) != owner_identity):raise ValueError()
            for suffix in ('-journal','-wal','-shm'):
                try:os.stat('rollout.sqlite3'+suffix,dir_fd=root_fd,follow_symlinks=False)
                except FileNotFoundError:continue
                raise ValueError()  # A dirty journal needs explicit recovery, not an immutable read.
        unchanged()
        data_fd = os.open('rollout.sqlite3',flags,dir_fd=root_fd)
        data_info = os.fstat(data_fd);data_identity = private(data_info)
        if not 100 <= data_info.st_size <= MAX_JOURNAL_BYTES:raise ValueError()
        raw = bytearray()
        while len(raw) <= data_info.st_size:
            chunk = os.read(data_fd,min(1024*1024,data_info.st_size+1-len(raw)))
            if not chunk:break
            raw.extend(chunk)
        if len(raw) != data_info.st_size or private(os.fstat(data_fd)) != data_identity:raise ValueError()
        if raw[:16] != b'SQLite format 3\0' or raw[18:20] != b'\x01\x01':raise ValueError()
        deadline = time.monotonic()+10
        database = sqlite3.connect(':memory:')
        database.deserialize(raw)
        database.execute('PRAGMA temp_store=MEMORY')
        database.execute('PRAGMA trusted_schema=OFF')
        database.execute('PRAGMA query_only=ON')
        database.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
        if database.execute('PRAGMA quick_check').fetchmany(2) != [('ok',)]:raise ValueError()
        if database.execute("SELECT name,type FROM sqlite_schema WHERE name IN ('binding','steps') ORDER BY name").fetchall() != [('binding','table'),('steps','table')]:raise ValueError()
        validate_saved_steps(database.execute('SELECT role,state,job FROM steps').fetchmany(4))
        rows = database.execute('SELECT id,spec FROM binding').fetchmany(2)
        if len(rows)!=1 or rows[0][0]!=1 or type(rows[0][1]) is not str or len(rows[0][1].encode())>65536:raise ValueError()
        saved = json.loads(rows[0][1],object_pairs_hook=unique_pairs)
        if type(saved) is not dict or set(saved)!={'snapshot','bindings','platform','steps','expected'} or saved['platform']!=platform:raise ValueError()
        spec = rollout_spec(saved['snapshot'],saved['bindings'],platform)
        if canonical(spec)!=rows[0][1] or time.monotonic()>deadline:raise ValueError()
        unchanged()
        if private(os.stat('rollout.sqlite3',dir_fd=root_fd,follow_symlinks=False)) != data_identity:raise ValueError()
        return dict(snapshot=spec['snapshot'],bindings=spec['bindings'],platform=platform,
                    plan_fingerprint=hashlib.sha256(canonical(spec).encode()).hexdigest(),
                    execution_authorized=False,live_scope_authorized=False)
    except Exception:
        raise ValueError('Saved operator plan unavailable; review private journal and recovery state') from None
    finally:
        if database is not None:database.close()
        for fd in (data_fd,owner_fd,root_fd):
            if fd is not None:os.close(fd)
