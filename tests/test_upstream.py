import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from upstream import ReadTransport, UpstreamError


class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.cert = Path(cls.temp.name)/'cert.pem'; cls.key = Path(cls.temp.name)/'key.pem'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-keyout',str(cls.key),'-out',str(cls.cert),'-subj','/CN=local-test',
            '-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def setUp(self):
        self.calls=[]; self.mode='json'; owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_DELETE(self):
                owner.calls.append(('DELETE',self.headers.get('Mcp-Session-Id')))
                self.send_response(204);self.send_header('Content-Length','0');self.end_headers()
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                owner.calls.append(body)
                if self.headers.get('Authorization') != 'Bearer '+'t'*32:
                    self.send_response(401);self.end_headers();return
                if owner.mode=='redirect':
                    self.send_response(302);self.send_header('Location','https://127.0.0.1:1/mcp');self.end_headers();return
                if owner.mode=='slow': time.sleep(.3)
                if 'id' not in body:
                    self.send_response(202);self.send_header('Content-Length','0');self.end_headers();return
                if body['method']=='initialize': result={'protocolVersion':'2025-03-26'}
                else:
                    if self.headers.get('Mcp-Session-Id') != 'fixture-session':
                        self.send_response(400);self.end_headers();return
                    result={'structuredContent':{'jid':'test@example.test','name':'Fixture'},'isError':False}
                    if owner.mode=='error': result={'isError':True,'content':[{'type':'text','text':'secret upstream error'}]}
                payload={'jsonrpc':'2.0','id':body['id'],'result':result}
                if owner.mode=='wrong-id': payload['id']=999
                raw=json.dumps(payload).encode();ctype='application/json'
                if owner.mode=='sse':raw=b'event: message\ndata: '+raw+b'\n\n';ctype='text/event-stream'
                if owner.mode=='oversize':raw=b'x'*65537
                self.send_response(200);self.send_header('Content-Type',ctype)
                self.send_header('Mcp-Session-Id','fixture-session')
                self.send_header('Content-Length',str(len(raw)));self.end_headers()
                try:self.wfile.write(raw)
                except (OSError,ssl.SSLError):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(str(self.cert),str(self.key))
        self.server.socket=context.wrap_socket(self.server.socket,server_side=True)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url=f'https://127.0.0.1:{self.server.server_port}/mcp'

    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join()
    def transport(self,**overrides):
        args=dict(url=self.url,token='t'*32,ca_pem=self.cert.read_text(),timeout=2);args.update(overrides)
        return ReadTransport(**args)

    def test_json_and_sse_session_lifecycle(self):
        for mode in ('json','sse'):
            self.mode=mode;self.calls.clear()
            self.assertEqual(self.transport().resolve('AUTO_TEST'),{'jid':'test@example.test','name':'Fixture'})
            self.assertEqual(self.calls[-1],('DELETE','fixture-session'))
            self.assertEqual(self.calls[2]['params'],{'name':'resolve_chat_reference','arguments':{'chat_ref':'AUTO_TEST'}})

    def test_rejects_redirect_size_protocol_id_and_upstream_error(self):
        for mode in ('redirect','oversize','wrong-id','error'):
            self.mode=mode
            with self.subTest(mode=mode),self.assertRaises(UpstreamError) as error:self.transport().resolve('AUTO_TEST')
            self.assertNotIn('secret',str(error.exception))

    def test_wrong_bearer_and_untrusted_certificate(self):
        with self.assertRaises(UpstreamError):self.transport(token='w'*32).resolve('AUTO_TEST')
        self.calls.clear()
        transport=self.transport()
        transport._context=ssl.create_default_context()
        with self.assertRaises(UpstreamError):transport.resolve('AUTO_TEST')
        self.assertEqual(self.calls,[])

    def test_no_network_for_invalid_config_or_write(self):
        for url in ('http://127.0.0.1/mcp','https://example.com/mcp',self.url+'?x=1',self.url.replace('/mcp','/admin')):
            with self.assertRaises(UpstreamError):self.transport(url=url)
        with self.assertRaises(UpstreamError):self.transport().call('send_message',{})
        with self.assertRaises(UpstreamError):self.transport().call('recent_messages',{'chat_jid':'anything'})
        self.assertEqual(self.calls,[])

    def test_absolute_deadline(self):
        self.mode='slow';start=time.monotonic()
        with self.assertRaises(UpstreamError):self.transport(timeout=.05).resolve('AUTO_TEST')
        self.assertLess(time.monotonic()-start, .25)
