"""Only owner invocation wakes with an event reference accept the full 2xx range."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from responder import publish
from responder_transport import post_webhook


class OwnerWebhook(unittest.TestCase):
    ref = 'a'*32

    def setUp(self):
        self.db = MagicMock()
        self.db.connect.return_value.execute.return_value.fetchone.return_value = (
            'grok', 'https://private.invalid/path', 'credential')
        self.conn = self.enterContext(patch('responder_transport.HTTPSConnection')).return_value
        self.log = self.enterContext(patch('builtins.print'))
        self.enterContext(patch('assignments.effective_owner', return_value='grok'))

    def dispatch(self):
        return publish(self.db,'person-a','DOT-WA-INVOKE sensitive',self.ref,None)

    def trace(self):
        raw = self.log.call_args.args[0]
        for secret in ('person-a','sensitive','credential','private.invalid',self.ref):
            self.assertNotIn(secret,raw)
        trace = json.loads(raw)
        self.assertEqual(trace['event_hash'],sha256(self.ref.encode()).hexdigest()[:16])
        self.assertGreaterEqual(trace['duration_ms'],0)
        return trace

    def test_success(self):
        for status in (200,202,204,299):
            self.conn.getresponse.return_value.status = status
            self.assertEqual(self.dispatch(),'grok_accepted')
            trace = self.trace()
            self.assertEqual(trace['http_status'],status)
            self.assertIsNotNone(trace['sent_at_ms'])
            self.assertEqual(trace['outcome'],'accepted')

    def test_rejection_and_timeout(self):
        for status in (199,302,403,503):
            self.conn.getresponse.return_value.status = status
            with self.assertRaises(OSError):
                self.dispatch()
            self.assertEqual(self.trace()['outcome'],'rejected')
        self.conn.connect.side_effect = TimeoutError('sensitive')
        with self.assertRaises(TimeoutError):
            self.dispatch()
        self.assertIsNone(self.trace()['sent_at_ms'])
        self.assertEqual(self.trace()['outcome'],'timeout')

    def test_other_posts_remain_strict(self):
        self.conn.getresponse.return_value.status = 202
        for kind, ref in [('member',self.ref), ('owner',None)]:
            with self.assertRaises(OSError):
                post_webhook('https://private.invalid','credential',dict(
                    kind='whatsapp_invocation',caller_kind=kind,event_ref=ref))
        self.log.assert_not_called()


if __name__ == '__main__':
    unittest.main()
