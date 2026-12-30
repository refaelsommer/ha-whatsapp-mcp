"""Exercise the HTTP failure boundary for every tool in disposable hosted catalogs.

Use the same configured accounts as check_hosted_catalog, with optional surfaces
enabled. No socket, external account, or real provider call is needed.
"""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import base64
import hashlib
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check_hosted_catalog as fixture
import audio_transfer
import video_upload
import cloud_listener
import chat_permissions
from cloud_catalog import AccountEndpoint
from cloud_listener import Handler
from grok_runtime import GrokRuntime
import member_contract
from scoped_invocation import STATUS_TOOL, TOOLS
from signal_lists import SignalLists
import voice_audio


class InMemoryHTTP(Handler):
    def setup(self):
        self.connection = SimpleNamespace(settimeout=lambda _: None)
        self.rfile = BytesIO(self.request)
        self.wfile = BytesIO()

    def finish(self):
        self.response = self.wfile.getvalue()


def post(server, method, params, token='synthetic'):
    data = json.dumps(dict(jsonrpc='2.0', id=1, method=method, params=params)).encode()
    headers = ('POST /mcp HTTP/1.0\r\nContent-Type: application/json\r\n'
               f'Authorization: Bearer {token}\r\nContent-Length: {len(data)}\r\n\r\n')
    log = StringIO()
    with redirect_stdout(log):
        reply = InMemoryHTTP(headers.encode() + data, ('localhost', 0), server)
    head, body = reply.response.split(b'\r\n\r\n', 1)
    return int(head.split()[1]), json.loads(body or b'null'), log.getvalue()


