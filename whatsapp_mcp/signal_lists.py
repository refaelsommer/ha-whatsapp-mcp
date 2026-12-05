"""HA-admin list edits layered over the configured signal profile."""
from contextlib import closing
import hashlib
import re


class SignalLists:
    def __init__(self, accounts, profiles):
        self.accounts = accounts
        self.base = {ref: p['signal'] for ref, p in profiles.items() if 'signal' in p}
        with closing(accounts.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS signal_edits '
                       '(ref TEXT,generation TEXT,kind TEXT,value TEXT,present INTEGER,'
                       'PRIMARY KEY(ref,generation,kind,value))')

    def values(self, ref, kind, db):
        signal = self.base[ref]
        if kind == 'names':
            values = {v.strip(): '' for v in signal['invocation_names'].split(',') if v.strip()}
        elif kind == 'chats':
            values = {jid: alias for alias, jid in signal['watches'].items()}
        else:
            raise ValueError('Unknown list')
        rows = db.execute('SELECT value,present FROM signal_edits JOIN accounts USING(ref) '
                          'WHERE ref=? AND generation=request_key AND kind=? ORDER BY value', (ref, kind))
        for value, present in rows:
            if present:
                alias = 'CHAT_' + hashlib.sha256(value.encode()).hexdigest()[:24].upper()
                values.setdefault(value, alias if kind == 'chats' else '')
            else:
                values.pop(value, None)
        return values

    def signal(self, ref):
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            names = self.values(ref, 'names', db)
            chats = self.values(ref, 'chats', db)
        return dict(self.base[ref], invocation_names=','.join(names),
                    watches={alias: jid for jid, alias in chats.items()})

    def edit(self, ref, generation, kind, value, add):
        value = value.strip()
        if (ref not in self.base or not value or len(value) > 128 or not value.isprintable()
                or (kind == 'names' and ',' in value)
                or (kind == 'chats' and not re.fullmatch(r'(?:\d+(?:-\d+)?@g\.us|\d+@s\.whatsapp\.net)', value, re.ASCII))):
            raise ValueError('Enter one valid list item.')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT request_key FROM accounts WHERE ref=?', (ref,)).fetchone() != (generation,):
                raise ValueError('Account changed. Reload this page.')
            items = self.values(ref, kind, db)
            if add and value not in items and len(items) >= 200:
                raise ValueError('List is full.')
            if add and kind == 'chats':
                alias = 'CHAT_' + hashlib.sha256(value.encode()).hexdigest()[:24].upper()
                if any(v == alias and k != value for k, v in items.items()):
                    raise ValueError('Watch tag is already in use.')
            db.execute('INSERT OR REPLACE INTO signal_edits VALUES (?,?,?,?,?)',
                       (ref, generation, kind, value, int(add)))
