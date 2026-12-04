from dataclasses import replace
import hashlib
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_admission import MediaAdmissionPolicy
from media_ledger import MediaLedger, TransferError
from media_manager import MediaManager
from media_payload import PayloadPool, PayloadError
from media_workers import MediaWorkers


class Provider:
    def __init__(self):
        self.calls = []
        self.fail = False

    def preflight(self, grant):
        return True

    def send(self, grant, read):
        self.calls.append((grant.account, read(0, 262144)['data']))
        if self.fail:
            raise RuntimeError('lost response')
        return 'receipt_' + str(len(self.calls))


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'payload').mkdir()
        self.now = 1100
        self.ledger = MediaLedger(self.root / 'ledger', clock=lambda: self.now)
        self.pool = PayloadPool(self.root / 'payload', 1000, reserve=0, clock=lambda: self.now)
        self.provider = Provider()
        self.policy = MediaAdmissionPolicy('person-a', 'approved', ('31600000001@s.whatsapp.net',),
                                           1000, 5000, 1000, 2, 300)
        self.a = self.manager(self.policy)
        self.b = self.manager(replace(self.policy, account='person-b'))
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.ledger.close())
        self.addCleanup(self.pool.close)

    def manager(self, policy):
        return MediaManager(policy, self.ledger, self.pool, self.provider, clock=lambda: self.now)

    def declaration(self, key, data=b'fixture'):
        return dict(request_key=key, recipient=self.policy.recipients[0], filename=key+'.txt',
                    mime_type='text/plain', caption='fixture', size=len(data),
                    sha256=hashlib.sha256(data).hexdigest())

    def ready(self, manager, key, data=b'fixture'):
        declaration = self.declaration(key, data)
        job = manager.begin(declaration)['job']
        manager.upload(job, 0, data, declaration['sha256'])
        manager.commit(job)
        return job

    def test_multiple_jobs_retry_cleanup_and_account_isolation(self):
        for manager in (self.a, self.b):
            jobs = [self.ready(manager, 'first'), self.ready(manager, 'second')]
            self.assertEqual(manager.begin(self.declaration('first'))['job'], jobs[0])
            with self.assertRaises(TransferError): manager.begin(self.declaration('third'))
            other = self.b if manager is self.a else self.a
            with self.assertRaises(TransferError): other.status(jobs[0])
            for job in jobs:
                self.assertEqual(manager.execute(job)['state'], 'succeeded')
                self.assertEqual(manager.execute(job)['state'], 'succeeded')
                with self.assertRaises(PayloadError): self.pool.status(manager.account, job)
            self.assertFalse(manager.controllers)
        self.assertEqual(len(self.provider.calls), 4)

    def test_extended_admission_fixed_deadline_and_cleanup_both_accounts(self):
        for account in ('person-a', 'person-b'):
            self.now = 1100
            policy = replace(self.policy, account=account, expires=100000, job_seconds=86400)
            manager = self.manager(policy)
            declaration = self.declaration('extended')
            first = manager.begin(declaration)
            self.assertEqual(first['expires'], 87500)
            self.now = 5000  # Beyond the old one-hour job ceiling.
            self.assertEqual(manager.begin(declaration), first)
            manager.upload(first['job'], 0, b'fixture', declaration['sha256'])
            manager.commit(first['job'])
            self.assertEqual(manager.execute(first['job'])['state'], 'succeeded')
            with self.assertRaises(PayloadError): self.pool.status(account, first['job'])
            final = manager.begin(self.declaration('expires'))
            self.now = final['expires']
            self.assertEqual(manager.status(final['job'])['state'], 'expired')
            with self.assertRaises(PayloadError): self.pool.status(account, final['job'])
            with self.assertRaises(TransferError): manager.begin(self.declaration('expires'))
        self.assertEqual(len(self.provider.calls), 2)

    def test_extended_restart_cannot_reconstruct_payload_or_extend_deadline(self):
        policy = replace(self.policy, expires=100000, job_seconds=86400)
        manager = self.manager(policy)
        declaration = self.declaration('restart_extended')
        first = manager.begin(declaration)
        self.now = 5000
        self.pool.close()
        self.ledger.close()
        self.ledger = MediaLedger(self.root / 'ledger', clock=lambda: self.now)
        manager = self.manager(policy)
        retry = manager.begin(declaration)
        self.assertEqual(retry['job'], first['job'])
        self.assertEqual(retry['expires'], first['expires'])
        self.assertEqual(retry['state'], 'interrupted')
        self.assertEqual(manager.execute(first['job'])['state'], 'interrupted')
        self.assertFalse(self.provider.calls)

    def test_bound_provider_receipt_checks_committed_identity_before_send(self):
        self.provider.requires_dispatch_identity = True
        for manager, receipt_matches in ((self.a, True), (self.b, False)):
            job = self.ready(manager, 'bound')
            grant = manager.controllers[job].grant
            def send(actual_grant, read, *, expected=grant, job=job, matches=receipt_matches):
                self.assertEqual(actual_grant, expected)
                self.assertEqual(self.ledger.status(expected.account, job)['state'], 'dispatching')
                identity = self.ledger.dispatch_identity(expected.account, job, expected.fingerprint())
                self.assertRegex(identity, r'^3EB0[A-F0-9]{18}$')
                self.provider.calls.append(read(0, 262144)['data'])
                return identity if matches else 'wrong_receipt'
            self.provider.send = send
            result = manager.execute(job)
            self.assertEqual(result['state'], 'succeeded' if receipt_matches else 'unknown_outcome')
            if not receipt_matches:
                self.assertIsNone(result['receipt'])
            self.assertEqual(manager.execute(job), result)
            with self.assertRaises(PayloadError): self.pool.status(manager.account, job)
        self.assertEqual(len(self.provider.calls), 2)

    def test_shared_quota_failure_cancels_only_new_job(self):
        job = self.a.begin(self.declaration('large', b'a'*700))['job']
        with self.assertRaises(TransferError): self.b.begin(self.declaration('large', b'b'*700))
        self.assertEqual(self.b.begin(self.declaration('large', b'b'*700))['state'], 'cancelled')
        self.assertEqual(self.a.status(job)['state'], 'receiving')
        self.a.cancel(job)
        self.assertEqual(self.b.begin(self.declaration('replacement', b'b'*700))['state'], 'receiving')

    def test_hash_failure_and_expiry_remove_private_controllers(self):
        declaration = self.declaration('bad')
        job = self.a.begin(declaration)['job']
        corrupt = b'x'*declaration['size']
        self.a.upload(job, 0, corrupt, hashlib.sha256(corrupt).hexdigest())
        with self.assertRaises(TransferError): self.a.commit(job)
        self.assertNotIn(job, self.a.controllers)
        job = self.ready(self.a, 'expires')
        self.now += 300
        self.assertEqual(self.a.pending(), [])
        self.assertFalse(self.a.controllers)
        self.assertEqual(self.a.status(job)['state'], 'expired')
        self.assertFalse(self.provider.calls)

    def test_restart_never_reconstructs_or_replays_payload(self):
        ready = self.ready(self.a, 'ready')
        claimed = self.ready(self.b, 'claimed')
        controller = self.b.controllers[claimed]
        self.assertTrue(self.ledger.claim('person-b', claimed, controller.fingerprint))
        self.pool.close()
        self.ledger.close()
        self.ledger = MediaLedger(self.root / 'ledger', clock=lambda: self.now)
        for policy, job, key, state in ((self.policy, ready, 'ready', 'interrupted'),
                                      (self.b.policy, claimed, 'claimed', 'unknown_outcome')):
            manager = self.manager(policy)
            self.assertEqual(manager.begin(self.declaration(key))['job'], job)
            self.assertEqual(manager.execute(job)['state'], state)
            self.assertFalse(manager.pending())
        self.assertFalse(self.provider.calls)

    def test_unknown_response_and_changed_policy_do_not_replay(self):
        job = self.ready(self.a, 'uncertain')
        self.provider.fail = True
        self.assertEqual(self.a.execute(job)['state'], 'unknown_outcome')
        self.assertEqual(self.a.begin(self.declaration('uncertain'))['job'], job)
        self.a.execute(job)
        self.assertEqual(len(self.provider.calls), 1)
        with self.assertRaises(TransferError):
            self.manager(replace(self.policy, max_file_bytes=900)).status(job)

    def test_unknown_file_blocks_new_keys_and_already_queued_replacements(self):
        original = self.ready(self.a, 'original')
        queued = self.ready(self.a, 'queued')
        self.provider.fail = True
        self.assertEqual(self.a.execute(original)['state'], 'unknown_outcome')
        self.assertEqual(self.a.execute(queued)['state'], 'cancelled')
        self.assertEqual(len(self.provider.calls), 1)
        with self.assertRaises(PayloadError): self.pool.status('person-a', queued)
        declaration = self.declaration('replacement')
        declaration.update(filename='renamed.txt', caption='changed caption')
        with self.assertRaises(TransferError): self.a.begin(declaration)
        with self.assertRaises(TransferError):
            self.manager(replace(self.policy, approval='renewed')).begin(declaration)
        # A different file or account is a distinct delivery intent.
        self.assertEqual(self.a.begin(self.declaration('different', b'different'))['state'], 'receiving')
        self.assertEqual(self.b.begin(declaration)['state'], 'receiving')

    def test_uncertain_intent_guard_survives_restart_and_compaction(self):
        job = self.ready(self.a, 'original')
        self.provider.fail = True
        self.a.execute(job)
        self.ledger.compact()
        self.ledger.close()
        self.ledger = MediaLedger(self.root/'ledger', clock=lambda:self.now)
        manager = self.manager(self.policy)
        self.assertEqual(manager.begin(self.declaration('original'))['job'], job)
        with self.assertRaises(TransferError): manager.begin(self.declaration('replacement'))

    def test_inflight_same_file_waits_and_legacy_unknown_fails_closed(self):
        first = self.ready(self.a, 'first')
        second = self.ready(self.a, 'second')
        controller = self.a.controllers[first]
        self.assertTrue(self.ledger.claim('person-a', first, controller.fingerprint))
        self.assertEqual(self.a.execute(second)['state'], 'verified')
        self.assertFalse(self.provider.calls)
        self.ledger.finish('person-a', first)
        self.assertEqual(self.a.execute(second)['state'], 'cancelled')
        # Simulate an older ledger whose uncertain job predates intent binding.
        with self.ledger.db:
            self.ledger.db.execute('DELETE FROM media_intents WHERE job=?', (first,))
        with self.assertRaises(TransferError): self.a.begin(self.declaration('other', b'other file'))
        self.assertEqual(self.b.begin(self.declaration('other', b'other file'))['state'], 'receiving')

    def test_workers_status_stays_responsive_during_provider_io(self):
        job = self.ready(self.a, 'blocked')
        entered, release = threading.Event(), threading.Event()
        original = self.provider.send
        def send(grant, read):
            entered.set()
            if not release.wait(3): raise RuntimeError('timeout')
            return original(grant, read)
        self.provider.send = send
        workers = MediaWorkers([self.a, self.b], interval=0.01)
        try:
            workers.start()
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.a.status(job)['state'], 'dispatching')
            self.assertEqual(self.a.begin(self.declaration('parallel'))['state'], 'receiving')
            self.assertFalse(workers.stop(timeout=0))
            release.set()
            self.assertTrue(workers.stop(timeout=2))
            self.assertEqual(self.a.status(job)['state'], 'succeeded')
        finally:
            release.set()
            workers.stop(timeout=3)


if __name__ == '__main__':
    unittest.main()
