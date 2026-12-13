"""HA-admin list edits layered over the configured signal profile."""
from contextlib import closing
import hashlib
import json
import re
import time

from accounts import account_is_current
from worker_snapshots import publish_worker_snapshot

import trigger_policy as triggers
MAX_SIGNAL_VALUE_CHARS = triggers.MAX_CHARS
MAX_SIGNAL_LIST_ENTRIES = triggers.LIMIT


class SignalLists:
    def __init__(self, accounts, profiles):
        self.accounts = accounts
        self.base = {ref: p['signal'] for ref, p in profiles.items() if 'signal' in p}
        with closing(accounts.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS signal_edits '
                       '(ref TEXT,generation TEXT,kind TEXT,value TEXT,present INTEGER,'
                       'PRIMARY KEY(ref,generation,kind,value))')

            db.execute("""CREATE TABLE IF NOT EXISTS trigger_requests(
                event TEXT PRIMARY KEY REFERENCES member_invocations(ref) ON DELETE CASCADE, ref TEXT,
                generation TEXT, grant_id TEXT REFERENCES invocation_participants(id) ON DELETE CASCADE, topic_revision INTEGER,
                rule_revision INTEGER, default_revision INTEGER, kind TEXT, value TEXT, expires INTEGER, code TEXT UNIQUE)""")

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
            if not account_is_current(db, ref, generation):
                return None
            return self.values(ref, kind, db)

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
        schema = dict(name=name, description='Show invocation names loaded for this account and whether saved changes await automatic refresh.',
                      inputSchema=dict(type='object', properties={}, additionalProperties=False),
                      annotations=dict(readOnlyHint=True))

        def call(operation, args):
            if operation != name:
                return endpoint.call_tool(operation, args)
            if args != {}:
                raise ValueError('list_invocation_names takes no arguments')
            with closing(self.accounts.connect()) as db:
                db.execute('BEGIN')
                if not account_is_current(db, ref, generation):
                    raise ValueError('Account discovery unavailable')
                saved = self.values(ref, 'names', db) if ref in self.base else {}
            result = dict(account_ref=ref, names=list(active), signal_configured=bool(running_signal),
                          changes_pending=set(active) != set(saved))
            return {'structuredContent': result, 'content': [{'type':'text', 'text':json.dumps(result, ensure_ascii=False)}]}

        return AccountEndpoint(ref, endpoint.allowed_tools,
                               lambda: [*endpoint.list_tools(), schema], call)

    def edit(self, ref, generation, kind, value, add):
        if kind != 'chats':
            with closing(self.accounts.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                self.change(db,ref,generation,kind,value,add,batch=True)
            return
        value = value.strip()
        if (ref not in self.base or not value or len(value) > MAX_SIGNAL_VALUE_CHARS or not value.isprintable()
                or (not re.fullmatch(r'(?:\d+(?:-\d+)?@g\.us|\d+@s\.whatsapp\.net)', value, re.ASCII))):
            raise ValueError('Enter one valid list item.')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not account_is_current(db, ref, generation):
                raise ValueError('Account changed. Reload this page.')
            items = self.values(ref, kind, db)
            if add and value not in items and len(items) >= MAX_SIGNAL_LIST_ENTRIES:
                raise ValueError('List is full.')
            if add:
                alias = 'CHAT_' + hashlib.sha256(value.encode()).hexdigest()[:24].upper()
                if any(v == alias and k != value for k, v in items.items()):
                    raise ValueError('Watch tag is already in use.')
            db.execute('INSERT OR REPLACE INTO signal_edits VALUES (?,?,?,?,?)',
                       (ref, generation, kind, value, int(add)))

    def change(self, db, ref, generation, kind, value, add, *, batch=False, preview=False):
        if ref not in self.base or not account_is_current(db,ref,generation):
            raise ValueError('Account changed. Reload this page.')
        values = triggers.prepare(kind,value,self.values(ref,kind,db),add,batch=batch)
        if preview:
            return
        present = (time.time_ns()//1000000 if kind=='reactions' else 1) if add else 0
        for item in values:
            db.execute('INSERT OR REPLACE INTO signal_edits VALUES (?,?,?,?,?)',
                       (ref,generation,kind,item,present))
        if add:
            added = {triggers.key(kind,v) for v in values}
            for event,item in db.execute('SELECT event,value FROM trigger_requests WHERE ref=? AND generation=? AND kind=?',
                                         (ref,generation,kind)).fetchall():
                if triggers.key(kind,item) in added:
                    db.execute('DELETE FROM trigger_requests WHERE event=?',(event,))

    def replying(self, ref):
        with closing(self.accounts.connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='invocation_delivery'").fetchone():
                return False
            return bool(db.execute("""SELECT 1 FROM automation_runtime r
                JOIN invocation_delivery d ON d.automation=r.key AND d.epoch=r.epoch
                LEFT JOIN invocation_lanes l ON r.key=l.lane
                LEFT JOIN dot_automations a ON a.key=r.key
                WHERE (l.account=? OR EXISTS (SELECT 1 FROM json_each(a.bindings) WHERE key=?))
                AND r.expires>unixepoch() AND d.state IN ('starting','preparing','finishing') LIMIT 1""",
                (ref,ref)).fetchone())

    def publish_reactions(self, ref, path, uid, previous):
        with closing(self.accounts.connect()) as db:
            rows = dict(db.execute("""SELECT value,present FROM signal_edits JOIN accounts USING(ref)
                WHERE ref=? AND generation=request_key AND kind='reactions' AND present>0
                AND ref NOT IN (SELECT ref FROM deleting)""",(ref,)))
        if rows != previous or not path.exists():
            publish_worker_snapshot(path, uid, rows)
        return rows
