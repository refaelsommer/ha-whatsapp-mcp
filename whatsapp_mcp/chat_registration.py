"""Register exact first-use chat identities. Operation handlers still authorize each call."""
from contextlib import closing
import re

from accounts import account_is_current
from chat_alias import ALIAS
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
        from cloud_catalog import cross_account_call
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

        def eligible(db):
            return (account_is_current(db, self.ref, self.generation)
                    and chat_permissions.account_role(db, self.ref, self.generation) == 'write'
                    and not legacy_permissions.blocked(db, *binding[:2], 'named archive read', 'alias', alias))

        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            if not eligible(db) or db.execute(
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
            if not eligible(db) or blocked_read(db, binding, jid, operation, field):
                return
        rows = self.archive(dict(operation='list_approved', permitted_jids=[jid], query='', limit=1))
        if len(rows) != 1 or rows[0].get('chat_jid') != jid:
            return
        name = rows[0].get('name')
        label = name if isinstance(name, str) and name.strip() and len(name) <= 256 and name.isprintable() else alias
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not eligible(db) or blocked_read(db, binding, jid, operation, field):
                return
            db.execute('INSERT OR IGNORE INTO named_aliases VALUES(?,?,?,?)', (*binding, jid))
            if db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                          binding).fetchone()[0] == jid:
                db.execute('INSERT OR IGNORE INTO named_read_labels VALUES(?,?,?,?)', (*binding, label))
