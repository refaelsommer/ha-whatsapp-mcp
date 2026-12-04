from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

MODULE = Path(__file__).parents[1] / 'whatsapp_mcp_gateway'
sys.path.insert(0, str(MODULE))
from send_ledger import LedgerError, SendLedger


class SendLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'ledger'
        self.ledger = SendLedger(self.path)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.ledger.close())

    def reserve(self, account='a', approval='approval', key='request'):
        return self.ledger.reserve(account, approval, key, 'a' * 64)

    def test_concurrent_reservation_and_claim(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda _: self.reserve(), range(50)))
            self.assertEqual(len({r['job_id'] for r in results}), 1)
            job = results[0]['job_id']
            claims = list(pool.map(lambda _: self.ledger.claim('a', job, 'a'*64), range(50)))
        self.assertEqual(sum(claims), 1)
        self.ledger.finish('a', job, 'succeeded', 'test_receipt')
        self.assertEqual(self.reserve()['state'], 'succeeded')
        self.assertFalse(self.ledger.claim('a', job, 'a'*64))

    def test_consumed_approval_cannot_send_again_with_new_key(self):
        self.reserve()
        for account, approval, key, digest in [('a','approval','new','a'*64),
                ('a','new','request','a'*64), ('a','approval','request','b'*64)]:
            with self.assertRaises(LedgerError):
                self.ledger.reserve(account, approval, key, digest)
        self.assertNotEqual(self.reserve('b')['job_id'], self.reserve()['job_id'])

    def test_account_isolation_and_policy_change(self):
        job = self.reserve()['job_id']
        for action in (lambda: self.ledger.status('b', job),
                       lambda: self.ledger.claim('b', job, 'a'*64),
                       lambda: self.ledger.finish('b', job, 'cancelled'),
                       lambda: self.ledger.claim('a', job, 'b'*64)):
            with self.assertRaises(LedgerError): action()
        self.assertEqual(self.ledger.status('a', job)['state'], 'queued')

    def test_terminal_states_never_requeue(self):
        for state in ('cancelled', 'expired', 'failed_before_dispatch', 'unknown_outcome'):
            job = self.reserve(approval=state, key=state)['job_id']
            if state == 'unknown_outcome': self.ledger.claim('a', job, 'a'*64)
            self.ledger.finish('a', job, state)
            self.assertFalse(self.ledger.claim('a', job, 'a'*64))
            with self.assertRaises(LedgerError):
                self.ledger.finish('a', job, 'succeeded', 'receipt')

    def test_only_pre_dispatch_work_can_be_cancelled(self):
        job = self.reserve()['job_id']
        with self.assertRaises(LedgerError): self.ledger.finish('a', job, 'succeeded', 'receipt')
        self.ledger.claim('a', job, 'a'*64)
        for state in ('cancelled', 'expired', 'failed_before_dispatch'):
            with self.assertRaises(LedgerError): self.ledger.finish('a', job, state)
        self.assertEqual(self.ledger.status('a', job)['state'], 'dispatching')

    def test_real_process_death_recovers_dispatch_as_unknown(self):
        self.ledger.close()
        script = '''import os, sys
from send_ledger import SendLedger
ledger=SendLedger(sys.argv[1])
a=ledger.reserve('a','approval','request','a'*64)
b=ledger.reserve('b','approval','request','a'*64)
ledger.claim('a',a['job_id'],'a'*64)
os._exit(0)
'''
        subprocess.run([sys.executable, '-c', script, str(self.path)],
            env={**os.environ, 'PYTHONPATH': str(MODULE)}, check=True)
        self.ledger = SendLedger(self.path)
        a, b = self.reserve(), self.reserve('b')
        self.assertEqual(a['state'], 'unknown_outcome')
        self.assertEqual(b['state'], 'queued')
        self.assertFalse(self.ledger.claim('a', a['job_id'], 'a'*64))
        self.assertTrue(self.ledger.claim('b', b['job_id'], 'a'*64))

    def test_second_process_cannot_recover_active_dispatch(self):
        job = self.reserve()['job_id']
        self.ledger.claim('a', job, 'a'*64)
        with self.assertRaisesRegex(LedgerError, 'Ledger unavailable'):
            SendLedger(self.path)
        self.assertEqual(self.ledger.status('a', job)['state'], 'dispatching')

    def test_persistence_permissions_and_minimal_output(self):
        job = self.reserve()['job_id']
        self.ledger.claim('a', job, 'a'*64)
        self.ledger.finish('a', job, 'succeeded', 'receipt')
        self.ledger.close()
        self.ledger = SendLedger(self.path)
        result = self.reserve()
        self.assertEqual(result, {'job_id':job, 'state':'succeeded', 'message_id':'receipt'})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.path/'send.sqlite3').stat().st_mode & 0o777, 0o600)

    def test_invalid_inputs_do_not_reserve(self):
        for value in ('', '../a', 'a'*129, None, True):
            with self.assertRaises(LedgerError): self.reserve(key=value)
        with self.assertRaises(LedgerError): self.ledger.reserve('a','p','k','not-a-digest')
        self.assertEqual(self.reserve()['state'], 'queued')

    def test_symlink_database_is_rejected(self):
        self.ledger.close()
        (self.path/'send.sqlite3').unlink()
        target = Path(self.temp.name)/'unrelated'
        target.write_text('preserve')
        (self.path/'send.sqlite3').symlink_to(target)
        with self.assertRaises(LedgerError): SendLedger(self.path)
        self.assertEqual(target.read_text(), 'preserve')


if __name__ == '__main__': unittest.main()
