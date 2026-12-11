"""HA-admin list edits layered over the configured signal profile."""
from contextlib import closing
import hashlib
import json
import re
import os
import tempfile
import time

MAX_SIGNAL_VALUE_CHARS = 128
MAX_SIGNAL_LIST_ENTRIES = 200
MAX_EMOJIS_PER_EDIT = 32
MAX_EMOJI_SEQUENCE_CHARS = 32


# One emoji sequence, including skin tones, joined emoji, flags and keycaps.
_atom = r'[🀀-🫿⌀-➿⬀-⯿©®™‼⁉]️?[🏻-🏿]?'
_emoji = re.compile(r'(?:[🇦-🇿]{2}|[0-9#*]️?⃣|' + _atom + '(?:‍' + _atom + ')*)')
_lifecycle = {'👀','🤔','✅','❌'}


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
        elif kind == 'reactions':
            values = {}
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

    def saved_values(self, ref, generation, kind):
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            if not self._current_account(db, ref, generation):
                return None
            return self.values(ref, kind, db)

    @staticmethod
    def _current_account(db, ref, generation):
        return db.execute('SELECT 1 FROM accounts WHERE ref=? AND request_key=? '
                          'AND ref NOT IN (SELECT ref FROM deleting)', (ref, generation)).fetchone() is not None

    def signal(self, ref):
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            names = self.values(ref, 'names', db)
            chats = self.values(ref, 'chats', db)
        return dict(self.base[ref], invocation_names=','.join(names),
                    watches={alias: jid for jid, alias in chats.items()})

    def bind_discovery(self, endpoint, running_signal):
        from cloud_catalog import AccountEndpoint
        name = 'list_invocation_names'
        ref = endpoint.ref
        generation = self.accounts.generation(ref)
        active = tuple(dict.fromkeys(value.strip() for value in
                       (running_signal or {}).get('invocation_names', '').split(',') if value.strip()))
        schema = dict(name=name, description='Show invocation names loaded at startup and whether saved changes await restart.',
                      inputSchema=dict(type='object', properties={}, additionalProperties=False),
                      annotations=dict(readOnlyHint=True))

        def call(operation, args):
            if operation != name:
                return endpoint.call_tool(operation, args)
            if args != {}:
                raise ValueError('list_invocation_names takes no arguments')
            with closing(self.accounts.connect()) as db:
                db.execute('BEGIN')
                if not self._current_account(db, ref, generation):
                    raise ValueError('Account discovery unavailable')
                saved = self.values(ref, 'names', db) if ref in self.base else {}
            result = dict(account_ref=ref, names=list(active), signal_configured=bool(running_signal),
                          changes_pending=set(active) != set(saved))
            return {'structuredContent': result, 'content': [{'type':'text', 'text':json.dumps(result, ensure_ascii=False)}]}

        return AccountEndpoint(ref, endpoint.allowed_tools,
                               lambda: [*endpoint.list_tools(), schema], call)

    def edit(self, ref, generation, kind, value, add):
        if kind == 'reactions':
            values = list(dict.fromkeys(item.strip() for item in value.split(',')))
            if (not values or len(values)>MAX_EMOJIS_PER_EDIT or (not add and len(values)!=1) or any(
                    not _emoji.fullmatch(item) or len(item)>MAX_EMOJI_SEQUENCE_CHARS or item.replace('️','') in _lifecycle for item in values)):
                raise ValueError('Enter individual emoji separated by commas. Lifecycle reactions are reserved.')
            with closing(self.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if ref not in self.base or not self._current_account(db, ref, generation):
                    raise ValueError('Account changed. Reload this page.')
                current = self.values(ref,kind,db)
                if add and len(set(current).union(values))>MAX_SIGNAL_LIST_ENTRIES:
                    raise ValueError('List is full.')
                for item in values:
                    if add and item in current:
                        continue
                    db.execute('INSERT OR REPLACE INTO signal_edits VALUES (?,?,?,?,?)',
                               (ref,generation,kind,item,time.time_ns()//1000000 if add else 0))
            return
        value = value.strip()
        if (ref not in self.base or not value or len(value) > MAX_SIGNAL_VALUE_CHARS or not value.isprintable()
                or (kind == 'names' and ',' in value)
                or (kind == 'chats' and not re.fullmatch(r'(?:\d+(?:-\d+)?@g\.us|\d+@s\.whatsapp\.net)', value, re.ASCII))):
            raise ValueError('Enter one valid list item.')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not self._current_account(db, ref, generation):
                raise ValueError('Account changed. Reload this page.')
            items = self.values(ref, kind, db)
            if add and value not in items and len(items) >= MAX_SIGNAL_LIST_ENTRIES:
                raise ValueError('List is full.')
            if add and kind == 'chats':
                alias = 'CHAT_' + hashlib.sha256(value.encode()).hexdigest()[:24].upper()
                if any(v == alias and k != value for k, v in items.items()):
                    raise ValueError('Watch tag is already in use.')
            db.execute('INSERT OR REPLACE INTO signal_edits VALUES (?,?,?,?,?)',
                       (ref, generation, kind, value, int(add)))

    def publish_reactions(self, ref, path, uid, previous):
        with closing(self.accounts.connect()) as db:
            rows = dict(db.execute("""SELECT value,present FROM signal_edits JOIN accounts USING(ref)
                WHERE ref=? AND generation=request_key AND kind='reactions' AND present>0""",(ref,)))
        if rows != previous or not path.exists():
            with tempfile.NamedTemporaryFile(mode='w', dir=path.parent,delete=False) as out:
                try:
                    json.dump(rows,out)
                    out.flush()
                    os.fchown(out.fileno(),0,uid)
                    os.fchmod(out.fileno(),0o440)
                    os.replace(out.name,path)
                finally:
                    from pathlib import Path
                    Path(out.name).unlink(missing_ok=True)
        return rows
