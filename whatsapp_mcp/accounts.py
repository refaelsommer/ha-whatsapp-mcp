"""Persistent account registry for the single-app candidate."""
from contextlib import closing
from pathlib import Path
import sqlite3

SLOTS = tuple('person-' + key for key in 'abcdefghij')


class Accounts:
    def __init__(self, root, reserve_legacy=False):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.database = self.root / 'accounts.sqlite'
        self.reserve_legacy = reserve_legacy
        with closing(self.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS accounts '
                       '(ref TEXT PRIMARY KEY, name TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL)')

    def connect(self):
        return sqlite3.connect(self.database, timeout=10)

    def list(self):
        with closing(self.connect()) as db:
            return db.execute('SELECT ref, name FROM accounts ORDER BY ref').fetchall()

    def add(self, name, request_key):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
            raise ValueError('Enter a display name of 1 to 64 characters')
        if not isinstance(request_key, str) or not 1 <= len(request_key) <= 128:
            raise ValueError('Invalid request key')
        name = name.strip()
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT ref, name FROM accounts WHERE request_key=?',
                                  (request_key,)).fetchone()
            if previous:
                if previous[1] != name:
                    raise ValueError('Request key already used for another name')
                return previous[0]
            used = {row[0] for row in db.execute('SELECT ref FROM accounts')}
            available = SLOTS[2:] if self.reserve_legacy else SLOTS
            ref = next((slot for slot in available if slot not in used), None)
            if ref is None:
                raise ValueError('All ten account slots are in use')
            db.execute('INSERT INTO accounts VALUES (?, ?, ?)', (ref, name, request_key))
            return ref

    def directory(self, ref):
        with closing(self.connect()) as db:
            if ref not in SLOTS or not db.execute('SELECT 1 FROM accounts WHERE ref=?', (ref,)).fetchone():
                raise ValueError('Unknown account')
        directory = self.root / ref
        directory.mkdir(mode=0o700, exist_ok=True)
        return directory
