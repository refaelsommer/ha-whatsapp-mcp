from recovery_directory_fixture import directories as fixture_directories
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parents[1]/'scripts'))
from cloud_account_recovery import AccountRecoverySource
from cloud_protected_inventory import FEATURES
from cloud_recovery_inventory import recovery_inventory
from cloud_recovery_jobs import RecoveryJobs
from cloud_recovery_rpc import RecoveryRPC, RecoveryRPCError
from cloud_recovery_transport import RecoveryClient, RecoveryServer, RecoveryTransport


class RecoveryTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.cert = Path(cls.temp.name)/'cert.pem'; cls.key = Path(cls.temp.name)/'key.pem'
        fixture = os.environ.get('WA_TEST_TLS_DIRECTORY')
        if fixture:
            for name in ('cert.pem', 'key.pem'): shutil.copyfile(Path(fixture)/name, Path(cls.temp.name)/name)
        else:
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                '-keyout', str(cls.key), '-out', str(cls.cert), '-subj', '/CN=local-test',
                '-addext', 'subjectAltName=IP:127.0.0.1'], check=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def binding(self, role='person-a', tls=False):
        features = {} if role == 'gateway' else dict.fromkeys(FEATURES, False)
        profile = recovery_inventory(role, features, 'a'*64)['profile_digest']
        source = AccountRecoverySource('/private', role, features, 'a'*64, profile, b'k'*32, 's'*32)
        owner = RecoveryJobs(source); self.addCleanup(owner.close)
        rpc = RecoveryRPC(owner, 'r'*32, other_tokens=[])
        transport = rpc.call; server = None
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(self.cert, self.key)
            server = RecoveryServer('127.0.0.1', 0, context, rpc)
            self.addCleanup(server.close); server.start()
            url = 'https://127.0.0.1:'+str(server.address[1])+RecoveryTransport.PATH
            transport = RecoveryTransport(url, self.cert.read_text())
        return owner, rpc, RecoveryClient(role, features, 'a'*64, profile, 'r'*32, transport), server

    @staticmethod
    def fixture(source, **kwargs):
        return dict(account=source._account, profile_digest=source._catalog['profile_digest'],
            inventory_digest=source._catalog['inventory_digest'],required_directories=fixture_directories(source._catalog),
            maintenance_cycle_digest='c'*64, observed_at=int(time.time()),
            required_files={'data/'+p: ({'absent': True} if v['optional'] else dict(size=0, sha256='e'*64))
                            for p,v in source._catalog['inventory'].items()},
            stable_across_reads=True, regular_file_coverage_verified=True, inventory_complete=False, recovery_verified=False, execution_authorized=False)

    def test_tls_all_roles_roundtrip_retry_release_shutdown(self):
        with patch.object(AccountRecoverySource, '__call__', self.fixture):
            for role in ('person-a', 'person-b', 'gateway'):
                owner, rpc, client, server = self.binding(role, tls=True)
                job = client.begin('b'*32, 'c'*64)['job_id']
                owner._active.join(1)
                self.assertEqual(client.begin('b'*32, 'c'*64)['job_id'], job)
                self.assertEqual(client.status(job)['state'], 'ready')
                self.assertEqual(client.result(job, 'c'*64)['manifest']['account'], role)
                self.assertEqual(client.release(job), client.release(job))
                with self.assertRaises(RecoveryRPCError): client.result(job, 'c'*64)
                server.close(); self.assertTrue(owner._closed)
                with self.assertRaises(RecoveryRPCError): client.status(job)

    def test_tls_credentials_and_foreign_account_never_collect(self):
        owner, rpc, client, server = self.binding(tls=True)
        original = client._token
        for token in ('s'*32, 'x'*32):
            client._token = token
            with self.assertRaises(RecoveryRPCError): client.begin('b'*32, 'c'*64)
        client._token = original
        client.account = 'person-b'
        with self.assertRaises(RecoveryRPCError): client.begin('b'*32, 'c'*64)
        self.assertEqual(owner._jobs, {})

    def test_response_binding_tampering_and_no_retry(self):
        owner, rpc, client, _ = self.binding()
        for field, value in [('account', 'person-b'), ('profile_digest', '0'*64),
                             ('nonce', '0'*32), ('operation', 'release'),
                             ('protocol', True), ('execution_authorized', True)]:
            calls = []
            def transport(token, raw):
                calls.append(True); reply = json.loads(rpc.call(token, raw)); reply[field] = value
                return json.dumps(reply).encode()
            client._transport = transport
            with patch.object(AccountRecoverySource, '__call__', self.fixture):
                with self.assertRaises(RecoveryRPCError): client.begin('b'*32, 'c'*64)
                owner._active.join(1)
            self.assertEqual(calls, [True])

    def test_result_inventory_cycle_age_and_job_binding(self):
        owner, rpc, client, _ = self.binding()
        with patch.object(AccountRecoverySource, '__call__', self.fixture):
            job = client.begin('b'*32, 'c'*64)['job_id']; owner._active.join(1)
        for mode in ('cycle', 'age', 'path', 'absence', 'legacy_inventory', 'old_contract', 'inventory_digest', 'coverage', 'directories', 'directory_parent', 'job'):
            def transport(token, raw):
                reply = json.loads(rpc.call(token, raw)); manifest = reply['data']['manifest']
                if mode == 'cycle': manifest['maintenance_cycle_digest'] = 'd'*64
                elif mode == 'age': manifest['observed_at'] = 0
                elif mode == 'path': manifest['required_files']['data/foreign'] = {'absent': True}
                elif mode == 'directory_parent':manifest['required_directories']={'data':dict(uid=0,gid=0,mode=0o700)}
                elif mode == 'directories':manifest['required_directories']={}
                elif mode == 'coverage':manifest['regular_file_coverage_verified']=False
                elif mode == 'old_contract':manifest.pop('inventory_digest')
                elif mode == 'inventory_digest':manifest['inventory_digest']='0'*64
                elif mode == 'legacy_inventory':
                    manifest['required_files']={k:v for k,v in manifest['required_files'].items() if not k.endswith('.lock')}
                elif mode == 'absence': manifest['required_files']['data/options.json'] = {'absent': True}
                else: reply['data']['job_id'] = 'f'*32
                return json.dumps(reply).encode()
            client._transport = transport
            with self.assertRaises(RecoveryRPCError): client.result(job, 'c'*64)

    def test_transport_rejects_public_and_wrong_route(self):
        for host, route in [('8.8.8.8', RecoveryTransport.PATH), ('127.0.0.1', '/internal/account-observation')]:
            with self.assertRaises(RecoveryRPCError):
                RecoveryTransport('https://'+host+route, self.cert.read_text())

    def test_shutdown_failure_retains_owner_for_retry(self):
        owner, rpc, client, server = self.binding(tls=True)
        with patch.object(owner, 'close', side_effect=RuntimeError('incomplete')):
            with self.assertRaises(RuntimeError): server.close()
        self.assertFalse(owner._closed)
        server.close(); self.assertTrue(owner._closed)


if __name__ == '__main__': unittest.main()
