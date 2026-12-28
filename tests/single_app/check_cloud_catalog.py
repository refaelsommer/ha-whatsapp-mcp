from pathlib import Path
import base64
import json
from unittest.mock import MagicMock, Mock
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from cloud_catalog import AccountEndpoint, CloudCatalog


class Routing(unittest.TestCase):
    def test_conflicting_worker_outcomes_cannot_confirm_an_operation(self):
        from http.client import HTTPConnection
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread
        from scoped_client import NativeScopedClient
        class Worker(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if request['method'] == 'tools/call':
                    body = self.server.frame
                    mime = self.server.mime
                    if mime == 'text/event-stream':
                        body = b'data: ' + body + b'\n\n'
                else:
                    body = json.dumps({'jsonrpc':'2.0', 'id':request.get('id'), 'result':{}}).encode()
                    mime = 'application/json'
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        client = NativeScopedClient('person-a', 'fixture')
        with HTTPServer(('127.0.0.1', 0), Worker) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                client.connection = lambda: HTTPConnection(*server.server_address, timeout=2)
                for server.mime in ('application/json', 'text/event-stream'):
                    for server.frame in (
                        b'{"jsonrpc":"2.0","id":2,"error":{"code":1},"result":{"ok":true}}',
                        b'{"jsonrpc":"2.0","id":2,"result":{"ok":false,"ok":true}}',
                    ):
                        with self.subTest(mime=server.mime, frame=server.frame), self.assertRaisesRegex(
                                RuntimeError, 'Scoped account response unavailable'):
                            client.request('tools/call', {'name':'fixture'})
                    server.frame = b'{"jsonrpc":"2.0","id":2,"result":{"ok":true}}'
                    self.assertEqual(client.request('tools/call', {'name':'fixture'}), {'ok':True})
            finally:
                server.shutdown()
                thread.join()

    def test_native_handoff_only_fires_once_after_complete_matching_post(self):
        from scoped_client import NativeScopedClient, after_worker_write
        client = NativeScopedClient('person-a', 'fixture')
        peer = NativeScopedClient('person-b', 'peer')
        connection = Mock()
        client.connection = peer.connection = Mock(return_value=connection)
        connection.getresponse.side_effect = ConnectionResetError('fixture response lost')
        callback = Mock()
        payload = dict(recipient='fixture', text='fixture')

        def post(account, method, operation, args):
            with self.assertRaises(ConnectionResetError):
                account._exchange('POST', dict(method=method, params=dict(name=operation, arguments=args)))

        with after_worker_write('person-a', 'send_message', payload, callback):
            post(peer, 'tools/call', 'send_message', payload)
            post(client, 'initialize', 'send_message', payload)
            post(client, 'tools/call', 'get_message', payload)
            post(client, 'tools/call', 'send_message', dict(payload, recipient='other'))
            connection.request.side_effect = ConnectionResetError('fixture post incomplete')
            post(client, 'tools/call', 'send_message', payload)
            callback.assert_not_called()
            connection.request.side_effect = None
            post(client, 'tools/call', 'send_message', payload)
            callback.assert_called_once_with()
            post(client, 'tools/call', 'send_message', payload)
        post(client, 'tools/call', 'send_message', payload)
        callback.assert_called_once_with()

    def test_rejected_initialize_closes_response_and_connection(self):
        from scoped_endpoint import NativeScopedClient
        client = NativeScopedClient('person-a', 'fixture')
        conn = Mock()
        client.connection = Mock(return_value=conn)
        response = MagicMock(status=503)
        response.__enter__.return_value = response
        conn.getresponse.return_value = response
        with self.assertRaisesRegex(RuntimeError, 'endpoint rejected request'):
            client.endpoint('person-a', {'list_chats'}).list_tools()
        self.assertEqual(conn.request.call_count, 1)
        response.__exit__.assert_called_once()
        conn.close.assert_called_once()

    def test_delegated_read_rechecks_current_grant_before_returning(self):
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        with TemporaryDirectory() as root:
            registry = Accounts(root)
            a, b = registry.add('First','a'), registry.add('Second','b')
            def permissions(op, args):
                self.assertEqual(op,'account_permissions')
                return {'structuredContent': {'requesting_account':a, 'accounts':[
                    {'account_ref':ref,'role':role,'granted':role!='none'} for ref,_,_,_,role in registry.permission_targets(a)]}}
            read = Mock(return_value={'structuredContent':{'messages':[]}})
            endpoints = [AccountEndpoint(a,{'account_permissions'},lambda:[],permissions),
                         AccountEndpoint(b,{'search_messages'},lambda:[],read)]
            catalog = CloudCatalog(endpoints,registry,[a,b])
            name = 'person_a__delegated_search_messages'
            args = dict(chat_jid='origin',message_id='source',executor_token='x'*40,epoch=1,
                        target_account=b,target_chat='archive',query='address',limit=3)
            with self.assertRaises(ValueError):
                catalog.call_tool(name,args)
            read.assert_not_called()
            registry.set_permission(a,b,'a','b','read')
            self.assertEqual(catalog.call_tool(name,args),read.return_value)
            read.assert_called_once_with('search_messages',dict(chat_jid='archive',query='address',limit=3))
            def revoke(*unused):
                registry.set_permission(a,b,'a','b','none')
                return {'structuredContent':{'messages':['private']}}
            read.side_effect = revoke
            with self.assertRaises(ValueError):
                catalog.call_tool(name,args)

    def test_pair_routes_require_role_and_keep_target_arguments_separate(self):
        registry = Mock()
        registry.generation.side_effect = lambda ref: ref
        registry.deleting.return_value = []
        permissions = Mock()
        target = Mock(return_value={'content':[]})
        a,b = 'person-a','person-b'
        operations = {'resolve_chat_by_name','rank_outgoing_chats','list_active_chats','group_info','send_message','approve_invoked_chat'}
        catalog = CloudCatalog([AccountEndpoint(a,{'account_permissions'},lambda:[],permissions),
                                AccountEndpoint(b,operations,lambda:[
                                    dict(name=k,inputSchema={'type':'object'}) for k in operations],target)],registry,[a,b])
        prefix = 'person_a_on_person_b__'
        self.assertNotIn(prefix+'approve_invoked_chat',catalog.cross_routes)
        args = dict(chat_jid='source',message_id='m',executor_token='a'*40,epoch=1,
                    target_arguments={'name':'Exact contact','chat_type':'contact'})
        for role in ('none','read','write'):
            permissions.return_value = {'structuredContent':dict(requesting_account=a,
                accounts=[dict(account_ref=b,granted=role!='none',role=role)])}
            for op in ('resolve_chat_by_name','rank_outgoing_chats','list_active_chats','group_info','send_message'):
                if op == 'rank_outgoing_chats':
                    args['target_arguments'] = {'since':100,'until':200}
                if op == 'group_info':
                    args['target_arguments'] = {'chat_jid':'group@g.us'}
                allowed = role=='write' or role=='read' and op!='send_message'
                target.reset_mock()
                if allowed:
                    catalog.call_tool(prefix+op,args)
                    target.assert_called_once_with(op,args['target_arguments'])
                else:
                    with self.assertRaises(ValueError):
                        catalog.call_tool(prefix+op,args)
                    target.assert_not_called()

    def test_delegated_permission_requests(self):
        registry = Mock()
        registry.generation.side_effect = lambda ref: ref
        registry.deleting.return_value = []
        checks, target = Mock(), Mock()
        ops = {'request_chat_permissions','request_named_chat_read'}
        routes = CloudCatalog([AccountEndpoint('person-a',{'account_permissions'},lambda:[],checks),
                              AccountEndpoint('person-b',ops,lambda:[],target)],registry,['person-a','person-b'])
        origin = dict(chat_jid='origin',message_id='source',executor_token='x'*40,epoch=1)
        self.assertNotIn('person_a_on_person_b__request_named_chat_read', routes.cross_routes)
        self.assertIn('person_b__request_named_chat_read', routes.routes)
        for role in ('none','read','write'):
            checks.return_value = {'structuredContent':dict(requesting_account='person-a',
                accounts=[dict(account_ref='person-b',granted=role!='none',role=role)])}
            for operation in ('read','write','send_text'):
                payload = dict(alias='fixture',operations=[operation])
                target.reset_mock()
                args = dict(origin,target_arguments=payload)
                route = 'person_a_on_person_b__request_chat_permissions'
                if role=='write' or role==operation=='read':
                    routes.call_tool(route,args)
                    target.assert_called_once_with('request_chat_permissions',payload)
                else:
                    with self.assertRaises(ValueError):
                        routes.call_tool(route,args)
                    target.assert_not_called()

    def test_pair_denial_points_to_paired_request_then_dashboard(self):
        registry = Mock()
        registry.generation.side_effect = lambda ref:ref
        registry.deleting.return_value = []
        permissions = Mock(return_value={'structuredContent':dict(requesting_account='person-a',
            accounts=[dict(account_ref='person-b',granted=True,role='read')])})
        target = Mock(side_effect=[{'isError':True,'structuredContent':{'error_code':'READ_NOT_GRANTED'}},
                                   {'structuredContent':{'operations':{'read':'pending'}}}])
        catalog = CloudCatalog([AccountEndpoint('person-a',{'account_permissions'},lambda:[],permissions),
            AccountEndpoint('person-b',{'named_chat_read_status','request_chat_permissions'},lambda:[],target)],
            registry,['person-a','person-b'])
        origin = dict(chat_jid='origin',message_id='m',executor_token='x'*40,epoch=1)
        alias = 'CHAT_'+'a'*32
        prefix = 'person_a_on_person_b__'
        denial = catalog.call_tool(prefix+'named_chat_read_status',dict(origin,target_arguments={'alias':alias}))
        step = denial['structuredContent']['next_step']
        self.assertEqual(step['tool'],prefix+'request_chat_permissions')
        pending = catalog.call_tool(step['tool'],dict(origin,**step['arguments']))
        self.assertEqual(pending['structuredContent']['next_step']['target_account'],'person-b')
        self.assertIn('bell',pending['structuredContent']['next_step']['instruction'])

    def test_audio_document_through_shared_route(self):
        from scoped_endpoint import NativeScopedClient
        client = NativeScopedClient('person-a', 'fixture')
        header = b'OggS' + bytes(22) + bytes([1, 19]) + b'OpusHead' + bytes(11)
        blob = base64.b64encode(header).decode()
        args = {'chat_jid': 'fixture', 'message_id': 'attachment'}
        resource = {'type': 'resource', 'resource': {'mimeType': 'audio/ogg', 'blob': blob}}
        client.request = Mock(return_value={'content': [resource]})
        route = CloudCatalog([client.endpoint('person-a', ['get_media'])])
        result = route.call_tool('person_a__get_media', args)
        self.assertEqual(result['content'], [{'type': 'audio', 'mimeType': 'audio/ogg', 'data': blob}])
        client.request.assert_called_once_with('tools/call', {'name': 'get_media', 'arguments': args})
        fallback = route.call_tool('person_a__get_media', {**args, 'audio_output': 'base64'})
        payload = json.loads(fallback['content'][0]['text'])
        self.assertEqual(base64.b64decode(payload['base64']), header)
        self.assertEqual(payload['bytes'], len(header))
        client.request.assert_called_with('tools/call', {'name': 'get_media', 'arguments': args})
        resource['resource']['blob'] = 'invalid'
        self.assertEqual(route.call_tool('person_a__get_media', args)['content'], [resource])

    def test_audio_fallback_limits_and_worker_denial(self):
        from scoped_endpoint import NativeScopedClient
        client = NativeScopedClient('person-a', 'fixture')
        client.request = Mock()
        route = client.endpoint('person-a', ['get_media'])
        args = {'chat_jid': 'fixture', 'message_id': 'attachment', 'audio_output': 'base64'}
        for size in (65536, 65537, 196608, 196609, 196611):
            with self.subTest(size=size):
                encoded = base64.b64encode(bytes(size)).decode()
                client.request.return_value = {'content': [{'type': 'audio', 'mimeType': 'audio/ogg', 'data': encoded}]}
                if size <= 196608:
                    block = route.call_tool('get_media', args)['content'][0]
                    self.assertEqual(json.loads(block['text'])['bytes'], size)
                else:
                    with self.assertRaisesRegex(ValueError, 'exceeds 192 KiB'):
                        route.call_tool('get_media', args)
        denied = {'isError': True, 'content': [{'type': 'text', 'text': 'outside approved scope'}]}
        client.request.return_value = denied
        self.assertEqual(route.call_tool('get_media', args), denied)

    def test_account_directory_is_local_scoped_and_generation_bound(self):
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        with TemporaryDirectory() as tmp:
            accounts = Accounts(tmp)
            a = accounts.add('Example א', 'one')
            accounts.add('Unbound', 'two')
            endpoint = AccountEndpoint(a, {'typing'}, lambda: [], Mock())
            catalog = CloudCatalog([endpoint], accounts, [a])
            self.assertIn('list_accounts', [tool['name'] for tool in catalog.list_tools()])
            def entries():
                return catalog.call_tool('list_accounts', {})['structuredContent']['accounts']
            self.assertEqual(entries(), [dict(account_ref=a, display_name='Example א', tool_prefix='person_a__')])
            with self.assertRaises(ValueError):
                catalog.call_tool('list_accounts', {'account_ref': a})
            accounts.begin_delete(a, 'one')
            self.assertEqual(entries(), [])
            accounts.finish_delete(a)
            self.assertEqual(accounts.add('Replacement', 'three'), a)
            self.assertEqual(entries(), [])
            endpoint.call_tool.assert_not_called()

    def test_single_action_returns_decision_without_a_permission_probe(self):
        from grok_runtime import GrokRuntime
        send = Mock()
        catalog = CloudCatalog([AccountEndpoint('person-a',
            {'write_approved_chat','request_chat_permissions','list_messages'},lambda:[],send)])
        alias='CHAT_'+'1'*32
        args=dict(alias=alias,operation='send_media',arguments=dict(kind='document',data='QUJD'))
        for runtime in (catalog, GrokRuntime(catalog)):
            for outcome, expected in [
                    (dict(id='m',status='sent'), 'allowed'),
                    (dict(error_code='WRITE_NOT_GRANTED'), 'denied'),
                    (dict(error_code='INVALID_ARGUMENT'), None),
                    (dict(error_code='ACCOUNT_SERVICE_UNAVAILABLE'), None),
                    (dict(id='m',status='unknown'), None),
                    (dict(state='cancelled',reason_code='cancelled_by_user'), None),
                    (dict(state='receiving',job='fixture'), None)]:
                send.reset_mock()
                send.return_value=dict(isError='error_code' in outcome,structuredContent=outcome)
                reply=runtime.call_tool('person_a__write_approved_chat',args)
                send.assert_called_once_with('write_approved_chat',args)
                data=reply['structuredContent']
                self.assertEqual(data.get('chat_permission'),expected)
                if expected:
                    self.assertEqual(json.loads(reply['content'][0]['text']),data)
                else:
                    self.assertEqual(data,outcome)
            send.reset_mock()
            send.return_value=dict(structuredContent={'messages':[],'alias':alias})
            page=runtime.call_tool('person_a__list_messages',dict(chat_jid=alias,limit=1))
            self.assertEqual(page['structuredContent']['chat_permission'],'allowed')
            send.assert_called_once_with('list_messages',dict(chat_jid=alias,limit=1))

    def test_qualified_discovery_and_calls(self):
        calls = []
        def endpoint(ref, tools):
            return AccountEndpoint(ref, frozenset(tools),
                lambda: [{'name': t, 'inputSchema': {'type': 'object'}} for t in ['list_messages','edit_message']],
                lambda name, args: calls.append((ref, name, args)))
        catalog = CloudCatalog([endpoint('person-a',['list_messages','edit_message']),
                                endpoint('person-b',['list_messages'])])
        self.assertEqual([t['name'] for t in catalog.list_tools()],
                         ['person_a__list_messages','person_a__edit_message','person_b__list_messages'])
        for name, args in [('list_messages',{}),('person_j__list_messages',{}),
                           ('person_b__edit_message',{}),
                           ('person_a__list_messages',{'account_ref':'person-b'})]:
            with self.assertRaises(ValueError):
                catalog.call_tool(name, args)
        self.assertEqual(calls, [])
        catalog.call_tool('person_b__list_messages', {'limit': 3})
        self.assertEqual(calls, [('person-b','list_messages',{'limit': 3})])
        with self.assertRaises(ValueError):
            CloudCatalog([endpoint('person-a',[]),endpoint('person-a',[])])


if __name__ == '__main__':
    unittest.main()
