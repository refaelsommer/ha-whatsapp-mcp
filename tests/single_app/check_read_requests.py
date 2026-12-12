import sqlite3
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
import read_requests as rr

class ReadApprovals(unittest.TestCase):
    def test_full_pending_queue_only_blocks_requests_needing_review(self):
        with TemporaryDirectory() as tmp:
            accounts = Accounts(Path(tmp))
            ref = accounts.add('Example', 'generation')
            def binding(index):
                return (ref, 'generation', f'CHAT_{index:032x}')
            with closing(accounts.connect()) as db, db:
                rr.tables(db)
                db.executemany('INSERT INTO named_read_labels VALUES (?,?,?,?)',
                               [(*binding(i), f'Chat {i}') for i in range(66)])
            now = int(time.time())
            bounds = dict(since=now-600, until=now, expires_at=now+300, max_messages=3)
            original = rr.request(accounts, *binding(0), bounds)
            rr.decide(accounts, original['request_id'], 'standing')
            with closing(accounts.connect()) as db, db:
                rr.audit(db, original['request_id'], 'read', 1)
                db.execute('UPDATE named_read_requests SET expires=? WHERE id=?',
                           (now-1, original['request_id']))
            for index in range(1, 65):
                self.assertEqual(rr.request(accounts, *binding(index), bounds)['state'], 'pending')
            with self.assertRaisesRegex(ValueError, 'Too many pending requests'):
                rr.request(accounts, *binding(65), bounds)
            narrower = dict(bounds, since=now-300)
            renewed = rr.request(accounts, *binding(0), narrower)
            self.assertEqual(renewed['state'], 'approved')
            self.assertEqual(rr.request(accounts, *binding(0), narrower), renewed)
            with closing(accounts.connect()) as db:
                self.assertEqual(rr.active(db, *binding(0))[4], 2)
                self.assertIsNone(rr.active(db, *binding(65)))

    def test_standing_budget_and_revocation(self):
        with TemporaryDirectory() as tmp:
            accounts=Accounts(Path(tmp))
            ref=accounts.add('alpha','generation')
            alias='CHAT_'+'a'*32
            binding=(ref,'generation',alias)
            with closing(accounts.connect()) as db, db:
                rr.tables(db)
                db.execute('INSERT INTO named_read_labels VALUES (?,?,?,?)',(*binding,'Example'))
            now=int(time.time())
            bounds=dict(since=now-3600,until=now-1,expires_at=now+300,max_messages=3)
            req=rr.request(accounts,*binding,bounds)
            self.assertEqual(req['state'],'pending')
            with closing(accounts.connect()) as db:
                self.assertIsNone(rr.active(db,*binding))
            with self.assertRaises(ValueError):
                rr.request(accounts,'person-b','other',alias,bounds)
            rr.decide(accounts,req['request_id'],'standing')
            with closing(accounts.connect()) as db, db:
                self.assertEqual(rr.active(db,*binding)[4],3)
                rr.audit(db,req['request_id'],'read',2)
                db.execute('UPDATE named_read_requests SET expires=?',(now-1,))
            second=rr.request(accounts,*binding,dict(bounds,since=now-120))
            self.assertEqual(second['state'],'approved')
            with closing(accounts.connect()) as db:
                self.assertEqual(rr.active(db,*binding)[4],1)
            rr.decide(accounts,req['request_id'],'stop')
            with closing(accounts.connect()) as db:
                self.assertIsNone(rr.active(db,*binding))

if __name__=='__main__':
    unittest.main()
