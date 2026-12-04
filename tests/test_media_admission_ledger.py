from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_admission import MediaAdmissionPolicy
from media_ledger import MediaLedger, TransferError


class AdmissionLedgerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.now = 1100
        self.ledger = MediaLedger(self.directory.name, clock=lambda:self.now)
        self.addCleanup(self.directory.cleanup)
        self.addCleanup(lambda:self.ledger.close())
        self.policy = MediaAdmissionPolicy('person-a', 'approved', ('31600000001@s.whatsapp.net',),
                                           1000, 5000, 10000, 2, 300)
        self.declaration = dict(request_key='request', recipient='31600000001@s.whatsapp.net',
                                filename='private.pdf', mime_type='application/pdf', caption='private caption',
                                size=35, sha256='a'*64)

    def test_retry_and_restart_preserve_first_acceptance_and_no_private_metadata(self):
        first, grant = self.ledger.begin_admitted(self.policy, self.declaration)
        self.now += 100
        self.assertEqual(self.ledger.begin_admitted(self.policy, self.declaration), (first, grant))
        self.ledger.close()
        self.ledger = MediaLedger(self.directory.name, clock=lambda:self.now)
        status, recovered = self.ledger.begin_admitted(self.policy, self.declaration)
        self.assertEqual(status['job'], first['job'])
        self.assertEqual(status['state'], 'interrupted')
        self.assertEqual(grant, recovered)
        raw = (Path(self.directory.name)/'media.sqlite3').read_bytes()
        for value in ('private.pdf', 'private caption', self.declaration['recipient']):
            self.assertNotIn(value.encode(), raw)

    def test_concurrent_admission_cap_and_account_independence(self):
        def attempt(index):
            try:
                return self.ledger.begin_admitted(self.policy, dict(self.declaration, request_key='r'+str(index)))
            except TransferError:
                return None
        with ThreadPoolExecutor(max_workers=8) as workers:
            admitted = [result for result in workers.map(attempt, range(16)) if result]
        self.assertEqual(len(admitted), 2)
        other = replace(self.policy, account='person-b')
        self.ledger.begin_admitted(other, self.declaration)
        self.ledger.cancel(self.policy.account, admitted[0][0]['job'])
        self.ledger.begin_admitted(self.policy, dict(self.declaration, request_key='new'))

    def test_account_policy_and_declaration_conflicts(self):
        status, grant = self.ledger.begin_admitted(self.policy, self.declaration)
        for policy, declaration in ((replace(self.policy, max_file_bytes=20000), self.declaration),
                                    (self.policy, dict(self.declaration, caption='changed'))):
            with self.assertRaises(TransferError): self.ledger.begin_admitted(policy, declaration)
        for account, fingerprint in (('person-b', self.policy.fingerprint()), ('person-a', 'b'*64)):
            with self.assertRaises(TransferError): self.ledger.admitted_status(account, status['job'], fingerprint)
        self.now = grant.expires
        with self.assertRaises(TransferError): self.ledger.begin_admitted(self.policy, self.declaration)

    def test_failed_companion_insert_rolls_back_transfer(self):
        self.ledger.db.execute("CREATE TRIGGER reject_admission BEFORE INSERT ON admissions BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.ledger.begin_admitted(self.policy, self.declaration)
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM transfers').fetchone()[0], 0)
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM admissions').fetchone()[0], 0)
        self.ledger.db.execute('DROP TRIGGER reject_admission')
        self.ledger.begin_admitted(self.policy, self.declaration)
