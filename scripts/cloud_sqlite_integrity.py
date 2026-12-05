"""Bounded in-memory integrity check for an explicitly sidecar-free SQLite image.

No source file, checkpoint, restore or connection to a live database. Execute in
an owned resource-limited worker. Structural integrity is not schema compatibility.
"""
import sqlite3

MAX_SQLITE_BYTES=128*1024*1024


def verify_sqlite_image(data,check):
    database=None
    try:
        if (type(data) not in (bytes,bytearray) or not 100<=len(data)<=MAX_SQLITE_BYTES
                or data[:16]!=b'SQLite format 3\0' or data[18] not in (1,2) or data[19] not in (1,2)
                or not callable(check) or not hasattr(sqlite3.Connection,'deserialize')):raise ValueError()
        check()
        # SQLite documents this normalization for deserialize. Only an isolated
        # memory copy changes, after caller verification of the original hash.
        # The caller must separately reject every WAL/SHM/journal archive member.
        copy=bytearray(data);copy[18]=copy[19]=1
        database=sqlite3.connect(':memory:')
        database.deserialize(copy)
        del copy
        database.execute('PRAGMA temp_store=MEMORY')
        database.execute('PRAGMA trusted_schema=OFF')
        database.execute('PRAGMA query_only=ON')
        def progress():
            try:check();return 0
            except Exception:return 1
        database.set_progress_handler(progress,1000)
        rows=database.execute('PRAGMA integrity_check').fetchmany(2)
        check()
        if rows!=[('ok',)]:raise ValueError()
    except Exception:
        raise ValueError('SQLite image integrity unavailable') from None
    finally:
        if database is not None:database.close()
