"""Verified SQLite exports and a separate, replaceable pre-restore safety copy."""
from contextlib import closing
from hashlib import sha256
import json

MAX_SNAPSHOTS = 30


def install(db):
    db.execute(f"""CREATE TABLE IF NOT EXISTS context_retention(
        id INTEGER PRIMARY KEY CHECK(id=1), copies INTEGER NOT NULL CHECK(copies BETWEEN 1 AND {MAX_SNAPSHOTS}))""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_snapshots(
        seq INTEGER PRIMARY KEY, sid TEXT UNIQUE NOT NULL, source TEXT NOT NULL, bytes INTEGER NOT NULL,
        digest TEXT NOT NULL, updated INTEGER NOT NULL, policy TEXT, safety INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS context_single_safety
                  ON context_snapshots(safety) WHERE safety=1""")
    # Preserve the old verified slot, but never infer its historical scope from today's settings.
    _preserve_legacy(db)


def limit(db):
    row = db.execute('SELECT copies FROM context_retention WHERE id=1').fetchone()
    return row[0] if row else 1


def save_limit(accounts, value, previous):
    from context_repository import controls_locked
    if (not isinstance(value, str) or not value.isascii() or not value.isdecimal()
            or not 1 <= int(value) <= MAX_SNAPSHOTS):
        raise ValueError('Invalid snapshot count')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not getattr(accounts, 'context_sync', None) or controls_locked(db) or str(limit(db)) != previous:
            raise ValueError('Backup settings changed')
        # Reductions take effect only on the next successful export.
        db.execute('INSERT OR REPLACE INTO context_retention VALUES(1,?)', (int(value),))


def policy_stamp(service):
    """Include dynamically enrolled accounts and their SELF ceilings in the restore fence."""
    bindings = [service.policy, service.generations, getattr(service.scopes, 'owners', {}),
                sorted(getattr(service.scopes, 'self_only', ()))]
    return sha256(json.dumps(bindings, sort_keys=True).encode()).hexdigest()


def entries(db):
    rows = db.execute("""SELECT sid,source,bytes,updated,digest,version,policy,safety
        FROM context_snapshots LEFT JOIN context_evidence USING(sid) ORDER BY seq DESC""")
    return [dict(sid=sid, source=source, bytes=size, updated=updated, digest=digest,
                 version=version, policy=policy, safety=bool(safety))
            for sid, source, size, updated, digest, version, policy, safety in rows]


def _preserve_legacy(db):
    db.execute("""INSERT OR IGNORE INTO context_snapshots(sid,source,bytes,digest,updated,policy)
        SELECT sid,source,bytes,digest,updated,NULL FROM context_slot""")


def publish(db, policy):
    """Rotate metadata in the export transaction. The synchronizer cleans files after commit."""
    _preserve_legacy(db)
    db.execute("""INSERT OR REPLACE INTO context_slot SELECT 1,sid,source,bytes,digest,unixepoch()
                  FROM context_switch""")
    db.execute("""INSERT INTO context_snapshots(sid,source,bytes,digest,updated,policy)
        SELECT sid,source,bytes,digest,updated,? FROM context_slot""", (policy,))
    db.execute("""DELETE FROM context_snapshots WHERE seq IN
        (SELECT seq FROM context_snapshots WHERE safety=0 ORDER BY seq DESC LIMIT -1 OFFSET ?)""",
               (limit(db),))


def set_safety(db, sid, source, size, digest, updated, policy):
    """Called inside the restore transaction after the new safety file has been verified."""
    db.execute('DELETE FROM context_snapshots WHERE safety=1')
    db.execute('INSERT INTO context_evidence(sid,version) VALUES(?,5)', (sid,))
    db.execute("""INSERT INTO context_snapshots(sid,source,bytes,digest,updated,policy,safety)
                  VALUES(?,?,?,?,?,?,1)""", (sid, source, size, digest, updated, policy))
