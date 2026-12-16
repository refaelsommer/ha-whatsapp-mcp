"""Admin preview and atomic recovery of the current managed context's data only."""
from contextlib import closing
from functools import lru_cache
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time

from assignments import RESPONDER, default_responder, effective_owner
from context_handoff import SCHEMA_VERSION, check_file, online_backup
from context_merge import SCHEMA, TABLES
from context_repository import controls_locked, request_pending
from context_sync import ID
from invocation_queue import lane_work_pending
import snapshot_history

REVIEW_SECONDS = 300
_JOURNALS = ('delete', 'truncate', 'persist')
# The browser also knows its CSRF token. Never rely on that alone to sign an impact review.
_KEY = secrets.token_bytes(32)


def _schema(db, name):
    return db.execute(f"""SELECT type, name, sql FROM {name}.sqlite_schema
        WHERE name NOT IN ('sqlite_stat1','sqlite_stat4') ORDER BY type,name""").fetchall()


@lru_cache(maxsize=1)
def _local_schema():
    with closing(sqlite3.connect(':memory:')) as reference:
        reference.executescript(SCHEMA)
        return _schema(reference, 'main')


def _selection(db, sync, sid):
    service = sync.service
    bot = default_responder(db)
    if (not service or controls_locked(db) or bot not in ('dot','grok')
            or effective_owner(db,RESPONDER,bot) != bot or not service.owner_reader(bot)
            or not service.handles_phase(db,bot,'backup')):
        raise ValueError('Managed reader unavailable')
    active = service.path(db,bot)
    if not active or (service.managed_return and not db.execute(
            'SELECT 1 FROM context_host_selection WHERE bot=? AND sid=?',(bot,active.name)).fetchone()):
        raise ValueError('Missing selection')
    if request_pending(db) or lane_work_pending(db, RESPONDER) or db.execute("""
        SELECT 1 FROM invocation_outbox WHERE state IN ('queued','processing') UNION ALL
        SELECT 1 FROM automation_runtime WHERE key=? AND expires>unixepoch()
        LIMIT 1""",(RESPONDER,)).fetchone():
        raise ValueError('Active requests')
    revision = db.execute('SELECT max(revision) FROM assignment_wakes').fetchone()[0]
    snapshots = snapshot_history.entries(db)
    entry = next((row for row in snapshots if row['sid']==sid), None)
    if (not entry or entry['source']!=bot or entry['version']!=SCHEMA_VERSION
            or entry['policy']!=snapshot_history.policy_stamp(service)):
        raise ValueError('Snapshot unavailable')
    return active, entry, revision, [row['sid'] for row in snapshots]


def _file_stamp(path):
    if path.is_symlink() or not path.is_file() or path.parent.is_symlink():
        raise ValueError('Unsafe file')
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _impact(db):
    # Never drop a tombstone, revive hidden text, or reassign an event.
    if db.execute("""SELECT 1 FROM live.turns l LEFT JOIN saved.turns s USING(account,chat_id,event_ref)
        WHERE (l.status='deleted' AND s.status IS NOT 'deleted')
           OR (l.status='redacted' AND coalesce(s.status,'') NOT IN ('deleted','redacted'))
           OR (s.id IS NOT NULL AND (l.role IS NOT s.role OR l.caller_kind IS NOT s.caller_kind
                OR l.message_id IS NOT s.message_id OR l.reply_to_event_ref IS NOT s.reply_to_event_ref))
           LIMIT 1""").fetchone():
        raise ValueError('Protected records would change')
    current, incoming, current_chats, new_chats, common = db.execute("""
        SELECT (SELECT count(*) FROM live.turns), (SELECT count(*) FROM saved.turns),
               (SELECT count(*) FROM live.chats), (SELECT count(*) FROM saved.chats),
               (SELECT count(*) FROM live.turns JOIN saved.turns USING(account,chat_id,event_ref))""").fetchone()
    return dict(current_messages=current, snapshot_messages=incoming, current_chats=current_chats,
                snapshot_chats=new_chats, added=incoming-common, removed=current-common)


