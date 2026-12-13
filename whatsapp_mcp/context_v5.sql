-- Canonical handoff schema for continuity v9, SQLite format version 5.
CREATE TABLE IF NOT EXISTS schema_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chats(account TEXT NOT NULL, chat_id TEXT NOT NULL, chat_scope TEXT NOT NULL DEFAULT 'owner-self',
  created_at_utc TEXT NOT NULL, updated_at_utc TEXT NOT NULL, tracking_since_ms INTEGER, revision INTEGER NOT NULL DEFAULT 0,
  dropped_legacy_count INTEGER NOT NULL DEFAULT 0, dropped_legacy_before_ms INTEGER, dropped_legacy_note TEXT,
  PRIMARY KEY(account, chat_id));
CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, chat_id TEXT NOT NULL,
  event_ref TEXT NOT NULL, message_id TEXT NOT NULL, ts_utc TEXT NOT NULL, ts_epoch REAL NOT NULL, israel_date TEXT NOT NULL,
  local_time TEXT NOT NULL, accepted_at_ms INTEGER NOT NULL DEFAULT 0, caller_kind TEXT NOT NULL, requester_id TEXT,
  requester_name TEXT, text TEXT, status TEXT NOT NULL, truncated INTEGER NOT NULL DEFAULT 0, redaction_reason TEXT,
  is_recall_question INTEGER NOT NULL DEFAULT 0, updated_at_utc TEXT NOT NULL, source_bot TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user', reply_to_event_ref TEXT,
  UNIQUE(account, chat_id, event_ref));
CREATE INDEX IF NOT EXISTS idx_turns_chat_reply ON turns(account, chat_id, reply_to_event_ref);
CREATE INDEX IF NOT EXISTS idx_turns_chat_time ON turns(account, chat_id, ts_epoch, accepted_at_ms, event_ref);
CREATE INDEX IF NOT EXISTS idx_turns_chat_day ON turns(account, chat_id, israel_date, ts_epoch, accepted_at_ms, event_ref);
CREATE INDEX IF NOT EXISTS idx_turns_chat_updated ON turns(account, chat_id, updated_at_utc);
CREATE INDEX IF NOT EXISTS idx_turns_chat_msg ON turns(account, chat_id, message_id);
CREATE TABLE IF NOT EXISTS dedupe_refs(account TEXT NOT NULL, chat_id TEXT NOT NULL, event_ref TEXT NOT NULL,
  seen_at_utc TEXT NOT NULL, PRIMARY KEY(account, chat_id, event_ref));
CREATE INDEX IF NOT EXISTS idx_dedupe_seen ON dedupe_refs(account, chat_id, seen_at_utc);
CREATE TABLE IF NOT EXISTS dropped_counts(account TEXT NOT NULL, chat_id TEXT NOT NULL, israel_date TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(account, chat_id, israel_date));
CREATE VIRTUAL TABLE IF NOT EXISTS turns_fts USING fts5(text, content='turns', content_rowid='id', tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS turns_fts_ai AFTER INSERT ON turns WHEN new.text IS NOT NULL BEGIN
  INSERT INTO turns_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS turns_fts_ad AFTER DELETE ON turns WHEN old.text IS NOT NULL BEGIN
  INSERT INTO turns_fts(turns_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TRIGGER IF NOT EXISTS turns_fts_au AFTER UPDATE OF text ON turns BEGIN
  INSERT INTO turns_fts(turns_fts, rowid, text) SELECT 'delete', old.id, old.text WHERE old.text IS NOT NULL;
  INSERT INTO turns_fts(rowid, text) SELECT new.id, new.text WHERE new.text IS NOT NULL;
END;
