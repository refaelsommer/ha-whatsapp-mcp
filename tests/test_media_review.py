import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_ledger import MediaLedger, TransferError
from media_review import review_media_ledger


class MediaReviewTests(unittest.TestCase):
    def test_private_quiescent_account_review_does_not_change_database(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ledger = MediaLedger(root, clock=lambda:1000)
            for account in ('person-a','person-b'):
                for index in range(2):
                    job = ledger.begin(account, 'request_'+str(index), 'a'*64, 35, 'b'*64, 1300)['job']
                    ledger.verified(account, job, 35, 'b'*64)
                    ledger.claim(account, job, 'a'*64)
                    if index == 0: ledger.finish(account, job)
            with self.assertRaises(TransferError): review_media_ledger(root,'person-a')
            ledger.close()
            before = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}
            report = review_media_ledger(root,'person-a',limit=1)
            self.assertEqual(report['counts'], {'dispatching':1,'unknown_outcome':1})
            self.assertEqual(len(report['unresolved']),1)
            self.assertTrue(report['truncated'])
            self.assertTrue(report['recovery_required'])
            self.assertFalse(report['automatic_resend_allowed'])
            self.assertFalse(report['unresolved'][0]['delivery_binding_available'])
            self.assertNotIn('person-b',str(report))
            self.assertEqual(before,{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()})
            (root/'media.sqlite3').chmod(0o644)
            with self.assertRaises(TransferError): review_media_ledger(root,'person-a')

    def test_missing_database_is_not_created(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(TransferError): review_media_ledger(directory,'person-a')
            self.assertEqual(list(Path(directory).iterdir()),[])


if __name__ == '__main__': unittest.main()
