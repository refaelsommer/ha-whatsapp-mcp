import hashlib
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT/'scripts')); sys.path.insert(0, str(ROOT/'candidates'))
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient
from media_admission import MediaAdmissionPolicy
from media_controller import MediaGrant
from media_service import MediaService
from media_ledger import TransferError
from test_upload_maintenance import Provider


class ServiceMaintenanceTests(unittest.TestCase):
    def fixture(self, account, protocol):
        temp=tempfile.TemporaryDirectory(prefix='maint-svc-', dir='/tmp');self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        ipc=MaintenanceSocket(root/'maintenance',gate,{
            'upload':{'token':'u'*32,'kinds':['upload']},
            'provider':{'token':'p'*32,'kinds':['provider']}})
        ipc.start();self.addCleanup(ipc.close)
        clients={name:MaintenanceClient(root/'maintenance',name[0]*32) for name in ('upload','provider')}
        now=int(time.time());data=b'synthetic upload'
        sha=hashlib.sha256(data).hexdigest();recipient='31600000001@s.whatsapp.net'
        scope=(MediaGrant(account,'fixture',recipient,'fixture.txt','text/plain','',len(data),sha,now-1,now+300)
               if protocol=='v1' else MediaAdmissionPolicy(account,'fixture',(recipient,),now-1,now+300,1000,2,120))
        provider=Provider()
        constructor='LocalWhatsAppProvider' if protocol=='v1' else 'AdmissionWhatsAppProvider'
        with patch('media_service.'+constructor,return_value=provider):
            service=MediaService(root,scope,10000,reserve=0,protocol=protocol,maintenance=clients)
        self.addCleanup(lambda:service.close(timeout=2))
        declaration=('request' if protocol=='v1' else dict(request_key='request',recipient=recipient,
                     filename='fixture.txt',mime_type='text/plain',caption='',size=len(data),sha256=sha))
        return service,gate,provider,declaration,data,sha

    def wait_for(self,predicate):
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            if predicate():return
            time.sleep(.01)
        self.fail('condition did not complete')

    def test_accounts_and_protocols_use_two_distinct_lifetimes(self):
        for account in ('person-a','person-b'):
            for protocol in ('v1','v2'):
                with self.subTest(account=account,protocol=protocol):
                    service,gate,provider,declaration,data,sha=self.fixture(account,protocol)
                    job=service.controller.begin(declaration)['job']
                    self.assertEqual(service.controller.begin(declaration)['job'],job)
                    self.assertEqual(gate.status()['active'],1)
                    service.controller.upload(job,0,data,sha);service.controller.commit(job)
                    service.start()
                    self.wait_for(lambda:gate.status()['completed']==2)
                    self.assertEqual(provider.calls,1);self.assertEqual(provider.bytes,data)
                    self.assertEqual(gate.status()['active'],0)
                    self.assertTrue(service.close(2));self.assertTrue(service.close(2))

    def test_idle_expiry_is_settled_by_existing_worker_loop(self):
        for protocol in ('v1','v2'):
            with self.subTest(protocol=protocol):
                service,gate,provider,declaration,data,sha=self.fixture('person-a',protocol)
                job=service.controller.begin(declaration)['job']
                service.ledger.clock=lambda:time.time()+1000
                service.start()
                self.wait_for(lambda:gate.status()['completed']==1)
                self.assertFalse(service.payloads.jobs);self.assertEqual(provider.calls,0)
                self.assertTrue(service.close(2))

    def test_shutdown_cancels_receiving_and_verified_staging(self):
        for protocol in ('v1','v2'):
            for ready in (False,True):
                with self.subTest(protocol=protocol,ready=ready):
                    service,gate,provider,declaration,data,sha=self.fixture('person-b',protocol)
                    job=service.controller.begin(declaration)['job']
                    if ready:service.controller.upload(job,0,data,sha);service.controller.commit(job)
                    self.assertTrue(service.close(2))
                    self.assertEqual(gate.status()['completed'],1);self.assertEqual(gate.status()['active'],0)
                    self.assertFalse(service.payloads.jobs);self.assertEqual(provider.calls,0)
                    with self.assertRaises(Exception):service.controller.begin(declaration)

    def test_partial_or_shared_participants_rejected(self):
        now=int(time.time())
        grant=MediaGrant('person-a','fixture','31600000001@s.whatsapp.net','f.txt','text/plain','',0,hashlib.sha256(b'').hexdigest(),now-1,now+10)
        class Participant:
            def admit(self,*args):pass
            def finish(self,*args):pass
        p=Participant()
        for mapping in ({},{'upload':p},{'upload':p,'provider':p},{'upload':p,'provider':object()}):
            with self.assertRaises(TransferError):MediaService('/not-used',grant,100,maintenance=mapping)

    def test_undrained_send_keeps_both_tickets_active(self):
        import threading
        for protocol in ('v1','v2'):
            with self.subTest(protocol=protocol):
                service,gate,provider,declaration,data,sha=self.fixture('person-a',protocol)
                job=service.controller.begin(declaration)['job']
                service.controller.upload(job,0,data,sha);service.controller.commit(job)
                entered,release=threading.Event(),threading.Event()
                original=provider.send
                def send(*args):
                    entered.set()
                    if not release.wait(3):raise RuntimeError('fixture timeout')
                    return original(*args)
                with patch.object(provider,'send',side_effect=send):
                    try:
                        service.start();self.assertTrue(entered.wait(2))
                        self.assertFalse(service.close(0))
                        self.assertEqual(gate.status()['active'],2)
                        self.assertTrue(service.payloads.jobs)
                    finally:release.set()
                    self.assertTrue(service.close(2))
                    self.assertEqual(gate.status()['completed'],2)
                    self.assertFalse(service.payloads.jobs)

    def test_v2_multiple_staged_jobs_keep_independent_tickets(self):
        service,gate,provider,declaration,data,sha=self.fixture('person-b','v2')
        first=service.controller.begin(declaration)['job']
        second=service.controller.begin(dict(declaration,request_key='second',filename='second.txt'))['job']
        self.assertNotEqual(first,second)
        self.assertEqual(service.controller.begin(declaration)['job'],first)
        self.assertEqual(gate.status()['active'],2)
        service.controller.cancel(first)
        self.assertEqual(gate.status()['active'],1)
        self.assertTrue(service.close(2))
        self.assertEqual(gate.status()['completed'],2)
        self.assertEqual(provider.calls,0)
