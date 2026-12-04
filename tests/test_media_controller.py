import hashlib
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_controller import MediaController, MediaGrant
from media_ledger import MediaLedger, TransferError
from media_payload import PayloadPool, PayloadError
from media_workers import MediaWorkers


class FakeProvider:
    def __init__(self): self.calls = 0; self.allowed = True; self.lose_response = False
    def preflight(self, grant): return self.allowed
    def send(self, grant, read_chunk):
        self.calls += 1
        self.data = read_chunk(0, 256 * 1024)['data']
        if self.lose_response: raise RuntimeError('simulated provider response loss')
        return 'fixture_receipt'


class MediaControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.now = 1000
        root = Path(self.temp.name); (root/'payload').mkdir()
        self.ledger = MediaLedger(root/'ledger', clock=lambda:self.now)
        self.pool = PayloadPool(root/'payload', 1000000, reserve=0, clock=lambda:self.now)
        self.provider = FakeProvider(); self.data = b'%PDF-harmless-fixture'
        self.grant = MediaGrant('person-a','fixture','31600000001@s.whatsapp.net','fixture.pdf','application/pdf','',len(self.data),hashlib.sha256(self.data).hexdigest(),900,1100)
        self.controller = MediaController(self.grant,self.ledger,self.pool,self.provider,clock=lambda:self.now)
        self.addCleanup(self.temp.cleanup); self.addCleanup(self.ledger.close); self.addCleanup(self.pool.close)

    def ready(self):
        job = self.controller.begin('request')['job']
        self.controller.upload(job,0,self.data,self.grant.sha256)
        self.controller.commit(job)
        return job

    def test_storage_loss_cancels_job_without_dispatch_or_reallocation(self):
        job = self.controller.begin('request')['job']
        with patch('media_payload.shutil.disk_usage', return_value=SimpleNamespace(free=0)):
            with self.assertRaises(TransferError):
                self.controller.upload(job, 0, self.data, self.grant.sha256)
        self.assertEqual(self.controller.status(job)['state'], 'cancelled')
        self.assertEqual(self.controller.begin('request')['state'], 'cancelled')
        self.assertEqual(self.controller.execute(job)['state'], 'cancelled')
        self.assertEqual(self.provider.calls, 0)
        with self.assertRaises(PayloadError): self.pool.status('person-a', job)

    def test_hash_failure_cancels_but_invalid_retry_keeps_valid_payload(self):
        job = self.controller.begin('request')['job']
        self.controller.upload(job, 0, self.data, self.grant.sha256)
        corrupt = b'x' * len(self.data)
        with self.assertRaises(PayloadError):
            self.controller.upload(job, 0, corrupt, hashlib.sha256(corrupt).hexdigest())
        self.assertEqual(self.controller.status(job)['state'], 'receiving')
        self.assertEqual(self.controller.commit(job)['state'], 'verified')
        self.controller.cancel(job)
        other = MediaController(replace(self.grant, approval='other'), self.ledger,
                                self.pool, self.provider, clock=lambda:self.now)
        job = other.begin('other_request')['job']
        other.upload(job, 0, corrupt, hashlib.sha256(corrupt).hexdigest())
        with self.assertRaises(TransferError): other.commit(job)
        self.assertEqual(other.status(job)['state'], 'cancelled')
        self.assertEqual(self.provider.calls, 0)

    def test_success_retry_and_payload_release(self):
        job=self.ready()
        self.assertEqual(self.controller.execute(job)['state'],'succeeded')
        self.assertEqual(self.provider.data,self.data)
        self.assertEqual(self.controller.begin('request')['job'],job)
        self.controller.execute(job)
        self.assertEqual(self.provider.calls,1)
        with self.assertRaises(PayloadError):self.pool.status('person-a',job)

    def test_new_request_key_cannot_duplicate_exact_file_approval(self):
        job=self.ready()
        with self.assertRaises(TransferError):self.controller.begin('different_key')
        self.provider.lose_response=True
        self.assertEqual(self.controller.execute(job)['state'],'unknown_outcome')
        with self.assertRaises(TransferError):self.controller.begin('another_key')
        self.assertEqual(self.controller.begin('request')['job'],job)
        self.assertEqual(self.provider.calls,1)

    def test_lost_response_is_unknown_and_never_replayed(self):
        job=self.ready();self.provider.lose_response=True
        self.assertEqual(self.controller.execute(job)['state'],'unknown_outcome')
        self.controller.execute(job)
        self.assertEqual(self.provider.calls,1)
        with self.assertRaises(PayloadError):self.pool.status('person-a',job)

    def test_truncated_spool_reconciles_without_resend_for_both_accounts(self):
        for account in ('person-a', 'person-b'):
            for phase in ('retry', 'dispatch'):
                with self.subTest(account=account, phase=phase):
                    provider = FakeProvider()
                    grant = replace(self.grant, account=account, approval=phase)
                    controller = MediaController(grant, self.ledger, self.pool, provider, clock=lambda:self.now)
                    key = account+'-'+phase
                    job = controller.begin(key)['job']
                    controller.upload(job, 0, self.data, grant.sha256)
                    controller.commit(job)
                    stream = self.pool.jobs[(account, job)]['file']
                    stream.truncate(1)
                    if phase == 'retry':
                        with self.assertRaises(TransferError):
                            controller.upload(job, 0, self.data, grant.sha256)
                        expected, calls = 'cancelled', 0
                    else:
                        expected, calls = 'unknown_outcome', 1
                    self.assertEqual(controller.execute(job)['state'], expected)
                    self.assertEqual(controller.execute(job)['state'], expected)
                    self.assertEqual(controller.begin(key)['job'], job)
                    self.assertEqual(controller.status(job)['state'], expected)
                    with self.assertRaises(TransferError):
                        controller.begin(key+'-replacement')
                    self.assertEqual(provider.calls, calls)
                    self.assertTrue(stream.closed)
                    with self.assertRaises(PayloadError): self.pool.status(account, job)

    def test_revoked_provider_permission_prevents_dispatch(self):
        job=self.ready();self.provider.allowed=False
        with self.assertRaises(TransferError):self.controller.execute(job)
        self.assertEqual(self.provider.calls,0)
        self.assertEqual(self.controller.status(job)['state'],'cancelled')
        with self.assertRaises(PayloadError):self.pool.status('person-a',job)

    def test_second_account_and_policy_change_cannot_reuse_job(self):
        job=self.ready()
        other=MediaController(replace(self.grant,account='person-b'),self.ledger,self.pool,FakeProvider(),clock=lambda:self.now)
        with self.assertRaises(TransferError):other.status(job)
        changed=MediaController(replace(self.grant,recipient='31600000002@s.whatsapp.net'),self.ledger,self.pool,FakeProvider(),clock=lambda:self.now)
        with self.assertRaises(TransferError):changed.execute(job)
        other_job=other.begin('request')['job']
        self.assertNotEqual(other_job,job)
        other.upload(other_job,0,self.data,self.grant.sha256);other.commit(other_job)
        self.assertEqual(other.execute(other_job)['state'],'succeeded')
        self.assertEqual(self.controller.status(job)['state'],'verified')

    def test_expiry_status_releases_payload_without_sending(self):
        job=self.ready();self.now=1100
        self.assertEqual(self.controller.execute(job)['state'],'expired')
        self.assertEqual(self.provider.calls,0)
        with self.assertRaises(PayloadError):self.pool.status('person-a',job)

    def test_simultaneous_execution_claims_once(self):
        job=self.ready();barrier=threading.Barrier(2)
        def preflight(grant):
            barrier.wait(timeout=2)
            return True
        self.provider.preflight=preflight
        with ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(lambda _:self.controller.execute(job),range(2)))
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.controller.status(job)['state'],'succeeded')

    def test_background_send_keeps_status_responsive_and_drains(self):
        job=self.ready();entered=threading.Event();release=threading.Event()
        original=self.provider.send
        def send(grant,read_chunk):
            entered.set()
            if not release.wait(2):raise RuntimeError('fake provider timeout')
            return original(grant,read_chunk)
        self.provider.send=send
        workers=MediaWorkers([self.controller],interval=0.01)
        try:
            workers.start();self.assertTrue(entered.wait(2))
            self.assertEqual(self.controller.status(job)['state'],'dispatching')
            self.assertEqual(self.controller.cancel(job)['state'],'dispatching')
            self.assertFalse(workers.stop(timeout=0))
            release.set();self.assertTrue(workers.stop(timeout=2))
            self.assertEqual(self.controller.status(job)['state'],'succeeded')
            self.assertEqual(self.provider.calls,1)
        finally:
            release.set();workers.stop(timeout=2)


if __name__ == '__main__':unittest.main()
