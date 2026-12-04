from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'candidates'));sys.path.insert(0,str(ROOT/'scripts'))
from media_reconciliation_worker import ArchiveReconciliationAttempts
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient


class ArchiveMaintenanceTests(unittest.TestCase):
    def fixture(self,account='person-a'):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root=Path(tmp.name)
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        listener=MaintenanceSocket(root/'ipc',gate,{'archive':{'token':'r'*32,'kinds':['reconciliation']}})
        listener.start();self.addCleanup(listener.close)
        client=MaintenanceClient(root/'ipc','r'*32)
        config=SimpleNamespace(job='media_'+'a'*32,approval='read_approval',grant=SimpleNamespace(account=account,fingerprint=lambda:'a'*64),read_starts=1000,read_expires=1300)
        ledger=Mock();ledger.bound_status.return_value={'state':'unknown_outcome'}
        now=[1100]
        with patch('media_reconciliation_worker.load_archive_config',return_value=config):
            worker=ArchiveReconciliationAttempts(root,account,ledger,clock=lambda:now[0],maintenance=client)
        return gate,client,worker,ledger,now

    def test_both_accounts_record_complete_reconciliation_once(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                gate,client,worker,ledger,now=self.fixture(account)
                with patch('media_reconciliation_worker.ArchiveSendVerifier') as verifier:
                    worker.tick();now[0]+=5;worker.tick()
                    self.assertEqual(verifier.return_value.reconcile.call_count,1)
                self.assertEqual(gate.status()['completed'],1);self.assertEqual(gate.status()['active'],0)
                self.assertTrue(worker.done)

    def test_closed_gate_does_not_read_archive_or_retry(self):
        gate,client,worker,ledger,now=self.fixture();gate.drain('maintenance')
        with patch('media_reconciliation_worker.ArchiveSendVerifier') as verifier:
            worker.tick();now[0]+=10;worker.tick();verifier.assert_not_called()
        self.assertTrue(worker.done);self.assertEqual(gate.status()['active'],0)
        ledger.record_archive_send.assert_not_called()

    def test_ticket_spans_reconciliation_and_blocks_hold(self):
        gate,client,worker,ledger,now=self.fixture();entered=threading.Event();release=threading.Event()
        def read(*_):
            entered.set()
            if not release.wait(2):raise RuntimeError('fixture wait')
        with patch('media_reconciliation_worker.ArchiveSendVerifier') as verifier:
            verifier.return_value.reconcile.side_effect=read
            thread=threading.Thread(target=worker.tick);thread.start()
            try:
                self.assertTrue(entered.wait(2));gate.drain('maintenance')
                with self.assertRaises(MaintenanceError):gate.hold('maintenance')
            finally:release.set();thread.join(2)
        self.assertFalse(thread.is_alive());self.assertEqual(gate.hold('maintenance')['phase'],'held')

    def test_uncertain_read_stays_unknown_and_does_not_retry(self):
        gate,client,worker,ledger,now=self.fixture('person-b')
        with patch('media_reconciliation_worker.ArchiveSendVerifier') as verifier:
            verifier.return_value.reconcile.side_effect=OSError('private fixture error')
            worker.tick();now[0]+=10;worker.tick()
            self.assertEqual(verifier.return_value.reconcile.call_count,1)
        self.assertEqual(gate.status()['unknown'],1);self.assertTrue(worker.done)

    def test_missing_admission_or_finish_confirmation_retains_ticket(self):
        for operation in ('admit','finish'):
            with self.subTest(operation=operation):
                gate,client,worker,ledger,now=self.fixture()
                original=client.admit
                def lost(*args,**kwargs):
                    if operation=='admit':original(*args,**kwargs)
                    raise MaintenanceError('fixture loss')
                with patch.object(client,operation,side_effect=lost),patch('media_reconciliation_worker.ArchiveSendVerifier') as verifier:
                    worker.tick();now[0]+=5;worker.tick()
                    self.assertEqual(verifier.return_value.reconcile.call_count,int(operation=='finish'))
                self.assertEqual(gate.status()['active'],1);self.assertTrue(worker.done)

    def test_inflight_finished_and_expired_jobs_do_not_admit(self):
        for state in ('dispatching','receiving','verified','succeeded'):
            gate,client,worker,ledger,now=self.fixture();ledger.bound_status.return_value={'state':state}
            with patch.object(client,'admit',wraps=client.admit) as admit,patch('media_reconciliation_worker.ArchiveSendVerifier') as verifier:
                worker.tick();admit.assert_not_called();verifier.assert_not_called()
            self.assertEqual(gate.status()['active'],0)
        gate,client,worker,ledger,now=self.fixture();now[0]=1300
        with patch.object(client,'admit',wraps=client.admit) as admit:
            worker.tick();admit.assert_not_called()
