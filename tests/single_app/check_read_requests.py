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
