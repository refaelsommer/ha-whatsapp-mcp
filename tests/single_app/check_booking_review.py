from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from translation import translate
from accounts import Accounts
from automation_library import AutomationLibrary
from booking_review import _rows, _stamp, close_booking, panel
from invocation_queue import lane_key


class BookingReview(unittest.TestCase):
    def test_booking_without_legacy_timestamp_table_can_be_reviewed(self):
        with TemporaryDirectory() as directory:
            accounts = Accounts(directory)
            ref = accounts.add('Example', 'gen')
            AutomationLibrary(accounts, [ref])
            lane = lane_key('assistant', ref, 'gen', '100@g.us')
            action = 'sub.' + 'b' * 64
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',
                           (lane, 'assistant', ref, 'gen', '100@g.us'))
                db.execute('INSERT INTO automation_runtime(key) VALUES(?)', (lane,))
                db.execute('INSERT INTO automation_actions VALUES(?,?,?,?)',
                           (lane, action, 'uncertain', '{}'))
                db.execute('DROP TABLE invocation_booking_times')
            server = SimpleNamespace(accounts=accounts, form_token='fixture')
            for queue_only in (True, False):
                count, html, active = panel(server, translate, queue_only=queue_only)
                self.assertEqual((count, active), (1, {lane}))
                self.assertIn('Clear booking', html)
            with closing(accounts.connect()) as db:
                row, = _rows(db)
                self.assertIsNone(row[8])
            close_booking(accounts, lane, action, _stamp(row))
            self.assertEqual(panel(server, translate), (0, '', set()))

    def test_stale_child_requires_current_snapshot_and_preserves_evidence(self):
        with TemporaryDirectory() as directory:
            accounts = Accounts(directory)
            ref = accounts.add('Example','gen')
            AutomationLibrary(accounts,[ref])
            lane = lane_key('assistant',ref,'gen','100@g.us')
            action = 'sub.'+'a'*64
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',(lane,'assistant',ref,'gen','100@g.us'))
                db.execute('INSERT INTO automation_runtime(key) VALUES(?)',(lane,))
                db.execute('INSERT INTO automation_actions VALUES(?,?,?,?)',(lane,action,'uncertain','{"error":"transport"}'))
                stamp = _stamp(_rows(db)[0])
                db.execute('UPDATE automation_runtime SET expires=unixepoch()+60')
            with self.assertRaises(ValueError):
                close_booking(accounts,lane,action,stamp)
            with closing(accounts.connect()) as db, db:
                db.execute('UPDATE automation_runtime SET expires=0,epoch=epoch+1')
            with self.assertRaises(ValueError):
                close_booking(accounts,lane,action,stamp)
            self.assertEqual(panel(SimpleNamespace(accounts=accounts,form_token='fixture'),translate)[0],1)
            with closing(accounts.connect()) as db:
                stamp = _stamp(_rows(db)[0])
            server = SimpleNamespace(accounts=accounts,form_token='fixture')
            self.assertEqual(panel(server,translate,queue_only=True)[2],{lane})
            with closing(accounts.connect()) as db, db:
                db.execute('UPDATE invocation_booking_times SET created=0')
            self.assertEqual(panel(server,translate,queue_only=True),(0,'',set()))
            self.assertEqual(panel(server,translate)[0],1)
            self.assertEqual(panel(server,translate)[2],set())
            close_booking(accounts,lane,action,stamp)
            with closing(accounts.connect()) as db:
                self.assertFalse(_rows(db))
                state,evidence = db.execute('SELECT state,evidence FROM automation_actions').fetchone()
                self.assertEqual(state,'complete')
                self.assertEqual(json.loads(evidence)['error'],'transport')
            with self.assertRaises(ValueError):
                close_booking(accounts,lane,action,stamp)
