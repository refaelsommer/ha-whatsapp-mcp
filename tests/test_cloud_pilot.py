import importlib.util,json,threading,unittest,urllib.request,sys
from pathlib import Path
from unittest.mock import patch, MagicMock
root=Path(__file__).parents[1]/'whatsapp_mcp_gateway'
def load(name):
    spec=importlib.util.spec_from_file_location(name,root/(name+'.py'));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
sys.path.insert(0,str(root))
pilot=load('pilot');runner=load('run')
class PilotTests(unittest.TestCase):
    def test_account_isolation_and_only_health(self):
        for account in ('Person A','Person B'):
            tools=pilot.dispatch(account,{'jsonrpc':'2.0','id':1,'method':'tools/list'})['result']['tools']
            self.assertEqual([t['name'] for t in tools],['connection_health']+[t['name'] for t in pilot.synthetic.catalog()])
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

    def test_supervisor_routes_and_stops_other_children(self):
        options={f'person_{a}_{k}':v for a in ('a','b') for k,v in [('tunnel_id','tunnel_'+a*32),('runtime_key','test-key-'+a)]}
        children=[MagicMock(),MagicMock(),MagicMock()]
        children[0].poll.return_value=1
        for child in children[1:]:child.poll.return_value=None
        with patch.object(runner.Path,'read_text',return_value=json.dumps(options)), patch.object(runner.signal,'signal'), patch.object(runner,'wait_for_server') as ready, patch.object(runner.subprocess,'Popen',side_effect=children) as spawn:
            self.assertEqual(runner.main(),1)
        ready.assert_called_once_with(children[0])
        for i,account in enumerate(('a','b'),1):
            call=spawn.call_args_list[i]
            self.assertIn('http://127.0.0.1:8090/person-'+account+'/mcp',call.args[0])
            self.assertIn('--mcp.oauth-discovery=disabled',call.args[0])
            self.assertIn('--control-plane.poll-channel=main',call.args[0])
            self.assertNotIn('test-key-'+account,' '.join(call.args[0]))
            self.assertEqual(call.kwargs['env']['CONTROL_PLANE_API_KEY'],'test-key-'+account)
            children[i].terminate.assert_called_once()
            children[i].wait.assert_called_once()

    def test_shutdown_signal_is_not_repeated_and_prevents_tunnel_start(self):
        options={f'person_{a}_{k}':v for a in ('a','b') for k,v in [('tunnel_id','tunnel_'+a*32),('runtime_key','test-key')]}
        child=MagicMock();child.poll.return_value=None
        handlers={}
        def register(sig,callback):handlers[sig]=callback
        def shutdown(child):
            handlers[runner.signal.SIGTERM]()
            handlers[runner.signal.SIGTERM]()
        with patch.object(runner.Path,'read_text',return_value=json.dumps(options)), patch.object(runner.signal,'signal',side_effect=register), patch.object(runner,'wait_for_server',side_effect=shutdown), patch.object(runner.subprocess,'Popen',return_value=child) as spawn:
            self.assertEqual(runner.main(),0)
            self.assertEqual(spawn.call_count,1)
        child.terminate.assert_called_once()
        child.wait.assert_called_once_with(timeout=35)

    def test_wait_for_server_retries_and_fails_on_exit(self):
        child=MagicMock();child.poll.return_value=None
        response=MagicMock();response.__enter__.return_value.read.return_value=b'{"status":"local_server_running"}'
        with patch.object(runner,'urlopen',side_effect=[OSError('not ready'),response]) as probe, patch.object(runner.time,'sleep'):
            runner.wait_for_server(child)
            self.assertEqual(probe.call_count,2)
        child.poll.return_value=1
        with self.assertRaises(RuntimeError):runner.wait_for_server(child)

    def test_server_failure_never_starts_tunnels(self):
        options={f'person_{a}_{k}':v for a in ('a','b') for k,v in [('tunnel_id','tunnel_'+a*32),('runtime_key','test-key')]}
        child=MagicMock();child.poll.return_value=None
        with patch.object(runner.Path,'read_text',return_value=json.dumps(options)), patch.object(runner.signal,'signal'), patch.object(runner,'wait_for_server',side_effect=RuntimeError), patch.object(runner.subprocess,'Popen',return_value=child) as spawn:
            self.assertEqual(runner.main(),1)
            self.assertEqual(spawn.call_count,1)
        child.terminate.assert_called_once()
