from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from read_policy import utc
from send_ledger import SendLedger
from write_policy import WriteBinding, WriteGrant, WriteGateway
from write_worker import WriteWorkers


class WriteWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.ledger=SendLedger(Path(self.temp.name)/'ledger')
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.ledger.close)
        self.bindings=[]
        for account in ('a','b'):
            grant=WriteGrant(account,'approval','AUTO_'+account,'100@s.whatsapp.net',
                '🤖 fixture','quote','2026-12-04T09:59:00Z','2026-12-04T10:59:00Z',True)
            backend=Mock()
            backend.preflight.return_value={'jid':grant.canonical_jid,'reply_chat_jid':grant.canonical_jid,
                'reply_id':'quote','allow_send':True,'recipient_allowed':True}
            backend.send_text.return_value={'message_id':'receipt'}
            self.bindings.append(WriteBinding(grant,backend))
        self.gateway=WriteGateway(self.ledger,self.bindings,clock=lambda:utc('2026-12-04T10:00:00Z'))
        self.workers=WriteWorkers(self.gateway,interval=0.01)
        self.addCleanup(self.workers.stop)

    def begin(self, account='a'):
        return self.gateway.call(account,'approved_text_send',{'approval_id':'approval','idempotency_key':'key'})

    def wait_state(self,account,job,state):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            if self.ledger.status(account,job)['state']==state:return
            time.sleep(0.005)
        self.fail('Timed out waiting for '+state)

    def test_both_accounts_execute_and_retry_once(self):
        self.workers.start()
        jobs={a:self.begin(a)['job_id'] for a in ('a','b')}
        for account,job in jobs.items():
            self.wait_state(account,job,'succeeded')
            self.assertEqual(self.begin(account)['job_id'],job)
        self.assertTrue(self.workers.stop())
        for b in self.bindings:b.backend.send_text.assert_called_once()

    def test_slow_account_does_not_block_other_or_acceptance(self):
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def delayed(**kwargs):
            entered.set()
            if not release.wait(3):raise TimeoutError()
            return {'message_id':'receipt'}
        self.bindings[0].backend.send_text.side_effect=delayed
        self.workers.start()
        a=self.begin()['job_id']
        self.assertTrue(entered.wait(2))
        self.assertEqual(self.begin()['job_id'],a)
        b=self.begin('b')['job_id']
        self.wait_state('b',b,'succeeded')
        self.assertFalse(self.workers.stop(timeout=0.01))
        release.set()
        self.assertTrue(self.workers.stop(timeout=3))
        self.assertEqual(self.ledger.status('a',a)['state'],'succeeded')

    def test_shutdown_during_preflight_leaves_queued_without_sending(self):
        entered,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        evidence=self.bindings[0].backend.preflight.return_value
        def delayed(**kwargs):
            entered.set()
            release.wait(3)
            return evidence
        self.bindings[0].backend.preflight.side_effect=delayed
        self.workers.start()
        job=self.begin()['job_id']
        self.assertTrue(entered.wait(2))
        self.assertFalse(self.workers.stop(timeout=0.01))
        release.set()
        self.assertTrue(self.workers.stop(timeout=3))
        self.assertEqual(self.ledger.status('a',job)['state'],'queued')
        self.bindings[0].backend.send_text.assert_not_called()

    def test_storage_failure_stops_workers_without_retry_loop(self):
        self.gateway.pending=Mock(side_effect=RuntimeError('private detail'))
        self.workers.start()
        deadline=time.monotonic()+2
        while self.workers.healthy and time.monotonic()<deadline:time.sleep(0.005)
        self.assertFalse(self.workers.healthy)
        self.assertTrue(self.workers.stop())
        self.assertLessEqual(self.gateway.pending.call_count,2)
        for b in self.bindings:b.backend.send_text.assert_not_called()

    def test_persisted_queued_job_resumes_but_unknown_does_not(self):
        a=self.begin()['job_id']
        b=self.begin('b')['job_id']
        self.ledger.claim('b',b,self.bindings[1].grant.fingerprint())
        self.ledger.close()
        self.ledger=SendLedger(Path(self.temp.name)/'ledger')
        self.addCleanup(self.ledger.close)
        self.gateway=WriteGateway(self.ledger,self.bindings,clock=lambda:utc('2026-12-04T10:00:00Z'))
        self.workers=WriteWorkers(self.gateway,interval=0.01)
        self.addCleanup(self.workers.stop)
        self.workers.start()
        self.wait_state('a',a,'succeeded')
        self.assertEqual(self.ledger.status('b',b)['state'],'unknown_outcome')
        self.assertTrue(self.workers.stop())
        self.bindings[1].backend.send_text.assert_not_called()


if __name__=='__main__':unittest.main()