class ToolErrors(unittest.TestCase):
    def test_disabled_membership_for_every_account(self):
        import group_creation
        import request_resume
        import runtime_config
        from owner_requests import OwnerRequests
        from codex_sends import WorkerTextClient
        self.assertFalse(runtime_config.GROUP_WRITES_ENABLED)
        for account in runtime_config.SLOTS:
            for operation in ('create_group','add_group_members','defer_request','resolve_group','group_source'):
                args = dict(operation=operation,account_ref=account)
                for result in (OwnerRequests.call(None,args),group_creation.request(None,None,args,None),
                               request_resume.resume(None,args)):
                    self.assertTrue(result['isError'])
                    self.assertEqual(result['structuredContent']['error_code'],'GROUP_WRITES_DISABLED')
                    self.assertFalse(result['structuredContent']['automatic_retry'])
                with self.assertRaises(ValueError):
                    WorkerTextClient(account,'fixture')._call_headers(dict(name=operation))
        self.assertFalse(request_resume.approve_document(None,None,None,None))
        self.assertEqual(request_resume.intake(None,None,None,None,None),{})

    def test_finish_stop_reasons(self):
        from tool_failures import classify
        for name in ('person_a__invocation_finish','person_b__invocation_finish'):
            for reason in ('Invocation closed. Stop without retry.', 'Invocation delivery unavailable',
                           'Stale finish reservation or checkpoint', 'Expired or stale executor'):
                details = classify(name,ValueError(reason))['structuredContent']
                self.assertEqual(details['reason'],reason)
                self.assertNotIn('resume_request',details['next_step'])
                self.assertFalse(details['automatic_retry'])
            self.assertNotIn('private-message',str(classify(name,ValueError('private-message'))))

    def test_invalid_result_does_not_drop_connection(self):
        from unittest.mock import Mock
        catalog = Mock()
        server = SimpleNamespace(server_port=0, dot=False, catalog=catalog, extra_principal=None,
                                 principals={b'Bearer synthetic': catalog})
        for invalid in (None, {'structuredContent': []}, {'content': [object()]},
                        {'structuredContent': {'value': float('nan')}}):
            catalog.call_tool.return_value = invalid
            status, reply, log = post(server, 'tools/call', {'name':'person_a__list_messages'})
            self.assertEqual(status, 200)
            self.assertTrue(reply['result']['isError'])
            self.assertEqual(reply['result']['structuredContent']['error_code'], 'INVALID_TOOL_RESPONSE')
            self.assertIn('INVALID_TOOL_RESPONSE', log)
        self.assertEqual(catalog.call_tool.call_count, 4)

    def test_direct_document_legacy_and_modern_http(self):
        case = fixture.HostedCatalog()
        self.addCleanup(case.doCleanups)
        case.setUp()
        # A real encoded page exceeds the private inline response limit.
        data = bytes(range(256)) * 20480 + b'last'
        def download(client, jid, mid, source, kind, mimes, *, metadata, original, progress=None):
            self.assertTrue(original)
            self.assertEqual(kind, 'FILE')
            metadata['mime'] = 'application/pdf'
            source.write(data)
            return len(data), hashlib.sha256(data).hexdigest()
        with patch('audio_transfer.download', side_effect=download) as worker:
            for ref in ('person-a','person-b'):
                case.archives[ref].execute("UPDATE messages SET media_type='document' WHERE message_id='source'")
                case.archives[ref].commit()
                chat_permissions.set_account_role(case.accounts, ref, ref, 'read')
                prefix = ref.replace('-','_')+'__'
                alias = case.invoke(prefix+'resolve_chat_by_name', name='Fixture')['alias']
                for dot in (False, True):
                    catalog = case.runtime.catalog if dot else case.runtime
                    server = SimpleNamespace(server_port=0, dot=dot, catalog=catalog, extra_principal=None,
                                             principals={b'Bearer synthetic':catalog})
                    for extra in ({}, dict(file_output='original',transfer_key='1'*64)):
                        digest = hashlib.sha256()
                        for pos in (0, 5242880):
                            args = dict(alias=alias, message_id='source', byte_offset=pos, byte_limit=5242880, **extra)
                            status, reply, log = post(server, 'tools/call', dict(
                                name=prefix+'get_approved_chat_media', arguments=args))
                            self.assertEqual(status, 200)
                            info = reply['result']['structuredContent']
                            self.assertNotIn('error_code',info)
                            self.assertNotIn(alias,log)
                            self.assertNotIn('1'*64,log)
                            raw = base64.b64decode(info['base64'], validate=True)
                            self.assertEqual((info['byte_offset'],info['byte_count']),(pos,len(raw)))
                            self.assertEqual(info['chunk_sha256'],hashlib.sha256(raw).hexdigest())
                            self.assertEqual(info.get('next_byte_offset'),None if pos else 5242880)
                            digest.update(raw)
                        self.assertTrue(info['complete'])
                        self.assertEqual(info['bytes'],len(data))
                        self.assertEqual(info['sha256'],digest.hexdigest())
            self.assertEqual(worker.call_count,8)

    def test_legacy_text_only_client_document(self):
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'clients'))
        self.addCleanup(sys.path.pop,0)
        from video_document_client import download_document
        case = fixture.HostedCatalog()
        self.addCleanup(case.doCleanups)
        case.setUp()
        ref = 'person-a'
        data = bytes(range(256)) * 8193
        def download(client, jid, mid, source, kind, mimes, *, metadata, original, progress=None):
            self.assertTrue(original)
            metadata['mime']='application/pdf'
            source.write(data)
            return len(data),hashlib.sha256(data).hexdigest()
        case.archives[ref].execute("UPDATE messages SET media_type='document' WHERE message_id='source'")
        case.archives[ref].commit()
        fixture.chat_permissions.set_account_role(case.accounts,ref,ref,'read')
        alias=case.invoke('person_a__resolve_chat_by_name',name='Fixture')['alias']
        catalog=case.runtime.catalog
        server=SimpleNamespace(server_port=0,dot=True,catalog=catalog,extra_principal=None,
                               principals={b'Bearer synthetic':catalog})
        def call(**args):
            self.assertEqual(set(args),{'alias','message_id','byte_offset','byte_limit'})
            status,reply,log=post(server,'tools/call',dict(name='person_a__get_approved_chat_media',arguments=args))
            self.assertEqual(status,200)
            self.assertNotIn(alias,log)
            return dict(content=reply['result']['content'])
        with patch('audio_transfer.download',side_effect=download) as worker:
            with download_document(call,alias,'source',client_limit=196608,legacy_document_offset_max=838860799) as f:
                self.assertEqual(f.read(),data)
            worker.assert_called_once()
        for option in (dict(parallel=True),dict(transfer_key='a'*64)):
            with self.assertRaises(ValueError):
                download_document(call,alias,'source',legacy_document_offset_max=838860799,**option)

    def test_large_inline_is_diagnostic_only(self):
        from unittest.mock import Mock
        catalog = Mock()
        server = SimpleNamespace(server_port=0, dot=False, catalog=catalog, extra_principal=None,
                                 principals={b'Bearer synthetic':catalog})
        args = dict(alias='private-alias',operation='send_media',arguments=dict(
            kind='document',data='A' * cloud_listener.NORMAL_REQUEST_BYTES))
        params = dict(name='person_a__write_approved_chat',arguments=args)
        status, reply, log = post(server,'tools/call',params)
        self.assertEqual(status,200)
        info = reply['result']['structuredContent']
        self.assertTrue(reply['result']['isError'])
        self.assertEqual(info['error_code'],'INLINE_UPLOAD_TOO_LARGE')
        self.assertEqual(info['limit_bytes'],1048576)
        self.assertEqual(info['max_file_bytes'],2_000_000_000)
        self.assertIn('stage=begin',info['next_step'])
        self.assertFalse(info['dispatched'])
        self.assertNotIn('private-alias',str(reply)+log)
        self.assertEqual(json.loads(reply['result']['content'][0]['text']),info)
        args['arguments']['data']='A'*video_upload.MAX_REQUEST
        status, reply, log=post(server,'tools/call',params)
        self.assertEqual(status,413)
        self.assertFalse(reply['dispatched'])
        self.assertIn('chunk_bytes',reply['next_step'])
        self.assertNotIn('private-alias',str(reply)+log)
        catalog.call_tool.assert_not_called()

    def test_worker_limit_and_record_limit(self):
        from scoped_client import WorkerResponseTooLarge
        from automation_schema import RecordLimitError
        from tool_failures import classify
        for operation, hint in [('list_messages','pages'), ('write_approved_chat','Never replay'),
                                ('get_media','file_output=original')]:
            info=classify('person_a__'+operation, WorkerResponseTooLarge('private-data'))['structuredContent']
            self.assertEqual(info['limit_bytes'],2097152)
            self.assertIn(hint,info['next_step'])
            self.assertNotIn('private-data',str(info))
        info=classify('person_a__get_media',ValueError('Base64 audio exceeds 192 KiB'))['structuredContent']
        self.assertEqual(info['limit_bytes'],196608)
        self.assertIn('get_approved_chat_media', info['next_step'])
        info=classify('automation_save',RecordLimitError(262144,262145))['structuredContent']
        self.assertEqual(info['error_code'],'RECORD_TOO_LARGE')
        self.assertEqual(info['actual_bytes'],262145)
        self.assertFalse(info['automatic_retry'])

    def test_hosted_tools(self):
        case = fixture.HostedCatalog()
        self.addCleanup(case.doCleanups)
        case.setUp()
        routes, profiles, approvals, library = case.policy_fixture
        routes[0]['tools'].extend(['drive_begin_with_progress', 'drive_sync_progress'])
        approvals.pairing = SimpleNamespace(automatic=True, sources=tuple(fixture.CHAT),
                                            target='person-c', managed={})
        signals = SignalLists(case.accounts, profiles)
        # Progress discovery extends the worker's Drive schema. The minimal
        # fixture omits its required list because it does not opt into notices.
        request = fixture.NativeScopedClient.request

        def discover(client, method, params):
            reply = request(client, method, params)
            for entry in reply['tools']:
                if entry['name'] == 'drive_begin':
                    entry['inputSchema'].setdefault('required', ['recipient'])
            return reply

        native = fixture.NATIVE | {'manage_invocation_trigger', 'edit_transfer_notice'}
        with patch.object(fixture, 'NATIVE', native), patch.object(fixture.NativeScopedClient, 'request', discover):
            catalog = fixture.configured_catalog(routes, profiles, approvals, library, signals,
                                                 workers=case.workers)
            # A third invocation-only enrollment publishes just these names.
            enrolled = [*TOOLS, STATUS_TOOL]
            catalog.endpoints['person-c'] = AccountEndpoint(
                'person-c', frozenset(t['name'] for t in enrolled), lambda: enrolled,
                lambda *_: self.fail('unexpected worker dispatch'))
            catalog.library = library
            from owner_requests import OwnerRequests
            catalog.owner_requests = OwnerRequests(catalog, case.workers, profiles)
            library.post_policy = {'fixture': {}}
            catalog.paired_phones = {}
            catalog.paired_enrollment = catalog.trigger_edits = True
            catalog.context_sync = SimpleNamespace(service=SimpleNamespace(
                managed_return=True, dot_start_context=True, catalog=catalog,
                managed={}, grok_mcp_readback=True))
            grok = self.audit(GrokRuntime(catalog, member_contract), dot=False)
            dot = self.audit(catalog, dot=True)
        self.assertTrue(member_contract.TOOL_NAMES <= grok)
        self.assertTrue(set(case.schema) <= grok)
        for names in (dot, grok):
            self.assertTrue({'person_a__search_history','person_b__search_history','person_a__list_messages', 'person_b__list_active_chats',
                             'owner_chat_request', 'paired_phone__invocation_finish', 'checkpoint_get',
                             'context_db_search', 'scheduled_post_update', 'person_c__invocation_start',
                             'person_a__drive_begin_with_progress', 'person_a__drive_sync_progress'} <= names)
        print(f'Grok {len(grok)}, Dot {len(dot)}, distinct names {len(dot | grok)}')

    def audit(self, catalog, dot):
        server = SimpleNamespace(server_port=0, dot=dot, catalog=catalog, extra_principal=None,
                                 principals={b'Bearer synthetic': catalog})
        status, reply, _ = post(server, 'tools/list', {})
        self.assertEqual(status, 200)
        entries = {entry['name']:entry for entry in reply['result']['tools']}
        names = set(entries)
        print('Auditing',len(names),'Dot' if dot else 'Grok','tool schemas and request boundaries')
        for prefix in ('person_a__','person_b__'):
            props = entries[prefix+'get_approved_chat_media']['inputSchema']['properties']
            self.assertEqual(props['file_output']['enum'],['original'])
            self.assertEqual(props['byte_offset']['maximum'],1_999_999_999)
            self.assertEqual(props['byte_limit']['maximum'],5*1024**2)
        self.assertEqual(audio_transfer.PAGE_BYTES,video_upload.PAGE_BYTES)
        self.assertEqual(video_upload.MAX_REQUEST,4*((video_upload.PAGE_BYTES+2)//3)+video_upload.ENVELOPE_BYTES)
        group = entries['owner_chat_request']['inputSchema']['properties']
        self.assertNotIn('resume_request',entries)
        self.assertEqual(set(group['operation']['enum']), {'resolve','read','send','schedule','status','cancel'})
        self.assertFalse({'participants','contact_names','draft_id'} & group.keys())
        self.assertIn('disabled',entries['owner_chat_request']['description'])
        self.assertFalse(any(n.split('__')[-1] in ('create_group', 'add_group_members', 'update_group_members') for n in names))
        present, missing = entries['automation_revision']['outputSchema']['oneOf']
        self.assertIn('revision', present['required'])
        self.assertEqual(missing['properties']['state']['const'], 'not_found')
        self.assertIs(missing['properties']['found']['const'], False)
        self.assertFalse(missing['additionalProperties'])
        self.assertEqual(set(missing['properties']), {'state','found','reason'})
        for prefix in ('person_a__', 'person_b__'):
            status, reply, _ = post(server, 'tools/call', dict(name=prefix+'list_active_chats',
                                                              arguments={'since':1, 'until':1}))
            self.assertEqual(status, 200)
            detail = reply['result']['structuredContent']
            self.assertEqual(detail['error_code'], 'INVALID_ARGUMENT')
            self.assertIn('until <= now', detail['next_step'])
        for name in sorted(names):
            # Two public controls bypass the ordinary dispatcher on Dot.
            target, attr = catalog, 'call_tool'
            if dot and name == voice_audio.CHECK['name']:
                target, attr = voice_audio, 'sample'
            if dot and name == audio_transfer.PROBE['name']:
                target, attr = audio_transfer, 'probe'
            params = dict(name=name, arguments={'private-input': 'synthetic'})
            with self.subTest(dot=dot, name=name, envelope_limit=True):
                # Scale only the normal limit so every route exercises the same ingress guard cheaply.
                with patch.object(target, attr) as dispatch, patch.object(cloud_listener,'NORMAL_REQUEST_BYTES',64):
                    status, body, log = post(server, 'tools/call', params)
                    self.assertEqual(status,413)
                    self.assertEqual(body['error_code'],'REQUEST_SIZE_LIMIT')
                    self.assertFalse(body['dispatched'])
                    self.assertFalse(body['automatic_retry'])
                    self.assertIn('next_step',body)
                    self.assertNotIn('private-input',str(body)+log)
                    dispatch.assert_not_called()
            with self.subTest(dot=dot, name=name, malformed_arguments=True):
                with patch.object(target, attr) as dispatch:
                    status, reply, log = post(server, 'tools/call', dict(name=name, arguments=['private-input']))
                    self.assertEqual(status, 200)
                    self.assertNotIn('private-', str(reply) + log)
                    self.assertIs(reply['result']['isError'], True)
                    self.assertEqual(reply['result']['structuredContent']['error_code'], 'INVALID_ARGUMENT')
                    dispatch.assert_not_called()
            for fault in (ValueError, RuntimeError, KeyError):
                with self.subTest(dot=dot, name=name, fault=fault.__name__):
                    with patch.object(target, attr, side_effect=fault('private-detail')) as dispatch:
                        status, reply, log = post(server, 'tools/call', params)
                        dispatch.assert_called_once()
                    self.assertEqual(status, 200)
                    self.assertNotIn('private-', str(reply) + log)
                    self.assertNotIn('error', reply)
                    result = reply['result']
                    self.assertIs(result['isError'], True)
                    self.assertTrue(result['structuredContent']['error_code'])
                    self.assertTrue(result['structuredContent']['reason'])
                    self.assertTrue(result['structuredContent']['next_step'])
                    self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
            with self.subTest(dot=dot, name=name, invalid_credential=True):
                with patch.object(target, attr) as dispatch:
                    status, reply, _ = post(server, 'tools/call', params, token='incorrect')
                    self.assertEqual((status, reply), (401, None))
                    dispatch.assert_not_called()
        return names


if __name__ == '__main__':
    unittest.main()
