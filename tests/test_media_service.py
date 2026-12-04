import hashlib
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_controller import MediaGrant
from media_admission import MediaAdmissionPolicy
from media_ledger import MediaLedger, TransferError
from media_service import MediaService


class MediaServiceTests(unittest.TestCase):
    def test_scope_cannot_implicitly_upgrade_or_downgrade_protocol(self):
        grant = MediaGrant('person-a', 'fixture', '31600000001@s.whatsapp.net', 'fixture.bin',
                           'application/octet-stream', '', 1, hashlib.sha256(b'x').hexdigest(), 1000, 1100)
        policy = MediaAdmissionPolicy('person-a', 'approved', (grant.recipient,), 1000, 2000, 1000, 2, 300)
        for scope, protocol in ((grant, 'v2'), (policy, 'v1'), (policy, 'v3')):
            with self.subTest(protocol=protocol):
                with self.assertRaises(TransferError):
                    MediaService('/nonexistent-fixture', scope, 1000, reserve=0, protocol=protocol)

    def test_undrained_shutdown_preserves_active_state_then_releases_payload(self):
        import time
        with tempfile.TemporaryDirectory(prefix='mservice-') as directory:
            root=Path(directory);os.chmod(root,0o700)
            provider_socket=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            provider_socket.bind(str(root/'provider.sock'));os.chmod(root/'provider.sock',0o600)
            self.addCleanup(provider_socket.close)
            data=b'fixture';now=int(time.time())
            grant=MediaGrant('person-a','fixture','31600000001@s.whatsapp.net','fixture.bin',
                             'application/octet-stream','',len(data),hashlib.sha256(data).hexdigest(),now-1,now+300)
            service=MediaService(root,grant,1000,reserve=0)
            entered=threading.Event();release=threading.Event()
            class BlockingProvider:
                def preflight(self,grant):return True
                def send(self,grant,read_chunk):
                    entered.set()
                    if not release.wait(3):raise RuntimeError('fixture timeout')
                    if read_chunk(0,len(data))['data']!=data:raise RuntimeError('fixture mismatch')
                    return 'receipt'
            service.controller.provider=BlockingProvider()
            job=service.controller.begin('request')['job']
            service.controller.upload(job,0,data,grant.sha256);service.controller.commit(job)
            try:
                service.start();self.assertTrue(entered.wait(2))
                self.assertFalse(service.close(timeout=0))
                self.assertFalse(service.healthy)
                self.assertFalse((root/'rpc.sock').exists())
                self.assertEqual(service.ledger.status('person-a',job)['state'],'dispatching')
                self.assertTrue(service.payloads.status('person-a',job)['ready'])
                release.set();self.assertTrue(service.close(timeout=2))
                self.assertTrue(service.close())
                self.assertFalse(service.payloads.jobs)
                with self.assertRaises(Exception):service.start()
                ledger=MediaLedger(root/'ledger')
                try:self.assertEqual(ledger.status('person-a',job)['state'],'succeeded')
                finally:ledger.close()
            finally:
                release.set();service.close(timeout=3)
