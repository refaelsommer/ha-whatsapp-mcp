from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import sys
from threading import Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from cloud_catalog import AccountEndpoint, CloudCatalog
from cloud_listener import CloudServer


class CloudListener(unittest.TestCase):
    def test_end_to_end_http(self):
        calls = []
        def endpoint(ref):
            def call(tool, args):
                calls.append((ref, tool))
                return {'content': [], 'structuredContent': {'account':ref}}
            return AccountEndpoint(ref, frozenset(['health']), lambda: [
                {'name':'health','inputSchema':{'type':'object'}}], call)
        token = secrets.token_hex(32)
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        accounts = Accounts(directory.name)
        a, b = accounts.add('First','original-a'), accounts.add('Second','original-b')
        requester = secrets.token_hex(32)
        catalog = CloudCatalog([endpoint(a),endpoint(b)],accounts,[a,b])
        server = CloudServer(0,token,catalog,{a:{'token':requester,'generation':'original-a'}})
        thread = Thread(target=server.serve_forever)
        thread.start()
        def post(method, params, credential=token):
            with closing(HTTPConnection(*server.server_address, timeout=3)) as conn:
                conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}),
                             {'Authorization':'Bearer ' + credential,'Content-Type':'application/json'})
                response = conn.getresponse()
                return response.status, json.loads(response.read() or b'null')
        try:
            from contextlib import redirect_stdout
            from io import StringIO
            logs = StringIO()
            with redirect_stdout(logs):
                self.assertEqual(post('tools/list',{},'private-test-bearer')[0],401)
                status,reply = post('tools/call',{'name':'person_a__invocation_finish','arguments':{'text':'private-test-message'}})
                self.assertEqual((status,reply['result']['structuredContent']['error_code']),(200,'SCOPE_OR_INPUT_REJECTED'))
            denied, dispatch, response = map(json.loads,logs.getvalue().splitlines())
            self.assertEqual((denied['authentication'],denied['http_status'],denied['operation']),('invalid',401,'unknown'))
            self.assertEqual((dispatch['stage'],response['category']),('dispatch','SCOPE_OR_INPUT_REJECTED'))
            self.assertEqual(dispatch['request_id'],response['request_id'])
            self.assertNotIn('private-test',logs.getvalue())
            self.assertNotIn(token,logs.getvalue())
            import base64
            info = post('initialize',{'protocolVersion':'2025-11-25'})[1]['result']['serverInfo']
            assert f'version: "{info["version"]}"' in Path(__file__).resolve().parents[2].joinpath('whatsapp_mcp/config.yaml').read_text()
            self.assertEqual(info['title'], 'WhatsApp MCP Connectivity')
            self.assertEqual(base64.b64decode(info['icons'][0]['src'].split(',',1)[1]), (Path(__file__).resolve().parents[2]/'whatsapp_mcp/icon.png').read_bytes())
            self.assertNotIn('icons', post('initialize',{'protocolVersion':'2025-03-26'})[1]['result']['serverInfo'])
            self.assertEqual(len(post('tools/list',{})[1]['result']['tools']),3)
            for forbidden in ('person_b__health','person_b__list_messages','automation_save','list_accounts'):
                self.assertIn('error',post('tools/call',{'name':forbidden},requester)[1])
            self.assertEqual(post('tools/list',{},requester)[1]['result']['tools'],[])
            self.assertEqual(calls,[])
            self.assertIn('error',post('tools/call',{'name':'health'})[1])
            self.assertEqual(calls,[])
            self.assertEqual(post('tools/call',{'name':'person_b__health'})[1]['result']['structuredContent']['account'],'person-b')
            self.assertEqual(calls,[('person-b','health')])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
