import base64
from dataclasses import replace
import hashlib
import json
import os
import select
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_admission import MediaAdmissionPolicy
from media_manager import MediaManager
from media_ledger import MediaLedger
from media_payload import PayloadPool
from media_rpc import MediaSocket
from test_media_rpc import UnixHTTP, NeverSend


class AdmissionRPCTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix='mv2-')
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        os.chmod(root, 0o700)
        self.ledger = MediaLedger(root/'ledger', clock=lambda:1100)
        self.pool = PayloadPool(root, 10000, reserve=0, clock=lambda:1100)
        self.addCleanup(self.ledger.close)
        self.addCleanup(self.pool.close)
        policy = MediaAdmissionPolicy('person-a', 'approved', ('31600000001@s.whatsapp.net',),
                                       1000, 2000, 1000, 2, 300)
        self.paths = {}
        for account in ('person-a', 'person-b'):
            manager = MediaManager(replace(policy, account=account), self.ledger,
                                   self.pool, NeverSend(), clock=lambda:1100)
            path = root/(account+'.sock')
            listener = MediaSocket(path, manager, protocol='v2')
            listener.start()
            self.addCleanup(listener.close)
            self.paths[account] = path
        self.data = b'harmless v2 fixture'
        self.declaration = dict(request_key='fixture', recipient=policy.recipients[0],
                                filename='fixture.txt', mime_type='text/plain', caption='fixture',
                                size=len(self.data), sha256=hashlib.sha256(self.data).hexdigest())

    def call(self, account, tool, args, path='/v2/call', expected=200):
        connection = UnixHTTP(self.paths[account])
        try:
            connection.request('POST', path, json.dumps({'tool':tool, 'arguments':args}),
                               {'Content-Type':'application/json'})
            response = connection.getresponse()
            body = json.loads(response.read())
            self.assertEqual(response.status, expected, body)
            return body
        finally:
            connection.close()

    def test_real_socket_round_trip_both_accounts_without_dispatch(self):
        jobs = {}
        for account in self.paths:
            result = self.call(account, 'media_begin', self.declaration)['result']
            job = jobs[account] = result['job']
            self.assertEqual(self.call(account, 'media_begin', self.declaration)['result'], result)
            args = dict(job=job, offset=0, data_base64=base64.b64encode(self.data).decode(),
                        sha256=self.declaration['sha256'])
            for _ in range(2):
                self.assertEqual(self.call(account, 'media_upload_chunk', args)['result']['received'], len(self.data))
            self.assertEqual(self.call(account, 'media_commit', {'job':job})['result']['state'], 'verified')
        self.assertNotEqual(*jobs.values())
        for account, foreign in (('person-a', 'person-b'), ('person-b', 'person-a')):
            self.call(account, 'media_status', {'job':jobs[foreign]}, expected=400)
            self.assertEqual(self.call(account, 'media_cancel', {'job':jobs[account]})['result']['state'], 'cancelled')
        self.assertFalse(self.pool.jobs)

    def test_wrong_protocol_unauthorized_recipient_and_overrides_allocate_nothing(self):
        for account in self.paths:
            self.call(account, 'media_begin', self.declaration, path='/call', expected=400)
            self.call(account, 'media_begin', {'request_key':'old-client'}, expected=400)
            for field, value in (('account', 'person-c'), ('expires', 9999), ('source_url', 'https://example.test/file'),
                                 ('path', '/tmp/file'), ('approval', 'override')):
                self.call(account, 'media_begin', dict(self.declaration, **{field:value}), expected=400)
            self.call(account, 'media_begin', dict(self.declaration, recipient='31600000002@s.whatsapp.net'), expected=400)
        self.assertFalse(self.pool.jobs)

    def test_wrong_protocol_waits_for_bounded_body_then_returns_denial(self):
        connection = UnixHTTP(self.paths['person-a'])
        raw = json.dumps({'tool':'media_begin', 'arguments':self.declaration}).encode()
        try:
            connection.putrequest('POST', '/call')
            connection.putheader('Content-Type', 'application/json')
            connection.putheader('Content-Length', str(len(raw)))
            connection.endheaders()
            readable, _, _ = select.select([connection.sock], [], [], 0.05)
            self.assertFalse(readable, 'server closed before the bounded body arrived')
            connection.send(raw)
            response = connection.getresponse()
            self.assertEqual(response.status, 400)
            self.assertIn('error', json.loads(response.read()))
            self.assertFalse(self.pool.jobs)
        finally:
            connection.close()


if __name__ == '__main__':
    unittest.main()
