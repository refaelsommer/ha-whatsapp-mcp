"""Merge v4/v5 inputs into a scoped v5 database without confusing replies with requests."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from context_handoff import SCHEMA_VERSION, online_backup, check_file, snapshot_version

SCHEMA = Path(__file__).with_name('context_v5.sql').read_text()
TURN_LIMIT = 100_000
TEXT_LIMIT = 2_000
DAYS = 365
TABLES = ('chats','turns','dedupe_refs','dropped_counts')


def scope_validator(allowed):
    """Require an explicit local policy for every account/chat, including tombstones."""
    policy = dict(allowed)
    def validate(path):
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            snapshot_version(db)
            for account, chat, scope in db.execute('SELECT account, chat_id, chat_scope FROM chats'):
                if not account or not chat or scope not in ('owner-self','dm','group','member') or policy.get((account,chat))!=scope:
                    raise ValueError('Unapproved history scope')
            for table in TABLES[1:]:
                if db.execute(f"""SELECT 1 FROM {table} t LEFT JOIN chats c USING(account,chat_id)
                                  WHERE c.account IS NULL LIMIT 1""").fetchone():
                    raise ValueError('Unbound history')
            if db.execute("""SELECT 1 FROM turns WHERE requester_id IS NOT NULL
                OR status NOT IN ('ok','deleted','redacted','missing_text')
                OR caller_kind NOT IN ('owner','member') OR length(text)>?
                OR (text IS NOT NULL AND typeof(text)!='text')
                OR ((status!='ok' OR redaction_reason IS NOT NULL) AND text IS NOT NULL)
                OR event_ref='' OR message_id='' LIMIT 1""",(TEXT_LIMIT,)).fetchone():
                raise ValueError('Invalid turn')
    return validate


def _merge(db, path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as src:
        src.execute('PRAGMA trusted_schema=OFF')
        version = snapshot_version(src)
        for table in TABLES:
            columns = [c[1] for c in db.execute(f'PRAGMA table_info({table})') if c[1]!='id']
            names = ','.join(columns)
            projection = names
            if version == 4 and table == 'turns':
                projection = ','.join({'role':"'user'",'reply_to_event_ref':'NULL'}.get(c,c) for c in columns)
            values = ','.join('?' for _ in columns)
            conflict = {
                'chats': """DO UPDATE SET tracking_since_ms=min(tracking_since_ms,excluded.tracking_since_ms),
                    dropped_legacy_count=max(dropped_legacy_count,excluded.dropped_legacy_count),
                    dropped_legacy_before_ms=coalesce(dropped_legacy_before_ms,excluded.dropped_legacy_before_ms),
                    dropped_legacy_note=coalesce(dropped_legacy_note,excluded.dropped_legacy_note),
                    created_at_utc=min(created_at_utc,excluded.created_at_utc),
                    updated_at_utc=max(updated_at_utc,excluded.updated_at_utc),revision=max(revision,excluded.revision)""",
                'turns': """DO UPDATE SET text=excluded.text,status=excluded.status,
                    redaction_reason=excluded.redaction_reason,truncated=excluded.truncated,
                    updated_at_utc=excluded.updated_at_utc
                    WHERE status!='deleted' AND (excluded.status='deleted'
                    OR (excluded.status='redacted' AND status!='redacted')
                    OR (status='missing_text' AND excluded.status='ok' AND excluded.text IS NOT NULL))""",
                'dedupe_refs': 'DO NOTHING',
                'dropped_counts': 'DO UPDATE SET count=max(count,excluded.count)',
            }[table]
            db.executemany(f'INSERT INTO {table}({names}) VALUES({values}) ON CONFLICT {conflict}',
                           src.execute(f'SELECT {projection} FROM {table}'))


def merge_v5(previous, bot, validate_scope):
    """Only trusted local DDL runs on the new database. Neither input is modified."""
    if bot not in ('dot','grok'):
        raise ValueError('Unknown target')
    def merge(incoming, candidate):
        if candidate.exists() or candidate.is_symlink():
            raise ValueError('Already staged')
        with closing(sqlite3.connect(candidate)) as db, db:
            db.execute('PRAGMA secure_delete=ON')
            db.executescript(SCHEMA)
            # A collision must never silently reclassify a request as a reply, or vice versa.
            db.execute("""CREATE TEMP TRIGGER reject_relabel BEFORE INSERT ON turns
                WHEN EXISTS(SELECT 1 FROM turns t WHERE t.account=NEW.account
                AND t.chat_id=NEW.chat_id AND t.event_ref=NEW.event_ref
                AND (t.role IS NOT NEW.role OR t.reply_to_event_ref IS NOT NEW.reply_to_event_ref
                     OR t.caller_kind IS NOT NEW.caller_kind))
                BEGIN SELECT RAISE(ABORT, 'Conflicting context identity'); END""")
            now = datetime.now(timezone.utc)
            cutoff = (now.astimezone(ZoneInfo('Asia/Jerusalem')).date()-timedelta(days=DAYS-1)).isoformat()
            db.executemany('INSERT INTO schema_meta VALUES (?,?)',[
                ('schema_version',str(SCHEMA_VERSION)),('source_bot',bot),('created_at_utc',now.isoformat()),
                ('last_import_at_utc',now.isoformat())])
            if previous is not None:
                baseline = candidate.with_name('baseline.sqlite')
                online_backup(previous, baseline)
                try:
                    check_file(baseline)
                    validate_scope(baseline)
                    _merge(db,baseline)
                finally:
                    baseline.unlink(missing_ok=True)
            validate_scope(incoming)
            _merge(db,incoming)
            # An expired trigger may have fallen out of retention. If present, it
            # must be a user request in this same chat and caller lane.
            if db.execute("""SELECT 1 FROM turns r JOIN turns t ON r.account=t.account
                    AND r.chat_id=t.chat_id AND r.reply_to_event_ref=t.event_ref
                    WHERE r.role='assistant' AND (t.role!='user' OR t.caller_kind!=r.caller_kind)
                    LIMIT 1""").fetchone():
                raise ValueError('Mismatched reply target')
            db.execute("""INSERT OR IGNORE INTO dedupe_refs
                SELECT account,chat_id,event_ref,updated_at_utc FROM turns""")
            db.execute("""DELETE FROM turns WHERE israel_date<? OR id IN (
                SELECT id FROM (SELECT id,row_number() OVER (PARTITION BY account,chat_id
                ORDER BY ts_epoch DESC,accepted_at_ms DESC,event_ref DESC) AS n FROM turns) WHERE n>?)""",
                (cutoff,TURN_LIMIT))
            db.execute("""DELETE FROM dedupe_refs WHERE rowid IN (
                SELECT rid FROM (SELECT rowid AS rid,row_number() OVER (PARTITION BY account,chat_id
                ORDER BY seen_at_utc DESC,event_ref DESC) AS n FROM dedupe_refs) WHERE n>?)""",(2*TURN_LIMIT,))
            db.execute('UPDATE chats SET revision=revision+1')
            db.execute("INSERT INTO turns_fts(turns_fts) VALUES ('rebuild')")
            db.execute("INSERT INTO turns_fts(turns_fts,rank) VALUES ('integrity-check',1)")
    return merge


# Existing callers still get the current, lossless output format.
merge_v4 = merge_v5
