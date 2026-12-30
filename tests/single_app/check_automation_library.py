"""Verify portable definitions across clients, retries and account replacement."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sys
from threading import Barrier
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from automation_schema import (ACTION_EVIDENCE_BYTES, AUTOMATION_RECORD_BYTES, INPUT_SCHEMAS,
                               MAX_STORED_COUNTER, DefinitionError, RecordLimitError)
from cloud_catalog import CloudCatalog
from tool_failures import classify


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.accounts = Accounts(self.root)
        self.ref = self.accounts.add('Example', 'first-generation')
        self.document = dict(name='Example reminder', instructions='Use the approved account.',
                             triggers=[{'kind':'schedule','timezone':'Europe/Paris'}], dependencies=[{'capability':'calendar','required':True}],
                             routes=[], extensions={}, schema_version=1, accounts=[self.ref], intended_enabled=True)

    def client(self, *refs):
        catalog = CloudCatalog([])
        catalog.library = AutomationLibrary(Accounts(self.root), refs)
        def call(name, **arguments):
            response = catalog.call_tool(name, arguments)
            return json.loads(response['content'][0]['text'])
        return call

    def test_persisted_invocation_keys_remain_compatible(self):
        from invocation_identity import invocation_action_key
        original = 'invoke.43f74b195c25744425687cd6ead472fe862d7e2192089bd48c604cd1d27f3b9f'
        cases = [
            (None, original),
            (('new', '2026-01-01T00:00:00Z'), original),
            (('edit', '2026-01-01T00:00:01Z'), 'invoke.21e7f9a19dd7de087b6fa64bc88bfd71a465a23bfc8073acd373610976f29812'),
            (('reaction', '2026-01-01T00:00:01Z'), 'invoke.5a5ce8f427ddb2f64fbb1bb9f5272847191fc2e73cb474f5d4c0865576573fe6'),
        ]
        for event, expected in cases:
            with self.subTest(event=event):
                self.assertEqual(invocation_action_key('person-a', 'fixture', 'קבוצה', 'MESSAGE_1', event), expected)

    def test_invalid_journal_arguments_leave_checkpoint_and_lease_unchanged(self):
        call = self.client(self.ref)
        key, token = 'fixture', 't' * 40
        call('automation_save', key=key, revision=0, definition=self.document)
        lease = call('automation_lease', key=key, executor_token=token, epoch=0, operation='claim')
        fence = dict(key=key, executor_token=token, epoch=lease['epoch'])
        before = call('checkpoint_get', key=key)
        action = dict(fence, action_key='example', operation='reserve', evidence={})
        for name, args in [
                ('automation_action', dict(action, executor_token=None)),
                ('automation_action', dict(action, action_key=['example'])),
                ('automation_action', dict(action, epoch=2**64)),
                ('automation_lease', dict(fence, executor_token={}, operation='release')),
                ('automation_get', dict(key=key, if_revision_matches=-1))]:
            with self.subTest(name=name, args=list(args)), self.assertRaises(ValueError):
                call(name, **args)
        self.assertEqual(call('checkpoint_get', key=key), before)
        self.assertEqual(call('automation_lease', **fence, operation='renew')['epoch'], lease['epoch'])

    def test_revision_cache_and_migration(self):
        from hashlib import sha256
        call = self.client(self.ref)
        key = 'reminder'
        doc = dict(self.document,instructions='בדיקה 📝\n')
        call('automation_save',key=key,revision=0,definition=doc)
        first = call('automation_revision',key=key)
        self.assertEqual(first['instructions_sha256'],sha256(doc['instructions'].encode()).hexdigest())
        self.assertEqual(first['definition_sha256'],call('automation_backup',key=key)['definition_sha256'])
        self.assertTrue(first['updated_at'].endswith('Z'))
        self.assertEqual(set(first),{'key','revision','instructions_sha256','definition_sha256','updated_at'})
        call('automation_save',key=key,revision=0,definition=doc)
        self.assertEqual(first,call('automation_revision',key=key))
        call('automation_save',key=key,revision=1,definition=dict(doc,name='New title'))
        second = call('automation_revision',key=key)
        self.assertEqual(second['revision'],2)
        self.assertEqual(first['instructions_sha256'],second['instructions_sha256'])
        self.assertNotEqual(first['definition_sha256'],second['definition_sha256'])
        with closing(self.accounts.connect()) as db, db:
            db.execute('DELETE FROM automation_digests')
        migrated = self.client(self.ref)('automation_revision',key=key)
        self.assertEqual(migrated,dict(second,updated_at=None))
        with self.assertRaises(ValueError):
            self.client()('automation_revision',key=key)

    def test_discovery_inventory(self):
        from cloud_catalog import DiscoveryCatalog
        catalog = CloudCatalog([])
        catalog.library = AutomationLibrary(self.accounts,[self.ref])
        discovery = DiscoveryCatalog(catalog)
        call = self.client(self.ref)
        for key, accounts, cap in [('bound',[self.ref],'calendar'),('capability',[],'WhatsApp.read'),('other',[],'gmail')]:
            doc = dict(self.document, accounts=accounts, dependencies=[dict(capability=cap, required=True)])
            call('automation_save', key=key,revision=0,definition=doc)
        raw = discovery.call_tool('automation_list', {'scope':'whatsapp'})['content'][0]['text']
        entries = json.loads(raw)['automations']
        self.assertEqual([item['key'] for item in entries], ['bound','capability'])
        self.assertEqual(entries[0]['accounts'][0]['tool_prefix'], catalog.name(self.ref,''))
        self.assertIsNone(entries[0]['designated_invocation_responder'])
        self.assertNotIn(self.document['instructions'], raw)
        self.assertNotIn('first-generation', raw)
        with self.assertRaises(ValueError):
            discovery.call_tool('automation_backup', {'key':'bound'})

    def test_scheduled_documentation_example_and_dependency_path(self):
        guide = (Path(__file__).resolve().parents[2] / 'docs/dot-automation-library.md').read_text()
        request = json.loads(guide.split('```json')[-1].split('```')[0])
        call = self.client(self.ref)
        dependency = request['definition']['dependencies'][0]
        del dependency['required']
        with self.assertRaisesRegex(ValueError, r'definition\.dependencies\[0\]\.required: missing required field'):
            call('automation_save', **request)
        self.assertEqual(call('automation_list')['automations'], [])
        dependency['required'] = True
        self.assertEqual(call('automation_save', **request)['revision'], 1)
        self.assertEqual(call('automation_backup', key=request['key'])['definition'], request['definition'])

    def test_connector_only_definition_checkpoint_and_disabled_restore(self):
        call = self.client()
        doc = dict(self.document, accounts=[], routes=[], dependencies=[dict(capability='gmail.search',required=True)])
        key = 'mail-review'
        self.assertEqual(call('automation_save',key=key,revision=0,definition=doc)['revision'],1)
        token = 'x'*40
        lease = call('automation_lease',key=key,epoch=0,executor_token=token,operation='claim')
        call('checkpoint_save',key=key,epoch=lease['epoch'],executor_token=token,revision=0,
             checkpoint={'verification':'unknown'})
        restored = self.client()
        snapshot = restored('automation_backup',key=key)
        self.assertEqual(snapshot['definition'],doc)
        report = restored('automation_restore',key=key,definition_sha256=snapshot['definition_sha256'],
                          checkpoint_sha256=snapshot['checkpoint_sha256'],available_capabilities=[])
        self.assertFalse(report['restore_enabled'])
        self.assertEqual(report['missing_required'],['gmail.search'])
        with self.assertRaisesRegex(ValueError,'outside declared accounts'):
            call('automation_save',key=key,revision=1,definition=dict(doc,routes=[dict(account_ref=self.ref)]))

    def test_backup_reads_chat_actions_in_one_batch(self):
        from hashlib import sha256
        from unittest.mock import patch

        call = self.client(self.ref)
        key = 'group-responder'
        call('automation_save', key=key, revision=0, definition=self.document)
        with closing(self.accounts.connect()) as db, db:
            for lane, parent in [(':third', key), (':second', key), (':first', key),
                                 (':other', 'other-responder'), (':missing-runtime', key)]:
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',
                           (lane, parent, self.ref, 'first-generation', lane))
                if lane != ':missing-runtime':
                    db.execute('INSERT INTO automation_runtime(key,revision,checkpoint) VALUES(?,1,?)',
                               (lane, json.dumps({'label': 'בדיקה'})))
            for lane, action, state in [(key, 'parent', 'complete'), (':second', 'z', 'reserved'),
                                        (':second', 'a', 'uncertain'), (':other', 'private', 'reserved'),
                                        (':missing-runtime', 'orphan', 'reserved')]:
                db.execute('INSERT INTO automation_actions VALUES(?,?,?,?)', (lane, action, state, '{}'))

        statements = []
        connect = Accounts.connect
        def traced(accounts):
            db = connect(accounts)
            db.set_trace_callback(statements.append)
            return db
        with patch.object(Accounts, 'connect', traced):
            result = call('automation_backup', key=key)
        action_reads = [s for s in statements if 'SELECT' in s.upper() and 'automation_actions' in s]
        self.assertLessEqual(len(action_reads), 2, action_reads)

        expected = dict(checkpoint_revision=0, checkpoint={}, actions=[
            dict(action_key='parent', state='complete', evidence={})],
            invocation_lanes={lane: dict(checkpoint_revision=1, checkpoint={'label': 'בדיקה'}, actions=[])
                              for lane in (':first', ':second', ':third')})
        expected['invocation_lanes'][':second']['actions'] = [
            dict(action_key='a', state='uncertain', evidence={}),
            dict(action_key='z', state='reserved', evidence={})]
        self.assertEqual({k: result[k] for k in expected}, expected)
        self.assertEqual(list(result['invocation_lanes']), list(expected['invocation_lanes']))
        self.assertEqual(call('checkpoint_get', key=key), expected)
        checksum = sha256(json.dumps(expected, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        self.assertEqual(result['checkpoint_sha256'], checksum)
        restored = call('automation_restore', key=key, definition_sha256=result['definition_sha256'],
                        checkpoint_sha256=checksum, available_capabilities=[])
        self.assertEqual(restored['unresolved_actions'], ['a', 'z'])

    def test_dashboard_backup_categories_and_search(self):
        from types import SimpleNamespace
        from backup_dashboard import panel
        from backup_repository import BackupRepository
        server = SimpleNamespace(accounts=self.accounts,library=True,backups=BackupRepository(self.accounts))
        call = self.client(self.ref)
        def save(key, name, accounts, capability, description):
            doc = dict(self.document,name=name,accounts=accounts,description=description,
                       dependencies=[dict(capability=capability,required=True)])
            call('automation_save',key=key,revision=0,definition=doc)
        self.assertIn('No backups in this category.',panel(server,{'list':'other'}))
        save('bound','Mailbox task',[self.ref],'calendar','Shared schedule')
        save('dependency','Optional workflow',[],'whatsapp.list_messages','Lookup')
        save('mail','WhatsApp newsletter',[],'gmail.search','Mail cleanup')
        whatsapp = panel(server)
        self.assertIn('WhatsApp MCP (2)',whatsapp)
        self.assertIn('Other Automations (1)',whatsapp)
        self.assertIn('backup-delete/bound',whatsapp)
        self.assertIn('backup-delete/dependency',whatsapp)
        self.assertNotIn('backup-delete/mail',whatsapp)
        for term in ('newsletter','cleanup','mail'):
            other = panel(server,dict(list='other',q=term))
            self.assertIn('backup-delete/mail',other)
            self.assertNotIn('backup-delete/bound',other)
            self.assertIn('q='+term,other)
            self.assertIn('name="list" value="other"',other)
        self.assertIn('No matches.',panel(server,dict(list='other',q='Shared schedule')))

    def test_description_round_trip(self):
        call = self.client(self.ref)
        call('automation_save', key='example', revision=0, definition=self.document)
        doc = dict(self.document, description='Checks the approved chat after a verified signal.')
        call('automation_save', key='example', revision=1, definition=doc)
        self.assertEqual(call('automation_backup', key='example')['definition'], doc)
        self.assertEqual(call('automation_list')['automations'][0]['description'], doc['description'])
        with self.assertRaisesRegex(ValueError,'description'):
            call('automation_save', key='example', revision=2, definition=dict(doc, description='x'*321))

    def test_restart_and_lost_response(self):
        save = dict(key='reminder', definition=self.document, revision=0)
        self.client(self.ref)('automation_save', **save)
        replacement = self.client(self.ref)
        self.assertEqual(replacement('automation_save', **save)['revision'], 1)
        self.assertEqual(replacement('automation_list')['automations'],
                         [dict(key='reminder', revision=1, name=self.document['name'])])
        self.assertEqual(replacement('automation_get', key='reminder')['definition'], self.document)

    def test_multilingual_definition_size_boundary(self):
        call = self.client(self.ref)
        key = 'example.invocation'
        for operation, field, expected in [('automation_save', 'definition', 262144),
                                            ('checkpoint_save', 'checkpoint', 262144),
                                            ('automation_action', 'evidence', 2048)]:
            prop = INPUT_SCHEMAS[operation]['properties'][field]
            self.assertIn(f'{expected} UTF-8 bytes', prop['description'])
        doc = dict(self.document, instructions='שלום 🤖')
        size = len(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode())
        doc['instructions'] += 'x' * (256 * 1024 - size)
        call('automation_save', key=key, revision=0, definition=doc)
        with self.assertRaises(RecordLimitError) as error:
            call('automation_save', key=key, revision=1,
                 definition=dict(doc, instructions=doc['instructions'] + 'x'))
        self.assertEqual(error.exception.limit_bytes, AUTOMATION_RECORD_BYTES)
        self.assertEqual(error.exception.actual_bytes, AUTOMATION_RECORD_BYTES + 1)
        self.assertNotIn('שלום', str(error.exception))
        rejected = classify('automation_save', error.exception)
        detail = rejected['structuredContent']
        self.assertEqual(json.loads(rejected['content'][0]['text']), detail)
        self.assertTrue(rejected['isError'])
        self.assertEqual(detail['error_code'], 'RECORD_TOO_LARGE')
        self.assertEqual((detail['limit_bytes'], detail['actual_bytes']), (262144, 262145))
        self.assertFalse(detail['automatic_retry'])
        self.assertIn('revision', detail['next_step'])
        self.assertNotIn('שלום', str(rejected))
        saved = call('automation_get', key=key)
        self.assertEqual((saved['revision'], saved['definition']), (1, doc))

        fence = dict(key=key, executor_token='k'*40)
        fence['epoch'] = call('automation_lease', **fence, epoch=0, operation='claim')['epoch']
        checkpoint = {'text': ''}
        checkpoint['text'] = 'x' * (256 * 1024 - len(json.dumps(checkpoint).encode()))
        call('checkpoint_save', **fence, revision=0, checkpoint=checkpoint)
        with self.assertRaisesRegex(ValueError, 'Record too large'):
            call('checkpoint_save', **fence, revision=1, checkpoint={'text': checkpoint['text'] + 'x'})
        backup = call('automation_backup', key=key)
        self.assertEqual((backup['definition'], backup['checkpoint']), (doc, checkpoint))

    def test_evidence_limit_preserves_reserved_action(self):
        call = self.client(self.ref)
        key = 'evidence-limit'
        call('automation_save', key=key, revision=0, definition=self.document)
        fence = dict(key=key, executor_token='_' * 32)
        fence['epoch'] = call('automation_lease', **fence, epoch=0, operation='claim')['epoch']
        data = {'proof':'פרטי'}
        data['proof'] += 'x' * (ACTION_EVIDENCE_BYTES - len(json.dumps(data, ensure_ascii=False).encode()))
        action = dict(fence, action_key='receipt')
        self.assertTrue(call('automation_action', **action, operation='reserve', evidence=data)['may_execute'])
        before = call('checkpoint_get', key=key)
        with self.assertRaises(RecordLimitError) as error:
            call('automation_action', **action, operation='complete', evidence={'proof':data['proof'] + 'x'})
        self.assertEqual((error.exception.limit_bytes, error.exception.actual_bytes), (2048, 2049))
        self.assertNotIn('פרטי', str(error.exception))
        self.assertEqual(call('checkpoint_get', key=key), before)
        self.assertFalse(call('automation_action', **action, operation='reserve', evidence=data)['may_execute'])

    def test_lease_and_revision_schema_match_runtime(self):
        call = self.client(self.ref)
        key = 'boundary'
        call('automation_save', key=key, revision=0, definition=self.document)
        props = INPUT_SCHEMAS['automation_lease']['properties']
        token = props['executor_token']
        self.assertEqual((token['minLength'], token['maxLength']), (32, 128))
        self.assertEqual(props['epoch']['maximum'], MAX_STORED_COUNTER)
        self.assertEqual(INPUT_SCHEMAS['automation_get']['properties']['if_revision_matches']['maximum'],
                         MAX_STORED_COUNTER)
        for text in ['a'*31, 'b'*129, '?'*32]:
            with self.assertRaises(DefinitionError):
                call('automation_lease', key=key, executor_token=text, epoch=0, operation='claim')
        for size in (32,128):
            token = 'A-'*(size//2)
            lease = call('automation_lease', key=key, executor_token=token, epoch=0, operation='claim')
            call('automation_lease', key=key, executor_token=token, epoch=lease['epoch'], operation='release')

    def test_concurrent_definitions(self):
        self.client(self.ref)('automation_save', key='reminder', revision=0, definition=self.document)
        def update(marker):
            try:
                self.client(self.ref)('automation_save', key='reminder', revision=1,
                                      definition=dict(self.document, name=marker))
                return marker
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [r for r in pool.map(update, ['fixture-2', 'fixture-3']) if r]
        self.assertEqual(len(winners), 1)
        saved = self.client(self.ref)('automation_get', key='reminder')
        self.assertEqual((saved['revision'], saved['definition']['name']), (2, winners[0]))

    def test_scoped_scheduled_calendar_reservation(self):
        key = 'example-schedule'
        call = self.client(self.ref)
        call('automation_save',key=key, revision=0, definition=self.document)
        fence = dict(key=key,executor_token='k'*40)
        fence['epoch'] = call('automation_lease',**fence,epoch=0,operation='claim')['epoch']
        def action(target, operation):
            return call('automation_action', **fence, action_key=target, operation=operation,
                        evidence={'result':'fixture'})
        action('old-edit','reserve')
        action('old-edit','uncertain')
        snapshot = call('automation_backup',key=key)
        with self.assertRaisesRegex(ValueError,'outstanding'):
            action('reminder-one','reserve')
        policy = {key:dict(definition_sha256=snapshot['definition_sha256'],
                           reminders=['reminder-one','reminder-two'],independent_uncertain_edits=['old-edit'])}
        catalog = CloudCatalog([])
        catalog.library = AutomationLibrary(self.accounts,[self.ref],calendar_policy=policy)
        def call(name, **args):
            return json.loads(catalog.call_tool(name,args)['content'][0]['text'])
        fence['epoch'] += 1
        with self.assertRaisesRegex(ValueError,'stale executor'):
            action('reminder-one','reserve')
        fence['epoch'] -= 1
        self.assertTrue(action('reminder-one','reserve')['may_execute'])
        self.assertFalse(action('reminder-one','reserve')['may_execute'])
        for target in ('dependent-edit','reminder-two','calendar.fake'):
            with self.assertRaisesRegex(ValueError,'outstanding'):
                action(target,'reserve')
        action('reminder-one','complete')
        self.assertFalse(action('reminder-one','reserve')['may_execute'])
        self.assertTrue(action('reminder-two','reserve')['may_execute'])
        self.assertEqual(action('old-edit','reserve')['state'],'uncertain')
        self.assertEqual(call('checkpoint_get',key=key)['actions'][0],snapshot['actions'][0])

    def test_internal_invocation_claim_and_reservation(self):
        key = 'example.invocation'
        call = self.client(self.ref)
        call('automation_save', key=key, revision=0, definition=self.document)
        library = AutomationLibrary(self.accounts, [self.ref])
        reserve = library.reserve_verified_invocation
        owner = 'a' * 40
        target = (key, self.ref, 'first-generation', 'private-chat')
        first = reserve(*target, 'source-1', owner, 0)
        epoch = first['lease']['epoch']
        self.assertTrue(first['may_execute'])
        self.assertFalse(reserve(*target, 'source-1', owner, epoch)['may_execute'])
        with self.assertRaisesRegex(ValueError, 'outstanding action'):
            reserve(*target, 'source-2', owner, epoch)
        with self.assertRaisesRegex(ValueError, 'Unavailable invocation account'):
            reserve(key, self.ref, 'replaced-generation', 'private-chat', 'source-1', owner, epoch)
        with self.assertRaisesRegex(ValueError, 'stale executor'):
            reserve(*target, 'source-1', owner, epoch + 1)
        call('automation_lease', key=key, executor_token=owner, epoch=epoch, operation='release')
        with self.assertRaisesRegex(ValueError, 'outstanding action'):
            reserve(*target, 'source-2', 'b' * 40, 0)
        # Reservation failure rolled back the new executor's lease claim too.
        self.assertFalse(reserve(*target, 'source-1', owner, 0)['may_execute'])

    def test_start_requires_exact_fresh_private_source_before_lease(self):
        from worker_signals import InvocationSourceSocket
        from unittest.mock import Mock
        from datetime import datetime, timezone
        key = 'example'
        call = self.client(self.ref)
        call('automation_save', key=key, revision=0, definition=self.document)
        library = AutomationLibrary(self.accounts, [self.ref])
        sock = Mock()
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {stamp} fixture 123@g.us'.encode()
        InvocationSourceSocket(sock, self.accounts, self.ref, 'first-generation').recv(256)
        args = (key, self.ref, 'first-generation', '123@g.us', 'fixture')
        with self.assertRaisesRegex(ValueError, 'Fresh invocation'):
            library.reserve_verified_invocation(*args, 'a'*40, 0, source_event=('edit', stamp))
        accepted = library.reserve_verified_invocation(*args, 'b'*40, 0, source_event=('new', stamp))
        self.assertTrue(accepted['may_execute'])

    def test_session_retries_checkpoint_without_resending(self):
        from datetime import datetime, timezone
        from unittest.mock import Mock
        from invocation_session import InvocationSession
        from worker_signals import InvocationSourceSocket
        key = 'example'
        self.client(self.ref)('automation_save', key=key, revision=0, definition=self.document)
        provider = Mock()
        provider.endpoint.ref = self.ref
        provider.send.return_value = 'receipt'
        sock = Mock()
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {stamp} fixture 123@g.us'.encode()
        InvocationSourceSocket(sock,self.accounts,self.ref,'first-generation').recv(256)
        session = InvocationSession(AutomationLibrary(self.accounts,[self.ref]), provider)
        verify = lambda: {'verified':True,'later_message':False}
        target = (key,'first-generation','123@g.us','fixture')
        import sqlite3
        with closing(self.accounts.connect()) as db, db:
            db.execute("""CREATE TRIGGER fail_start BEFORE INSERT ON invocation_delivery BEGIN
                SELECT RAISE(ABORT,'fixture delivery unavailable'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'fixture delivery unavailable'):
            session.start(*target, ('new', stamp), 'a'*40, 0, 'en', True, False, verify)
        provider.reaction.assert_not_called()
        with closing(self.accounts.connect()) as db, db:
            self.assertEqual(db.execute('SELECT state FROM automation_actions WHERE key=?', (key,)).fetchall(), [])
            self.assertFalse(db.execute('SELECT 1 FROM automation_runtime WHERE key=? AND expires>unixepoch()', (key,)).fetchone())
            db.execute('DROP TRIGGER fail_start')
        start = session.start(*target,('new',stamp),'a'*40,0,'en',True,False,verify)
        self.assertIsNone(start['ack'])
        epoch = start['epoch']
        session.start(*target,('new',stamp),'a'*40,epoch,'en',True,False,verify)
        provider.send.assert_not_called()
        with self.assertRaisesRegex(ValueError,'Checkpoint changed'):
            session.finish(*target,'a'*40,epoch,'🤖 Answer',8,{'source':'fixture'},verify)
        self.assertEqual(session.finish(*target,'a'*40,epoch,'🤖 Answer',0,{'source':'fixture'},verify)['receipt'],'receipt')
        provider.send.assert_called_once_with('123@g.us','🤖 Answer',None)
        provider.edit.assert_not_called()

    def test_deleted_source_settles_without_whatsapp_calls(self):
        from datetime import datetime, timezone
        from unittest.mock import Mock
        from invocation_session import InvocationSession
        from worker_signals import InvocationSourceSocket
        key = 'example'
        self.client(self.ref)('automation_save', key=key, revision=0, definition=self.document)
        provider = Mock()
        provider.endpoint.ref = self.ref
        sock = Mock()
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {stamp} fixture 123@g.us'.encode()
        InvocationSourceSocket(sock,self.accounts,self.ref,'first-generation').recv(256)
        session = InvocationSession(AutomationLibrary(self.accounts,[self.ref]), provider)
        verify = lambda: {'verified':True,'later_message':False}
        target = (key,'first-generation','123@g.us','fixture')
        start = session.start(*target,('new',stamp),'a'*40,0,'en',False,True,verify)
        provider.reset_mock()
        result = session.finish(*target,'a'*40,start['epoch'],'🤖 Late',0,{},
                                lambda: {'verified':False,'deleted':True})
        self.assertEqual((result['reason'],result['expires']),('source_deleted',0))
        self.assertEqual(provider.mock_calls, [])

    def test_cancel_clears_typing_and_rejects_late_final(self):
        from datetime import datetime, timezone
        from unittest.mock import Mock
        from invocation_session import InvocationSession
        from worker_signals import InvocationSourceSocket
        key = 'example'
        self.client(self.ref)('automation_save', key=key, revision=0, definition=self.document)
        provider = Mock()
        provider.endpoint.ref = self.ref
        sock = Mock()
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {stamp} fixture 123@g.us'.encode()
        InvocationSourceSocket(sock,self.accounts,self.ref,'first-generation').recv(256)
        session = InvocationSession(AutomationLibrary(self.accounts,[self.ref]), provider)
        verify = lambda: {'verified':True,'later_message':False}
        target = (key,'first-generation','123@g.us','fixture')
        start = session.start(*target,('new',stamp),'a'*40,0,'en',False,True,verify)
        for _ in range(2):
            saved = session.cancel(*target,'a'*40,start['epoch'],0,{'source':'fixture'})
            self.assertEqual(saved['checkpoint_revision'],1)
        provider.typing.assert_called_with('123@g.us', False)
        with self.assertRaises(ValueError):
            session.finish(*target,'a'*40,start['epoch'],'🤖 Late',1,{},verify)
        provider.send.assert_not_called()
        provider.edit.assert_not_called()

    def test_finish_invocation_commits_checkpoint_and_evidence_together(self):
        key = 'example.invocation'
        call = self.client(self.ref)
        call('automation_save', key=key, revision=0, definition=self.document)
        library = AutomationLibrary(self.accounts, [self.ref])
        reserved = library.reserve_verified_invocation(key, self.ref, 'first-generation', 'chat', 'source', 'a'*40, 0)
        args = (key, self.ref, 'first-generation', 'chat', 'source', 'a'*40, reserved['lease']['epoch'])
        evidence = {'receipt':'verified-fixture'}
        checkpoint = {'source':'source'}
        with self.assertRaisesRegex(ValueError, 'Checkpoint changed'):
            library.finish_invocation_action(*args, evidence, 9, checkpoint)
        self.assertEqual(call('checkpoint_get', key=key)['actions'][0]['state'], 'reserved')
        for _ in range(2):
            self.assertEqual(library.finish_invocation_action(*args, evidence, 0, checkpoint),
                             {'action_state':'complete', 'checkpoint_revision':1})
        self.assertEqual(call('checkpoint_get', key=key)['checkpoint'], checkpoint)

    def test_simultaneous_verified_starts_share_one_action_and_epoch(self):
        key = 'example.invocation'
        self.client(self.ref)('automation_save', key=key, revision=0, definition=self.document)
        clients = [AutomationLibrary(Accounts(self.root), [self.ref]) for _ in range(2)]
        ready = Barrier(2)

        def start(client):
            ready.wait(timeout=5)
            return client.reserve_verified_invocation(
                key, self.ref, 'first-generation', 'fixture-chat', 'same-source', 'a' * 40, 0)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(start, clients))
        self.assertCountEqual([r['may_execute'] for r in results], [True, False])
        self.assertEqual(results[0]['action_key'], results[1]['action_key'])
        self.assertEqual(results[0]['lease']['epoch'], results[1]['lease']['epoch'])

    def test_concurrent_invocation_ack_reservation(self):
        first, second = self.client(self.ref), self.client(self.ref)
        key = 'example.invocation'
        first('automation_save', key=key, revision=0, definition=self.document)
        owner = dict(key=key, executor_token='a'*40)
        lease = first('automation_lease', **owner, epoch=0, operation='claim')
        args = dict(owner, epoch=lease['epoch'], action_key='event-1.ack')
        ready = Barrier(2)

        def reserve(client):
            ready.wait(timeout=5)
            return client('automation_action', **args, operation='reserve', evidence={})['may_execute']

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(reserve, (first, second)), [True, False])
        first('automation_action', **args, operation='uncertain', evidence={'reason': 'lost response'})
        retry = self.client(self.ref)('automation_action', **args, operation='reserve', evidence={})
        self.assertEqual(retry, {'may_execute': False, 'state': 'uncertain'})

    def test_twelve_disabled_restores_and_fencing(self):
        source, target = self.client(self.ref), self.client(self.ref)
        keys = [f'fixture.{i}' for i in range(12)]
        for key in keys:
            source('automation_save', key=key, revision=0, definition=self.document)
        self.assertEqual(len(target('automation_list')['automations']), 12)
        for key in keys:
            snap = target('automation_backup', key=key)
            check = target('automation_restore', key=key, definition_sha256=snap['definition_sha256'],
                           checkpoint_sha256=snap['checkpoint_sha256'], available_capabilities=[])
            self.assertFalse(check['restore_enabled'])
            self.assertEqual(check['missing_required'], ['calendar'])
            self.assertEqual(snap['definition'], self.document)
        key = keys[0]
        token = 'a'*40
        lease = source('automation_lease', key=key, executor_token=token, epoch=0, operation='claim')
        fence = dict(key=key, executor_token=token, epoch=lease['epoch'])
        with self.assertRaises(ValueError):
            target('automation_lease', key=key, executor_token='b'*40, epoch=0, operation='claim')
        cp = dict(fence, revision=0, checkpoint={'verification':'unknown'})
        self.assertEqual(source('checkpoint_save', **cp), source('checkpoint_save', **cp))
        act = dict(fence, action_key='once', operation='reserve', evidence={})
        self.assertTrue(source('automation_action', **act)['may_execute'])
        self.assertFalse(source('automation_action', **act)['may_execute'])
        source('automation_lease', **fence, operation='release')
        new = target('automation_lease', key=key, executor_token='b'*40, epoch=0, operation='claim')
        self.assertGreater(new['epoch'], fence['epoch'])
        with self.assertRaises(ValueError):
            source('checkpoint_save', **cp)
        fresh = dict(key=key, executor_token='b'*40, epoch=new['epoch'])
        self.assertFalse(target('automation_action', **fresh, action_key='once',operation='reserve', evidence={})['may_execute'])
        with self.assertRaises(ValueError):
            target('automation_action', **fresh, action_key='another',operation='reserve', evidence={})
        target('automation_action', **fresh, action_key='once',operation='complete',evidence={'receipt':'fixture'})
        self.assertEqual(target('automation_backup',key=key)['actions'][0]['state'],'complete')

    def test_route_and_generation_isolation(self):
        save = dict(key='reminder', revision=0, definition=self.document)
        self.client(self.ref)('automation_save', **save)
        def check_hidden(client):
            self.assertEqual(client('automation_list')['automations'], [])
            with self.assertRaises(ValueError):
                client('automation_get', key='reminder')
            with self.assertRaises(ValueError):
                client('automation_save', **save)
        check_hidden(self.client('person-b'))
        self.accounts.begin_delete(self.ref, 'first-generation')
        check_hidden(self.client(self.ref))
        self.accounts.finish_delete(self.ref)
        self.assertEqual(self.accounts.add('Replacement', 'next-generation'), self.ref)
        check_hidden(self.client(self.ref))


if __name__ == '__main__':
    unittest.main()
