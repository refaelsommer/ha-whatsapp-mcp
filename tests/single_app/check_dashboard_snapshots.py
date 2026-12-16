"""Exercise the admin form boundary with temporary databases and no network."""
import re
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import check_snapshot_restore
from dashboard import Handler
import dashboard_snapshots as ui
import snapshot_history
from translation import translate


class DashboardSnapshots(unittest.TestCase):
    def setUp(self):
        self.fixture = check_snapshot_restore.Restore()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.server = SimpleNamespace(accounts=self.fixture.accounts, form_token='admin', context_alerts=Mock())
        self.handler = SimpleNamespace(server=self.server, tr=translate, reply=lambda status, body, *args: (status,body))
        self.handler.valid_form = lambda *args: Handler.valid_form(self.handler,*args)

    def post(self, path, token='admin', **fields):
        self.handler.path = path
        return ui.update(self.handler, {k:[v] for k,v in dict(fields,token=token).items()})

    def test_retention_preview_confirmation(self):
        self.assertEqual(self.post(ui.RETENTION,token='bad',previous='1',limit='5')[0],403)
        status,body = self.post(ui.RETENTION,previous='1',limit='5')
        self.assertEqual(status,200)
        self.assertEqual(snapshot_history.limit(self.fixture.db),5)
        self.assertNotIn(self.fixture.sid,body)
        choice = re.search('name="choice" value="([a-f0-9]+)"',body)[1]
        self.assertEqual(self.post(ui.PREVIEW,choice='bad')[0],409)
        status,body = self.post(ui.PREVIEW,choice=choice)
        self.assertEqual(status,200)
        self.assertIn('Messages removed: 1',body)
        self.assertNotIn('synthetic-',body)
        review = re.search('name="review" value="([^"]+)"',body)[1]
        self.assertEqual(self.post(ui.RESTORE,choice=choice,review=review)[0],403)
        self.assertEqual(self.post(ui.RESTORE,choice=choice,review=review,confirm='no')[0],403)
        self.assertEqual(len(self.fixture.rows()),2)
        status,body = self.post(ui.RESTORE,choice=choice,review=review,confirm='yes')
        self.assertEqual(status,200)
        self.assertIn('Before last restore',body)
        self.assertEqual(len(self.fixture.rows()),1)
        self.assertEqual(self.post(ui.RESTORE,choice=choice,review=review,confirm='yes')[0],409)

    def test_alert_boundary(self):
        self.assertEqual(self.post(ui.TEST,token='bad')[0],403)
        self.assertEqual(self.post(ui.TEST,message='not allowed')[0],403)
        self.server.context_alerts.send_test.assert_not_called()
        self.assertEqual(self.post(ui.PROBE)[0],200)
        self.server.context_alerts.send_probe.assert_called_once()
        self.server.context_alerts.send_test.assert_not_called()
        self.assertEqual(self.post(ui.TEST)[0],200)
        self.server.context_alerts.send_test.assert_called_once()
        self.server.context_alerts.enabled = False
        self.assertEqual(self.post(ui.TEST)[0],503)


if __name__ == '__main__':
    unittest.main()
