import hashlib
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient
from media_controller import MediaController,MediaGrant
from media_ledger import MediaLedger
from media_payload import PayloadPool
from media_workers import MediaWorkers


class Provider:
    def __init__(self):self.calls=0;self.uncertain=False
    def preflight(self,grant):return True
    def send(self,grant,read_chunk):
        self.calls+=1;self.bytes=read_chunk(0,1024)['data']
        if self.uncertain:raise RuntimeError('lost fake receipt')
        return 'fixture_receipt'


class WorkerMaintenanceTests(unittest.TestCase):
    def fixture(self,account):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);(root/'payload').mkdir()
        ledger=MediaLedger(root/'ledger',clock=lambda:1000);self.addCleanup(ledger.close)
        pool=PayloadPool(root/'payload',1000000,reserve=0,clock=lambda:1000);self.addCleanup(pool.close)
        data=b'harmless media fixture';provider=Provider()
        grant=MediaGrant(account,'fixture','31600000001@s.whatsapp.net','fixture.txt','text/plain','',len(data),hashlib.sha256(data).hexdigest(),900,1100)
        controller=MediaController(grant,ledger,pool,provider,clock=lambda:1000)
        job=controller.begin('request')['job'];controller.upload(job,0,data,grant.sha256);controller.commit(job)
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        listener=MaintenanceSocket(root/'ipc',gate,{'worker':{'token':'w'*32,'kinds':['provider']}});listener.start();self.addCleanup(listener.close)
        client=MaintenanceClient(root/'ipc','w'*32)
        workers=MediaWorkers([controller],maintenance={account:client},interval=.01)
        self.addCleanup(lambda:workers.stop(timeout=2))
        return controller,job,provider,gate,client,workers

    def test_both_accounts_dispatch_and_complete_only_after_provider(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                controller,job,provider,gate,client,workers=self.fixture(account)
                self.assertEqual(workers._execute(controller,job)['state'],'succeeded')
                self.assertEqual(provider.calls,1);self.assertEqual(provider.bytes,b'harmless media fixture')
                self.assertEqual(gate.status()['completed'],1);self.assertEqual(gate.status()['active'],0)

    def test_closed_gate_prevents_preflight_and_dispatch(self):
        controller,job,provider,gate,client,workers=self.fixture('person-a')
        gate.drain('maintenance')
        with patch.object(provider,'preflight',wraps=provider.preflight) as preflight:
            workers.start();self.assertTrue(workers.failed.wait(2));workers.stop(2)
            preflight.assert_not_called()
        self.assertEqual(provider.calls,0);self.assertEqual(controller.status(job)['state'],'verified')
        self.assertEqual(gate.status()['active'],0)

    def test_inflight_provider_blocks_drain_until_outcome_ack(self):
        controller,job,provider,gate,client,workers=self.fixture('person-a')
        entered=threading.Event();release=threading.Event();finished=threading.Event()
        original=provider.send;finish=client.finish
        def send(*args):
            entered.set()
            if not release.wait(2):raise RuntimeError('fixture timeout')
            return original(*args)
        def record(*args,**kwargs):finish(*args,**kwargs);finished.set()
        with patch.object(provider,'send',side_effect=send),patch.object(client,'finish',side_effect=record):
            try:
                workers.start();self.assertTrue(entered.wait(2));gate.drain('maintenance')
                with self.assertRaises(MaintenanceError):gate.hold('maintenance')
                self.assertEqual(gate.status()['active'],1)
                release.set();self.assertTrue(finished.wait(2));workers.stop(2)
                self.assertEqual(gate.hold('maintenance')['phase'],'held')
            finally:release.set();workers.stop(2)

    def test_unknown_send_retained_and_worker_does_not_retry(self):
        controller,job,provider,gate,client,workers=self.fixture('person-b');provider.uncertain=True
        workers.start();self.assertTrue(workers.failed.wait(2));workers.stop(2)
        self.assertEqual(provider.calls,1);self.assertEqual(controller.status(job)['state'],'unknown_outcome')
        self.assertEqual(gate.status()['unknown'],1)
        gate.drain('review')
        with self.assertRaises(MaintenanceError):gate.hold('review')

    def test_lost_admission_confirmation_prevents_provider(self):
        controller,job,provider,gate,client,workers=self.fixture('person-a');admit=client.admit
        def lost(*args):admit(*args);raise MaintenanceError('lost fixture confirmation')
        with patch.object(client,'admit',side_effect=lost):
            workers.start();self.assertTrue(workers.failed.wait(2));workers.stop(2)
        self.assertEqual(provider.calls,0);self.assertEqual(gate.status()['active'],1)
        self.assertEqual(controller.status(job)['state'],'verified')

    def test_lost_outcome_record_halts_without_repeating_send(self):
        controller,job,provider,gate,client,workers=self.fixture('person-a')
        with patch.object(client,'finish',side_effect=MaintenanceError('fixture outage')):
            workers.start();self.assertTrue(workers.failed.wait(2));workers.stop(2)
        self.assertEqual(provider.calls,1);self.assertEqual(controller.status(job)['state'],'succeeded')
        self.assertEqual(gate.status()['active'],1)

    def test_nonterminal_stop_keeps_ticket_for_review(self):
        controller,job,provider,gate,client,workers=self.fixture('person-b')
        workers.stopping.set()
        with self.assertRaises(RuntimeError):workers._execute(controller,job)
        self.assertEqual(provider.calls,0);self.assertEqual(controller.status(job)['state'],'verified')
        self.assertEqual(gate.status()['unknown'],1)

    def test_partial_or_foreign_account_bindings_rejected(self):
        controller,job,provider,gate,client,workers=self.fixture('person-a')
        for mapping in ({},{'person-b':client},{'person-a':object()}):
            with self.assertRaises(ValueError):MediaWorkers([controller],maintenance=mapping)
