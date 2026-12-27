"""Synthetic same-phone owner access and dispatch boundary checks."""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
import chat_permissions as grants
from cloud_catalog import cross_account_call
from owner_chat_adapter import OwnerChatAdapter


CHAT = '1234@g.us'
SELF = '5555@s.whatsapp.net'


class OwnerChatTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.accounts = Accounts(directory.name)
        grants.initialize(self.accounts)
        for name in ('a','b','c','d'):
            self.accounts.add(name, 'generation-' + name)
        self.ref = 'person-d'
        self.gen = 'generation-d'
        self.worker = SimpleNamespace(token='local', standing_text_key='aa'*32,
                                      process=SimpleNamespace(poll=lambda: None))
        self.workers = SimpleNamespace(storage=Path(directory.name)/'workers',
            account_locks={self.ref:RLock(), 'person-b':RLock()},
            running={self.ref:self.worker, 'person-b':self.worker})
        self.checks = []
        self.guard = Mock(side_effect=self.authorize)
        self.adapter = self.create(self.ref, self.gen)
        self.role('write')
        self.alias = self.adapter.alias(CHAT)
        archive = patch('archive_client.query', return_value=[CHAT])
        self.archive = archive.start()
        self.addCleanup(archive.stop)
        request = patch('codex_sends.WorkerTextClient.request', autospec=True,
                        return_value={'isError':False,'structuredContent':{'id':'one'}})
        self.request = request.start()
        self.addCleanup(request.stop)

    def create(self, ref, gen):
        return OwnerChatAdapter(self.accounts, self.workers, ref, gen, {'token':'profile'}, self.guard)

    def role(self, role):
        grants.set_account_role(self.accounts, self.ref, self.gen, role)

    def authorize(self, db, jid, op):
        self.assertTrue(db.in_transaction)
        self.checks.append((jid, op))

    def resolve(self):
        response = self.adapter.resolve('Example', 'group')
        self.assertEqual(response['structuredContent'], {'alias': self.alias})

    def test_paired_contact_and_read_page(self):
        self.role('read')
        self.resolve()
        self.assertEqual(self.checks, [(None,'resolve_chat_by_name'),(CHAT,'resolve_chat_by_name')])
        self.assertEqual(self.adapter.target(self.alias), CHAT)
        self.archive.return_value = [{'cursor':'14:9','text':'שלום'}, {'cursor':'10:1','text':'older'}]
        page = self.adapter.read(self.alias, 1, '19:7')['structuredContent']
        storage, ref, args = self.archive.call_args.args
        self.assertEqual((storage, ref, args['jid'], args['cursor'], args['limit']),
                         (self.workers.storage, self.ref, CHAT, '19:7',2))
        self.assertEqual(page['messages'], [{'text':'שלום'}])
        self.assertEqual(page['next_cursor'], '14:9')
        self.assertEqual(self.checks[-2:], [(CHAT,'list_messages')]*2)
        with self.assertRaisesRegex(ValueError,'Write'):
            self.adapter.send(self.alias,'hello')
        self.request.assert_not_called()

    def test_read_rechecks_revocation_and_guard(self):
        self.resolve()
        def revoke(*args):
            self.role('individual')
            return [{'text':'hidden'}]
        self.archive.side_effect = revoke
        denied = self.adapter.read(self.alias,1)
        self.assertTrue(denied['isError'])
        self.assertNotIn('hidden',str(denied))
        self.role('read')
        self.guard.side_effect = [True,False]
        with self.assertRaisesRegex(ValueError,'approved route'):
            self.adapter.read(self.alias,1)

    def test_no_grant_no_alias_and_no_ambiguous_matches(self):
        self.role('individual')
        self.assertTrue(self.adapter.resolve('Example','group')['isError'])
        with self.assertRaises(ValueError):
            self.adapter.target(self.alias)
        self.role('write')
        self.archive.return_value = [CHAT, '222@g.us']
        self.assertTrue(self.adapter.resolve('Example','group')['isError'])
        self.archive.assert_called()
        self.guard.side_effect = [False]
        self.archive.reset_mock()
        with self.assertRaises(ValueError):
            self.resolve()
        self.archive.assert_not_called()

    def test_only_local_generation(self):
        self.resolve()
        for other in (self.create('person-b','generation-b'), self.create(self.ref,'stale')):
            with self.assertRaises(ValueError):
                other.target(self.alias)
        mark = cross_account_call.set(True)
        try:
            with self.assertRaises(ValueError):
                self.adapter.send(self.alias, 'hello')
        finally:
            cross_account_call.reset(mark)
        self.request.assert_not_called()

    def test_register_same_chat_for_later_standing_send(self):
        alias = self.adapter.alias(SELF)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.adapter.check_send(db,alias,SELF,'hello')
        self.request.assert_not_called()
        self.checks.clear()
        response = self.adapter.send(alias,'hello')
        self.assertEqual(response['structuredContent']['id'], 'one')
        self.assertEqual(self.checks, [(SELF,'send_message')])
        client, method, payload = self.request.call_args.args
        self.assertEqual((client.ref,method), (self.ref,'tools/call'))
        self.assertIn('X-HA-Standing-Text',client._call_headers(payload))
        self.assertEqual(payload,dict(name='send_message',arguments=dict(recipient=SELF,text='hello')))
        self.role('read')
        with self.assertRaises(ValueError):
            self.adapter.send(alias,'hello')
        self.request.assert_called_once()

    def test_explicit_revocation_beats_account_role(self):
        self.resolve()
        with closing(self.accounts.connect()) as db, db:
            for op, field in [('send_message','recipient'),('list_messages','chat_jid')]:
                db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                           (self.ref,self.gen,op,field,CHAT))
        self.archive.reset_mock()
        self.assertTrue(self.adapter.read(self.alias,1)['isError'])
        self.archive.assert_not_called()
        with self.assertRaises(ValueError):
            self.adapter.send(self.alias,'hello')
        self.request.assert_not_called()

    def test_person_b_quote_and_signature(self):
        b = self.create('person-b','generation-b')
        grants.set_account_role(self.accounts, 'person-b','generation-b','write')
        with patch('archive_client.paired_identity',return_value=SELF):
            alias = b.resolve('SELF','contact')['structuredContent']['alias']
        for text, reply in [('hello','msg'),('🤖 hello',None)]:
            with self.assertRaisesRegex(ValueError,'quoted'):
                b.send(alias,text,reply)
        self.request.assert_not_called()
        b.send(alias,'🤖 hello','msg')
        self.assertEqual(self.request.call_args.args[2]['arguments'],
                         dict(text='🤖 hello',recipient=SELF,reply_to='msg'))

    def test_individual_grant_excludes_text_only_and_fails_closed_on_missing_proof(self):
        self.resolve()
        self.role('individual')
        grants.request(self.accounts,(self.ref,self.gen,self.alias),'Example',['send_text'])
        with closing(self.accounts.connect()) as db:
            key, = db.execute('SELECT id FROM shared_chat_permissions').fetchone()
        grants.decide(self.accounts,key,'approve')
        with self.assertRaisesRegex(ValueError,'Write'):
            self.adapter.send(self.alias,'hello')
        grants.decide(self.accounts,key,'upgrade')
        with self.assertRaisesRegex(ValueError,'quote'):
            self.adapter.send(self.alias,'hello','bad id')
        self.adapter.send(self.alias,'hello')
        self.worker.standing_text_key = ''
        with self.assertRaisesRegex(ValueError,'unavailable'):
            self.adapter.send(self.alias,'hello')
        self.request.assert_called_once()

    def test_literal_identity_and_binding_conflict(self):
        self.archive.return_value = [dict(chat_jid=CHAT)]
        self.assertTrue(self.adapter.resolve(CHAT,'contact')['isError'])
        self.assertEqual(self.adapter.resolve(CHAT,'group')['structuredContent']['alias'],self.alias)
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE named_aliases SET jid='999@g.us'")
        with self.assertRaises(ValueError):
            self.adapter.send(self.alias,'hello')
        self.request.assert_not_called()

    def test_guard_failure_prevents_dispatch_and_no_retry_on_uncertainty(self):
        self.resolve()
        self.guard.side_effect = [False, True]
        with self.assertRaises(ValueError):
            self.adapter.send(self.alias,'hello')
        self.request.assert_not_called()
        self.request.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.adapter.send(self.alias,'hello')
        self.request.assert_called_once()


if __name__ == '__main__':
    unittest.main()
