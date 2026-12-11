import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from supervisor_transport import SupervisorTransport, SupervisorTransportError, SupervisorInventoryTransport


class SupervisorTransportTests(unittest.TestCase):
    def setUp(self):
        self.mode = 'ok'; self.calls = []
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self): self.respond()
            def do_POST(self): self.respond()
            def respond(self):
                data = self.rfile.read(int(self.headers.get('Content-Length', '0')))
                outer.calls.append((self.command, self.path, data, self.headers.get('Authorization')))
                try:
                    if outer.mode == 'disconnect': return
                    if outer.mode == 'headers':
                        time.sleep(.4)
                    self.send_response(302 if outer.mode == 'redirect' else 200)
                    self.send_header('Content-Type', 'application/json')
                    if outer.mode == 'redirect': self.send_header('Location', '/jobs/foreign')
                    if outer.mode == 'encoding': self.send_header('Content-Encoding', 'gzip')
                    if outer.mode == 'declared': self.send_header('Content-Length', str(1024*1024+1))
                    if outer.mode == 'duplicate':
                        self.send_header('Content-Length', '2'); self.send_header('Content-Length', '2')
                    if outer.mode == 'truncated': self.send_header('Content-Length', '999')
                    if outer.mode in ('chunked','ambiguous'):
                        self.send_header('Transfer-Encoding', 'chunked')
                    if outer.mode == 'ambiguous': self.send_header('Content-Length', '2')
                    self.end_headers()
                    if outer.mode == 'drip':
                        for _ in range(20):
                            self.wfile.write(b' '); self.wfile.flush(); time.sleep(.04)
                    elif outer.mode == 'chunked': self.wfile.write(b'2\r\n{}\r\n0\r\n\r\n')
                    elif outer.mode == 'large': self.wfile.write(b'x' * (1024*1024+1))
                    else: self.wfile.write(b'{"result":"ok","data":{}}')
                except (BrokenPipeError, ConnectionResetError): pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        real = http.client.HTTPConnection
        self.origins = []
        def local(host, port, **kw):
            self.origins.append((host, port))
            return real('127.0.0.1', self.server.server_port, **kw)
        self.mock = patch('supervisor_connection.http.client.HTTPConnection', side_effect=local)
        self.mock.start(); self.addCleanup(self.mock.stop)
        self.transport = SupervisorTransport('fixture-secret-' + 'x'*32, timeout=.15)

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()

    def test_exact_routes_authentication_and_no_proxy(self):
        with patch.dict('os.environ', {'http_proxy':'http://invalid.example', 'HTTP_PROXY':'http://invalid.example'}):
            self.assertEqual(self.transport('GET', '/jobs/fixture_1', None), b'{"result":"ok","data":{}}')
            self.transport('POST', '/store/addons/fixture_a/update', {'background':True, 'backup':False})
            self.transport('POST', '/store/addons/fixture_b/install', {'background':True})
        self.assertEqual(self.origins, [('172.30.32.2',80)]*3)
        self.assertEqual(self.calls[1][2], b'{"background":true,"backup":false}')
        self.assertTrue(all(c[3] == 'Bearer fixture-secret-'+'x'*32 for c in self.calls))
        self.assertNotIn('fixture-secret', repr(self.transport))

    def test_chunked_response_is_bounded_and_decoded(self):
        self.mode = 'chunked'
        self.assertEqual(self.transport('GET','/jobs/x',None), b'{}')
        self.assertEqual(len(self.calls),1)

    def test_refused_response_stream_closes_while_caller_retains_it(self):
        self.mode = 'redirect'
        responses = []
        begin = http.client.HTTPResponse.begin

        def observe(response):
            begin(response)
            responses.append(response)

        with patch.object(http.client.HTTPResponse, 'begin', observe):
            with self.assertRaises(SupervisorTransportError):
                self.transport('GET', '/jobs/fixture', None)
        self.assertEqual(len(responses), 1)
        self.assertTrue(responses[0].isclosed())

    def test_invalid_arguments_never_connect(self):
        for args in [('GET','https://foreign/jobs/x',None),('GET','/jobs/x?token=x',None),
                     ('GET','/jobs/../x',None),('GET','/jobs/x',{}),
                     ('POST','/store/addons/a/update',{'background':1,'backup':False}),
                     ('POST','/store/addons/a/update',{'background':True}),
                     ('POST','/store/addons/a/install',{'background':True,'extra':'secret'}),
                     ('DELETE','/jobs/x',None)]:
            with self.subTest(args=args), self.assertRaises(SupervisorTransportError): self.transport(*args)
        self.assertEqual(self.origins, [])

    def test_response_errors_redacted_and_post_never_retried(self):
        for mode in ['redirect','encoding','declared','duplicate','truncated','large','disconnect','ambiguous']:
            self.mode = mode
            before = len(self.calls)
            with self.subTest(mode=mode), self.assertRaises(SupervisorTransportError) as caught:
                self.transport('POST','/store/addons/a/install',{'background':True})
            self.assertEqual(str(caught.exception), 'Supervisor request unavailable; reconcile before retrying')
            self.assertEqual(len(self.calls), before+1)

    def test_total_deadline_covers_headers_and_dripping_body(self):
        for mode in ['headers','drip']:
            self.mode = mode
            start = time.monotonic()
            with self.subTest(mode=mode), self.assertRaises(SupervisorTransportError):
                self.transport('GET','/jobs/x',None)
            self.assertLess(time.monotonic()-start, .6)
        self.assertEqual(len(self.calls),2)

    def test_configuration_rejected_without_network(self):
        for token, timeout in [('short',15),('x'*32+'\n',15),('x'*32,0),('x'*32,31),('x'*32,float('nan')),('x'*32,True)]:
            with self.assertRaises(SupervisorTransportError): SupervisorTransport(token,timeout)
        self.assertEqual(self.origins,[])


    def test_inventory_transport_is_exact_read_only_and_reuses_bounded_http(self):
        transport=SupervisorInventoryTransport('fixture-secret-'+'x'*32,['fixture_a','fixture_b','fixture_gateway'],timeout=.15)
        for slug in ('fixture_a','fixture_b','fixture_gateway'):
            for path in ('/addons/'+slug+'/info','/store/addons/'+slug):
                self.assertEqual(transport('GET',path,None),b'{"result":"ok","data":{}}')
        before=len(self.origins)
        for method,path,body in [('POST','/store/addons/fixture_a/install',{'background':True}),
                                 ('GET','/jobs/x',None),('GET','/addons/foreign/info',None),
                                 ('GET','/addons/fixture_a/info?x=1',None),('GET','/store/addons',None),
                                 ('GET','/addons/fixture_a/info',{})]:
            with self.assertRaises(SupervisorTransportError):transport(method,path,body)
        self.assertEqual(len(self.origins),before)
        self.mode='redirect'
        with self.assertRaises(SupervisorTransportError):transport('GET','/addons/fixture_a/info',None)
        self.assertEqual(len(self.calls),7)

    def test_inventory_bindings_rejected_before_connecting(self):
        for slugs in ([],['a','b'],['a','b','a'],['a','b','../c'],['a','b',1],{'a','b','c'}):
            with self.assertRaises(SupervisorTransportError):
                SupervisorInventoryTransport('x'*32,slugs)
        self.assertFalse(self.origins)

    def test_operator_transport_combines_exact_preflight_and_rollout_routes(self):
        from supervisor_transport import SupervisorOperatorTransport
        slugs=['fixture_a','fixture_b','fixture_gateway']
        transport=SupervisorOperatorTransport('fixture-secret-'+'x'*32,slugs,timeout=.15)
        slugs[0]='foreign'
        for slug in ('fixture_a','fixture_b','fixture_gateway'):
            transport('GET','/addons/'+slug+'/info',None)
            transport('GET','/store/addons/'+slug,None)
            transport('POST','/store/addons/'+slug+'/install',{'background':True})
            transport('POST','/store/addons/'+slug+'/update',{'background':True,'backup':False})
        transport('GET','/jobs/fixture_job',None)
        self.assertEqual(len(self.calls),13)
        self.assertTrue(all(call[3]=='Bearer fixture-secret-'+'x'*32 for call in self.calls))
        before=len(self.origins)
        for request in [('POST','/store/addons/foreign/update',{'background':True,'backup':False}),
                        ('GET','/addons/foreign/info',None),('POST','/addons/fixture_a/options',{}),
                        ('POST','/addons/fixture_a/stop',{}),('POST','/backups/new/partial',{}),
                        ('GET','/store/addons',None),('GET','/jobs/fixture_job?extra=1',None),
                        ('POST','/store/addons/fixture_a/update',{'background':True,'backup':True})]:
            with self.assertRaises(SupervisorTransportError):transport(*request)
        self.assertEqual(len(self.origins),before)
        self.mode='disconnect'
        with self.assertRaises(SupervisorTransportError):
            transport('POST','/store/addons/fixture_a/update',{'background':True,'backup':False})
        self.assertEqual(len(self.calls),14)
