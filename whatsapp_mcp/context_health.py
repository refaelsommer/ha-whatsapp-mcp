"""Bounded admin diagnostics for the active HA-managed context only."""
from contextlib import closing
import sqlite3
from threading import Lock
from time import monotonic, time

from assignments import RESPONDER, default_responder, effective_owner
from context_handoff import SCHEMA_VERSION, snapshot_version
from context_repository import controls_locked

CHECK_SECONDS = 0.75
LOCK_MS = 50
# One app per process. Concurrent dashboard tabs must not stack integrity scans.
_scanning = Lock()


def _selection(accounts):
    service = getattr(getattr(accounts, 'context_sync', None), 'service', None)
    if not service:
        return 'external'
    with closing(accounts.connect()) as db:
        db.execute(f'PRAGMA busy_timeout={LOCK_MS}')
        db.execute('BEGIN')
        if controls_locked(db):
            return 'pending'
        bot = default_responder(db)
        if bot not in ('dot', 'grok') or effective_owner(db, RESPONDER, bot) != bot:
            return 'unavailable'
        if not service.handles_phase(db, bot, 'backup'):
            return 'external'
        path = service.path(db, bot)
        if not path:
            return 'unavailable'
        info = path.lstat()
        return bot, path, info.st_dev, info.st_ino


def _measure(path):
    started = monotonic()
    now = time()
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=LOCK_MS/1000)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.set_progress_handler(lambda: int(monotonic()-started >= CHECK_SECONDS), 1000)
        db.execute('BEGIN')
        try:
            if snapshot_version(db) != SCHEMA_VERSION or db.execute('PRAGMA quick_check(1)').fetchone() != ('ok',):
                return dict(state='invalid')
        except ValueError:
            return dict(state='invalid')
        pages = db.execute('PRAGMA page_count').fetchone()[0]
        page_size = db.execute('PRAGMA page_size').fetchone()[0]
        chats = db.execute('SELECT count(*) FROM chats').fetchone()[0]
        total, users, recent, latest = db.execute("""
            SELECT count(*), count(*) FILTER (WHERE role='user'),
                count(*) FILTER (WHERE ts_epoch > ? AND ts_epoch <= ?), max(ts_epoch)
            FROM turns""", (now-86400, now)).fetchone()
    if latest is not None and (not isinstance(latest, (int, float)) or not 0 <= latest < 253402300800):
        return dict(state='invalid')
    elapsed = monotonic()-started
    if elapsed >= CHECK_SECONDS:
        return dict(state='timeout')
    return dict(state='ok', bytes=pages*page_size, messages=total, users=users, replies=total-users,
                chats=chats, recent=recent, latest=int(latest) if latest is not None else None,
                elapsed_ms=round(elapsed*1000, 2), checked=int(time()))


def health(accounts):
    """Return only aggregate metadata or a fixed diagnostic. Never expose SQL errors."""
    if not _scanning.acquire(blocking=False):
        return dict(state='busy')
    try:
        selected = _selection(accounts)
        if isinstance(selected, str):
            return dict(state=selected)
        bot, path, *_ = selected
        result = _measure(path)
        if _selection(accounts) != selected:
            return dict(state='pending')
        if result['state'] == 'ok':
            result['bot'] = bot
        return result
    except sqlite3.Error as error:
        code = getattr(error, 'sqlite_errorcode', 0) & 255
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return dict(state='busy')
        if code == sqlite3.SQLITE_INTERRUPT:
            return dict(state='timeout')
        if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_ERROR):
            return dict(state='invalid')
        return dict(state='unavailable')
    except (ValueError, OSError, TypeError):
        return dict(state='unavailable')
    finally:
        _scanning.release()
