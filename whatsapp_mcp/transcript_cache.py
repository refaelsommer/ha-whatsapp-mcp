"""Four-hour SQLite transcript cache, keyed by account generation, chat, message and language."""
import json
import time
from contextlib import closing
from threading import Lock
from weakref import WeakValueDictionary


CACHE_SECONDS = 4 * 60 * 60
_cache_locks = WeakValueDictionary()
_cache_guard = Lock()


def cached_transcript(accounts, key, compute):
    # Serialize matching misses only. Other recordings can decode independently.
    with _cache_guard:
        lock = _cache_locks.get(key)
        if lock is None:
            lock = _cache_locks[key] = Lock()
    with lock:
        now = int(time.time())
        with closing(accounts.connect()) as db, db:
            db.execute('DELETE FROM voice_transcripts WHERE expires <= ?', (now,))
            row = db.execute(
                'SELECT result FROM voice_transcripts WHERE generation=? AND chat=? AND message=? AND language=?',
                key).fetchone()
        if row:
            try:
                cached = json.loads(row[0])
            except (ValueError, TypeError):
                cached = None
            if isinstance(cached, dict) and isinstance(cached.get('transcript'), str) and cached['transcript'].strip():
                return cached
            # Damaged cache data must not prevent a fresh decode.
        value = compute()
        with closing(accounts.connect()) as db, db:
            db.execute(
                'INSERT OR REPLACE INTO voice_transcripts(generation,chat,message,language,expires,result) '
                'SELECT ?,?,?,?,?,? WHERE EXISTS (SELECT 1 FROM accounts WHERE request_key=?)',
                (*key, int(time.time()) + CACHE_SECONDS, json.dumps(value), key[0]))
        return value
