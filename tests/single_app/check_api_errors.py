"""Exercise the HTTP failure boundary for every tool in disposable hosted catalogs.

Use the same configured accounts as check_hosted_catalog, with optional surfaces
enabled. No socket, external account, or real provider call is needed.
"""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check_hosted_catalog as fixture
import audio_transfer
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
    def test_finish_stop_reasons(self):
        from tool_failures import classify
        for name in ('person_a__invocation_finish','person_b__invocation_finish'):
            for reason in ('Invocation closed. Stop without retry.', 'Invocation delivery unavailable',
                           'Stale finish reservation or checkpoint', 'Expired or stale executor'):
                details = classify(name,ValueError(reason))['structuredContent']
                self.assertEqual(details['reason'],reason)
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
        group = entries['owner_chat_request']['inputSchema']['properties']
        self.assertTrue({'group_source','create_group','resolve_group','add_group_members'} <= set(group['operation']['enum']))
        self.assertTrue({'alias', 'group_jid', 'group_name'} <= group.keys())
        self.assertEqual(group['participants']['maxItems'],1023)
        self.assertTrue(group['participants']['uniqueItems'])
        self.assertEqual(group['contact_names']['maxItems'],1023)
        self.assertEqual(group['contact_names']['items']['maxLength'],160)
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
