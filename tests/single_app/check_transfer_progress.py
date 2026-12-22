"""Synthetic queue progress checks. No uploads, downloads or private data."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from transfer_progress import ACTIVE_SECONDS, MAX_ACTIVE, MAX_RESULTS, RESULT_SECONDS, TransferProgress


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.progress = TransferProgress(clock=lambda: self.now)
        self.update = self.progress.update
        self.rows = self.progress.rows

    def test_dashboard_confirmation(self):
        import sqlite3
        from unittest.mock import Mock
        from dashboard_forms import authenticated_fields
        from dashboard_queues import update
        def connect():
            db = sqlite3.connect(':memory:')
            db.execute('CREATE TABLE accounts (ref, request_key, name)')
            db.execute('CREATE TABLE deleting (ref)')
            db.execute("INSERT INTO accounts VALUES ('person-a', ?, 'Account A')", (gen,))
            return db
        gen = 'current'
        handler = Mock(path='/cancel-transfer')
        handler.valid_form.side_effect = lambda form,*keys: authenticated_fields(form,'valid',*keys)
        handler.reply.side_effect = lambda status,*args: status
        handler.server.accounts.connect.side_effect = connect
        handler.server.workers.transfer_progress = self.progress
        stop = Mock(return_value=True)
        key = ('person-a','upload',(gen,'private-job'))
        self.update(*key, 'receiving', 2, 10, cancel=stop)
        row, = self.rows(handler.server.accounts)
        self.assertNotIn('private-job',str(row))
        form = dict(token=['valid'],confirm=['yes'],transfer=[row['cancel_id']])
        for changes in (dict(token=['wrong']),dict(confirm=['no']),dict(transfer=['a','b']),dict(extra=['x'])):
            self.assertEqual(update(handler,dict(form,**changes)),403)
        gen = 'replacement'
        self.assertEqual(update(handler,form),409)
        gen = 'current'
        stop.assert_not_called()
        self.assertEqual(update(handler,form),200)
        self.assertEqual(update(handler,form),409)
        stop.assert_called_once()
        self.update(*key, 'receiving', 8, 10)
        self.assertEqual(self.rows()[0]['stage'],'cancelled')
        self.assertNotIn('cancel_id',self.rows(handler.server.accounts)[0])
        self.assertTrue(self.progress.cancellation(*key))

    def test_no_cancel_after_dispatch(self):
        from unittest.mock import Mock
        stop = Mock()
        key = ('person-a','upload',('current','job'))
        self.update(*key,'receiving',1,5,cancel=stop)
        token = self.progress._controls[key][0]
        self.update(*key,'dispatching',5,5)
        self.assertFalse(self.progress.cancel(None,token))
        stop.assert_not_called()

    def test_expired_control_cannot_cancel_replacement(self):
        from unittest.mock import Mock
        stop = Mock(return_value=True)
        key = ('person-a','download',('current',object()))
        self.update(*key,'preparing',cancel=stop)
        stale = self.progress._controls[key][0]
        self.now += ACTIVE_SECONDS
        self.update(*key,'reading',1,10,cancel=stop)
        self.assertFalse(self.progress.cancel(None, stale))
        stop.assert_not_called()

    def test_unconfirmed_stop_is_not_a_cancellation(self):
        from unittest.mock import Mock, patch
        key = ('person-a','upload',('current','job'))
        self.update(*key,'receiving',1,10,cancel=lambda:False)
        with patch('accounts.account_is_current',return_value=True):
            self.assertFalse(self.progress.cancel(Mock(),self.progress._controls[key][0]))
        self.assertFalse(self.progress.cancellation(*key))
        self.assertEqual(self.rows()[0]['stage'],'receiving')

    def test_generation_scoped_display(self):
        import sqlite3
        from types import SimpleNamespace
        db = sqlite3.connect(':memory:')
        db.execute('CREATE TABLE accounts (ref, request_key, name)')
        db.execute("INSERT INTO accounts VALUES ('person-a', 'new', 'Account A')")
        self.update('person-a', 'download', ('old', object()), 'reading', 50, 100)
        self.update('person-a', 'upload', ('new', object()), 'receiving', 8, 40)
        self.assertEqual(self.progress.rows(SimpleNamespace(connect=lambda: db)),
                         [dict(account='Account A', direction='upload', stage='receiving', current=8, total=40)])

    def test_upload_and_uncertain_receipt(self):
        key = ('person-a', 'upload', ('generation', 'private-key'))
        self.update(*key, 'receiving', 10, 20)
        self.update(*key, 'receiving', 20)
        self.update(*key, 'dispatching')
        self.update(*key, 'receiving', 1)
        self.assertEqual(self.rows(), [dict(account='person-a', direction='upload',
                                            stage='dispatching', current=20, total=20)])
        self.rows()[0]['current'] = 0
        self.update(*key, 'unconfirmed')
        self.update(*key, 'dispatching')
        self.assertEqual(self.rows()[0]['stage'], 'unconfirmed')
        self.update(*key, 'complete')
        self.update(*key, 'failed')
        self.assertEqual(self.rows()[0]['stage'], 'complete')
        self.assertEqual(self.rows()[0]['current'], 20)

    def test_read_leg_resets_once(self):
        key = ('person-a', 'download', 1)
        self.update(*key, 'preparing')
        self.assertIsNone(self.rows()[0]['total'])
        self.update(*key, 'preparing', 100, 100)
        self.update(*key, 'reading', 5, 90)
        self.update(*key, 'preparing', 100, 100)
        self.update(*key, 'reading', 4, 90)
        self.update(*key, 'reading', 89, 91)
        self.update(*key, 'failed')
        self.update(*key, 'reading', 90, 90)
        self.assertEqual(self.rows(), [dict(account='person-a', direction='download',
                                            stage='failed', current=5, total=90)])

    def test_distinct_identity_and_invalid_telemetry(self):
        for stage, current, total in [('reading', 0, 1), ('private reason', 1, 2),
                                      ('receiving', True, 2), ('receiving', -1, 1),
                                      ('receiving', 1, 0), ('receiving', 2, 1)]:
            self.update('person-a', 'upload', 'job', stage, current, total)
        self.assertEqual(self.rows(), [])
        self.update('person-a', 'upload', 'job', 'receiving')
        self.update('person-b', 'upload', 'job', 'receiving')
        self.update('person-a', 'download', 'job', 'reading')
        self.assertEqual(len(self.rows()), 3)

    def test_bounds_and_expiry(self):
        for index in range(MAX_ACTIVE + 10):
            self.update('person-a', 'download', index, 'reading', index)
        for index in range(MAX_RESULTS + 10):
            self.update('person-a', 'upload', index, 'complete', index)
        self.assertEqual(len(self.rows()), MAX_ACTIVE + MAX_RESULTS)
        self.assertEqual(self.rows()[0]['current'], 10)
        self.assertEqual(self.rows()[MAX_ACTIVE]['current'], MAX_RESULTS + 9)
        self.now = RESULT_SECONDS
        self.assertEqual(len(self.rows()), MAX_ACTIVE)
        self.update('person-a', 'download', 10, 'reading', 1)
        self.now = ACTIVE_SECONDS
        self.assertEqual(self.rows(), [])

    def test_measured_speed_and_estimate(self):
        key = ('person-a', 'upload', 1)
        self.update(*key, 'receiving', 100, 1000)
        self.assertNotIn('bytes_per_second', self.rows()[0])
        self.now = 2
        self.update(*key, 'receiving', 300)
        self.assertEqual(self.rows()[0]['bytes_per_second'], 100)
        self.assertEqual(self.rows()[0]['remaining_seconds'], 7)
        self.now = 4
        self.update(*key, 'receiving', 250)
        self.assertEqual(self.rows()[0]['remaining_seconds'], 14)
        self.now = 32
        self.assertNotIn('bytes_per_second', self.rows()[0])
        self.update(*key, 'receiving', 400)
        self.assertNotIn('remaining_seconds', self.rows()[0])
        self.now += 2
        self.update(*key, 'receiving', 800)
        self.assertEqual(self.rows()[0]['remaining_seconds'], 1)
        self.update(*key, 'dispatching', 1000)
        self.assertNotIn('remaining_seconds', self.rows()[0])

    def test_download_rate_resets_per_leg(self):
        key = ('person-a', 'download', 1)
        self.update(*key, 'preparing')
        self.now = 5
        self.update(*key, 'preparing', 500)
        self.assertEqual(self.rows()[0]['bytes_per_second'], 100)
        self.assertNotIn('remaining_seconds', self.rows()[0])
        self.update(*key, 'reading', 10, 100)
        self.assertNotIn('bytes_per_second', self.rows()[0])
        self.now += 2
        self.update(*key, 'reading', 50, 100)
        self.assertEqual(self.rows()[0]['remaining_seconds'], 3)
        self.update(*key, 'failed')
        self.assertNotIn('remaining_seconds', self.rows()[0])

    def test_burst_and_recent_window(self):
        for i in range(6001):
            self.now = i / 100
            self.update('person-a','upload',1,'receiving',i + max(0, i-3000),10000)
        self.assertAlmostEqual(self.rows()[0]['bytes_per_second'], 200)
        self.assertEqual(self.rows()[0]['remaining_seconds'], 5)

    def test_parallel_reports(self):
        def observe(count):
            self.update('person-a', 'upload', 1, 'receiving', count, 2_000_000_000)
            return self.rows()[0]['current']
        with ThreadPoolExecutor(max_workers=8) as pool:
            counts = list(pool.map(observe, range(1000)))
        self.assertTrue(all(value >= index for index, value in enumerate(counts)))
        self.assertEqual(self.rows()[0]['current'], 999)


if __name__ == '__main__':
    unittest.main()
