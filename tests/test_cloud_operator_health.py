import json
from pathlib import Path
import ssl
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import AccountObservationError
from cloud_operator_health import OperatorHealthClient
import test_cloud_observation_transport as observation_fixture


class OperatorHealthTests(unittest.TestCase):
    setUpClass=classmethod(observation_fixture.ObservationTLSTests.setUpClass.__func__)
    tearDownClass=classmethod(observation_fixture.ObservationTLSTests.tearDownClass.__func__)

    def setUp(self):
        self.calls=[];self.account='person-a';self.change=lambda value:None;self.status=200
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                outer.calls.append((self.path,dict(self.headers)))
                value=dict(protocol=1,account=outer.account,nonce=self.headers.get('X-Request-Nonce'),
                           connected=True,logged_in=False,pairing=True)
                outer.change(value)
                raw=json.dumps(value).encode()
                self.send_response(outer.status)
                self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(raw)))
                self.end_headers();self.wfile.write(raw)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.server.daemon_threads=True
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert,self.key)
        self.server.socket=context.wrap_socket(self.server.socket,server_side=True)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        self.url='https://127.0.0.1:'+str(self.server.server_port)+'/internal/operator-health'

    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join()

    def client(self,account='person-a',url=None):
        return OperatorHealthClient(account,url or self.url,self.cert.read_text(),'s'*32)

    def test_actual_tls_exact_account_nonce_and_boolean_status(self):
        for account in ('person-a','person-b'):
            self.account=account;client=self.client(account)
            before=len(self.calls)
            self.assertEqual(client.connection_status(),dict(connected=True,logged_in=False,pairing=True))
            self.assertEqual(len(self.calls),before+1)
            client.connection_status()
            self.assertNotEqual(self.calls[-1][1]['X-Request-Nonce'],self.calls[-2][1]['X-Request-Nonce'])
            path,headers=self.calls[-1]
            self.assertEqual(path,'/internal/operator-health')
            self.assertEqual(headers['Authorization'],'Bearer '+'s'*32)
            self.assertNotIn('Content-Length',headers)

    def test_foreign_nonce_account_extra_fields_and_non_boolean_fail_without_retry(self):
        for fields in ({'nonce':'0'*32},{'account':'person-b'},{'jid':'PRIVATE'},{'protocol':True},
                       {'connected':1},{'pairing':'false'}):
            self.change=lambda value:value.update(fields)
            before=len(self.calls)
            with self.assertRaises(AccountObservationError) as error:self.client().connection_status()
            self.assertEqual(len(self.calls),before+1)
            self.assertNotIn('PRIVATE',str(error.exception))

    def test_wrong_path_public_address_and_redirect_denied(self):
        for url in (self.url+'?all=1',self.url.replace('/internal/operator-health','/cloud/mcp'),
                    'https://8.8.8.8/internal/operator-health','https://0.0.0.0/internal/operator-health'):
            with self.assertRaises(AccountObservationError):self.client(url=url)
        self.assertEqual(self.calls,[])
        self.status=302
        with self.assertRaises(AccountObservationError):self.client().connection_status()
        self.assertEqual(len(self.calls),1)
