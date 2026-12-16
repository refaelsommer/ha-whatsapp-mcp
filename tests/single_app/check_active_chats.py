"""Synthetic account isolation, pagination and live grant checks for activity metadata."""
import json
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from chat_alias import alias_for_chat
import chat_permissions
from cloud_catalog import AccountEndpoint
from named_chats import bind, RESOLVE

ACTIVE = 'list_active_chats'
WINDOW = dict(since=1767218400, until=1767304800)
JIDS = ['120000000000000001@g.us', '15550101234@s.whatsapp.net', '200000000000001@lid']


class ActiveChats(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.accounts = Accounts(root)
        self.ref = self.accounts.add('Example', 'alpha')
        self.second = self.accounts.add('Other', 'beta')
        chat_permissions.initialize(self.accounts)
        self.approvals = SimpleNamespace(accounts=self.accounts, root=root)
        self.role('read')
        self.endpoint = self.bind(self.ref)
        self.archive = self.enterContext(patch('archive_client.query', side_effect=self.query))

    def role(self, role):
        chat_permissions.set_account_role(self.accounts, self.ref, 'alpha', role)

    def bind(self, ref):
        base = AccountEndpoint(ref, frozenset({RESOLVE, 'list_messages', 'list_chats'}), list, None)
        profile = {'token': 'fixture', 'policy': json.dumps({'grants': []})}
        return bind(base, profile, self.approvals, object())

    def query(self, root, ref, request):
        if request['operation'] == 'all_chat_ids':
            return JIDS
        self.assertEqual(request['operation'], ACTIVE)
        return [dict(chat_jid=jid, display_name='Example', kind='group' if jid.endswith('@g.us') else 'direct',
                     messages_received=2, messages_sent=0, owner_wrote=False)
                for jid in JIDS if jid in request['permitted_jids'] and jid > request['after']][:request['limit']]

    def page(self, **options):
        response = self.endpoint.call_tool(ACTIVE, {**WINDOW, **options})
        self.assertFalse(response.get('isError'), response)
        return response['structuredContent']

    def test_count_cache_is_scoped_bounded_and_expires(self):
        from active_chats import GroupCounts
        cache = GroupCounts()
        jid = JIDS[0]
        group = dict(jid=jid, members=[dict(jid="100@lid"), dict(jid="200@lid")])
        rows = [dict(chat_jid=jid)]
        with patch('active_chats.time.monotonic', return_value=10):
            cache.observe(None, jid, dict(structuredContent=dict(group=group)))
            cache.project(('a','b'), rows, set())
            self.assertIsNone(rows[0]['participant_count'])
            cache.project(None, rows, set())
            self.assertEqual(rows[0]['participant_count'], 2)
            self.assertNotIn('100@lid', repr(cache.entries))
        with patch('active_chats.time.monotonic', return_value=10+cache.TTL_SECONDS):
            cache.project(None, rows, set())
            self.assertIsNone(rows[0]['participant_count'])
        cache.observe(None, jid, dict(structuredContent=dict(group=group)))
        cache.project(None, rows, {jid})
        self.assertIsNone(rows[0]['participant_count'])
        self.assertFalse(cache.entries)
        for invalid in [dict(group, truncated=True), dict(group, jid='222@g.us'),
                        dict(group, members=group['members']*2)]:
            cache.observe(None, jid, dict(structuredContent=dict(group=invalid)))
        self.assertFalse(cache.entries)

    def test_discovery(self):
        self.assertIn(ACTIVE, self.endpoint.allowed_tools)
        schema = next(t for t in self.endpoint.list_tools() if t['name'] == ACTIVE)['inputSchema']
        self.assertEqual(set(schema['required']), {'since', 'until'})
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(schema['properties']['limit']['maximum'], 50)

    def test_keyset_paging_alias_and_incoming_only_chat(self):
        first = self.page(limit=2, direction='received')
        self.assertTrue(first['next_cursor'])
        self.assertEqual(self.archive.call_args.args[2]['direction'], 'received')
        last = self.page(limit=2, direction='received', cursor=first['next_cursor'])
        self.assertFalse(last.get('next_cursor'))
        self.assertEqual(self.archive.call_args.args[2]['after'], JIDS[1])
        rows = first['chats'] + last['chats']
        self.assertEqual([row['chat_jid'] for row in rows], JIDS)
        for row in rows:
            self.assertFalse(row['owner_wrote'])
            self.assertEqual(row['alias'], alias_for_chat('fixture', self.ref, 'alpha', row['chat_jid']))

    def test_activity_does_not_register_media_alias(self):
        row = self.page()['chats'][0]
        self.assertFalse(row['alias_resolved'])
        reply = self.endpoint.call_tool('get_approved_chat_media', dict(alias=row['alias'], message_id='test'))
        self.assertTrue(reply['isError'])
        self.assertEqual(reply['structuredContent']['error_code'], 'CHAT_ALIAS_UNRESOLVED')

    def test_zone_and_flags(self):
        self.page(since='2026-01-01T00:00:00+02:00', until='2026-01-01T22:00:00Z',
                  include_groups=False, include_direct=True)
        request = self.archive.call_args.args[2]
        self.assertEqual({key: request[key] for key in WINDOW}, WINDOW)
        self.assertFalse(request['include_groups'])
        self.assertTrue(request['include_direct'])

    def test_reject_invalid_arguments(self):
        for fields in [{'since': True}, {'since': -1}, {'since': WINDOW['until']},
                       {'until': WINDOW['since'] - 1}, {'until': '2026-01-01T22:00:00'},
                       {'direction': 'all'}, {'include_direct': 1}, {'include_groups': 'true'},
                       {'limit': False}, {'limit': 0}, {'limit': 51}, {'cursor': 'forged'},
                       {'permitted_jids': JIDS}]:
            with self.subTest(fields=fields):
                response = self.endpoint.call_tool(ACTIVE, {**WINDOW, **fields})
                self.assertTrue(response['isError'])
                self.assertNotIn(JIDS[0], json.dumps(response))

    def test_scope_revoked_while_worker_is_running(self):
        def revoke(root, ref, request):
            rows = self.query(root, ref, request)
            if request['operation'] == ACTIVE:
                self.role('individual')
            return rows
        self.archive.side_effect = revoke
        response = self.endpoint.call_tool(ACTIVE, WINDOW)
        self.assertTrue(response['isError'])
        self.assertNotIn(JIDS[0], json.dumps(response))

    def test_no_archive_read_with_no_grant(self):
        self.role('individual')
        response = self.endpoint.call_tool(ACTIVE, WINDOW)
        self.assertTrue(response['isError'])
        self.archive.assert_not_called()

    def test_legacy_grant_and_revoked_cursor(self):
        self.role('individual')
        grant = dict(tool='list_messages', argument_scope='constrained',
                     starts_at='2026-01-01T00:00:00Z', expires_at='2027-01-01T00:00:00Z',
                     arguments={'chat_jid': JIDS[:2], 'limit': [5]})
        base = AccountEndpoint(self.ref, frozenset({RESOLVE, 'list_messages', 'list_chats'}), list, None)
        profile = {'token': 'fixture', 'policy': json.dumps({'grants': [grant]})}
        self.endpoint = bind(base, profile, self.approvals, object())
        with patch('named_chats.time.time', return_value=1796000000):
            first = self.page(limit=1)
            self.assertEqual(set(self.archive.call_args.args[2]['permitted_jids']), set(JIDS[:2]))
            with closing(self.accounts.connect()) as db, db:
                db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                           (self.ref, 'alpha', 'list_messages', 'chat_jid', JIDS[1]))
            response = self.endpoint.call_tool(ACTIVE, dict(WINDOW, cursor=first['next_cursor']))
            self.assertTrue(response['isError'])
            self.assertNotIn(JIDS[1], json.dumps(response))
            self.assertEqual([row['chat_jid'] for row in self.page()['chats']], JIDS[:1])

    def test_cursor_cannot_cross_accounts_or_filters(self):
        cursor = self.page(limit=1)['next_cursor']
        chat_permissions.set_account_role(self.accounts, self.second, 'beta', 'read')
        second = self.bind(self.second)
        for endpoint, change in [(second, {}), (self.endpoint, {'direction':'sent'}),
                                 (self.endpoint, {'since': WINDOW['since'] + 1})]:
            with self.subTest(change=change):
                response = endpoint.call_tool(ACTIVE, dict(WINDOW, cursor=cursor, limit=1, **change))
                self.assertTrue(response['isError'])
                self.assertNotIn(JIDS[1], json.dumps(response))


if __name__ == '__main__':
    unittest.main()
