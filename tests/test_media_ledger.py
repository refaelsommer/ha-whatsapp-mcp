from pathlib import Path
import sys
import subprocess
import json
import os
import stat
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_ledger import MediaLedger, TransferError


class MediaLedgerTests(unittest.TestCase):
    def test_existing_unsafe_files_are_rejected_without_permission_repair(self):
        for name in ('owner.lock','media.sqlite3','media.sqlite3-journal','media.sqlite3-wal','media.sqlite3-shm'):
            for defect in ('public','hardlink','symlink','fifo'):
                with self.subTest(name=name,defect=defect),tempfile.TemporaryDirectory() as directory:
                    root=Path(directory);path=root/name;outside=root/'fixture'
                    if defect=='fifo':os.mkfifo(path,0o600)
                    elif defect=='symlink':
                        outside.write_bytes(b'unchanged');outside.chmod(0o600);path.symlink_to(outside)
                    else:
                        path.write_bytes(b'unchanged');path.chmod(0o644 if defect=='public' else 0o600)
                        if defect=='hardlink':os.link(path,outside)
                    before=path.lstat()
                    with patch('media_ledger.sqlite3.connect') as connect:
                        with self.assertRaises(TransferError):MediaLedger(root)
                        connect.assert_not_called()
                    after=path.lstat()
                    self.assertEqual((before.st_ino,before.st_mode,before.st_nlink),
                                     (after.st_ino,after.st_mode,after.st_nlink))
                    if defect!='fifo':self.assertEqual(path.read_bytes(),b'unchanged')

    def test_unsafe_directory_is_not_silently_repaired(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);root.chmod(0o755)
            with self.assertRaises(TransferError):MediaLedger(root)
            self.assertEqual(stat.S_IMODE(root.stat().st_mode),0o755)
            self.assertEqual(list(root.iterdir()),[])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = 1000
        self.ledger = MediaLedger(self.temp.name, clock=lambda: self.now)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: self.ledger.close())

    def begin(self, key='request'):
        return self.ledger.begin('a', key, 'a'*64, 31, 'b'*64, 1100)

    def verify(self, job): self.ledger.verified('a', job, 31, 'b'*64)

    def test_retirement_preserves_retry_receipt_and_hard_capacity(self):
        self.ledger.capacity = 1
        self.ledger.retained_capacity = 2
        job = self.begin()['job']
        self.verify(job)
        self.ledger.claim('a', job, 'a'*64)
        self.ledger.finish('a', job, 'receipt')
        def fresh(key):
            return self.ledger.begin('b', key, 'c'*64, 31, 'b'*64, self.now + 100)
        self.now = 1100 + 30 * 86400 - 1
        with self.assertRaises(TransferError): fresh('new')
        self.now += 1
        second = fresh('new')
        self.assertEqual(self.begin()['receipt'], 'receipt')
        self.ledger.cancel('b', second['job'])
        self.now += 31 * 86400
        with self.assertRaisesRegex(TransferError, 'retained capacity'): fresh('third')
        self.ledger.compact()
        self.ledger.close()
        self.ledger = MediaLedger(self.temp.name, clock=lambda:self.now,
                                  capacity=1, retained_capacity=2)
        self.assertEqual(self.begin()['job'], job)
        self.assertEqual(self.begin()['receipt'], 'receipt')
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM transfers').fetchone()[0], 2)
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM retired_transfers').fetchone()[0], 1)
        with self.assertRaises(TransferError):
            self.ledger.begin('a', 'replacement', 'a'*64, 31, 'b'*64,
                              self.now + 100, single_use=True)

    def test_uncertain_outcomes_never_retire(self):
        self.ledger.capacity = 1
        job = self.begin()['job']
        self.verify(job)
        self.ledger.claim('a', job, 'a'*64)
        self.ledger.finish('a', job)
        self.now += 100 * 86400
        with self.assertRaisesRegex(TransferError, 'capacity'):
            self.ledger.begin('b', 'new', 'c'*64, 31, 'b'*64, self.now + 100)
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM retired_transfers').fetchone()[0], 0)
        self.assertEqual(self.begin()['state'], 'unknown_outcome')

    def test_retirement_transaction_and_terminal_state_eligibility(self):
        jobs = {}
        for key in ('cancelled', 'expired', 'interrupted', 'dispatching'):
            jobs[key] = self.begin(key)['job']
        self.ledger.cancel('a', jobs['cancelled'])
        # Restart converts pending jobs to interrupted, never retryable sends.
        self.ledger.close()
        self.ledger = MediaLedger(self.temp.name, clock=lambda:self.now)
        jobs['expired'] = self.begin('expire_after_restart')['job']
        jobs['dispatching'] = self.begin('dispatch_after_restart')['job']
        self.verify(jobs['dispatching'])
        self.ledger.claim('a', jobs['dispatching'], 'a'*64)
        self.now = 1100 + 30 * 86400
        self.ledger.capacity = 1
        with self.assertRaises(TransferError):
            self.ledger.begin('b', 'new', 'c'*64, 31, 'b'*64, self.now + 100)
        # A denied admission rolls back its accounting changes.
        self.assertEqual(self.ledger.db.execute('SELECT count(*) FROM retired_transfers').fetchone()[0], 0)
        self.ledger.capacity = 2
        self.ledger.begin('b', 'new', 'c'*64, 31, 'b'*64, self.now + 100)
        retired = {row['job'] for row in self.ledger.db.execute('SELECT job FROM retired_transfers')}
        for key in ('cancelled', 'expired', 'interrupted'):
            self.assertIn(jobs[key], retired)
        self.assertNotIn(jobs['dispatching'], retired)
        self.assertEqual(self.ledger.status('a', jobs['dispatching'])['state'], 'dispatching')

    def test_compaction_preserves_outcomes_and_retry_keys(self):
        jobs = {}
        for key in ('success', 'unknown', 'cancelled', 'expired'):
            job = self.begin(key)['job']; jobs[key] = job
            if key in ('success', 'unknown'):
                self.verify(job)
                self.assertTrue(self.ledger.claim('a', job, 'a'*64))
                self.ledger.finish('a', job, 'receipt' if key == 'success' else None)
            elif key == 'cancelled':
                self.ledger.cancel('a', job)
        self.now = 1100
        before = {key:self.ledger.status('a', job) for key, job in jobs.items()}
        report = self.ledger.compact()
        self.assertEqual(report['records_retained'], 4)
        self.assertNotIn('receipt', json.dumps(report))
        self.ledger.close()
        self.ledger = MediaLedger(self.temp.name, clock=lambda:self.now)
        for key, job in jobs.items():
            self.assertEqual(self.begin(key), before[key])
            self.assertFalse(self.ledger.claim('a', job, 'a'*64))

    def test_compaction_rejects_each_active_state(self):
        job = self.begin()['job']
        with self.assertRaises(TransferError): self.ledger.compact()
        self.verify(job)
        with self.assertRaises(TransferError): self.ledger.compact()
        self.assertTrue(self.ledger.claim('a', job, 'a'*64))
        with self.assertRaises(TransferError): self.ledger.compact()
        self.ledger.finish('a', job)
        self.assertEqual(self.ledger.compact()['records_retained'], 1)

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

    def test_abrupt_process_exit_preserves_dispatch_boundary_and_drops_payload(self):
        code = r"""
import hashlib,json,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from media_ledger import MediaLedger
from media_payload import PayloadPool
root=Path(sys.argv[2]);account=sys.argv[3];phase=sys.argv[4]
data=b'crash-fixture';digest=hashlib.sha256(data).hexdigest()
ledger=MediaLedger(root/'ledger',clock=lambda:1000)
payload=root/'payload';payload.mkdir()
pool=PayloadPool(payload,1024,reserve=0)
job=ledger.begin(account,'request','a'*64,len(data),digest,1100,single_use=True)['job']
pool.begin(account,job,len(data),digest,60)
pool.upload(account,job,0,data,digest)
if phase!='receiving':
 pool.commit(account,job);ledger.verified(account,job,len(data),digest)
if phase in ('dispatching','succeeded'):
 assert ledger.claim(account,job,'a'*64)
if phase=='succeeded':ledger.finish(account,job,'fixture_receipt')
print(json.dumps({'job':job,'sha':digest,'size':len(data)}),flush=True)
os._exit(0)
"""
        for account in ('person-a', 'person-b'):
            for phase in ('receiving', 'verified', 'dispatching', 'succeeded'):
                with self.subTest(account=account,phase=phase), tempfile.TemporaryDirectory() as directory:
                    result=subprocess.run([sys.executable,'-c',code,
                        str(Path(__file__).parents[1]/'candidates'),directory,account,phase],
                        check=True,capture_output=True,text=True,timeout=10)
                    record=json.loads(result.stdout)
                    self.assertEqual(list((Path(directory)/'payload').iterdir()),[])
                    ledger=MediaLedger(Path(directory)/'ledger',clock=lambda:1000)
                    try:
                        expected={'receiving':'interrupted','verified':'interrupted',
                                  'dispatching':'unknown_outcome','succeeded':'succeeded'}[phase]
                        status=ledger.status(account,record['job'])
                        self.assertEqual(status['state'],expected)
                        self.assertEqual(status['receipt'],'fixture_receipt' if phase=='succeeded' else None)
                        retry=ledger.begin(account,'request','a'*64,record['size'],record['sha'],1100,single_use=True)
                        self.assertEqual(retry['job'],record['job'])
                        self.assertEqual(retry['state'],expected)
                        self.assertFalse(ledger.claim(account,record['job'],'a'*64))
                        with self.assertRaises(TransferError):
                            ledger.begin(account,'new-key','a'*64,record['size'],record['sha'],1100,single_use=True)
                        with self.assertRaises(TransferError):ledger.status('other',record['job'])
                    finally:ledger.close()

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
