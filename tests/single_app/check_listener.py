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
    def assert_tool_failure(self, reply):
        self.assertNotIn('error', reply)
        result = reply['result']
        self.assertIs(result['isError'], True)
        details = result['structuredContent']
        self.assertRegex(details['error_code'], r'^[A-Z][A-Z0-9_]+$')
        self.assertIsInstance(details['reason'], str)
        self.assertTrue(details['reason'])
        self.assertEqual(result['content'][0]['type'], 'text')
        self.assertEqual(json.loads(result['content'][0]['text']), details)
        self.assertNotIn('private-fixture', str(reply))
        return details['reason']

    def test_request_boundaries(self):
        from unittest.mock import Mock, patch
        from scoped_client import ScopedClient
        from responder_context import request_trace
        from cloud_listener import Handler
        from hashlib import sha256
        worker = object.__new__(ScopedClient)
        catalog = Mock()
        catalog.call_tool.side_effect = lambda *_: worker.request('tools/call', dict(
            name='send_message', arguments=dict(recipient='private-fixture', text='private-fixture')))
        secret = secrets.token_hex(24)
        with CloudServer(0, secret, catalog) as server:
            def execute(delivery):
                worker._exchange = Mock(side_effect=[(None, 'session'), (None, 'session'), delivery, (None, None)])
                handler = Thread(target=server.handle_request)
                with patch('builtins.print') as log, closing(HTTPConnection('127.0.0.1', server.server_port, timeout=5)) as client:
                    handler.start()
                    client.request('POST', '/mcp', json.dumps(dict(jsonrpc='2.0', id='private-fixture',
                        method='tools/call', params=dict(name='person_a__send_approved_chat_text'))),
                        {'Authorization':'Bearer '+secret, 'Content-Type':'application/json',
                         'X-Request-ID':'private-fixture','CF-Ray':'ignore me'})
                    response = client.getresponse()
                    response.read()
                    handler.join(5)
                    rows = [json.loads(call.args[0]) for call in log.call_args_list]
                self.assertNotIn('private-fixture', str(rows))
                self.assertNotIn(secret, str(rows))
                self.assertEqual({r['request_id'] for r in rows}, {response.getheader('X-MCP-Request-ID')})
                self.assertEqual(rows[1]['edge_id_hash'], sha256(b'private-fixture').hexdigest()[:24])
                self.assertNotIn('ray_hash',rows[1])
                stages = [r.get('stage') for r in rows]
                self.assertEqual(stages[:4], ['awaiting_headers','headers_received','body_parsed','dispatch'])
                self.assertEqual(rows[3]['operation'],'person_a__send_approved_chat_text')
                self.assertEqual(stages[-2:], ['response','response_written'])
                return rows
            for dest, expected in [('private-fixture',True), ('wrong',False)]:
                rows = execute((dict(structuredContent=dict(chat_jid=dest, from_me=True, id='private-fixture')),None))
                self.assertEqual([r['matched'] for r in rows if r.get('stage')=='worker_receipt'],[expected])
            rows = execute(TimeoutError('private-fixture'))
            self.assertEqual([r['phase'] for r in rows if r.get('stage')=='worker_failed'],['operation'])
            self.assertNotIn('worker_receipt', str(rows))
        self.assertIsNone(request_trace.get())
        handler = object.__new__(Handler)
        handler.begin_trace()
        handler.trace = Mock()
        handler._write_response = Mock(side_effect=BrokenPipeError())
        with self.assertRaises(BrokenPipeError):
            handler.respond(200)
        self.assertEqual([c.args[0] for c in handler.trace.call_args_list], ['response','response_write_failed'])

    def test_native_read_startup(self):
        from unittest.mock import Mock, patch
        from named_chat_reads import ApprovedChatReads
        from codex_sends import WorkerTextClient
        source = Mock(ref='person-a')
        worker = Mock(token='synthetic')
        def read():
            return ApprovedChatReads.read_native(source, 'list_messages', ('person-a','generation','alias'),
                                                 '111@g.us', dict(limit=1), None)
        with patch('named_chat_reads.time.sleep') as sleep, patch('builtins.print') as log, \
                patch.object(WorkerTextClient, '_exchange') as exchange:
            source._authorized_worker.return_value = worker
            exchange.side_effect = [ConnectionRefusedError('private'), ({},'session'), (None,'session'),
                                    ({'ok':True},'session'), (None,None)]
            self.assertTrue(read()['ok'])
            self.assertEqual(source._authorized_worker.call_count, 3)
            self.assertEqual(sum((c.args[1] or {}).get('method')=='tools/call' for c in exchange.call_args_list),1)
            sleep.assert_called_once()
            self.assertNotIn('private',str(log.call_args_list))
            for error, calls in [(TimeoutError,1),(RuntimeError,1),(ConnectionRefusedError,2)]:
                exchange.reset_mock()
                exchange.side_effect = error
                self.assertEqual(read()['structuredContent']['error_code'],'WORKER_READ_UNAVAILABLE')
                self.assertEqual(exchange.call_count,calls)
            exchange.side_effect = [({},'session'),(None,'session'),ConnectionRefusedError(),(None,None)]
            with self.assertRaises(ConnectionRefusedError):
                read()
            exchange.side_effect = ConnectionRefusedError
            source._authorized_worker.side_effect = [worker,None]
            self.assertEqual(read()['structuredContent']['error_code'],'READ_NOT_GRANTED')
            with self.assertRaises(ConnectionRefusedError):
                WorkerTextClient('person-a','synthetic').request('tools/call',dict(name='send_message',arguments={}))

    def test_guidance_for_read_failures_only(self):
        from unittest.mock import Mock
        token = secrets.token_hex(32)
        catalog = Mock()
        server = CloudServer(0, token, catalog)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            def call(name, **args):
                request = dict(jsonrpc='2.0', id=1, method='tools/call', params=dict(name=name, arguments=args))
                with closing(HTTPConnection(*server.server_address, timeout=3)) as http:
                    http.request('POST', '/mcp', json.dumps(request), {'Authorization':'Bearer '+token,
                                                                        'Content-Type':'application/json'})
                    return json.load(http.getresponse())

            media = 'person_a__get_approved_chat_media'
            catalog.call_tool.side_effect = ValueError('private-fixture')
            denied = call(media)['result']
            self.assertTrue(denied['isError'])
            self.assertEqual(denied['structuredContent']['error_code'], 'SCOPE_OR_INPUT_REJECTED')
            self.assertNotIn('private-fixture', str(denied))
            catalog.call_tool.side_effect = None
            for code, phrase in [('VIDEO_TOO_LARGE', 'compressed clip'),
                                 ('MEDIA_INLINE_TOO_LARGE', 'inline attachment limit'),
                                 ('VIDEO_SOURCE_UNAVAILABLE', 'does not prove'),
                                 ('VIDEO_DOWNLOAD_TIMEOUT', 'confirmed reason')]:
                value = dict(error_code=code, limit_bytes=100)
                original = dict(isError=True, structuredContent=value, content=[dict(type='text', text=json.dumps(value))])
                catalog.call_tool.return_value = original
                reply = call(media)['result']
                self.assertEqual(reply['structuredContent'], value)
                self.assertEqual(reply['content'][:-1], original['content'])
                hint = reply['content'][-1]['text']
                self.assertIn(phrase, hint)
                self.assertIn('accepted owner request', hint)
                self.assertIn('original lease', hint)
            for op in ('invocation_start', 'invocation_finish', 'invocation_finish_status', 'write_approved_chat'):
                self.assertEqual(call('person_b__'+op)['result'], original)
            for error in (True, False):
                pending = dict(isError=error, structuredContent=dict(error_code='VIDEO_PREPARING'), content=[])
                catalog.call_tool.return_value = pending
                self.assertEqual(call(media)['result'], pending)
            from unittest.mock import patch
            import voice_outcome
            server.dot = True
            import base64, hashlib
            from grok_runtime import GrokRuntime
            catalog.context_sync = None
            catalog.list_tools.return_value = []
            catalog.routes = {media: object()}
            grok = GrokRuntime(catalog)
            self.assertIn('check_audio_transfer', [t['name'] for t in grok.list_tools()])
            for reply in (grok.call_tool('check_audio_transfer', dict(byte_limit=5242880)),
                          call('check_audio_transfer', byte_limit=5242880)['result']):
                payload = reply['structuredContent']
                raw = base64.b64decode(payload['base64'], validate=True)
                self.assertEqual(len(raw), 5242880)
                self.assertEqual(hashlib.sha256(raw).hexdigest(), payload['sha256'])
                self.assertEqual(payload['sha256'], payload['chunk_sha256'])
            self.assert_tool_failure(call('check_audio_transfer', byte_limit=5242881))
            catalog.routes = {}
            self.assertNotIn('check_audio_transfer', [t['name'] for t in grok.list_tools()])
            self.assertEqual(call('check_audio_playback',byte_limit=8192)['result']['structuredContent']['byte_count'],8192)
            self.assert_tool_failure(call('check_audio_playback',byte_limit=999999))
            wide = call('check_audio_playback',byte_limit=196608)['result']['structuredContent']
            self.assertEqual(wide['next_byte_offset'],196608)
            self.assertEqual(len(base64.b64decode(wide['audio_base64'],validate=True)),196608)
            full = bytearray()
            while True:
                result = call('check_audio_playback',byte_offset=len(full))['result']
                sample = result['structuredContent']
                self.assertNotIn('audio_base64',str(result['content']))
                data = base64.b64decode(sample['audio_base64'],validate=True)
                self.assertEqual(len(data),sample['byte_count'])
                self.assertEqual(hashlib.sha256(data).hexdigest(),sample['chunk_sha256'])
                full.extend(data)
                if sample['part_complete']:
                    break
                self.assertEqual(sample['next_byte_offset'],len(full))
            self.assertGreater(len(full),96*1024)
            self.assertTrue(full.startswith(b'OggS'))
            self.assertEqual(len(full),sample['part_bytes'])
            self.assertEqual(hashlib.sha256(full).hexdigest(),sample['part_sha256'])
            self.assert_tool_failure(call('check_audio_playback',path='private'))
            for hidden in ('person_a__transcribe_message','person_a_on_person_b__transcribe_message'):
                self.assert_tool_failure(call(hidden))
            for server.dot in (False, True):
                for name in voice_outcome.HA_INVOCATION:
                    catalog.call_tool.reset_mock()
                    self.assert_tool_failure(call(name))
                    catalog.call_tool.assert_not_called()
            for name in voice_outcome.DIRECT:
                for server.dot in (False, True):
                    for body,expected in [
                            (dict(state='authorized'), 'authorized'),
                            (dict(state='reported'), 'reported'),
                            (dict(audio_base64='private-fixture',part_complete=True), 'part_ready'),
                            (dict(audio_base64='private-fixture',part_complete=False), 'page'),
                            (dict(state='private-fixture'), 'ready')]:
                        catalog.call_tool.return_value = dict(structuredContent=dict(body,part_sha256='private-fixture'))
                        with patch('builtins.print') as trace:
                            call(name)
                        rows = [json.loads(c.args[0]) for c in trace.call_args_list]
                        self.assertEqual([r['state'] for r in rows if r.get('stage') == 'voice_result'],[expected])
                        self.assertNotIn('private-fixture',str(rows))
                for code,stage in [('AUDIO_FORMAT_UNSUPPORTED','format'),
                                   ('VIDEO_TOO_LARGE','download'),('NO_AUDIO_STREAM','format'),
                                   ('VIDEO_AUDIO_FAILED','decode'),
                                   ('AUDIO_RUN_ACTIVE','capacity'),
                                   ('AUDIO_SOURCE_UNAVAILABLE_AT_WORKER','download'),
                                   ('WHISPER_TIMEOUT','recognition'),('private-fixture','processing')]:
                    catalog.call_tool.return_value = dict(isError=True, structuredContent=dict(
                        error_code=code, text='private-fixture'), content=[])
                    with patch('builtins.print') as trace:
                        reply = call(name)['result']
                    self.assertFalse(reply['isError'])
                    self.assertEqual(reply['structuredContent']['state'],'failed')
                    self.assertEqual(reply['structuredContent']['failed_stage'],stage)
                    self.assertNotIn('private-fixture',str(trace.call_args_list)+str(reply))
                    self.assertIn(reply['structuredContent']['error_code'],str(trace.call_args_list))
                pending = dict(isError=False, structuredContent=dict(state='processing',
                    error_code='TRANSCRIPTION_PREPARING',retry_after_seconds=10),content=[])
                catalog.call_tool.return_value = pending
                self.assertEqual(call(name)['result'],pending)
            server.dot = False
            catalog.call_tool.side_effect = OSError('private-fixture')
            for name, language, phrase in [(media, 'en', 'cause is unknown'),
                                           ('person_b__transcribe_message', 'he', 'בקשת בעל החשבון')]:
                reply = call(name, language=language)
                self.assertIn('Account service unavailable', self.assert_tool_failure(reply))
                self.assertIn(phrase, reply['result']['content'][-1]['text'])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_paired_finish_validation_is_specific_without_leaking_values(self):
        from unittest.mock import Mock
        token = secrets.token_hex(32)
        catalog = Mock()
        server = CloudServer(0,token,catalog)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            for reason,expected in [
                    ('Expected AI-identified final response','FINISH_INPUT_INVALID'),
                    ('Use checkpoint_revision returned by invocation_start','FINISH_INPUT_INVALID'),
                    ('private-fixture','SCOPE_OR_INPUT_REJECTED')]:
                catalog.call_tool.side_effect = ValueError(reason)
                request = dict(jsonrpc='2.0', id=1, method='tools/call',
                               params=dict(name='paired_phone__invocation_finish', arguments={}))
                with closing(HTTPConnection(*server.server_address, timeout=3)) as http:
                    http.request('POST','/mcp',json.dumps(request),{'Authorization':'Bearer '+token,
                                                                    'Content-Type':'application/json'})
                    response = json.load(http.getresponse())
                self.assert_tool_failure(response)
                reply = response['result']
                self.assertEqual(reply['structuredContent']['error_code'],expected)
                if expected=='FINISH_INPUT_INVALID':
                    self.assertEqual(reply['structuredContent']['reason'],reason)
                self.assertNotIn('private-fixture',str(reply))
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_malformed_worker_receipt_reports_service_failure(self):
        from http.client import IncompleteRead
        from unittest.mock import MagicMock
        from scoped_client import NativeScopedClient

        token = secrets.token_hex(32)
        client = NativeScopedClient('person-a', 'worker-fixture')
        conn = MagicMock()
        client.connection = lambda: conn
        endpoint = client.endpoint('person-a', {'write_approved_chat'})
        operation = 'person_a__write_approved_chat'
        server = CloudServer(0, token, CloudCatalog([endpoint]))
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            for mime, raw, missing in [
                    ('application/json', b'{private-fixture', 0),
                    ('text/event-stream', b'data: \xff\n\n', 0),
                    ('application/json', b'{"jsonrpc":"2.0","id":2,"result":{}}', 8),
                    ('application/json', IncompleteRead(b'private-fixture'), 0)]:
                with self.subTest(mime=mime, raw=raw):
                    def response(data, content_type, remaining=0):
                        item = MagicMock(status=200)
                        item.__enter__.return_value = item
                        item.getheader.side_effect = lambda key, default=None: content_type if key == 'Content-Type' else default
                        if isinstance(data, bytes):
                            item.read.return_value = data
                            item.length = len(data) + remaining
                        else:
                            item.read.side_effect = data
                        return item
                    conn.reset_mock()
                    conn.getresponse.side_effect = [
                        response(b'{"jsonrpc":"2.0","id":1,"result":{}}', 'application/json'),
                        response(b'', 'application/json'), response(raw, mime, missing)]
                    request = dict(jsonrpc='2.0', id=1, method='tools/call', params=dict(name=operation, arguments={}))
                    with closing(HTTPConnection(*server.server_address, timeout=3)) as http:
                        http.request('POST', '/mcp', json.dumps(request), {'Authorization': 'Bearer ' + token,
                                                                          'Content-Type': 'application/json'})
                        reply = json.load(http.getresponse())
                    self.assertIn('Check status', self.assert_tool_failure(reply))
                    self.assertNotIn('private-fixture', str(reply))
                    self.assertEqual([json.loads(c.args[2])['method'] for c in conn.request.call_args_list],
                                     ['initialize', 'notifications/initialized', 'tools/call'])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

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
        def post(method, params, credential=token, *, origin=None):
            with closing(HTTPConnection(*server.server_address, timeout=3)) as conn:
                headers = {'Content-Type':'application/json'}
                if credential:
                    headers['Authorization'] = 'Bearer ' + credential
                if origin:
                    headers['Origin'] = origin
                conn.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':1,'method':method,'params':params}),headers)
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
            denied, dispatch, response = [r for r in map(json.loads,logs.getvalue().splitlines())
                                          if r['stage'] in ('dispatch', 'response')]
            self.assertEqual((denied['authentication'],denied['http_status'],denied['operation']),('invalid',401,'unknown'))
            self.assertEqual((dispatch['stage'],response['category']),('dispatch','SCOPE_OR_INPUT_REJECTED'))
            self.assertEqual(dispatch['request_id'],response['request_id'])
            self.assertNotIn('private-test',logs.getvalue())
            self.assertNotIn(token,logs.getvalue())
            for operation in ('person_b__group_info','person_a__list_active_chats','automation_revision'):
                safe_log = StringIO()
                with redirect_stdout(safe_log):
                    post('tools/call',dict(name=operation,arguments={'invalid':'private-test'}))
                row = json.loads(safe_log.getvalue().splitlines()[-1])
                self.assertEqual((row['operation'],row['authentication']), (operation,'accepted'))
                self.assertNotIn('private-test',safe_log.getvalue())
            import base64
            info = post('initialize',{'protocolVersion':'2025-11-25'})[1]['result']['serverInfo']
            assert f'version: "{info["version"]}"' in Path(__file__).resolve().parents[2].joinpath('whatsapp_mcp/config.yaml').read_text()
            self.assertEqual(info['title'], 'WhatsApp MCP Connectivity')
            self.assertEqual(base64.b64decode(info['icons'][0]['src'].split(',',1)[1]), (Path(__file__).resolve().parents[2]/'whatsapp_mcp/icon.png').read_bytes())
            self.assertNotIn('icons', post('initialize',{'protocolVersion':'2025-03-26'})[1]['result']['serverInfo'])
            self.assertEqual(len(post('tools/list',{})[1]['result']['tools']),3)
            for forbidden in ('person_b__health','person_b__list_messages','automation_save','list_accounts'):
                self.assert_tool_failure(post('tools/call',{'name':forbidden},requester)[1])
            self.assertEqual(post('tools/list',{},requester)[1]['result']['tools'],[])
            self.assertEqual(calls,[])
            for params in ({'name':'health'}, {}, {'name': ['private-fixture']},
                           {'name':'person_b__health', 'arguments':['private-fixture']}):
                status, reply = post('tools/call', params)
                self.assertEqual(status, 200)
                self.assert_tool_failure(reply)
            self.assertEqual(calls,[])
            self.assertEqual(post('tools/call',{'name':'person_b__health'})[1]['result']['structuredContent']['account'],'person-b')
            self.assertEqual(calls,[('person-b','health')])
            from automation_library import AutomationLibrary
            catalog.library = AutomationLibrary(accounts, [a, b])
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO dot_automations VALUES(?,?,?,?)',
                           ('private-hidden', 1, json.dumps({a:'retired-generation'}), '{}'))
                db.execute('INSERT INTO automation_digests VALUES(?,?,?,?,NULL)',
                           ('private-hidden', 1, 'hidden', 'hidden'))
            # A negative lookup is ordinary data in the authenticated library view.
            for operation in ('automation_revision', 'automation_get', 'checkpoint_get'):
                lookup = dict(name=operation, arguments={'key': 'private-missing'})
                status, reply = post('tools/call', lookup)
                self.assertEqual(status, 200)
                self.assertNotIn('error', reply)
                result = reply['result']
                self.assertIs(result['isError'], False)
                self.assertEqual(result['structuredContent'], dict(state='not_found', found=False,
                    reason='No matching automation in the current library view.'))
                self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
                hidden = dict(name=operation, arguments={'key': 'private-hidden'})
                self.assertEqual(post('tools/call', hidden), (status, reply))
                self.assertEqual(post('tools/call', lookup, 'wrong-credential'), (401, None))
                self.assertEqual(post('tools/call', lookup, None), (401, None))
                self.assertEqual(post('tools/call', lookup, origin='https://example.invalid'), (403, None))
                self.assert_tool_failure(post('tools/call', dict(name=operation, arguments={}))[1])
            status, reply = post('tools/call', {'name': 'automation_lease', 'arguments': {
                'key': 'example', 'operation': 'release', 'epoch': 1,
                'executor_token': {'private-fixture': True}}})
            self.assertEqual(status, 200)
            self.assertIn('executor_token', self.assert_tool_failure(reply))
            self.assertNotIn('private-fixture', str(reply))
            _, after = post('tools/call', {'name': 'automation_list', 'arguments': {'summary': True}})
            self.assertEqual(json.loads(after['result']['content'][0]['text'])['automations'], [])
            # A visible automation without a saved checkpoint is distinct from a missing key.
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO dot_automations VALUES(?,?,?,?)',
                           ('visible', 1, json.dumps({a:'original-a'}), '{}'))
            status, reply = post('tools/call', dict(name='checkpoint_get', arguments={'key':'visible'}))
            self.assertEqual(status, 200)
            self.assertFalse(reply['result'].get('isError'))
            self.assertEqual(json.loads(reply['result']['content'][0]['text']),
                             dict(checkpoint_revision=0, checkpoint={}, actions=[]))
            self.assertEqual(post('unknown-method', {})[1]['error']['code'], -32601)
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
