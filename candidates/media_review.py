"""Read-only, offline review of account-bound transfer outcomes.

Not an MCP tool. Requires the coordinator to have released its ownership lock.
Never instantiates MediaLedger (which performs restart reconciliation), changes
an outcome, authorizes a replacement or reads payload/provider files.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat

from media_ledger import TransferError, identifier

STATES = {'receiving', 'verified', 'dispatching', 'interrupted', 'cancelled',
          'expired', 'unknown_outcome', 'succeeded'}


def review_media_ledger(directory, account, limit=20):
    identifier(account)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise TransferError('Invalid review limit')
    root = Path(directory)
    owner = None
    database = None
    try:
        for path, mode, is_directory in ((root, 0o700, True),
                                         (root/'owner.lock', 0o600, False),
                                         (root/'media.sqlite3', 0o600, False)):
            info = path.lstat()
            correct = stat.S_ISDIR(info.st_mode) if is_directory else stat.S_ISREG(info.st_mode)
            if not correct or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != mode:
                raise ValueError()
        owner = os.open(root/'owner.lock', os.O_RDONLY | os.O_NOFOLLOW)
        fcntl.flock(owner, fcntl.LOCK_SH | fcntl.LOCK_NB)
        database = sqlite3.connect((root/'media.sqlite3').absolute().as_uri()+'?mode=ro', uri=True)
        database.row_factory = sqlite3.Row
        database.execute('PRAGMA query_only=ON')
        database.execute('BEGIN')
        counts = {}
        for row in database.execute('SELECT state,count(*) AS n FROM transfers WHERE account=? GROUP BY state', (account,)):
            if row['state'] not in STATES: raise ValueError()
            counts[row['state']] = row['n']
        # Old databases may predate intent binding. Missing bindings are reported
        # conservatively, rather than creating/migrating a table during review.
        has_intents = database.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='media_intents'").fetchone()
        rows = database.execute('''SELECT job,request_key,state,size,expires FROM transfers
            WHERE account=? AND state IN ('unknown_outcome','dispatching')
            ORDER BY rowid LIMIT ?''', (account, limit)).fetchall()
        pending = []
        for row in rows:
            identifier(row['job']); identifier(row['request_key'])
            bound = bool(has_intents and database.execute('SELECT 1 FROM media_intents WHERE job=?', (row['job'],)).fetchone())
            pending.append(dict(row, delivery_binding_available=bound))
        total = counts.get('unknown_outcome',0)+counts.get('dispatching',0)
        return dict(account=account, counts=counts, unresolved=pending, truncated=total>len(pending),
                    automatic_resend_allowed=False, permissions_changed=False,
                    recovery_required=bool(counts.get('dispatching',0)),
                    interpretation='Stored metadata only; this report does not prove delivery or non-delivery.')
    except (OSError, ValueError, sqlite3.Error):
        raise TransferError('Read-only review unavailable; use a private, quiescent ledger') from None
    finally:
        if database is not None: database.close()
        if owner is not None: os.close(owner)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--account', required=True)
    parser.add_argument('--limit', type=int, default=20)
    args = parser.parse_args()
    try:
        print(json.dumps(review_media_ledger(args.directory, args.account, args.limit), sort_keys=True))
        return 0
    except TransferError:
        print('Read-only review unavailable; no outcome or permission was changed.')
        return 1


if __name__ == '__main__': raise SystemExit(main())