def _replace(db, sync, active, entry):
    # Register the durable safety file in the same transaction as the live rows.
    safety_id = secrets.token_hex(32)
    path = sync.root/safety_id
    online_backup(active, path)
    proof = check_file(path)
    sync.service.validate(path)
    with path.open('rb') as file:
        os.fsync(file.fileno())
    directory = os.open(sync.root, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    snapshot_history.set_safety(db,safety_id,entry['source'],proof['bytes'],proof['sha256'],
                                int(time.time()),entry['policy'])
    # Exact locally generated DDL was checked before allowing SQLite's FTS triggers.
    db.execute('PRAGMA live.secure_delete=ON')
    db.execute('PRAGMA trusted_schema=ON')
    for table in reversed(TABLES):
        db.execute(f'DELETE FROM live.{table}')
    for table in TABLES:
        db.execute(f'INSERT INTO live.{table} SELECT * FROM saved.{table}')
    db.execute("INSERT INTO live.turns_fts(turns_fts,rank) VALUES ('integrity-check',1)")
    if db.execute('PRAGMA live.quick_check(1)').fetchone() != ('ok',):
        raise ValueError('Restore validation failed')


def _operation(accounts, sid, secret, review):
    if not isinstance(sid,str) or not re.fullmatch(ID['pattern'],sid) or not secret:
        raise ValueError('Invalid snapshot')
    sync = getattr(accounts,'context_sync',None)
    if not sync or sync.root.is_symlink():
        raise ValueError('History unavailable')
    applying = review is not None
    now = int(time.time())
    if applying and (not isinstance(review,str) or not re.fullmatch('[0-9]{10}:[a-f0-9]{64}',review)):
        raise ValueError('Invalid confirmation')
    issued = int(review[:10]) if applying else now
    if not 0 <= now-issued < REVIEW_SECONDS:
        raise ValueError('Expired confirmation')
    saved = sync.root/sid
    with closing(sqlite3.connect(accounts.database.absolute().as_uri()+'?mode=rw',uri=True,timeout=2)) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        selected = _selection(db, sync, sid)
        active, entry, revision, ids = selected
        stamps = [_file_stamp(p) for p in (active,saved)]
        db.execute("ATTACH DATABASE ? AS live",(active.as_uri()+'?mode=rw',))
        db.execute("ATTACH DATABASE ? AS saved",(saved.as_uri()+'?mode=ro&immutable=1',))
        # SQLite's multi-file super-journal requires persistent rollback journals.
        for name in ('main','live'):
            if db.execute(f'PRAGMA {name}.journal_mode').fetchone()[0] not in _JOURNALS:
                raise ValueError('Cannot guarantee atomic recovery')
            db.execute(f'PRAGMA {name}.synchronous=FULL')
        db.execute('BEGIN IMMEDIATE' if applying else 'BEGIN')
        if selected != _selection(db,sync,sid):
            raise ValueError('Selection changed')
        for name,path in (('live',active),('saved',saved)):
            if _schema(db,name)!=_local_schema():
                raise ValueError('Unsupported layout')
            proof = check_file(path)
            if name=='live':
                baseline = proof['sha256']
            if name=='saved' and (proof['bytes'],proof['sha256'])!=(entry['bytes'],entry['digest']):
                raise ValueError('Snapshot changed')
            sync.service.validate(path)
        impact = _impact(db)
        evidence = [secret,issued,active.name,baseline,stamps,entry,revision,ids,impact]
        token = hmac.new(_KEY,json.dumps(evidence,sort_keys=True).encode(),hashlib.sha256).hexdigest()
        signed = f'{issued}:{token}'
        if stamps!=[_file_stamp(p) for p in (active,saved)]:
            raise ValueError('Files changed')
        if not applying:
            return dict(review=signed, source=entry['source'], updated=entry['updated'],
                        bytes=entry['bytes'], **impact)
        if not hmac.compare_digest(signed,review) or time.time() >= issued + REVIEW_SECONDS:
            raise ValueError('Stale confirmation')
        try:
            _replace(db,sync,active,entry)
        finally:
            sync.cleanup_needed = True


def preview(accounts, sid, secret):
    return _run(accounts, sid, secret, None)


def restore(accounts, sid, secret, review):
    if not review:
        raise ValueError('Missing confirmation')
    _run(accounts, sid, secret, review)


def _run(accounts,sid,secret,review):
    try:
        return _operation(accounts,sid,secret,review)
    except (ValueError, OSError, TypeError, sqlite3.Error):
        raise ValueError('Review unavailable or stale') from None
