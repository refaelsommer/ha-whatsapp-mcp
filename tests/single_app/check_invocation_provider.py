from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from invocation_provider import InvocationProvider


class InvocationProviderTests(unittest.TestCase):
    def setUp(self):
        self.endpoint = Mock(allowed_tools={'send_message', 'typing', 'edit_message'})
        self.endpoint.call_tool.return_value = {'structuredContent': {'chat_jid': 'chat', 'id': 'ack', 'from_me': True}}
        self.provider = InvocationProvider(self.endpoint)

    def test_language_quote_and_exact_edit(self):
        self.assertEqual(self.provider.acknowledge('chat', 'he', None), 'ack')
        self.endpoint.call_tool.assert_called_with('send_message', {'recipient': 'chat', 'text': '🤖 חושב…'})
        self.provider.send('chat', '🤖 Answer', 'source')
        self.endpoint.call_tool.assert_called_with('send_message', {'recipient': 'chat', 'text': '🤖 Answer', 'reply_to': 'source'})
        self.assertEqual(self.provider.edit('chat', 'ack', '🤖 Answer'), 'ack')
        self.endpoint.call_tool.return_value['structuredContent']['id'] = 'different'
        with self.assertRaises(RuntimeError):
            self.provider.edit('chat', 'ack', '🤖 Answer')

    def test_refresh_stops_on_lease_loss_and_deadline(self):
        from threading import Event
        from invocation_session import InvocationTyping
        for lifetime, valid in [(1, False), (0.02, True)]:
            stopped = Event()
            provider = Mock()
            provider.typing.side_effect = lambda chat,on: None if on else stopped.set()
            indicator = InvocationTyping(provider,interval=0.005,lifetime=lifetime)
            indicator.start('chat','action',lambda:valid)
            self.assertTrue(stopped.wait(1))
            self.assertEqual(provider.typing.call_args.args, ('chat',False))
            calls = provider.typing.call_count
            indicator.finish('chat','action')
            self.assertEqual(provider.typing.call_count, calls)

    def test_preflight_rejects_incomplete_or_foreign_authorization(self):
        self.endpoint.allowed_tools.add('check_text_send')
        value = dict(allow_send=True, recipient_allowed=True, jid='chat', reply_chat_jid='chat', reply_id='source')
        self.endpoint.call_tool.return_value = {'structuredContent':value}
        self.provider.verify_send_scope('chat','source')
        for field, replacement in [('allow_send', False),('recipient_allowed', False),('jid','other'),
                                   ('reply_chat_jid','other'),('reply_id','different')]:
            self.endpoint.call_tool.return_value = {'structuredContent': dict(value, **{field: replacement})}
            with self.assertRaisesRegex(ValueError, 'scope unverified'):
                self.provider.verify_send_scope('chat','source')
        self.assertTrue(all(c.args[0] == 'check_text_send' for c in self.endpoint.call_tool.call_args_list))

    def test_denied_uncertain_and_foreign_receipts(self):
        self.endpoint.allowed_tools.remove('edit_message')
        with self.assertRaises(ValueError):
            self.provider.edit('chat', 'ack', 'text')
        self.endpoint.call_tool.assert_not_called()
        for result in ({'isError': True}, {}, {'structuredContent': {'chat_jid':'other','id':'ack','from_me':True}}):
            self.endpoint.call_tool.return_value = result
            with self.assertRaises(RuntimeError):
                self.provider.send('chat', 'answer', 'source')
        self.assertEqual(self.endpoint.call_tool.call_count, 3)


if __name__ == '__main__':
    unittest.main()
