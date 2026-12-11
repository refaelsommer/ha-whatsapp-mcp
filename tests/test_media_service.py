from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / 'whatsapp_mcp'))
sys.path.insert(0, str(ROOT / 'candidates'))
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

    def test_worker_start_failure_can_close_and_reopen_service(self):
        with tempfile.TemporaryDirectory(prefix='media-reopen-', dir='/tmp') as directory:
            root = Path(directory)
            grant = MediaGrant('person-a', 'fixture', '31600000001@s.whatsapp.net', 'fixture.txt',
                               'text/plain', '', 1, hashlib.sha256(b'x').hexdigest(), 1000, 1100)
            with patch('media_service.LocalWhatsAppProvider', return_value=Mock()):
                service = MediaService(root, grant, 1000, reserve=0)
                with patch.object(threading.Thread, 'start', side_effect=RuntimeError('fixture')), self.assertRaises(TransferError):
                    service.start()
                self.assertTrue(service.closed)
                self.assertFalse((root / 'rpc.sock').exists())
                reopened = MediaService(root, grant, 1000, reserve=0)
                try:
                    reopened.start()
                    self.assertTrue(reopened.healthy)
                finally:
                    self.assertTrue(reopened.close())

    def test_close_during_drive_fetch_can_drain_the_original_transfer(self):
        from test_media_rpc import UnixHTTP
        data = b'fixture document'
        now = int(time.time())
        policy = MediaAdmissionPolicy('person-a', 'approved', ('31600000001@s.whatsapp.net',),
                                      now - 1, now + 300, 1000, 2, 120)
        args = dict(request_key='fixture', recipient=policy.recipients[0], filename='fixture.txt',
                    mime_type='text/plain', caption='', size=len(data), sha256=hashlib.sha256(data).hexdigest())
        entered, release = threading.Event(), threading.Event()
        def download():
            entered.set()
            if not release.wait(5):
                raise TimeoutError('fixture download stalled')
            return io.BytesIO(data)
        with tempfile.TemporaryDirectory(prefix='drive-close-', dir='/tmp') as directory:
            root = Path(directory)
            (root / 'drive.json').write_text('{"folder_id":"fixture"}')
            provider = Mock()
            with patch('media_service.AdmissionWhatsAppProvider', return_value=provider):
                service = MediaService(root, policy, 1000, reserve=0, protocol='v2')
            def rpc(tool, arguments):
                conn = UnixHTTP(root / 'rpc.sock')
                try:
                    conn.request('POST', '/v2/call', json.dumps(dict(tool=tool, arguments=arguments)),
                                 {'Content-Type': 'application/json'})
                    response = conn.getresponse()
                    result = json.loads(response.read())
                    self.assertEqual(response.status, 200, result)
                    return result['result']
                finally:
                    conn.close()
            with patch('media_drive.begin_upload', return_value=(None, 'file', 'session')), patch(
                    'media_drive.StagedFile') as staged:
                staged.return_value.size = len(data)
                staged.return_value.digest = args['sha256']
                staged.return_value.open.side_effect = download
                try:
                    service.start()
                    job = rpc('drive_begin', args)['job']
                    rpc('drive_commit', {'job': job})
                    self.assertTrue(entered.wait(2))
                    self.assertFalse(service.close(timeout=0))
                    self.assertFalse((root / 'rpc.sock').exists())
                    self.assertEqual(service.ledger.status(policy.account, job)['state'], 'receiving')
                    release.set()
                    self.assertTrue(service.close(timeout=2))
                    self.assertTrue(service.close(timeout=0))
                    staged.return_value.open.assert_called_once()
                    provider.send.assert_not_called()
                    with closing(sqlite3.connect(root / 'drive-jobs.sqlite')) as db:
                        self.assertEqual(db.execute('SELECT state FROM jobs WHERE job=?', (job,)).fetchone(), ('reconcile',))
                        self.assertEqual(db.execute('SELECT received FROM fetch_progress WHERE job=?', (job,)).fetchone(), (len(data),))
                finally:
                    release.set()
                    service.close(timeout=3)

    def test_undrained_shutdown_preserves_active_state_then_releases_payload(self):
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
