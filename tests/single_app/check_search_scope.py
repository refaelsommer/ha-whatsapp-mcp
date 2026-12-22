"""Synthetic permission matrix for native archive search."""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from chat_alias import alias_for_chat
import chat_permissions
from cloud_catalog import all_chats_binding, cross_account_call, requesting_only
from search_scope import resolve_scope


class SearchScopeTest(unittest.TestCase):
    first = '123@g.us'
    second = '456@s.whatsapp.net'
    third = '567@lid'
    generation = 'fixture'

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.accounts = Accounts(Path(directory.name))
        self.ref = self.accounts.add('Example', self.generation)
        chat_permissions.initialize(self.accounts)

    def alias(self, generation, jid):
        return alias_for_chat('test', self.ref, generation, jid)

    def scope(self, chats=None, **kwargs):
        return resolve_scope(self.accounts, self.ref, self.generation, chats, self.alias, **kwargs)

    def wide(self, role='read'):
        chat_permissions.set_account_role(self.accounts, self.ref, self.generation, role)

    def block(self, op, field, target):
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO revoked_legacy_scopes VALUES (?,?,?,?,?)",
                       (self.ref, self.generation, op, field, target))

    def grant(self, jid, role, state='approved'):
        alias = self.alias(self.generation, jid)
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO named_aliases VALUES (?,?,?,?)",
                       (self.ref, self.generation, alias, jid))
            db.execute("INSERT INTO shared_chat_permissions VALUES (?,?,?,?,?,?,?,1)",
                       (alias + role, self.ref, self.generation, alias, 'example', role, state))
        return alias

    def test_individual(self):
        with self.assertRaises(PermissionError):
            self.scope()
        alias = self.grant(self.first, 'read')
        self.grant(self.second, 'write')
        self.grant(self.third, 'send_text')
        self.grant(self.third, 'read', 'pending')
        self.grant(self.third, 'write', 'revoked')
        self.assertEqual(self.scope()['allowed'], [self.first, self.second])
        self.assertEqual(self.scope([alias, self.second, self.first]), self.scope())
        with self.assertRaises(PermissionError):
            self.scope([self.first, self.third])
        chat_permissions.decide(self.accounts, alias + 'read', 'revoke')
        self.assertEqual(self.scope()['allowed'], [self.second])
        with self.assertRaises(PermissionError):
            self.scope([alias])

    def test_same_decision_as_native_standing_grant(self):
        alias = self.grant(self.first, 'read')
        second = self.grant(self.second, 'write')
        third = self.grant(self.third, 'send_text')
        with closing(self.accounts.connect()) as db:
            for role in ('individual', 'read', 'write'):
                self.wide(role)
                expected = {jid for jid, key in [(self.first, alias), (self.second, second), (self.third, third)]
                            if chat_permissions.standing_grant(db, (self.ref, self.generation, key))}
                actual = self.scope()['allowed']
                self.assertEqual(expected, set(actual) if actual is not None else {self.first, self.second, self.third})
        self.block('named archive read', 'alias', alias)
        self.assertEqual(self.scope(), dict(allowed=None, excluded=[self.first]))
        self.wide('individual')
        self.assertEqual(self.scope()['allowed'], [self.second])

    def test_identity_mismatch(self):
        alias = self.grant(self.first, 'read')
        with closing(self.accounts.connect()) as db, db:
            db.execute('UPDATE named_aliases SET jid=? WHERE alias=?', (self.second, alias))
        for chats in (None, [alias], [self.first], [self.second]):
            with self.assertRaises(PermissionError):
                self.scope(chats)

    def test_full_read_and_write(self):
        for role in ('read', 'write'):
            self.wide(role)
            self.assertEqual(self.scope(), dict(allowed=None, excluded=[]))
            self.assertEqual(self.scope([self.second])['allowed'], [self.second])
        alias = self.alias(self.generation, self.second)
        self.assertEqual(self.scope([alias], archive=lambda request: [self.second])['allowed'], [self.second])
        self.block('list_messages', 'chat_jid', self.first)
        self.block('search_history', 'chat_jid', self.second)
        self.assertEqual(self.scope(), dict(allowed=None, excluded=[self.first, self.second]))
        with self.assertRaises(PermissionError):
            self.scope([self.second])

    def test_unregistered_block_and_role_change(self):
        self.wide()
        alias = self.alias(self.generation, self.first)
        self.block('named archive read', 'alias', alias)
        with self.assertRaises(PermissionError):
            self.scope([self.first])
        with self.assertRaises(PermissionError):
            self.scope()
        self.assertEqual(self.scope(archive=lambda request: [self.first, self.third, 'status@broadcast']),
                         dict(allowed=[self.third], excluded=[self.first]))

        def revoke(request):
            self.assertEqual(request, dict(operation='all_chat_ids', include_orphans=True))
            self.wide('individual')
            return [self.first, self.third]

        with self.assertRaises(PermissionError):
            self.scope(archive=revoke)

    def test_invalid_and_delegated(self):
        self.wide()
        for invalid in ([], '', ['status@broadcast'], [None], ['%'], ['CHAT_bad']):
            with self.assertRaises(ValueError):
                self.scope(invalid)
        for context in (requesting_only, cross_account_call, all_chats_binding):
            token = context.set(True)
            try:
                with self.assertRaises(PermissionError):
                    self.scope()
            finally:
                context.reset(token)
        with self.assertRaises(PermissionError):
            resolve_scope(self.accounts, self.ref, 'stale', None, self.alias)
        with closing(self.accounts.connect()) as db, db:
            db.execute('INSERT INTO deleting VALUES (?)', (self.ref,))
        with self.assertRaises(PermissionError):
            self.scope()


if __name__ == '__main__':
    unittest.main()
