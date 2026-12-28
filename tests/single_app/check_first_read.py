"""First-use resolution only for verified archive targets with existing full access."""
from contextlib import closing
import unittest
from unittest.mock import patch

import check_active_chats as fixture
from chat_alias import alias_for_chat
from named_chat_catalog import CHAT_MEDIA, RESOLVE, STATUS


class FirstRead(unittest.TestCase):
    role = fixture.ActiveChats.role
    bind = fixture.ActiveChats.bind

    def setUp(self):
        fixture.ActiveChats.setUp(self)
        self.role('write')
        self.media = self.enterContext(patch('named_chat_reads.ApprovedChatReads.read_media',
                                             autospec=True, return_value={'structuredContent': {'ok': True}}))

    def query(self, root, ref, request):
        self.assertEqual(ref, self.ref)
        if request == {'operation': 'all_chat_ids'}:
            return fixture.JIDS
        if request['operation'] == 'list_approved':
            return [dict(chat_jid=j, name='Exact fixture') for j in request['permitted_jids'] if j in fixture.JIDS]
        self.assertEqual(request['operation'], 'read')
        self.assertEqual(request['jid'], fixture.JIDS[0])
        return [{'text': 'synthetic'}]

    def alias(self, jid, generation='alpha'):
        return alias_for_chat('fixture', self.ref, generation, jid)

    def rows(self):
        with closing(self.accounts.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM shared_chat_permissions').fetchall())
            self.assertFalse(db.execute('SELECT 1 FROM named_read_requests').fetchall())
            return db.execute('SELECT account,generation,alias,jid FROM named_aliases').fetchall()

    page = fixture.ActiveChats.page

    def test_wide_status_skips_individual_and_temporary_queries(self):
        statements = []
        connect = self.accounts.connect
        def trace():
            db = connect()
            db.set_trace_callback(statements.append)
            return db
        with patch.object(self.accounts, 'connect', side_effect=trace), patch('read_requests.active') as temporary:
            reply = self.endpoint.call_tool(STATUS, dict(alias=self.alias(fixture.JIDS[0])))
            self.assertEqual(reply['structuredContent']['access'], 'standing')
            self.assertFalse(any('FROM shared_chat_permissions' in q for q in statements))
            temporary.assert_not_called()

    def test_reactions_then_one_remaining_gap_for_same_chat(self):
        from named_chat_writes import ApprovedChatWrites
        from threading import Lock
        from types import SimpleNamespace
        jid, other = fixture.JIDS[:2]
        binding = lambda j: (self.ref, 'alpha', self.alias(j))
        workers = SimpleNamespace(account_locks={self.ref: Lock()})
        endpoint = SimpleNamespace(ref=self.ref, allowed_tools={'send_message','react'})
        writes = ApprovedChatWrites(self.accounts, workers, endpoint, 'alpha', {}, lambda *a: True,
                                    lambda gen, chat: self.alias(chat, gen))
        events = []
        def dispatch(db, operation, *args, **kwargs):
            events.append(operation)
        with patch.object(writes, '_dispatch', side_effect=dispatch), \
                patch('invocation_timing.READY_REACTION_GAP_SECONDS', 0.75), \
                patch('invocation_timing.time.monotonic', side_effect=[1.,1.25,1.5]), \
                patch('invocation_timing.time.sleep', side_effect=events.append):
            for mid in ('one','two'):
                writes.write(binding(jid), jid, dict(alias=self.alias(jid), operation='react',
                                                     arguments=dict(message_id=mid,emoji='✅')))
            for target in (other,jid,jid):
                writes.send_text(binding(target), target, dict(text='synthetic'))
        self.assertEqual(events, ['react','react','send_message',0.5,'send_message','send_message'])

    def test_page_first_use(self):
        self.archive.side_effect = lambda *args: fixture.ActiveChats.query(self, *args)
        first = self.page(limit=2)
        self.assertEqual(len(self.rows()), 2)
        self.assertTrue(all(r['alias_resolved'] for r in first['chats']))
        self.assertEqual(self.archive.call_count, 2)
        self.page(limit=2, cursor=first['next_cursor'])
        self.assertEqual(len(self.rows()), 3)
        self.assertEqual(self.archive.call_count, 4)

    def test_fifty_new_chats_one_transaction(self):
        statements = []
        connect = self.accounts.connect
        def trace():
            db = connect()
            db.set_trace_callback(statements.append)
            return db
        ids = [f'1555010{i:04d}@s.whatsapp.net' for i in range(50)]
        self.archive.side_effect = [ids, [dict(chat_jid=j, name='Example') for j in ids]]
        with patch.object(self.accounts, 'connect', side_effect=trace):
            self.endpoint.call_tool('list_chats', dict(limit=50))
        self.assertEqual(self.archive.call_count, 2)
        self.assertEqual(len(self.rows()), 50)
        self.assertEqual(statements.count('BEGIN IMMEDIATE'), 1)
        self.assertEqual(sum(q.startswith('INSERT OR IGNORE INTO named_') for q in statements), 2)

    def test_list_mixed_page(self):
        existing, fresh, blocked = fixture.JIDS
        self.endpoint.call_tool(STATUS, dict(alias=self.alias(existing)))
        with closing(self.accounts.connect()) as db, db:
            db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                       (self.ref, 'alpha', 'list_messages', 'chat_jid', blocked))
        def query(root, ref, request):
            if request['operation'] == 'all_chat_ids':
                return fixture.JIDS
            return [dict(chat_jid=j, name='New') for j in fixture.JIDS]
        self.archive.side_effect = query
        self.archive.reset_mock()
        rows = self.endpoint.call_tool('list_chats', {})['structuredContent']['chats']
        self.assertEqual([r.get('alias') for r in rows], [self.alias(existing), self.alias(fresh), None])
        self.assertEqual(self.archive.call_count, 2)
        self.assertCountEqual([row[3] for row in self.rows()], [existing, fresh])
        with closing(self.accounts.connect()) as db:
            self.assertEqual(dict(db.execute('SELECT alias,label FROM named_read_labels')),
                             {self.alias(existing): 'Exact fixture', self.alias(fresh): 'New'})

    def test_first_use_each_entry(self):
        group, contact, lid = fixture.JIDS
        call = self.endpoint.call_tool
        listed = call('list_messages', dict(chat_jid=self.alias(group), limit=1))
        self.assertEqual(listed['structuredContent']['messages'], [{'text': 'synthetic'}])
        status = call(STATUS, dict(alias=self.alias(contact)))
        self.assertEqual(status['structuredContent']['access'], 'standing')
        args = dict(alias=self.alias(lid), message_id='fixture')
        self.assertEqual(call(CHAT_MEDIA, args)['structuredContent'], {'ok': True})
        self.media.assert_called_once()
        self.assertEqual(self.media.call_args.args[1:], (CHAT_MEDIA, args, (self.ref, 'alpha', self.alias(lid)), lid))
        self.assertEqual([c.args[2]['operation'] for c in self.archive.call_args_list],
                         ['all_chat_ids', 'list_approved', 'read', 'all_chat_ids', 'list_approved', 'all_chat_ids', 'list_approved'])
        self.assertCountEqual(self.rows(), [(self.ref, 'alpha', self.alias(j), j) for j in fixture.JIDS])

    def test_exact_jid_requires_worker_match_and_type(self):
        for jid in fixture.JIDS:
            kind = 'group' if jid.endswith('@g.us') else 'contact'
            args = dict(name=jid, chat_type=kind)
            self.assertEqual(self.endpoint.call_tool(RESOLVE, args)['structuredContent']['alias'], self.alias(jid))
        self.assertEqual(len(self.rows()), 3)
        self.assertEqual(self.archive.call_count, 3)

    def denied(self, jid, generation='alpha'):
        alias = self.alias(jid, generation)
        calls = [(STATUS, dict(alias=alias)), ('list_messages', dict(chat_jid=alias, limit=1)),
                 (CHAT_MEDIA, dict(alias=alias, message_id='fixture'))]
        if generation == 'alpha':
            calls.append((RESOLVE, dict(name=jid, chat_type='group')))
        for name, args in calls:
            with self.subTest(name=name):
                self.assertTrue(self.endpoint.call_tool(name, args).get('isError'))
                self.assertEqual(self.rows(), [])
        self.media.assert_not_called()

    def test_unknown_and_wrong_generation(self):
        self.denied('120000000000000009@g.us')
        self.denied(fixture.JIDS[0], 'beta')
        self.assertTrue(self.endpoint.call_tool(RESOLVE, dict(name=fixture.JIDS[0], chat_type='contact')).get('isError'))
        self.assertEqual(self.rows(), [])

    def test_read_only_or_individual_role(self):
        for role in ('read', 'individual'):
            self.role(role)
            self.denied(fixture.JIDS[0])
        self.archive.assert_not_called()

    def test_operation_blocks(self):
        jid = fixture.JIDS[0]
        for operation, field, target in [('get_media', 'chat_jid', jid), ('list_messages', 'chat_jid', jid),
                                         ('named archive read', 'alias', self.alias(jid))]:
            with self.subTest(operation=operation):
                with closing(self.accounts.connect()) as db, db:
                    db.execute('DELETE FROM revoked_legacy_scopes')
                    db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                               (self.ref, 'alpha', operation, field, target))
                if operation == 'get_media':
                    args = dict(alias=self.alias(jid), message_id='fixture')
                    self.assertTrue(self.endpoint.call_tool(CHAT_MEDIA, args).get('isError'))
                    self.media.assert_not_called()
                    self.assertEqual(self.rows(), [])
                else:
                    self.denied(jid)

    def test_shared_dispatch_and_labels(self):
        import named_chat_catalog as catalog
        from named_chats import bind
        from cloud_catalog import AccountEndpoint
        base = AccountEndpoint(self.ref, frozenset({RESOLVE, 'list_messages', 'send_message', 'group_info'}), list, None)
        endpoint = bind(base, {'token':'fixture','policy':'{"grants":[]}'}, self.approvals, object())
        jid = fixture.JIDS[0]
        alias = self.alias(jid)
        for name, args, method in [
                (catalog.CHAT_WRITE, dict(alias=alias, operation='react', arguments={}), 'ApprovedChatWrites.write'),
                (catalog.TEXT_SEND, dict(alias=alias, text='fixture'), 'ApprovedChatWrites.send_text'),
                (catalog.REACTIONS, dict(chat_jid=alias, message_id='fake'), 'ApprovedChatReads.read_reactions'),
                ('transcribe_message', dict(chat_jid=alias, message_id='fake'), 'voice_service.transcribe_authorized'),
                ('list_messages', dict(chat_jid=jid, limit=1), 'ApprovedChatReads.read_native')]:
            with self.subTest(name=name), patch('named_chats.'+method, return_value={}) as dispatch:
                with closing(self.accounts.connect()) as db, db:
                    db.execute('DELETE FROM named_read_labels')
                    db.execute('DELETE FROM named_aliases')
                endpoint.call_tool(name, args)
                dispatch.assert_called_once()
                self.assertEqual(self.rows(), [(self.ref, 'alpha', alias, jid)])
                with closing(self.accounts.connect()) as db:
                    self.assertEqual(db.execute('SELECT label FROM named_read_labels').fetchone()[0], 'Exact fixture')
                self.archive.reset_mock()
                endpoint.call_tool(STATUS, dict(alias=alias))
                self.archive.assert_not_called()

    def test_new_group_inline_file_without_preflight(self):
        from types import SimpleNamespace
        from threading import RLock
        from named_chats import bind
        from cloud_catalog import AccountEndpoint, CloudCatalog
        from codex_sends import WorkerTextClient
        from grok_runtime import GrokRuntime
        from named_chat_catalog import CHAT_WRITE
        worker = SimpleNamespace(token='fixture', process=SimpleNamespace(poll=lambda:None),
                                 standing_text_key='12'*32)
        workers = SimpleNamespace(account_locks={self.ref:RLock()}, running={self.ref:worker})
        base = AccountEndpoint(self.ref, {RESOLVE,'list_chats','list_messages','send_media','send_message'},list,None)
        endpoint = bind(base, {'token':'fixture','policy':'{"grants":[]}'}, self.approvals, workers)
        catalog = CloudCatalog([endpoint])
        route = catalog.name(self.ref,CHAT_WRITE)
        jid = fixture.JIDS[0]
        args = dict(alias=self.alias(jid),operation='send_media',
                    arguments=dict(kind='document',data='QUJD'*(210528//3),
                                   mime_type='application/pdf',file_name='test.pdf'))
        self.assertFalse(self.rows())
        receipt = dict(structuredContent=dict(id='confirmed',chat_jid=jid,status='sent'))
        with patch.object(WorkerTextClient,'request',autospec=True,return_value=receipt) as post:
            reply = GrokRuntime(catalog).call_tool(route,args)
            self.assertEqual(reply['structuredContent'],dict(receipt['structuredContent'],chat_permission='allowed'))
            self.assertEqual(self.rows(), [(self.ref,'alpha',args['alias'],jid)])
            post.assert_called_once()
            client, method, params = post.call_args.args
            self.assertEqual(method,'tools/call')
            self.assertEqual(params,dict(name='send_media',arguments=dict(args['arguments'],recipient=jid)))
            self.assertIn('X-HA-Standing-Media',client._call_headers(params))
            self.role('read')
            refused = catalog.call_tool(route,args)
            self.assertEqual(refused['structuredContent']['chat_permission'],'denied')
            post.assert_called_once()

    def test_no_cross_account_registration(self):
        from cloud_catalog import cross_account_call
        token = cross_account_call.set(True)
        try:
            self.denied(fixture.JIDS[0])
            self.archive.assert_not_called()
        finally:
            cross_account_call.reset(token)

    def test_loss_during_lookup(self):
        def revoke(*args):
            self.role('individual')
            return self.query(*args)
        self.archive.side_effect = revoke
        args = dict(alias=self.alias(fixture.JIDS[0]), message_id='fixture')
        self.assertTrue(self.endpoint.call_tool(CHAT_MEDIA, args).get('isError'))
        self.archive.assert_called_once()
        self.media.assert_not_called()
        self.assertEqual(self.rows(), [])


if __name__ == '__main__':
    unittest.main()
