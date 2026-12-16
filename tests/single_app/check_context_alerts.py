"""Synthetic registry and a mocked local HA transport. Never contacts a webhook."""
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
import context_alerts as alerts


class Alerts(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.accounts.context_sync = SimpleNamespace(service=SimpleNamespace(backup_hours=0))
        self.key = 'b' * 64
        self.alerts = alerts.ContextAlerts(self.accounts, self.key)
        self.report = dict(state='ok', bot='grok', bytes=100000, messages=35, elapsed_ms=12.7,
                           chats=20, checked=100000, unrelated='not exported')
        self.probe = self.enterContext(patch.object(alerts, 'health', return_value=self.report))
        self.transport = self.enterContext(patch.object(alerts, 'HTTPConnection'))
        self.http = self.transport.return_value
        self.response = self.http.getresponse.return_value.__enter__.return_value
        self.response.status = 204

    def payloads(self):
        return [json.loads(call.args[2]) for call in self.http.request.call_args_list]

    def sample(self, *states):
        for state in states:
            self.probe.return_value = self.report.copy() if state == 'ok' else dict(state=state)
            self.alerts._check()

    def test_disabled(self):
        for key in (None, '', 'a'*63, 'a'*65, 'A'*64, 'x'*64, 'https://example.com/'):
            monitor = alerts.ContextAlerts(self.accounts, key)
            self.assertFalse(monitor.enabled)
            self.assertFalse(monitor.send_test())
            self.assertFalse(monitor.send_probe())
            monitor.monitor(None)
        self.probe.assert_not_called()
        self.transport.assert_not_called()

    def test_test_and_probe(self):
        self.assertTrue(self.alerts.send_probe())
        self.probe.assert_not_called()
        self.assertTrue(self.alerts.send_test())
        self.probe.return_value = dict(state='invalid')
        self.assertTrue(self.alerts.send_test())
        self.assertEqual(self.probe.call_count, 2)
        self.assertEqual(self.payloads(), [
            dict(kind='probe',state='ok',messages=-1,bytes=-1,elapsed_ms=-1),
            dict(kind='test',state='ok',messages=35,bytes=100000,elapsed_ms=13),
            dict(kind='test',state='invalid',messages=-1,bytes=-1,elapsed_ms=-1)])
        self.transport.assert_called_with('homeassistant', 8123, timeout=alerts.WEBHOOK_TIMEOUT_SECONDS)
        self.assertEqual(self.http.request.call_args.args[:2], ('POST','/api/webhook/'+self.key))
        self.assertEqual(self.http.close.call_count, 3)
        self.assertFalse(self.alerts._path.exists())

    def test_transport_errors(self):
        for status in (301, 400, 503):
            self.response.status = status
            self.assertFalse(self.alerts.send_test())
        self.http.request.side_effect = TimeoutError(self.key)
        self.assertFalse(self.alerts.send_test())
        self.assertEqual(self.http.request.call_count, 4)
        self.assertEqual(self.http.close.call_count, 4)

    def test_confirm_deduplicate_and_recover(self):
        self.sample('pending','external','busy','timeout','pending','timeout')
        self.assertFalse(self.payloads())
        self.sample('timeout','timeout','busy','busy','ok','invalid','pending','invalid')
        self.assertEqual(self.alerts._path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(self.alerts._path.read_text()), ['invalid'])
        self.alerts = alerts.ContextAlerts(self.accounts, self.key)
        self.sample('invalid','ok','invalid','ok','unavailable','unavailable')
        self.assertEqual([p['state'] for p in self.payloads()],
                         ['timeout','busy','invalid','invalid','unavailable'])

    def test_no_ambiguous_retry(self):
        with patch('builtins.print') as logs:
            self.http.request.side_effect = TimeoutError(self.key)
            self.sample('invalid','invalid')
            self.assertNotIn(self.key,str(logs.call_args_list))
        self.assertEqual(self.http.request.call_count,1)

    def test_schedule_and_capacity(self):
        self.accounts.context_sync.service.backup_hours = 24
        self.report['bot'] = 'dot'
        self.sample('ok')
        self.assertFalse(self.payloads())
        self.report['bot'] = 'grok'
        self.sample('ok','ok')
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO context_slot VALUES(1,'test','grok',1,'test',?)",
                       (self.report['checked'] - 86400 - alerts.GRACE_SECONDS,))
        self.sample('ok')
        self.assertEqual([p['state'] for p in self.payloads()],['missing'])
        self.report['checked'] += 1
        self.sample('ok','ok')
        self.report['bytes'] = alerts.LIMIT
        with closing(self.accounts.connect()) as db, db:
            db.execute("""INSERT INTO context_switch(id,source,target,phase)
                          VALUES(1,'grok','grok','failed')""")
        self.sample('ok','ok')
        self.assertEqual([p['state'] for p in self.payloads()],
                         ['missing','overdue','capacity','backup_failed'])

    def test_monitor_interval(self):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False,True]
        self.alerts.monitor(stop)
        self.assertEqual(self.probe.call_count,2)
        stop.wait.assert_called_with(900)
        self.assertFalse(self.payloads())


if __name__ == '__main__':
    unittest.main()
