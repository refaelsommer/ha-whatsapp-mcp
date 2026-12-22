import base64
from dataclasses import replace
import hashlib
import hmac
import json
import os
import select
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_admission import MediaAdmissionPolicy
from media_manager import MediaManager
from media_ledger import MediaLedger, TransferError
from media_provider import AdmissionWhatsAppProvider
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

    def test_standing_recipient_requires_registry_peer_for_every_operation(self):
        for account in self.paths:
            declaration = dict(self.declaration, recipient='31600000002@lid')
            with patch('media_rpc._trusted_peer', return_value=False):
                self.call(account, 'approved_media_begin', declaration, expected=400)
            with patch('media_rpc._trusted_peer', return_value=True):
                self.call(account, 'media_begin', declaration, expected=400)
                result = self.call(account, 'approved_media_begin', declaration)['result']
                self.assertEqual(self.call(account, 'approved_media_begin', declaration)['result'], result)
                self.call(account, 'approved_media_begin', dict(declaration, recipient='../bad'), expected=400)
            handle = dict(job=result['job'])
            chunk = dict(handle, offset=0, data_base64=base64.b64encode(self.data).decode(),
                         sha256=declaration['sha256'])
            with patch('media_rpc._trusted_peer', return_value=False):
                self.call(account, 'media_upload_chunk', chunk, expected=400)
            with patch('media_rpc._trusted_peer', return_value=True):
                self.assertEqual(self.call(account, 'media_upload_chunk', chunk)['result']['received'], len(self.data))
            with patch('media_rpc._trusted_peer', return_value=False):
                for op in ('media_commit', 'media_cancel', 'media_status'):
                    self.call(account, op, handle, expected=400)
            with patch('media_rpc._trusted_peer', return_value=True):
                self.assertEqual(self.call(account, 'media_status', handle)['result']['state'], 'receiving')
                self.assertEqual(self.call(account, 'media_commit', handle)['result']['state'], 'verified')
                self.assertEqual(self.call(account, 'media_cancel', handle)['result']['state'], 'cancelled')
        self.assertFalse(self.pool.jobs)

    def test_provider_proof_for_exact_standing_grant_only(self):
        policy = MediaAdmissionPolicy('person-b', 'standing_documents_v1', (), 1000, 2000, 1000, 2, 300)
        with self.assertRaises(TransferError):
            policy.admit(self.declaration, accepted_at=1100, now=1100)
        grant = policy.admit(self.declaration, accepted_at=1100, now=1100, standing=True)
        key = bytes(range(32))
        with patch.dict(os.environ, HA_STANDING_MEDIA_KEY=key.hex()):
            provider = AdmissionWhatsAppProvider(self.paths['person-b'], policy)
        binding = f'standing-document-v1\n{policy.fingerprint()}\n{grant.fingerprint()}'
        signature = provider._headers(grant)['X-Media-Standing']
        self.assertEqual(signature, hmac.digest(key, binding.encode(), 'sha256').hex())
        self.assertNotEqual(signature, provider._headers(replace(grant, recipient='202@g.us'))['X-Media-Standing'])
        with self.assertRaises(TransferError):
            provider._headers(replace(grant, account='person-a'))
        with patch.dict(os.environ, HA_STANDING_MEDIA_KEY=''):
            with self.assertRaises(TransferError):
                AdmissionWhatsAppProvider(self.paths['person-b'], policy)._headers(grant)
        old = replace(policy, recipients=(grant.recipient,), approval='legacy')
        legacy = old.admit(self.declaration, accepted_at=1100, now=1100)
        self.assertNotIn('X-Media-Standing', provider._headers(legacy))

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
