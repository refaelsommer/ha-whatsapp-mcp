from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import sqlite3
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_admission import MediaAdmissionPolicy
from media_dispatch_identity import planned_message_id
from media_ledger import MediaLedger, TransferError


class DispatchLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name) / 'ledger'
        self.ledger = MediaLedger(self.directory, clock=lambda: 1100)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.ledger.close())

    def ready(self, account='person-a', key='request', sha='a'*64):
        policy = MediaAdmissionPolicy(account, 'approved', ('31600000001@s.whatsapp.net',),
                                      1000, 5000, 10000, 4, 300)
        declaration = dict(request_key=key, recipient=policy.recipients[0], filename='fixture.txt',
                           mime_type='text/plain', caption='', size=35, sha256=sha)
        status, grant = self.ledger.begin_admitted(policy, declaration)
        self.ledger.verified(account, status['job'], grant.size, grant.sha256)
        return status['job'], grant.fingerprint()

    def test_single_atomic_claim_binding_survives_restart_and_compaction(self):
        for account in ('person-a', 'person-b'):
            job, fingerprint = self.ready(account)
            self.assertIsNone(self.ledger.dispatch_identity(account, job, fingerprint))
            def claim(_):
                return self.ledger.claim(account, job, fingerprint, bind_dispatch_identity=True)
            with ThreadPoolExecutor(max_workers=4) as workers:
                self.assertEqual(sum(workers.map(claim, range(4))), 1)
            self.assertEqual(self.ledger.dispatch_identity(account, job, fingerprint), planned_message_id(fingerprint))
            other = 'person-b' if account == 'person-a' else 'person-a'
            with self.assertRaises(TransferError): self.ledger.dispatch_identity(other, job, fingerprint)
            with self.assertRaises(TransferError): self.ledger.dispatch_identity(account, job, 'b'*64)
            self.ledger.close()
            self.ledger = MediaLedger(self.directory, clock=lambda: 1100)
            self.assertEqual(self.ledger.status(account, job)['state'], 'unknown_outcome')
            self.ledger.compact()
            self.assertEqual(self.ledger.dispatch_identity(account, job, fingerprint), planned_message_id(fingerprint))
            self.assertFalse(claim(None))

    def test_collision_rolls_back_claim_without_releasing_existing_binding(self):
        first, first_fp = self.ready()
        second, second_fp = self.ready(key='other', sha='b'*64)
        with patch('media_ledger.planned_message_id', return_value='3EB0'+'A'*18):
            self.assertTrue(self.ledger.claim('person-a', first, first_fp, bind_dispatch_identity=True))
            self.ledger.finish('person-a', first, 'receipt')
            with self.assertRaises(TransferError):
                self.ledger.claim('person-a', second, second_fp, bind_dispatch_identity=True)
        self.assertEqual(self.ledger.status('person-a', second)['state'], 'verified')
        self.assertIsNone(self.ledger.dispatch_identity('person-a', second, second_fp))
        self.assertEqual(self.ledger.dispatch_identity('person-a', first, first_fp), '3EB0'+'A'*18)

    def test_legacy_claim_never_gains_retroactive_identity(self):
        job, fingerprint = self.ready()
        self.assertTrue(self.ledger.claim('person-a', job, fingerprint))
        self.ledger.finish('person-a', job)
        self.assertFalse(self.ledger.claim('person-a', job, fingerprint, bind_dispatch_identity=True))
        self.assertIsNone(self.ledger.dispatch_identity('person-a', job, fingerprint))

    def test_failed_state_write_rolls_back_identity_reservation(self):
        job, fingerprint = self.ready()
        self.ledger.db.execute("""CREATE TRIGGER fail_claim BEFORE UPDATE OF state ON transfers
            WHEN NEW.state='dispatching' BEGIN SELECT RAISE(ABORT,'fixture failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.claim('person-a', job, fingerprint, bind_dispatch_identity=True)
        self.assertEqual(self.ledger.status('person-a', job)['state'], 'verified')
        self.assertIsNone(self.ledger.dispatch_identity('person-a', job, fingerprint))

    def test_unadmitted_and_invalid_mode_do_not_claim(self):
        status = self.ledger.begin('person-a', 'legacy', 'a'*64, 35, 'b'*64, 1400)
        job = status['job']
        self.ledger.verified('person-a', job, 35, 'b'*64)
        for mode in (True, 1, None, 'true'):
            with self.assertRaises(TransferError):
                self.ledger.claim('person-a', job, 'a'*64, bind_dispatch_identity=mode)
        self.assertEqual(self.ledger.status('person-a', job)['state'], 'verified')
        self.assertIsNone(self.ledger.dispatch_identity('person-a', job, 'a'*64))

    def test_verified_archive_result_preserves_unknown_history_and_retry(self):
        job, fingerprint = self.ready()
        self.ledger.claim('person-a', job, fingerprint, bind_dispatch_identity=True)
        self.ledger.finish('person-a', job)
        evidence = dict(account='person-a', approval='fresh_read', grant_fingerprint=fingerprint,
                        message_id=planned_message_id(fingerprint), sent_at=1100, observed_at=1100)
        result = self.ledger.record_archive_send('person-a', job, fingerprint, evidence)
        self.assertEqual(result['state'], 'succeeded')
        self.assertEqual(result['receipt'], evidence['message_id'])
        self.assertEqual(self.ledger.record_archive_send('person-a', job, fingerprint, evidence), result)
        record = self.ledger.db.execute('SELECT * FROM archive_reconciliations WHERE job=?', (job,)).fetchone()
        self.assertEqual(record['previous_state'], 'unknown_outcome')
        self.assertEqual(record['recorded_at'], 1100)
        # Retirement must preserve every companion record, not just the receipt.
        tables = ('transfers', 'admissions', 'media_intents', 'dispatch_identities',
                  'archive_reconciliations')
        before = {table: tuple(self.ledger.db.execute(
            f'SELECT * FROM {table} WHERE job=?', (job,)).fetchone()) for table in tables}
        later = 1400 + 30 * 86400
        self.ledger.clock = lambda: later
        self.ledger.capacity = 1
        other = self.ledger.begin('person-b', 'new', 'c'*64, 35, 'd'*64, later + 100)
        self.ledger.cancel('person-b', other['job'])
        self.assertIsNotNone(self.ledger.db.execute(
            'SELECT job FROM retired_transfers WHERE job=?', (job,)).fetchone())
        self.ledger.compact()
        self.ledger.close()
        self.ledger = MediaLedger(self.directory, clock=lambda: later)
        for table in tables:
            self.assertEqual(tuple(self.ledger.db.execute(
                f'SELECT * FROM {table} WHERE job=?', (job,)).fetchone()), before[table])
        self.assertEqual(self.ledger.record_archive_send('person-a', job, fingerprint, evidence), result)
        self.assertFalse(self.ledger.claim('person-a', job, fingerprint, bind_dispatch_identity=True))
        with self.assertRaises(TransferError):
            self.ledger.record_archive_send('person-a', job, fingerprint, dict(evidence, approval='different'))

    def test_unverified_stale_foreign_and_historical_results_cannot_resolve(self):
        job, fingerprint = self.ready()
        self.ledger.claim('person-a', job, fingerprint, bind_dispatch_identity=True)
        self.ledger.finish('person-a', job)
        evidence = dict(account='person-a', approval='fresh_read', grant_fingerprint=fingerprint,
                        message_id=planned_message_id(fingerprint), sent_at=1100, observed_at=1100)
        for change in ({'account':'person-b'}, {'grant_fingerprint':'b'*64}, {'message_id':'wrong'},
                       {'sent_at':1099}, {'sent_at':1401}, {'sent_at':True}, {'observed_at':1039},
                       {'observed_at':1101}, {'extra':True}):
            with self.assertRaises(TransferError):
                self.ledger.record_archive_send('person-a', job, fingerprint, dict(evidence, **change))
            self.assertEqual(self.ledger.status('person-a', job)['state'], 'unknown_outcome')
        with self.assertRaises(TransferError):
            self.ledger.record_archive_send('person-b', job, fingerprint, dict(evidence, account='person-b'))
        legacy, legacy_fp = self.ready('person-b')
        self.ledger.claim('person-b', legacy, legacy_fp)
        self.ledger.finish('person-b', legacy)
        with self.assertRaises(TransferError):
            self.ledger.record_archive_send('person-b', legacy, legacy_fp,
                dict(evidence, account='person-b', grant_fingerprint=legacy_fp, message_id=planned_message_id(legacy_fp)))
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM archive_reconciliations').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
