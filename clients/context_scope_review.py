"""Local, read-only scope counts. Never creates a policy or exports identifiers."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from context_merge import CHAT_SCOPES, TABLES


def review(database: Path, allowed=None):
    """Compare one committed view, including WAL, to the worker's existing map."""
    if callable(allowed):
        accepts = allowed
    else:
        policy = dict(allowed or {})
        def accepts(account, chat, scope):
            return policy.get((account, chat)) == scope
    counts = dict.fromkeys(CHAT_SCOPES, 0)
    unmatched = unsupported = 0
    uri = database.resolve(strict=True).as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if not set(TABLES) <= tables:
            raise ValueError('Missing context tables')
        for account, chat, scope in db.execute('SELECT account,chat_id,chat_scope FROM chats'):
            if not account or not chat or scope not in counts:
                unsupported += 1
            else:
                counts[scope] += 1
                if not accepts(account, chat, scope):
                    unmatched += 1
        # A tombstone without a chats row must not disappear from the review.
        unbound = any(db.execute(f"""SELECT 1 FROM {table} t
            LEFT JOIN chats c USING(account,chat_id) WHERE c.account IS NULL LIMIT 1""").fetchone()
                      for table in TABLES if table != 'chats')
    return dict(chats=counts, outside_map=unmatched, unsupported=unsupported, unbound=unbound)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: context_scope_review.py DATABASE')
    try:
        print(json.dumps(review(Path(sys.argv[1]))))
    except (OSError, RuntimeError, sqlite3.Error, ValueError):
        sys.exit('Scope review unavailable')
