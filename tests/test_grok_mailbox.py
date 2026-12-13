"""Mailbox-only checks using a disposable home and no external calls."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

HELPER = Path(__file__).resolve().parents[1] / 'scripts/codex-grok-mailbox'


class Mailbox(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.env = dict(os.environ, HOME=root.name)
        self.folder = Path(root.name)/'.local/share/codex-grok-mailbox'

    def call(self, *args, body='', code=0):
        r = subprocess.run([sys.executable, str(HELPER), *args], env=self.env,
                           text=True, input=body, capture_output=True, timeout=6)
        self.assertEqual(r.returncode,code,r.stderr)
        return r.stdout.strip()

    def test_delivery_is_distinct_from_receipt(self):
        key = 'test-handoff'
        for _ in range(2):
            self.call('submit',key,body='private-text')
        self.call('submit',key,body='different',code=2)
        self.assertEqual(len(json.loads(self.call('inbox'))),1)
        tracked = json.loads(self.call('track',key,code=2))
        self.assertTrue(tracked['last_inbox_check'])
        self.assertIsNone(tracked['acknowledged_at'])
        self.assertNotIn('private-text',str(tracked))
        self.assertFalse(tracked['webhook_configured'])
        self.assertEqual(self.call('ack',key),'acknowledged')
        self.assertEqual(self.call('status',key),'acknowledged')
        self.assertTrue(json.loads(self.call('track',key,'--wait','1'))['acknowledged_at'])
        self.assertEqual(self.call('inbox'),'[]')

    def test_bounded_wake_retry_preserves_pending(self):
        key = 'test-retry'
        self.call('submit',key,body='one')
        # Invalid configuration cannot issue any HTTP request.
        config = self.folder/'coordination-webhook.json'
        config.write_text('{}')
        config.chmod(0o600)
        with sqlite3.connect(self.folder/'outbox.sqlite') as db:
            db.execute('UPDATE pickup SET queued=?',(int(time.time())-901,))
        first = json.loads(self.call('track',key,'--wait','1',code=2))
        self.assertTrue(first['overdue'])
        self.assertTrue(first['retry_at'])
        second = json.loads(self.call('track',key,'--wait','1',code=2))
        self.assertEqual(second['retry_at'],first['retry_at'])
        self.assertEqual(json.loads(self.call('inbox')),[dict(id=key,message='one')])


if __name__ == '__main__':
    unittest.main()
