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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_account_observation import AccountObservationClient, AccountObservationRPC, AccountObservationError
from cloud_observation_transport import ObservationTransport


class ObservationTLSTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.cert = Path(cls.temp.name) / 'cert.pem'
        cls.key = Path(cls.temp.name) / 'key.pem'
        fixture = os.environ.get('WA_TEST_TLS_DIRECTORY')
        if fixture:
            shutil.copyfile(Path(fixture)/'cert.pem', cls.cert)
            shutil.copyfile(Path(fixture)/'key.pem', cls.key)
        else:
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                '-keyout',str(cls.key),'-out',str(cls.cert),'-subj','/CN=local-test',
                '-addext','subjectAltName=IP:127.0.0.1'],check=True,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.mode = 'ok'
        self.calls = []
        self.reads = []
        def reader():
            self.reads.append(True)
            return dict(inventory_digest='d'*64,maintenance_cycle_digest='e'*64,protected_state_digest='c'*64,
                maintenance=dict(phase='open',active=1,supervision_active=0,unknown=0,completed=2))
        self.rpc = AccountObservationRPC('person-a','a'*64,'t'*32,reader)
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                outer.calls.append((self.path, self.headers.get('Authorization'), body))
                try:
                    raw = outer.rpc.call(self.headers.get('Authorization','')[7:], body)
                    status = 200
                except AccountObservationError:
                    raw, status = b'private failure', 403
                try:
                    if outer.mode == 'slow': time.sleep(.4)
                    self.send_response(302 if outer.mode == 'redirect' else status)
                    if outer.mode != 'missing_length':
                        self.send_header('Content-Length',str(20000 if outer.mode == 'large' else len(raw)))
                    if outer.mode == 'duplicate_length': self.send_header('Content-Length',str(len(raw)))
                    self.send_header('Content-Type','application/json')
                    if outer.mode == 'duplicate_type': self.send_header('Content-Type','application/json')
                    if outer.mode == 'chunked': self.send_header('Transfer-Encoding','chunked')
                    if outer.mode == 'gzip': self.send_header('Content-Encoding','gzip')
                    self.end_headers()
                    if outer.mode == 'drip':
                        for byte in raw:
                            self.wfile.write(bytes([byte])); self.wfile.flush(); time.sleep(.04)
                    else:
                        self.wfile.write(raw[:3] if outer.mode == 'truncated' else raw)
                except (OSError, ssl.SSLError): pass
        self.server = ThreadingHTTPServer(('127.0.0.1',0), Handler)
        self.server.daemon_threads = True
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert,self.key)
        self.server.socket = context.wrap_socket(self.server.socket,server_side=True)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.url = 'https://127.0.0.1:'+str(self.server.server_port)+ObservationTransport.PATH

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def client(self, token='t'*32, account='person-a', profile='a'*64, **kwargs):
        return AccountObservationClient(account,profile,token,
            ObservationTransport(self.url,self.cert.read_text(),**kwargs))

    def test_actual_tls_bound_protocol_roundtrip(self):
        result = self.client().observe()
        self.assertEqual(result['maintenance']['active'],1)
        self.assertFalse(result['snapshot_complete'])
        self.assertFalse(result['execution_authorized'])
        self.assertEqual(len(self.calls),1)
        path, auth, body = self.calls[0]
        self.assertEqual(path,ObservationTransport.PATH)
        self.assertEqual(auth,'Bearer '+'t'*32)
        self.assertEqual(set(json.loads(body)),{'operation','nonce'})

    def test_authentication_and_account_profile_binding(self):
        with self.assertRaises(AccountObservationError): self.client(token='x'*32).observe()
        self.assertEqual(self.reads,[])
        for options in ({'account':'person-b'},{'profile':'b'*64}):
            with self.assertRaises(AccountObservationError): self.client(**options).observe()
        self.assertEqual(len(self.calls),3)

    def test_headers_rejected_without_retry(self):
        for mode in ('redirect','missing_length','duplicate_length','duplicate_type','chunked','gzip','large','truncated'):
            self.mode = mode
            count = len(self.calls)
            with self.subTest(mode=mode), self.assertRaises(AccountObservationError): self.client().observe()
            self.assertEqual(len(self.calls),count+1)

    def test_total_deadline_slow_headers_and_body(self):
        for mode in ('slow','drip'):
            self.mode = mode
            start = time.monotonic()
            with self.subTest(mode=mode), self.assertRaises(AccountObservationError): self.client(timeout=.15).observe()
            self.assertLess(time.monotonic()-start,.6)

    def test_tls_handshake_has_same_total_deadline(self):
        listener = socket.socket()
        listener.bind(('127.0.0.1',0)); listener.listen(1)
        received = []
        def peer():
            conn, _ = listener.accept()
            with conn:
                received.append(conn.recv(4096))
                time.sleep(.3)  # Never send a TLS ServerHello.
        thread = threading.Thread(target=peer,daemon=True)
        thread.start()
        try:
            transport = ObservationTransport('https://127.0.0.1:'+str(listener.getsockname()[1])+
                ObservationTransport.PATH,self.cert.read_text(),timeout=.1)
            start = time.monotonic()
            with self.assertRaises(AccountObservationError):
                AccountObservationClient('person-a','a'*64,'t'*32,transport).observe()
            self.assertLess(time.monotonic()-start,.4)
        finally:
            listener.close(); thread.join(timeout=1)
        self.assertTrue(received)
        self.assertNotIn(b'Bearer',received[0])
        self.assertEqual(self.calls,[])

    def test_untrusted_ca_and_wrong_ip_never_send_credentials(self):
        transport = ObservationTransport(self.url,self.cert.read_text())
        transport._context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with self.assertRaises(AccountObservationError):
            AccountObservationClient('person-a','a'*64,'t'*32,transport).observe()
        transport = ObservationTransport(self.url,self.cert.read_text())
        # Same local socket, different certificate identity; no application POST.
        transport._host = 'localhost'
        with self.assertRaises(AccountObservationError):
            AccountObservationClient('person-a','a'*64,'t'*32,transport).observe()
        self.assertEqual(self.calls,[])

    def test_invalid_configuration_and_mutations_never_connect(self):
        for url in (self.url.replace('https:','http:'),self.url+'?x=1',self.url.replace('127.0.0.1','localhost'),self.url+'/send'):
            with self.assertRaises(AccountObservationError): ObservationTransport(url,self.cert.read_text())
        for timeout in (True,0,5,float('nan')):
            with self.assertRaises(AccountObservationError): ObservationTransport(self.url,self.cert.read_text(),timeout=timeout)
        transport = ObservationTransport(self.url,self.cert.read_text())
        for body in (b'{"operation":"drain","nonce":"' + b'a'*32 + b'"}',b'{"operation":"observe","operation":"observe"}'):
            with self.assertRaises(AccountObservationError): transport('t'*32,body)
        self.assertEqual(self.calls,[])


if __name__ == '__main__': unittest.main()
