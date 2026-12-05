import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_account_observation import AccountObservationRPC, AccountObservationClient, AccountObservationError
from cloud_observation_transport import ObservationTransport
from cloud_observation_server import ObservationServer


class ObservationServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.cert = Path(cls.temp.name)/'cert.pem'
        cls.key = Path(cls.temp.name)/'key.pem'
        fixture = os.environ.get('WA_TEST_TLS_DIRECTORY')
        if fixture:
            shutil.copyfile(Path(fixture)/'cert.pem',cls.cert)
            shutil.copyfile(Path(fixture)/'key.pem',cls.key)
        else:
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                '-keyout',str(cls.key),'-out',str(cls.cert),'-subj','/CN=local-test',
                '-addext','subjectAltName=IP:127.0.0.1'],check=True,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def setUp(self):
        self.reads = 0
        self.started, self.release = threading.Event(), threading.Event()
        self.block = False
        def read():
            self.reads += 1
            if self.block:
                self.started.set(); self.release.wait(10)
            return dict(inventory_digest='d'*64,maintenance_cycle_digest='e'*64,protected_state_digest='c'*64,
                maintenance=dict(phase='open',active=0,supervision_active=0,unknown=0,completed=3))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert,self.key)
        self.rpc = AccountObservationRPC('person-a','a'*64,'t'*32,read)
        self.server = ObservationServer('127.0.0.1',0,context,self.rpc)
        self.server.start()
        self.addCleanup(self.cleanup)
        self.port = self.server.address[1]
        self.context = ssl.create_default_context(cadata=self.cert.read_text())

    def cleanup(self):
        self.release.set()
        self.server.close()

    def client(self, token='t'*32, account='person-a'):
        transport = ObservationTransport('https://127.0.0.1:'+str(self.port)+ObservationTransport.PATH,
            self.cert.read_text())
        return AccountObservationClient(account,'a'*64,token,transport)

    def request(self, method='POST', path=ObservationTransport.PATH, body=None, extras=()):
        body = body if body is not None else json.dumps(dict(operation='observe',nonce='a'*32)).encode()
        conn = http.client.HTTPSConnection('127.0.0.1',self.port,context=self.context,timeout=3)
        try:
            conn.putrequest(method,path)
            for key,value in [('Authorization','Bearer '+'t'*32),('Content-Type','application/json'),
                              ('Content-Length',str(len(body)))]+list(extras):
                conn.putheader(key,value)
            conn.endheaders(body)
            response = conn.getresponse()
            return response.status,response.read()
        finally: conn.close()

    def test_real_server_client_roundtrip_and_close(self):
        result = self.client().observe()
        self.assertEqual(result['maintenance']['completed'],3)
        self.assertFalse(result['snapshot_complete'])
        self.assertFalse(result['execution_authorized'])
        self.assertEqual(self.reads,1)
        self.server.close(); self.server.close()
        with self.assertRaises(AccountObservationError): self.client().observe()
        with self.assertRaises(AccountObservationError): self.server.start()

    def test_lifecycle_check_rejects_unstarted_closed_and_failed_listener(self):
        self.server.check()
        fresh=ObservationServer('127.0.0.1',0,self.server._server.context,self.rpc)
        self.addCleanup(fresh.close)
        with self.assertRaises(AccountObservationError):fresh.check()
        failure=threading.Event()
        def fail():
            failure.set()
            raise RuntimeError('private transport detail must not escape')
        with patch.object(fresh._server,'handle_request',side_effect=fail), patch('threading.excepthook') as hook:
            fresh.start()
            self.assertTrue(failure.wait(1))
            fresh._thread.join(1)
            self.assertFalse(fresh._thread.is_alive())
            with self.assertRaisesRegex(AccountObservationError,'^Observation listener unavailable$'):fresh.check()
            hook.assert_not_called()
        fresh.close();fresh.close()
        with self.assertRaises(AccountObservationError):fresh.check()
        self.server.close()
        with self.assertRaises(AccountObservationError):self.server.check()

    def test_new_owner_can_restart_same_port_after_completed_request(self):
        self.client().observe()
        context=self.server._server.context
        duplicate=ObservationServer('127.0.0.1',self.port,context,self.rpc)
        with self.assertRaises(AccountObservationError):duplicate.start()
        duplicate.close()
        self.assertEqual(self.client().observe()['maintenance']['completed'],3)
        self.server.close()
        replacement=ObservationServer('127.0.0.1',self.port,context,self.rpc)
        try:
            replacement.start()
            self.assertEqual(self.client().observe()['maintenance']['completed'],3)
        finally:replacement.close()

    def test_wrong_account_token_and_no_secret_error(self):
        for options in ({'token':'x'*32},{'account':'person-b'}):
            with self.assertRaises(AccountObservationError): self.client(**options).observe()
        self.assertEqual(self.reads,1)  # Wrong token was rejected before reader.
        status, body = self.request(body=b'{"operation":"send","secret":"private"}')
        self.assertEqual(status,403)
        self.assertNotIn(b'private',body)
        self.assertNotIn(b't'*32,body)

    def test_bad_headers_path_methods_and_mutations_do_not_read(self):
        cases = [dict(method='GET'), dict(path='/mcp'), dict(path=ObservationTransport.PATH+'?account=b'),
                 dict(body=b'{"operation":"drain"}'),dict(body=b'{"operation":"observe","operation":"drain"}'),
                 dict(extras=[('Authorization','Bearer '+'t'*32)]),
                 dict(extras=[('Content-Type','application/json')]),dict(extras=[('Content-Length','1')]),
                 dict(extras=[('Transfer-Encoding','chunked')]),dict(extras=[('Content-Encoding','gzip')]),
                 dict(extras=[('Expect','100-continue')])]
        for options in cases:
            with self.subTest(options=options):
                status,body = self.request(**options)
                self.assertGreaterEqual(status,400)
                self.assertNotIn(b'private',body)
        self.assertEqual(self.reads,0)
        self.assertEqual(self.request()[0],200)  # Rejections do not kill listener.

    def test_stalled_handshake_and_headers_are_cut_off(self):
        # A peer not sending TLS cannot occupy the only request slot forever.
        raw = socket.create_connection(('127.0.0.1',self.port),timeout=3)
        start = time.monotonic()
        try: self.assertEqual(raw.recv(1),b'')
        finally: raw.close()
        self.assertLess(time.monotonic()-start,3)
        raw = self.context.wrap_socket(socket.create_connection(('127.0.0.1',self.port)),server_hostname='127.0.0.1')
        raw.settimeout(3)
        start = time.monotonic()
        try:
            raw.sendall(b'POST /internal/account-observation HTTP/1.1\r\nHost: local\r\n')
            self.assertEqual(raw.recv(1),b'')
        finally: raw.close()
        self.assertLess(time.monotonic()-start,3)
        self.assertEqual(self.reads,0)
        self.assertEqual(self.request()[0],200)

    def test_close_interrupts_handshake(self):
        raw = socket.create_connection(('127.0.0.1',self.port),timeout=3)
        try:
            time.sleep(.05)
            start = time.monotonic(); self.server.close()
            self.assertLess(time.monotonic()-start,.5)
            self.assertEqual(raw.recv(1),b'')
        finally: raw.close()

    def test_blocked_reader_does_not_claim_shutdown(self):
        self.block = True
        errors = []
        def call():
            try: self.client().observe()
            except AccountObservationError: errors.append(True)
        thread = threading.Thread(target=call,daemon=True); thread.start()
        self.assertTrue(self.started.wait(2))
        with self.assertRaisesRegex(AccountObservationError,'ownership retained'):
            self.server.close()
        self.assertTrue(self.server._thread.is_alive())
        with self.assertRaises(AccountObservationError): self.server.start()
        self.release.set(); thread.join(2); self.server.close()
        self.assertFalse(self.server._thread.is_alive())
        self.assertTrue(errors)

    def test_start_does_not_resolve_names(self):
        server = ObservationServer('127.0.0.1',0,self.server._server.context,self.rpc)
        try:
            with patch('socket.getfqdn',side_effect=AssertionError('No DNS allowed')):
                server.start()
            self.assertGreater(server.address[1],0)
        finally:
            server.close()

    def test_invalid_binding_cannot_listen(self):
        for host in ('0.0.0.0','8.8.8.8','localhost','224.0.0.1'):
            with self.assertRaises(AccountObservationError): ObservationServer(host,0,self.context,self.rpc)
        with self.assertRaises(AccountObservationError): ObservationServer('127.0.0.1',0,self.context,self.rpc)
        with self.assertRaises(AccountObservationError):
            ObservationServer('127.0.0.1',True,self.server._server.context,self.rpc)


if __name__ == '__main__': unittest.main()
