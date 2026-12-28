"""Register exact first-use chat identities. Operation handlers still authorize each call."""
from contextlib import closing
import json
import re

from accounts import account_is_current
from chat_alias import ALIAS
from cloud_catalog import cross_account_call
import chat_permissions
import legacy_permissions


def blocked_read(db, binding, jid, operation, field='chat_jid'):
    ref, generation, alias = binding

    def denied(tool, key, value):
        return legacy_permissions.blocked(db, ref, generation, tool, key, value)

    return (denied('named archive read', 'alias', alias)
            or denied('list_messages', 'chat_jid', jid)
            or denied(operation, field, jid))


class ChatRegistration:
    def __init__(self, accounts, ref, generation, archive, chat_alias):
        self.accounts = accounts
        self.ref = ref
        self.generation = generation
        self.archive = archive
        self.chat_alias = chat_alias

    def ensure(self, target, operation, field="chat_jid"):
        """Recover a computed alias from the exact local archive under existing full access."""
        if cross_account_call.get() or not isinstance(target, str):
            return
        if legacy_permissions.CHAT.fullmatch(target):
            jid = target
            alias = self.chat_alias(self.generation, jid)
        elif re.fullmatch(ALIAS, target):
            jid, alias = None, target
        else:
            return
        binding = self.ref, self.generation, alias

        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            if not self._eligible(db) or db.execute(
                    'SELECT 1 FROM named_aliases JOIN named_read_labels USING(account,generation,alias) '
                    'WHERE account=? AND generation=? AND alias=?', binding).fetchone():
                return
        # No worker I/O inside a write transaction. Never resolve by approximate label.
        if jid is None:
            matches = {candidate for candidate in self.archive(dict(operation='all_chat_ids'))
                       if isinstance(candidate, str) and legacy_permissions.CHAT.fullmatch(candidate)
                       and self.chat_alias(self.generation, candidate) == alias}
            if len(matches) != 1:
                return
            jid = matches.pop()
        with closing(self.accounts.connect()) as db:
            if not self._eligible(db) or blocked_read(db, binding, jid, operation, field):
                return
        rows = self.archive(dict(operation='list_approved', permitted_jids=[jid], query='', limit=1))
        if len(rows) != 1 or rows[0].get('chat_jid') != jid:
            return
        self.ensure_page(rows, [jid], operation, field)

    def _eligible(self, db):
        return (account_is_current(db, self.ref, self.generation)
                and chat_permissions.account_role(db, self.ref, self.generation) == 'write')

    def saved_aliases(self, rows):
        """Confirm only exact account-local identities on this page in one query."""
        candidates = {self.chat_alias(self.generation, jid): jid for row in rows
                      if isinstance(jid := row.get('chat_jid'), str) and legacy_permissions.CHAT.fullmatch(jid)}
        if not candidates:
            return {}
        with closing(self.accounts.connect()) as db:
            saved = db.execute(
                'SELECT alias,jid FROM named_aliases JOIN named_read_labels USING(account,generation,alias) '
                'WHERE account=? AND generation=? AND alias IN (SELECT value FROM json_each(?))',
                (self.ref, self.generation, json.dumps(list(candidates))))
            return {jid: alias for alias, jid in saved if candidates.get(alias) == jid}

    def ensure_page(self, rows, permitted, operation, field='chat_jid'):
        """Use only returned rows from the authorized worker, never cursor lookahead."""
        if not rows or cross_account_call.get():
            return
        allowed = set(permitted)
        targets = {}
        for row in rows:
            jid = row.get('chat_jid', row.get('jid'))
            if isinstance(jid, str) and jid in allowed and legacy_permissions.CHAT.fullmatch(jid):
                targets[jid] = row.get('display_name') or row.get('name') or row.get('push_name')
        if not targets:
            return
        with closing(self.accounts.connect()) as db, db:
            if not self._eligible(db):
                return
            db.execute('BEGIN IMMEDIATE')
            if not self._eligible(db):
                return
            account = self.ref, self.generation
            denied = legacy_permissions.revoked_targets(db, *account, 'list_messages', 'chat_jid')
            denied.update(legacy_permissions.revoked_targets(db, *account, operation, field))
            revoked = legacy_permissions.revoked_targets(db, *account, 'named archive read', 'alias')
            batch = []
            for jid, name in targets.items():
                alias = self.chat_alias(self.generation, jid)
                if jid in denied or alias in revoked:
                    continue
                label = name if isinstance(name, str) and name.strip() and len(name) <= 256 and name.isprintable() else alias
                batch.append((alias, jid, label))
            if not batch:
                return
            payload = json.dumps(batch)
            db.execute("""INSERT OR IGNORE INTO named_aliases(account,generation,alias,jid)
                          SELECT ?,?,json_extract(value,'$[0]'),json_extract(value,'$[1]')
                          FROM json_each(?)""", (*account, payload))
            db.execute("""INSERT OR IGNORE INTO named_read_labels(account,generation,alias,label)
                          SELECT n.account,n.generation,n.alias,json_extract(b.value,'$[2]')
                          FROM json_each(?) b JOIN named_aliases n
                          ON n.alias=json_extract(b.value,'$[0]') AND n.jid=json_extract(b.value,'$[1]')
                          WHERE n.account=? AND n.generation=?""", (payload, *account))
