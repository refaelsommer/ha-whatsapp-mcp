import json
import os
import shutil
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
from upstream import ReadTransport, AccountHealthTransport, UpstreamError


class TLSFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.cert = Path(cls.temp.name)/'cert.pem'; cls.key = Path(cls.temp.name)/'key.pem'
        if fixture := os.environ.get('WA_TEST_TLS_DIRECTORY'):
            shutil.copyfile(Path(fixture)/'cert.pem',cls.cert)
            shutil.copyfile(Path(fixture)/'key.pem',cls.key)
            return
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-keyout',str(cls.key),'-out',str(cls.cert),'-subj','/CN=local-test',
            '-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def setUp(self):
        self.calls=[]; self.mode='json'; self.health=None; self.authorizations=[]; owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_DELETE(self):
                owner.calls.append(('DELETE',self.headers.get('Mcp-Session-Id')))
                self.send_response(204);self.send_header('Content-Length','0');self.end_headers()
            def do_POST(self):
                owner.authorizations.append(self.headers.get('Authorization'))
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
                    if owner.health is not None: result={'structuredContent':owner.health,'isError':False}
                    if owner.mode=='error': result={'isError':True,'content':[{'type':'text','text':'secret upstream error'}]}
                payload={'jsonrpc':'2.0','id':body['id'],'result':result}
                if owner.mode=='wrong-id': payload['id']=999
                if owner.mode=='boolean-id': payload['id']=True
                if owner.mode in ('float-id','float-id-sse'): payload['id']=float(body['id'])
                raw=json.dumps(payload).encode();ctype='application/json'
                if owner.mode in ('duplicate-json','duplicate-sse'):
                    raw=raw.replace(b'"result":',b'"result": {}, "result":',1)
                if owner.mode=='duplicate-health' and body['method']=='tools/call':
                    raw=raw.replace(b'"connected": true',b'"connected": false, "connected": true')
                if owner.mode=='nonfinite': raw=raw[:-1]+b',"unrelated": NaN}'
                if owner.mode in ('duplicate-sse','float-id-sse'):raw=b'event: message\ndata: '+raw+b'\n\n';ctype='text/event-stream'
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



class TransportTests(TLSFixture):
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


class AccountHealthTests(TLSFixture):
    def health_transport(self):
        return AccountHealthTransport(self.url,'t'*32,self.cert.read_text(),timeout=2)

    def test_health_probe_uses_only_empty_connection_status_and_redacts_metadata(self):
        for mode in ('json','sse'):
            self.mode=mode;self.calls.clear();self.authorizations.clear()
            self.health=dict(connected=True,logged_in=True,pairing=False,jid='PRIVATE_ID',name='PRIVATE_NAME')
            result=self.health_transport().connection_status()
            self.assertEqual(result,dict(connected=True,logged_in=True,pairing=False))
            self.assertNotIn('PRIVATE',json.dumps(result))
            tools=[c['params'] for c in self.calls if isinstance(c,dict) and c.get('method')=='tools/call']
            self.assertEqual(tools,[dict(name='connection_status',arguments={})])
            self.assertTrue(self.authorizations)
            self.assertTrue(all(a=='Bearer '+'t'*32 for a in self.authorizations))
            self.assertEqual(self.calls[-1],('DELETE','fixture-session'))

    def test_disconnected_and_pairing_are_preserved_as_unhealthy_observations(self):
        for value in (dict(connected=False,logged_in=True,pairing=False),
                      dict(connected=True,logged_in=False,pairing=False),
                      dict(connected=True,logged_in=True,pairing=True)):
            self.health=value
            self.assertEqual(self.health_transport().connection_status(),value)

    def test_missing_or_non_boolean_status_and_other_tools_are_denied(self):
        for field in ('connected','logged_in','pairing'):
            for value in (None,0,1,'true',[],{}):
                self.health=dict(connected=True,logged_in=True,pairing=False)
                self.health[field]=value
                with self.subTest(field=field,value=value),self.assertRaises(UpstreamError):
                    self.health_transport().connection_status()
        self.health=dict(connected=True,logged_in=True)
        with self.assertRaises(UpstreamError):self.health_transport().connection_status()
        before=len(self.calls)
        for tool,args in (('recent_messages',{}),('send_message',{}),('connection_status',{'account':'foreign'})):
            with self.assertRaises(UpstreamError):self.health_transport().call(tool,args)
        self.assertEqual(len(self.calls),before)

    def test_health_error_ca_and_redirect_fail_without_private_details(self):
        self.health=dict(connected=True,logged_in=True,pairing=False)
        for mode in ('error','redirect','wrong-id'):
            self.mode=mode
            with self.assertRaises(UpstreamError) as error:self.health_transport().connection_status()
            self.assertNotIn('secret',str(error.exception))
        with self.assertRaises(UpstreamError):AccountHealthTransport(self.url,'t'*32,'invalid CA')


    def test_ambiguous_json_and_non_integer_rpc_ids_are_rejected(self):
        self.health=dict(connected=True,logged_in=True,pairing=False)
        for mode in ('duplicate-json','duplicate-sse','duplicate-health','nonfinite','boolean-id','float-id','float-id-sse'):
            self.mode=mode;self.calls.clear()
            with self.subTest(mode=mode):
                with self.assertRaises(UpstreamError):
                    self.health_transport().connection_status()
                self.assertLessEqual(len([c for c in self.calls if isinstance(c,dict) and c.get('method')=='tools/call']),1)
                if mode != 'duplicate-health':
                    self.assertEqual(len([c for c in self.calls if isinstance(c,dict)]),1)
