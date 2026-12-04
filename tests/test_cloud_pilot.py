import importlib.util,json,threading,unittest,urllib.request
from pathlib import Path
root=Path(__file__).parents[1]/'whatsapp_mcp_gateway'
def load(name):
    spec=importlib.util.spec_from_file_location(name,root/(name+'.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
pilot=load('pilot');runner=load('run')
class PilotTests(unittest.TestCase):
    def test_account_isolation_and_only_health(self):
        for account in ('Person A','Person B'):
            tools=pilot.dispatch(account,{'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']
            self.assertEqual([t['name'] for t in tools],['connection_health'])
            r=pilot.dispatch(account,{'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'connection_health','arguments':{'nonce':'check'}}})
            self.assertEqual(r['result']['structuredContent']['account'],account)
            self.assertFalse(r['result']['structuredContent']['whatsapp_access'])
            self.assertIn('error',pilot.dispatch(account,{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'send_media'}}))
    def test_bad_input(self):
        for args in ([],{'nonce':9},{'nonce':'x'*65},{'recipient':'anything'}):
            self.assertIn('error',pilot.dispatch('Person A',{'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'connection_health','arguments':args}}))
    def test_settings(self):
        options={f'person_{a}_{k}':v for a in ('a','b') for k,v in [('tunnel_id','tunnel_'+a*32),('runtime_key','test-only')]}
        self.assertEqual(len(runner.settings(options)),2)
        options['person_b_tunnel_id']=options['person_a_tunnel_id']
        with self.assertRaises(ValueError):runner.settings(options)
        with self.assertRaises(ValueError):runner.settings({})
    def test_http_routes_and_notification(self):
        server=pilot.make_server(0);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            for route in ('person-a','person-b'):
                url='http://127.0.0.1:'+str(server.server_port)+'/'+route+'/mcp'
                def call(body):return urllib.request.urlopen(urllib.request.Request(url,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}))
                with call({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-03-26'}}) as r:self.assertIn('serverInfo',json.load(r)['result'])
                with call({'jsonrpc':'2.0','method':'notifications/initialized'}) as r:self.assertEqual(r.status,202)
        finally:server.shutdown();server.server_close();thread.join()
