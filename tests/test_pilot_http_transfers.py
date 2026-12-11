"""Exercise synthetic acceptance over real loopback HTTP, without tunnel credentials."""
import base64
import hashlib
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).parents[1] / 'whatsapp_mcp_gateway'))
import pilot
import synthetic


class HttpTransferTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.transfers = synthetic.Transfers(clock=lambda: self.now)
        self.store_patch = patch.object(synthetic, 'transfers', self.transfers)
        self.store_patch.start()
        self.server = pilot.make_server(0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.store_patch.stop()

    def post(self, route, body):
        url = f'http://127.0.0.1:{self.server.server_port}/{route}/mcp'
        with urlopen(Request(url, data=body, headers={'Content-Type': 'application/json'}), timeout=5) as response:
            return json.load(response)

    def call(self, route, name, **arguments):
        return self.post(route, json.dumps({'jsonrpc': '2.0', 'id': 1,
            'method': 'tools/call', 'params': {'name': name, 'arguments': arguments}}).encode())

    def data(self, route, name, **arguments):
        result = self.call(route, name, **arguments)['result']
        self.assertFalse(result['isError'])
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result['structuredContent']

    def test_multichunk_both_routes_isolation_release_and_expiry(self):
        payload = bytes(range(256)) * 48
        digest = hashlib.sha256(payload).hexdigest()
        for route, other, account in [('person-a', 'person-b', 'Person A'), ('person-b', 'person-a', 'Person B')]:
            args = dict(request_key='http-roundtrip', size=len(payload), sha256=digest)
            job = self.data(route, 'synthetic_begin', **args)['job_id']
            self.assertEqual(self.data(route, 'synthetic_begin', **args)['job_id'], job)
            self.assertTrue(self.call(other, 'synthetic_status', job_id=job)['result']['isError'])
            for offset in range(0, len(payload), 4096):
                chunk_args = dict(job_id=job, offset=offset, data_base64=base64.b64encode(payload[offset:offset+4096]).decode())
                first = self.data(route, 'synthetic_upload_chunk', **chunk_args)
                self.assertEqual(self.data(route, 'synthetic_upload_chunk', **chunk_args)['received'], first['received'])
            self.assertEqual(self.data(route, 'synthetic_commit', job_id=job)['state'], 'queued')
            deadline = time.monotonic() + 5
            while True:
                status = self.data(route, 'synthetic_status', job_id=job)
                if status['state'] != 'queued':
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            self.assertEqual(status['state'], 'ready')
            self.assertEqual(status['sha256'], digest)
            self.assertEqual(status['account'], account)
            self.assertFalse(status['whatsapp_access'])
            downloaded = bytearray()
            while len(downloaded) < len(payload):
                part = self.data(route, 'synthetic_download_chunk', job_id=job, offset=len(downloaded))
                chunk = base64.b64decode(part['data_base64'], validate=True)
                self.assertEqual(hashlib.sha256(chunk).hexdigest(), part['chunk_sha256'])
                downloaded.extend(chunk)
                self.assertEqual(part['next_offset'], len(downloaded))
                self.assertEqual(part['eof'], len(downloaded) == len(payload))
            self.assertEqual(downloaded, payload)
            for _ in range(2):
                self.assertEqual(self.data(route, 'synthetic_release', job_id=job)['state'], 'released')
            self.assertFalse(self.transfers.jobs[(account, job)]['data'])
            self.assertTrue(self.call(route, 'synthetic_download_chunk', job_id=job, offset=0)['result']['isError'])
            expired = self.data(route, 'synthetic_begin', request_key='expiry', size=1, sha256=hashlib.sha256(b'x').hexdigest())['job_id']
            self.data(route, 'synthetic_upload_chunk', job_id=expired, offset=0, data_base64='eA==')
            stored = self.transfers.jobs[(account, expired)]
            self.now += 301
            self.assertTrue(self.call(route, 'synthetic_status', job_id=expired)['result']['isError'])
            self.assertFalse(stored['data'])
            self.assertNotIn((account, expired), self.transfers.jobs)

    def test_http_limits_and_malformed_tool_names(self):
        for route in ('person-a', 'person-b'):
            for name in (None, 1, [], {}):
                response = self.call(route, name)
                self.assertEqual(response['error']['code'], -32602)
            for body, code in ((b'x' * 16385, 413), (b'{', 400)):
                with self.assertRaises(HTTPError) as error:
                    self.post(route, body)
                with error.exception as response:
                    self.assertEqual(response.code, code)
            self.assertEqual(self.data(route, 'connection_health', nonce='still-alive')['status'], 'ok')
