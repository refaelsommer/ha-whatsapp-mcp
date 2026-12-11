import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_controller import MediaController, MediaGrant
from media_ledger import MediaLedger, TransferError
from media_payload import PayloadPool
from media_rpc import MediaSocket, MAX_BODY


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__('localhost', timeout=3)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class NeverSend:
    def preflight(self, grant):
        raise AssertionError('RPC must not dispatch synchronously')


class MediaRPCTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mrpc-')
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name); os.chmod(root, 0o700)
        self.data = bytes(range(256)) * 1024
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.ledger = MediaLedger(root/'ledger', clock=lambda:1000)
        self.pool = PayloadPool(root, 1000000, reserve=0, clock=lambda:1000)
        self.addCleanup(self.ledger.close); self.addCleanup(self.pool.close)
        grant = MediaGrant('person-a','fixture','31600000001@s.whatsapp.net',
                           'fixture.bin','application/octet-stream','',len(self.data),self.digest,900,1100)
        self.controller = MediaController(grant,self.ledger,self.pool,NeverSend(),clock=lambda:1000)
        self.path = root/'rpc.sock'
        self.listener = MediaSocket(self.path,self.controller)
        self.listener.start(); self.addCleanup(self.listener.close)

    def request(self, value, raw=False, headers=None):
        connection = UnixHTTP(self.path)
        try:
            body = value if raw else json.dumps(value)
            connection.request('POST','/call',body,headers or {'Content-Type':'application/json'})
            response = connection.getresponse()
            self.assertEqual(response.getheader('Cache-Control'),'no-store')
            return response.status,json.loads(response.read())
        finally:
            connection.close()

    def call(self, tool, **args):
        status, body = self.request({'tool':tool,'arguments':args})
        self.assertEqual(status,200,body)
        return body['result']

    def test_max_chunk_retry_commit_status_cancel_and_cleanup(self):
        self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        job = self.call('media_begin',request_key='request')['job']
        self.assertEqual(self.call('media_begin',request_key='request')['job'],job)
        args = dict(job=job,offset=0,data_base64=base64.b64encode(self.data).decode(),sha256=self.digest)
        for _ in range(2):
            self.assertEqual(self.call('media_upload_chunk',**args)['received'],len(self.data))
        self.assertEqual(self.call('media_commit',job=job)['state'],'verified')
        self.assertEqual(self.call('media_status',job=job)['state'],'verified')
        self.assertEqual(self.call('media_cancel',job=job)['state'],'cancelled')
        self.assertFalse(self.pool.jobs)
        self.assertEqual(self.call('media_status',job=job)['state'],'cancelled')

    def test_reject_ambiguous_and_unbounded_requests_without_allocation(self):
        values = [
            '{"tool":"media_begin","tool":"media_status","arguments":{}}',
            '{"tool":"media_begin","arguments":{"request_key":"x","request_key":"y"}}',
            '{"tool":"media_begin","arguments":{"request_key":NaN}}',
            json.dumps({'tool':'media_begin','arguments':{'request_key':'x','account':'person-b'}}),
            json.dumps({'tool':'execute','arguments':{'job':'x'}}),
            json.dumps({'tool':[], 'arguments':{}}),
        ]
        for raw in values:
            with self.subTest(raw=raw[:80]):
                status,body=self.request(raw,raw=True)
                self.assertIn(status,(400,413)); self.assertIn('error',body)
        # Oversized length is rejected before reading or allocating the body.
        status, _ = self.request('', raw=True, headers={
            'Content-Type':'application/json', 'Content-Length':str(MAX_BODY+1)})
        self.assertEqual(status,413)
        self.assertFalse(self.pool.jobs)

    def test_invalid_base64_offset_and_other_account_job_denied(self):
        job=self.call('media_begin',request_key='request')['job']
        for encoded,offset in [('AA==\n',0),('AB==',0),('AA==',True),('AA==',-1)]:
            status,_=self.request({'tool':'media_upload_chunk','arguments':dict(
                job=job,offset=offset,data_base64=encoded,sha256=self.digest)})
            self.assertEqual(status,400)
        status,_=self.request({'tool':'media_status','arguments':{'job':'other_account_job'}})
        self.assertEqual(status,400)
        self.assertEqual(self.pool.status('person-a',job)['received'],0)

    def test_activation_failure_releases_own_socket_and_preserves_replacement(self):
        path = self.path.with_name('activation.sock')
        def replace_then_fail():
            path.unlink()
            path.write_text('replacement')
            raise OSError('fixture activation failure')
        for failure in (OSError('fixture activation failure'), replace_then_fail):
            with patch('media_rpc._Server.server_activate', side_effect=failure), self.assertRaises(OSError):
                MediaSocket(path, self.controller)
            if callable(failure):
                self.assertEqual(path.read_text(), 'replacement')
            else:
                self.assertFalse(path.exists())

    def test_failed_thread_start_closes_without_waiting_for_an_unstarted_server(self):
        path = self.path.with_name('startup.sock')
        listener = MediaSocket(path, self.controller)
        with patch('media_rpc.threading.Thread.start', side_effect=RuntimeError('fixture')), self.assertRaises(RuntimeError):
            listener.start()
        with patch.object(listener.server, 'shutdown', side_effect=AssertionError('server never ran')):
            listener.close()
        self.assertFalse(path.exists())

    def test_existing_socket_is_not_replaced_and_private_parent_required(self):
        with self.assertRaises(OSError):MediaSocket(self.path,self.controller)
        self.call('media_begin',request_key='still_alive')
        root=self.path.parent
        os.chmod(root,0o755)
        try:
            with self.assertRaises(TransferError):MediaSocket(root/'other.sock',self.controller)
        finally:os.chmod(root,0o700)
        self.listener.close()
        self.assertFalse(self.path.exists())


if __name__ == '__main__': unittest.main()
