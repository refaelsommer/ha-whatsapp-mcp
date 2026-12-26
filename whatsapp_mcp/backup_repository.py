"""Dashboard read models and deletion transactions for the shared backup library."""
from contextlib import closing
from dataclasses import dataclass
import time
from typing import Optional

from invocation_identity import QUEUE_ACTION_MATCH

ACTION_HISTORY_LIMIT = 500
STALE_CONFIRMATION = 'Confirmation expired or backup changed. Review the backup again.'


def install(db):
    db.execute("CREATE TABLE IF NOT EXISTS backup_changes(key TEXT PRIMARY KEY, version TEXT, updated TEXT)")
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_action_history (
        id INTEGER PRIMARY KEY, key TEXT NOT NULL, state TEXT NOT NULL, stamp TEXT NOT NULL)""")
    if 'action' not in {c[1] for c in db.execute('PRAGMA table_info(dashboard_action_history)')}:
        db.execute('ALTER TABLE dashboard_action_history ADD COLUMN action TEXT')
        for op in ('INSERT', 'UPDATE'):
            db.execute(f'DROP TRIGGER IF EXISTS dashboard_action_{op}')
    db.execute('CREATE INDEX IF NOT EXISTS history_action ON dashboard_action_history(key,action)')
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_action_sources (
        key TEXT, action TEXT, account TEXT, generation TEXT, chat TEXT, message_id TEXT,
        kind TEXT, source_time TEXT, PRIMARY KEY(key,action))""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS dashboard_source_prune AFTER DELETE ON dashboard_action_history
        WHEN OLD.action IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM dashboard_action_history WHERE key=OLD.key AND action=OLD.action)
        BEGIN DELETE FROM dashboard_action_sources WHERE key=OLD.key AND action=OLD.action; END""")
    for operation, condition in [('INSERT',''), ('UPDATE','WHEN OLD.state != NEW.state')]:
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS dashboard_action_{operation}
            AFTER {operation} ON automation_actions {condition} BEGIN
            INSERT INTO dashboard_action_history(key,action,state,stamp)
            VALUES(NEW.key,NEW.action,NEW.state,strftime('%Y-%m-%d %H:%M:%S UTC','now'));
            DELETE FROM dashboard_action_history WHERE id <= last_insert_rowid()-{ACTION_HISTORY_LIMIT};
            END""")
    for table in ('dot_automations', 'automation_actions', 'automation_runtime'):
        updates = 'UPDATE OF revision' if table == 'automation_runtime' else 'UPDATE'
        operations = [updates] if table == 'automation_runtime' else ['INSERT', updates]
        for operation in operations:
            name = 'stamp_' + table + '_' + operation.split()[0]
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {name} AFTER {operation} ON {table}
                BEGIN INSERT OR REPLACE INTO backup_changes VALUES
                (NEW.key,lower(hex(randomblob(16))),strftime('%Y-%m-%d %H:%M:%S UTC','now')); END""")

    # Chat-lane work is part of its parent's backup and deletion confirmation.
    db.execute("""CREATE TRIGGER IF NOT EXISTS stamp_backup_parent AFTER INSERT ON backup_changes
        WHEN EXISTS(SELECT 1 FROM invocation_lanes WHERE lane=NEW.key)
        BEGIN INSERT OR REPLACE INTO backup_changes(key,version,updated)
        SELECT responder,NEW.version,NEW.updated FROM invocation_lanes WHERE lane=NEW.key; END""")


QUERY = """SELECT d.key, json_extract(d.definition,'$.name'), json_extract(d.definition,'$.description'), d.revision, c.updated,
    COALESCE(c.version,'legacy'), COALESCE(r.revision,0), max(COALESCE(r.expires,0),COALESCE((SELECT max(lr.expires) FROM invocation_lanes l JOIN automation_runtime lr ON lr.key=l.lane WHERE l.responder=d.key),0)),
    (SELECT count(*) FROM automation_actions a WHERE (a.key=d.key OR a.key IN (SELECT lane FROM invocation_lanes WHERE responder=d.key)) AND a.state!='complete')
    , (EXISTS(SELECT 1 FROM json_each(d.bindings)) OR EXISTS(
        SELECT 1 FROM json_each(d.definition,'$.dependencies') dep
        WHERE lower(trim(json_extract(dep.value,'$.capability'))) = 'whatsapp'
           OR lower(trim(json_extract(dep.value,'$.capability'))) GLOB 'whatsapp.*'))
    FROM dot_automations d LEFT JOIN backup_changes c USING(key) LEFT JOIN automation_runtime r USING(key)"""


class BackupUnavailable(ValueError):
    pass


class BackupConflict(ValueError):
    pass


@dataclass(frozen=True)
class Backup:
    key: str
    name: str
    description: Optional[str]
    revision: int
    updated: Optional[str]
    version: str
    checkpoint: int
    expires: int
    pending: int
    is_whatsapp: int


class BackupRepository:
    def __init__(self, accounts):
        self.accounts = accounts

    def list(self):
        with closing(self.accounts.connect()) as db:
            return [Backup(*row) for row in db.execute(QUERY + ' ORDER BY c.updated DESC,d.key')]

    @staticmethod
    def _review(db, key):
        row = db.execute(QUERY + ' WHERE d.key=?', (key,)).fetchone()
        if row is None:
            raise BackupUnavailable('Backup unavailable')
        backup = Backup(*row)
        if backup.pending or backup.expires > time.time():
            raise BackupConflict('Reconcile outstanding actions and release the active executor before deleting.')
        finishing = db.execute("""
            SELECT 1 FROM invocation_outbox WHERE state IN ('queued','processing')
            AND (runtime=? OR runtime IN (SELECT lane FROM invocation_lanes WHERE responder=?))
            LIMIT 1""", (key, key)).fetchone()
        if finishing:
            raise BackupConflict('Wait for the queued reply to finish before deleting this backup.')
        waiting = db.execute(f"""
            SELECT 1 FROM invocation_queue q
            JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
            WHERE q.responder=? AND q.deadline>=unixepoch()
              AND NOT EXISTS(SELECT 1 FROM deleting WHERE ref=q.account)
              AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH} AND a.state='complete')
            LIMIT 1""", (key,)).fetchone()
        if waiting:
            raise BackupConflict('An invocation is waiting. Finish or clear its queue before deleting this backup.')
        return backup

    def review(self, key):
        with closing(self.accounts.connect()) as db:
            return self._review(db, key)

    def delete(self, key, reviewed_version, deadline):
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            backup = self._review(db, key)
            if backup.version != reviewed_version or deadline < time.time():
                raise BackupConflict(STALE_CONFIRMATION)
            # A terminal queue entry relies on its journal row to suppress another wake.
            # Remove those entries alongside the journal while admission is fenced.
            db.execute('DELETE FROM invocation_queue WHERE responder=?', (key,))
            for table in ('dashboard_action_history', 'automation_actions', 'automation_runtime',
                          'backup_changes', 'dot_automations'):
                db.execute(f'DELETE FROM {table} WHERE key=? OR key IN '
                           '(SELECT lane FROM invocation_lanes WHERE responder=?)', (key, key))
            db.execute('DELETE FROM invocation_lanes WHERE responder=?', (key,))
