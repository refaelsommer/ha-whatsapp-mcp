from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_ledger import MediaLedger, TransferError


class MediaLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = 1000
        self.ledger = MediaLedger(self.temp.name, clock=lambda: self.now)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.ledger.close())

    def begin(self, key='request'):
        return self.ledger.begin('a', key, 'a'*64, 31, 'b'*64, 1100)

    def verify(self, job): self.ledger.verified('a', job, 31, 'b'*64)

    def test_restart_loses_payload_but_never_retries_uncertain_send(self):
        receiving = self.begin('receiving')['job']
        ready = self.begin('ready')['job']; self.verify(ready)
        sent = self.begin('sent')['job']; self.verify(sent)
        self.assertTrue(self.ledger.claim('a', sent, 'a'*64))
        self.ledger.close()
        self.ledger = MediaLedger(self.temp.name, clock=lambda: self.now)
        for job in (receiving, ready): self.assertEqual(self.ledger.status('a', job)['state'], 'interrupted')
        self.assertEqual(self.ledger.status('a', sent)['state'], 'unknown_outcome')
        self.assertFalse(self.ledger.claim('a', sent, 'a'*64))
        self.assertEqual(self.begin('sent')['job'], sent)

    def test_receipt_and_request_survive_expiry(self):
        job = self.begin()['job']; self.verify(job)
        self.assertTrue(self.ledger.claim('a', job, 'a'*64))
        self.assertFalse(self.ledger.claim('a', job, 'a'*64))
        self.ledger.finish('a', job, 'receipt')
        self.now = 1200
        self.assertEqual(self.begin()['state'], 'succeeded')
        self.assertEqual(self.ledger.cancel('a', job)['receipt'], 'receipt')
        with self.assertRaises(TransferError): self.ledger.finish('a', job, 'different')

    def test_isolation_conflicts_and_cancel_before_dispatch(self):
        job = self.begin()['job']
        with self.assertRaises(TransferError): self.ledger.status('b', job)
        with self.assertRaises(TransferError): self.ledger.begin('a', 'request', 'c'*64, 31, 'b'*64, 1100)
        self.assertEqual(self.ledger.cancel('a', job)['state'], 'cancelled')
        self.assertFalse(self.ledger.claim('a', job, 'a'*64))
        self.assertEqual(self.begin()['state'], 'cancelled')

    def test_expiry_and_single_process_ownership(self):
        job = self.begin()['job']; self.verify(job)
        with self.assertRaises(TransferError): MediaLedger(self.temp.name)
        self.now = 1100
        self.assertFalse(self.ledger.claim('a', job, 'a'*64))
        self.assertEqual(self.ledger.status('a', job)['state'], 'expired')
        self.assertEqual((Path(self.temp.name)/'media.sqlite3').stat().st_mode & 0o777, 0o600)


if __name__ == '__main__': unittest.main()
