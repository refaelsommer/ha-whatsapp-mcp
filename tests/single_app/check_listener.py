from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import sys
from threading import Event, Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from cloud_catalog import AccountEndpoint, CloudCatalog
from cloud_listener import CloudServer


class CloudListener(unittest.TestCase):
    def test_start_boundaries(self):
        from unittest.mock import Mock, patch
        from cloud_listener import Handler
        token = secrets.token_hex(32)
        entered, release = Event(), Event()
        catalog = Mock(context_sync=None)
        def slow(tool, args):
            entered.set()
            if not release.wait(3):
                raise RuntimeError('mock timeout')
            return {'content': [], 'structuredContent': {'source_text':'private-reply'}}
        catalog.call_tool.side_effect = slow
        server = CloudServer(0, token, catalog)
        thread = Thread(target=server.serve_forever)
        thread.start()
        def call(prefix):
            with closing(HTTPConnection(*server.server_address, timeout=5)) as http:
                params = dict(name=prefix+'__invocation_start', arguments={'event_ref':'private-source'})
                http.request('POST','/mcp',json.dumps(dict(jsonrpc='2.0',id=1,method='tools/call',params=params)),
                             {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                return json.load(http.getresponse())
        try:
            for prefix in ['person_a','person_b','paired_phone']:
                entered.clear()
                release.clear()
                written = Event()
                def observe(line, **kwargs):
                    if json.loads(line)['stage'] == 'write_returned':
                        written.set()
                with patch('builtins.print', side_effect=observe) as trace:
                    replies = []
                    client = Thread(target=lambda: replies.append(call(prefix)))
                    client.start()
                    try:
                        self.assertTrue(entered.wait(2))
                        self.assertEqual([json.loads(c.args[0])['stage'] for c in trace.call_args_list], ['dispatch'])
                    finally:
                        release.set()
                        client.join(6)
                    self.assertTrue(written.wait(2))
                    self.assertEqual(replies[0]['result']['structuredContent']['source_text'],'private-reply')
                    rows = [json.loads(c.args[0]) for c in trace.call_args_list]
                    self.assertEqual([r['stage'] for r in rows],['dispatch','catalog_returned','response','write_returned'])
                    self.assertEqual(len({r['request_id'] for r in rows}),1)
                    self.assertTrue(all(r['operation']==prefix+'__invocation_start' for r in rows))
                    self.assertNotIn('private-',str(rows))
                    self.assertNotIn(token,str(rows))
            handler = Mock(trace_operation='person_a__invocation_start',trace_preflight=False)
            handler.write_response.side_effect = BrokenPipeError('private-failure')
            with self.assertRaises(BrokenPipeError):
                Handler.respond(handler, 200, {'result':{}})
            self.assertEqual([c.args[0] for c in handler.trace.call_args_list],['response','write_failed'])
            self.assertNotIn('private-',str(handler.trace.call_args_list))
        finally:
            release.set()
            server.shutdown()
            thread.join()
            server.server_close()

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
            for name in voice_outcome.DIRECT:
                for refusal in (False,True):
                    catalog.call_tool.side_effect = ValueError('private-source') if refusal else None
                    catalog.call_tool.return_value = {'structuredContent':{'state':'preflight','notice_confirmed':True}}
                    written = Event()
                    def observe(line, **kwargs):
                        if json.loads(line)['stage']=='write_returned':
                            written.set()
                    with patch('builtins.print',side_effect=observe) as logs:
                        call(name,progress_action='preflight',event_ref='private-source')
                        self.assertTrue(written.wait(2))
                    rows = [json.loads(c.args[0]) for c in logs.call_args_list]
                    self.assertEqual([r['stage'] for r in rows], ['dispatch'] +
                        ([] if refusal else ['catalog_returned','voice_result']) + ['response','write_returned'])
                    self.assertEqual(rows[0]['voice_action'],'preflight')
                    self.assertEqual(len({r['request_id'] for r in rows}),1)
                    self.assertNotIn('private-source',str(rows))
                    self.assertNotIn(token,str(rows))
            catalog.call_tool.side_effect = None
            import base64, hashlib
            self.assertEqual(call('check_audio_playback',byte_limit=8192)['result']['structuredContent']['byte_count'],8192)
            self.assertIn('error',call('check_audio_playback',byte_limit=999999))
            with patch('builtins.print') as fixture_trace:
                wide = call('check_audio_playback',byte_limit=196608)['result']['structuredContent']
                call('check_audio_playback',byte_limit=196608,byte_offset=wide['next_byte_offset'])
                self.assertIn('error',call('check_audio_playback',path='private-fixture'))
            rows = [json.loads(c.args[0]) for c in fixture_trace.call_args_list]
            self.assertEqual([r['state'] for r in rows if r['stage']=='voice_fixture'], ['page','last_page'])
            self.assertTrue(all(r['operation']=='check_audio_playback' for r in rows))
            for hidden in ('private-fixture','audio_base64',wide['part_sha256'],wide['audio_base64'][:32],token):
                self.assertNotIn(hidden,str(rows))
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
            self.assertIn('error',call('check_audio_playback',path='private'))
            for hidden in ('person_a__transcribe_message','person_a_on_person_b__transcribe_message'):
                self.assertIn('error',call(hidden))
            for name in voice_outcome.INVOCATION_TOOLS:
                server.dot = name not in voice_outcome.DIRECT
                catalog.call_tool.reset_mock()
                self.assertIn('error',call(name))
                catalog.call_tool.assert_not_called()
                server.dot = not server.dot
                if server.dot:
                    for action,stage,expected in (
                            ('recognized','recognition','recognized'), ('gap','recognition','gap'),
                            ('translating','translate','translating'), ('stopped','stop_decode','stopped'),
                            ('private-fixture','recognition','unclassified'),
                            ('recognized','private-fixture','unclassified')):
                        digest = 'd' * 64
                        result = dict(state='reported', stage=stage, part=0, part_sha256=digest)
                        catalog.call_tool.return_value = dict(structuredContent=result)
                        with patch('builtins.print') as trace:
                            for part,echo in ((0,digest),(1,digest),(0,'a'*64)):
                                call(name, progress_action=action, part=part, part_sha256=echo)
                        rows = [json.loads(c.args[0]) for c in trace.call_args_list]
                        self.assertEqual([r['report_kind'] for r in rows if r.get('stage')=='voice_result'],
                                         [expected,'unclassified','unclassified'])
                        for hidden in ('private-fixture',digest,'part_sha256'):
                            self.assertNotIn(hidden,str(rows))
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
            msg = call(media)['error']['message']
            self.assertIn('Account service unavailable', msg)
            self.assertIn('cause is unknown', msg)
            self.assertNotIn('private-fixture', msg)
            self.assertIn('בקשת בעל החשבון', call('person_b__transcribe_message', language='he')['error']['message'])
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
                    reply = json.load(http.getresponse())['result']
                self.assertTrue(reply['isError'])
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
                    self.assertEqual(reply['error']['code'], -32603)
                    self.assertIn('Check status', reply['error']['message'])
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
            from automation_library import AutomationLibrary
            catalog.library = AutomationLibrary(accounts, [a, b])
            status, reply = post('tools/call', {'name': 'automation_lease', 'arguments': {
                'key': 'example', 'operation': 'release', 'epoch': 1,
                'executor_token': {'private-fixture': True}}})
            self.assertEqual(status, 200)
            self.assertEqual(reply['error']['code'], -32602)
            self.assertIn('executor_token', reply['error']['message'])
            self.assertNotIn('private-fixture', str(reply))
            _, after = post('tools/call', {'name': 'automation_list', 'arguments': {'summary': True}})
            self.assertEqual(json.loads(after['result']['content'][0]['text'])['automations'], [])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == '__main__':
    unittest.main()
