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
from media_upload_maintenance import MaintainedUploads


class Provider:
    def __init__(self):self.calls=0;self.uncertain=False
    def preflight(self,grant):return True
    def send(self,grant,read_chunk):
        self.calls+=1;self.bytes=read_chunk(0,1024)['data']
        if self.uncertain:raise RuntimeError('lost fake receipt')
        return 'fixture_receipt'


class UploadMaintenanceTests(unittest.TestCase):
    def fixture(self,account):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name);(root/'payload').mkdir()
        ledger=MediaLedger(root/'ledger',clock=lambda:1000);self.addCleanup(ledger.close)
        pool=PayloadPool(root/'payload',1000000,reserve=0,clock=lambda:1000);self.addCleanup(pool.close)
        data=b'harmless media fixture';provider=Provider()
        grant=MediaGrant(account,'fixture','31600000001@s.whatsapp.net','fixture.txt','text/plain','',len(data),hashlib.sha256(data).hexdigest(),900,1100)
        controller=MediaController(grant,ledger,pool,provider,clock=lambda:1000)
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        listener=MaintenanceSocket(root/'ipc',gate,{'worker':{'token':'w'*32,'kinds':['upload']}});listener.start();self.addCleanup(listener.close)
        client=MaintenanceClient(root/'ipc','w'*32)
        uploads=MaintainedUploads(controller,client)
        return uploads,provider,gate,client,pool,data

    def test_receiving_and_verified_lifetimes_both_accounts(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                uploads,provider,gate,client,pool,data=self.fixture(account)
                job=uploads.begin('request')['job']
                self.assertEqual(uploads.begin('request')['job'],job)
                self.assertEqual(gate.status()['active'],1)
                uploads.upload(job,0,data,uploads.grant.sha256);uploads.commit(job)
                gate.drain('upgrade')
                with self.assertRaises(MaintenanceError):gate.hold('upgrade')
                self.assertEqual(uploads.execute(job)['state'],'succeeded')
                self.assertEqual(uploads.commit(job)['state'],'succeeded')
                self.assertEqual(uploads.execute(job)['state'],'succeeded')
                self.assertEqual(provider.calls,1);self.assertEqual(gate.status()['completed'],1)
                self.assertEqual(gate.hold('upgrade')['phase'],'held')
                self.assertFalse(pool.jobs)

    def test_lost_admission_never_allocates_or_retries(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-a')
        admit=client.admit
        def lost(*args):admit(*args);raise RuntimeError('lost reply')
        with patch.object(client,'admit',side_effect=lost) as call:
            with self.assertRaises(Exception):uploads.begin('request')
            self.assertEqual(uploads.begin('request')['state'],'cancelled')
            self.assertEqual(call.call_count,1)
        self.assertFalse(pool.jobs);self.assertEqual(provider.calls,0)
        self.assertEqual(gate.status()['active'],1)

    def test_closed_admission_prevents_allocation(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-b')
        gate.drain('upgrade')
        with self.assertRaises(Exception):uploads.begin('request')
        self.assertFalse(pool.jobs);self.assertEqual(gate.status()['active'],0)

    def test_cancel_and_expiry_cleanup(self):
        for mode in ('cancel','expire'):
            with self.subTest(mode=mode):
                uploads,provider,gate,client,pool,data=self.fixture('person-a')
                job=uploads.begin('request')['job']
                if mode=='cancel':uploads.cancel(job)
                else:
                    uploads.ledger.clock=lambda:1200
                    uploads.settle()
                self.assertFalse(pool.jobs);self.assertEqual(gate.status()['completed'],1)

    def test_lost_finish_is_not_retried(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-a')
        job=uploads.begin('request')['job']
        with patch.object(client,'finish',side_effect=RuntimeError('lost')) as finish:
            uploads.cancel(job);uploads.cancel(job);uploads.settle()
            self.assertEqual(finish.call_count,1)
        self.assertFalse(pool.jobs);self.assertEqual(gate.status()['active'],1)

    def test_unknown_provider_stays_unknown(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-b')
        job=uploads.begin('request')['job'];uploads.upload(job,0,data,uploads.grant.sha256);uploads.commit(job)
        provider.uncertain=True
        self.assertEqual(uploads.execute(job)['state'],'unknown_outcome')
        self.assertEqual(gate.status()['unknown'],1);self.assertFalse(pool.jobs)

    def test_inflight_send_not_finished_by_status(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-a')
        job=uploads.begin('request')['job'];uploads.upload(job,0,data,uploads.grant.sha256);uploads.commit(job)
        entered,release=threading.Event(),threading.Event()
        original=provider.send
        def send(*args):
            entered.set()
            if not release.wait(2):raise RuntimeError('timeout')
            return original(*args)
        with patch.object(provider,'send',side_effect=send):
            thread=threading.Thread(target=uploads.execute,args=(job,));thread.start()
            try:
                self.assertTrue(entered.wait(2));uploads.status(job);uploads.cancel(job);uploads.settle()
                self.assertEqual(gate.status()['active'],1)
            finally:release.set();thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertEqual(gate.status()['completed'],1)

    def test_cleanup_error_keeps_unknown(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-b')
        job=uploads.begin('request')['job']
        with patch.object(pool,'release',side_effect=OSError('fixture close failure')):
            with self.assertRaises(OSError):uploads.cancel(job)
        self.assertEqual(gate.status()['unknown'],1)

    def test_missing_ticket_cannot_dispatch_existing_job(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-a')
        raw=uploads.controller
        job=raw.begin('request')['job'];raw.upload(job,0,data,raw.grant.sha256);raw.commit(job)
        with self.assertRaises(Exception):uploads.execute(job)
        with self.assertRaises(Exception):uploads.begin('request')
        self.assertEqual(provider.calls,0);self.assertEqual(gate.status()['active'],0)

    def test_cleanup_error_cannot_be_hidden_by_later_empty_release(self):
        uploads,provider,gate,client,pool,data=self.fixture('person-b')
        job=uploads.begin('request')['job'];original=pool.release
        calls=[]
        def release(*args):
            calls.append(1)
            if len(calls)==1:
                original(*args)
                raise OSError('cleanup confirmation lost')
            return original(*args)
        with patch.object(pool,'release',side_effect=release):
            with self.assertRaises(OSError):uploads.cancel(job)
        self.assertEqual(gate.status()['unknown'],1)
