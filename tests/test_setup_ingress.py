import http.client
from pathlib import Path
import socket
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
import setup_ingress


class SetupIngressTests(unittest.TestCase):
    def test_startup_does_not_depend_on_reverse_dns(self):
        with patch('socket.getfqdn',side_effect=AssertionError('DNS unavailable')) as lookup:
            server=setup_ingress.SetupIngressServer(('127.0.0.1',0),self.page)
            try:
                self.assertEqual(server.server_name,'127.0.0.1')
                self.assertEqual(server.server_port,server.socket.getsockname()[1])
                lookup.assert_not_called()
            finally:server.server_close()

    def setUp(self):
        self.page=b'<!doctype html><html><title>Setup review</title><p>Person A and Person B</p></html>'
        self.server=setup_ingress.SetupIngressServer(('127.0.0.1',0),self.page)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start();self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join()

    def call(self,method='GET',path='/',headers=None):
        connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        try:
            connection.request(method,path,headers=headers or {})
            response=connection.getresponse()
            return response.status,dict(response.headers),response.read()
        finally:connection.close()

    def test_non_supervisor_and_spoofed_forwarded_headers_are_denied(self):
        for headers in ({},{'X-Forwarded-For':'172.30.32.2','X-Remote-User-Id':'fixture-owner'}):
            with self.assertRaises((http.client.RemoteDisconnected,ConnectionResetError,BrokenPipeError)):
                self.call(headers=headers)
        request=type('Socket',(),{'settimeout':lambda *_:None})()
        self.assertTrue(self.server.verify_request(request,('172.30.32.2',100)))
        self.assertFalse(self.server.verify_request(request,('172.30.32.3',100)))

    def test_authorized_read_and_head_no_credentials_or_caching(self):
        with patch.object(setup_ingress,'SUPERVISOR_PEER','127.0.0.1'):
            status,headers,body=self.call()
            self.assertEqual(status,200);self.assertEqual(body,self.page)
            self.assertEqual(headers['Cache-Control'],'no-store')
            self.assertNotIn('Server',headers);self.assertNotIn('Set-Cookie',headers)
            self.assertIn("form-action 'none'",headers['Content-Security-Policy'])
            status,headers,body=self.call('HEAD')
            self.assertEqual(status,200);self.assertEqual(body,b'')
            self.assertEqual(int(headers['Content-Length']),len(self.page))

    def test_paths_writes_and_bodies_never_have_side_effect_routes(self):
        with patch.object(setup_ingress,'SUPERVISOR_PEER','127.0.0.1'):
            for path in ('/options','/../data/options.json','/?token=PRIVATE','/mcp','//private'):
                status,_,body=self.call(path=path)
                self.assertEqual(status,404);self.assertNotIn(b'PRIVATE',body)
            for method in ('POST','PUT','PATCH','DELETE','OPTIONS','TRACE','CONNECT'):
                self.assertEqual(self.call(method)[0],405)
            self.assertEqual(self.call(headers={'Content-Length':'1'})[0],400)
            self.assertEqual(self.call(headers={'Transfer-Encoding':'chunked'})[0],400)

    def test_invalid_pages_never_bind_listener(self):
        for page in (b'',b'x'*(setup_ingress.MAX_PAGE_BYTES+1),'not bytes',b'\xff'):
            with self.assertRaises((ValueError,UnicodeError)):
                setup_ingress.SetupIngressServer(('127.0.0.1',0),page)


    def test_incomplete_headers_are_bounded_and_do_not_block_next_read(self):
        with patch.object(setup_ingress,'SUPERVISOR_PEER','127.0.0.1'):
            with socket.create_connection(('127.0.0.1',self.server.server_port),timeout=4) as connection:
                connection.sendall(b'GET / HTTP/1.1\r\nHost: fixture\r\n')
                try:response=connection.recv(4096)
                except ConnectionResetError:response=b''
                self.assertNotIn(self.page,response)
            self.assertEqual(self.call()[0],200)
