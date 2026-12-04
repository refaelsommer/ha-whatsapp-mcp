import copy
from datetime import timedelta
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).parents[1] / 'whatsapp_mcp_gateway'))
from read_policy import Binding, ReadDenied, ReadGateway, ReadScope, utc


class ReadPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = utc('2026-12-04T10:00:00Z')
        self.backends = {}
        bindings = []
        for account in ('a', 'b'):
            scope = ReadScope(account, 'AUTO_'+account, account+'@example.test',
                '2026-12-04T09:00:00Z', '2026-12-04T10:00:00Z', '2026-12-04T11:00:00Z', True)
            backend = Mock()
            backend.resolve.return_value = {'jid': scope.canonical_jid, 'name': 'Test chat'}
            backend.recent.return_value = {'chats': [{'jid': scope.canonical_jid, 'messages': [
                {'chat_jid': scope.canonical_jid, 'id': 'fixture', 'timestamp': '2026-12-04T09:30:00Z',
                 'text': 'harmless fixture', 'from_me': True, 'secret_extra': 'omit'}]}], 'total': 1, 'truncated': False}
            self.backends[account] = backend
            bindings.append(Binding(scope, backend))
        self.bindings = bindings
        self.gateway = ReadGateway(bindings, clock=lambda: self.now)
        self.args = dict(chat_ref='AUTO_a', since='2026-12-04T09:00:00Z', until='2026-12-04T10:00:00Z')

    def test_both_accounts_bounded_query_and_projection(self):
        for account in ('a', 'b'):
            args = dict(self.args, chat_ref='AUTO_'+account)
            result = self.gateway.call(account, 'approved_chat_messages', args)
            self.assertEqual(result['account_id'], account)
            self.assertFalse(result['write_access'])
            self.assertNotIn('secret_extra', result['messages'][0])
            self.assertNotIn('chat_jid', result['messages'][0])
            self.backends[account].recent.assert_called_once_with(chat_jid=account+'@example.test',
                since=args['since'], until=args['until'], limit=5, include_from_me=True)

    def test_invalid_requests_never_contact_backend(self):
        cases = [('a', 'send_message', self.args), ('c', 'approved_chat_messages', self.args)]
        for change in ({'chat_ref':'AUTO_b'}, {'account':'b'}, {'limit':True}, {'limit':21},
                       {'since':'2026-12-04T08:59:59Z'}, {'until':'2026-12-04T10:00:01Z'},
                       {'since':'2026-12-04T09:00:00+00:00'}, {'since':'2026-12-04T10:00:00Z'}):
            cases.append(('a', 'approved_chat_messages', dict(self.args, **change)))
        for account, tool, args in cases:
            with self.subTest(args=args), self.assertRaises(ReadDenied):
                self.gateway.call(account, tool, args)
        for backend in self.backends.values():
            backend.resolve.assert_not_called(); backend.recent.assert_not_called()

    def test_disabled_default_expiry_and_duplicate_binding(self):
        with self.assertRaises(ReadDenied): ReadGateway().call('a', 'approved_chat_messages', self.args)
        scope = self.bindings[0].scope
        disabled = ReadScope(scope.account_id, scope.chat_ref, scope.canonical_jid, scope.since, scope.until, scope.expires_at)
        with self.assertRaises(ReadDenied):
            ReadGateway([Binding(disabled,self.backends['a'])]).call('a','approved_chat_messages',self.args)
        with self.assertRaises(ReadDenied): ReadGateway([self.bindings[0],self.bindings[0]])
        self.now += timedelta(hours=1)
        with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)
        self.backends['a'].resolve.assert_not_called()

    def test_mapping_change_blocks_messages_and_errors_are_sanitized(self):
        self.backends['a'].resolve.return_value['jid'] = 'b@example.test'
        with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)
        self.backends['a'].recent.assert_not_called()
        self.backends['a'].resolve.side_effect = RuntimeError('secret bearer token')
        with self.assertRaisesRegex(ReadDenied, '^Approved read failed$'):
            self.gateway.call('a','approved_chat_messages',self.args)

    def test_untrusted_response_rejected(self):
        original = copy.deepcopy(self.backends['a'].recent.return_value)
        for changes in ({'chat_jid':'b@example.test'}, {'timestamp':'2026-12-04T10:00:00Z'},
                        {'text':'x'*8193}, {'from_me':1}, {'id':''}):
            result = copy.deepcopy(original)
            result['chats'][0]['messages'][0].update(changes)
            self.backends['a'].recent.return_value = result
            with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)
        self.backends['a'].recent.return_value = dict(original,total=2)
        with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)

    def test_expiry_during_resolution_stops_read(self):
        def resolve(ref):
            self.now += timedelta(hours=2)
            return {'jid':'a@example.test'}
        self.backends['a'].resolve.side_effect = resolve
        with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)
        self.backends['a'].recent.assert_not_called()

    def test_expiry_during_read_does_not_disclose_result(self):
        result = self.backends['a'].recent.return_value
        def recent(**query):
            self.now += timedelta(hours=2)
            return result
        self.backends['a'].recent.side_effect = recent
        with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)

    def test_identity_does_not_fetch_messages(self):
        result = self.gateway.call('a','approved_chat_identity',{'chat_ref':'AUTO_a'})
        self.assertEqual(result, {'account_id':'a','chat_ref':'AUTO_a','name':'Test chat','write_access':False})
        self.backends['a'].recent.assert_not_called()

    def test_invalid_scope_and_oversized_response(self):
        for start,end in [('2026-12-04T08:00:00Z','2026-12-04T10:00:00Z'),
                          ('2026-12-04T10:00:00Z','2026-12-04T09:00:00Z')]:
            with self.assertRaises(ReadDenied):
                ReadScope('a','alias','a@example.test',start,end,'2026-12-04T11:00:00Z')
        self.backends['a'].recent.return_value['extra'] = 'x'*65536
        with self.assertRaises(ReadDenied): self.gateway.call('a','approved_chat_messages',self.args)
