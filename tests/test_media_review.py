import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_ledger import MediaLedger, TransferError
from media_review import review_media_ledger
from media_admission import MediaAdmissionPolicy


class MediaReviewTests(unittest.TestCase):
    def test_dispatch_identity_and_audit_are_account_bound_bounded_and_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            ledger=MediaLedger(root,clock=lambda:1100)
            jobs={}
            for account in ('person-a','person-b'):
                policy=MediaAdmissionPolicy(account,'approved',('31600000001@s.whatsapp.net',),1000,5000,1000,4,300)
                for index in range(3):
                    declaration=dict(request_key='request_'+str(index),recipient=policy.recipients[0],filename='private-name.txt',
                                     mime_type='text/plain',caption='private caption',size=35,sha256=str(index+1)*64)
                    status,grant=ledger.begin_admitted(policy,declaration)
                    job=status['job'];jobs[(account,index)]=job
                    ledger.verified(account,job,35,grant.sha256)
                    ledger.claim(account,job,grant.fingerprint(),bind_dispatch_identity=True)
                    ledger.finish(account,job)
                    if index<2:
                        ledger.record_archive_send(account,job,grant.fingerprint(),dict(account=account,approval='fresh_read',
                            grant_fingerprint=grant.fingerprint(),message_id=ledger.dispatch_identity(account,job,grant.fingerprint()),
                            sent_at=1100,observed_at=1100))
            ledger.compact();ledger.close()
            before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}
            report=review_media_ledger(root,'person-a',limit=1)
            self.assertEqual(report['reconciliation_count'],2)
            self.assertTrue(report['reconciliations_truncated'])
            self.assertEqual(len(report['reconciliations']),1)
            self.assertEqual(report['reconciliations'][0]['previous_state'],'unknown_outcome')
            self.assertEqual(report['unresolved'][0]['job'],jobs[('person-a',2)])
            self.assertRegex(report['unresolved'][0]['planned_message_id'],r'^3EB0[A-F0-9]{18}$')
            for private in ('private-name.txt','private caption','31600000001','person-b',jobs[('person-b',0)]):
                self.assertNotIn(private,str(report))
            self.assertEqual(before,{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()})

    def test_old_schema_review_does_not_create_new_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger=MediaLedger(directory,clock=lambda:1000)
            job=ledger.begin('person-a','old','a'*64,35,'b'*64,1300)['job']
            ledger.verified('person-a',job,35,'b'*64);ledger.claim('person-a',job,'a'*64);ledger.finish('person-a',job)
            for table in ('dispatch_identities','archive_reconciliations','media_intents'):
                ledger.db.execute('DROP TABLE '+table)
            ledger.db.commit();ledger.close()
            database=Path(directory)/'media.sqlite3';before=database.read_bytes()
            report=review_media_ledger(directory,'person-a')
            self.assertIsNone(report['unresolved'][0]['planned_message_id'])
            self.assertEqual(report['reconciliations'],[])
            self.assertEqual(report['reconciliation_count'],0)
            self.assertEqual(database.read_bytes(),before)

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
