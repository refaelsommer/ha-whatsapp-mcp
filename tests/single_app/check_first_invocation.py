"""Cold and installed owner routes with real source admission and fake worker IPC."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
import chat_permissions
from cloud_catalog import AccountEndpoint, CloudCatalog
from invocation_identity import invocation_action_key
import read_requests
from scoped_invocation import bind
from worker_signals import InvocationSourceSocket
from signal_lists import SignalLists
from trigger_policy import Declined


class FirstInvocation(unittest.TestCase):
    chat = '222@g.us'
    generation = 'generation'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.accounts = Accounts(self.root)
        self.ref = self.accounts.add('Person A', self.generation)
        self.library = AutomationLibrary(self.accounts, [self.ref])
        self.library.call('automation_save', dict(key='example', revision=0, definition=dict(
            schema_version=1, name='Example', instructions='Reply once', accounts=[self.ref],
            triggers=[], dependencies=[], routes=[], extensions={}, intended_enabled=True)))
        chat_permissions.initialize(self.accounts)
        chat_permissions.set_account_role(self.accounts, self.ref, self.generation, 'write')
        with closing(self.accounts.connect()) as db, db:
            read_requests.tables(db)
        self.stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.seconds = int(datetime.fromisoformat(self.stamp.replace('Z', '+00:00')).timestamp())
        self.reactions = []
        self.verified = True
        for target, callback in [('approval_notices.post_notice', self.notice),
                                 ('scoped_invocation.archive_client.query', self.query),
                                 ('invocation_session.InvocationTyping.start', None)]:
            mock = patch(target, side_effect=callback)
            self.addCleanup(mock.stop)
            mock.start()

    def notice(self, path, uid, payload):
        self.reactions.append(('notice', payload['Phase'], payload['Chat'], payload['Source'],
                               payload['Kind'], payload['Stamp']))
        return True

    def query(self, path, ref, args):
        if args['operation'] == 'chat_label':
            return 'Fixture'
        self.assertEqual(args['operation'], 'verify_invocation')
        self.assertEqual(args['jid'], self.chat)
        self.assertEqual(args['source_seconds'], self.seconds)
        if args.get('include_group_command') and hasattr(self,'group_text'):
            return dict(verified=True,later_message=False,source_text=self.group_text,
                        group_source_length=len(self.group_text))
        return dict(verified=self.verified, later_message=False)

    def dispatch(self, name, args):
        mid = args.get('message_id', args.get('reply_to'))
        if name == 'check_text_send':
            return dict(structuredContent=dict(jid=self.chat, reply_chat_jid=self.chat,
                reply_id=mid, allow_send=True, recipient_allowed=True))
        if name == 'set_invocation_reaction':
            self.reactions.append(('provider', args['emoji'], args['chat_jid'], mid))
            return dict(structuredContent=dict(chat_jid=self.chat, message_id=mid, removed=False))
        self.assertEqual(name, 'message_context')
        return dict(structuredContent=dict(chat_jid=self.chat, target_index=0,
            messages=[dict(id=mid, chat_jid=self.chat, from_me=True, text='Example hello')]))

    def bind(self, known):
        chats = ['111@g.us'] + ([self.chat] if known else [])
        tools = {'react', 'invocation_start', 'invocation_finish', 'message_context', 'typing', 'send_message'}
        endpoint = AccountEndpoint(self.ref, tools, lambda: [], self.dispatch)
        profile = dict(token='fixture', notice_edit_key='11' * 32, invocation_reactions=True,
                       cloud_write_preflight=True, invocation_source_events=True,
                       send_recipients=chats, signal={'invocation_names':'Example'},
                       invocation_routes={c:dict(automation='example', editable=False, quote_required=True)
                                          for c in chats})
        handlers = {}
        approvals = SimpleNamespace(accounts=self.accounts, root=self.root)
        self.catalog = CloudCatalog([bind(endpoint, profile, approvals, self.library, handlers)])
        self.handler = handlers[self.ref]

    def wait(self, thread):
        if thread is not None:
            thread.join(5)
            self.assertFalse(thread.is_alive())

    def admit(self, kind, mid, *, deliver=True):
        sock = Mock()
        sock.recv.return_value = f'SOURCE1 {kind} {self.stamp} {mid} {self.chat}'.encode()
        workers = []

        def receive(chat, source):
            workers.append(self.handler(chat, source))
        receiver = InvocationSourceSocket(sock, self.accounts, self.ref, self.generation,
                                          receive if deliver else None)
        receiver.recv(256)
        receiver.recv(256)  # repeated exact source datagram
        self.assertEqual(len(workers), int(deliver))
        for worker in workers:
            self.wait(worker)
        ref = receiver.reference_for([('INVOKE:' + self.chat).encode()])
        self.assertTrue(ref)
        return ref

    def start_response(self, ref):
        return self.catalog.call_tool('person_a__invocation_start',
            dict(event_ref=ref, epoch=0, language='en'))

    def start(self, ref):
        return self.start_response(ref)['structuredContent']

    def assert_queued(self, ref, reason):
        result = self.start_response(ref)
        self.assertIs(result['isError'], False)
        value = result['structuredContent']
        self.assertEqual(json.loads(result['content'][0]['text']), value)
        self.assertEqual(value['state'], 'queued')
        self.assertEqual(value['reason_code'], reason)
        self.assertIs(value['automatic_retry'], False)
        self.assertNotIn('executor_token', value)
        return value

    def queued_refs(self):
        with closing(self.accounts.connect()) as db:
            return [row[0] for row in db.execute('SELECT event_ref FROM invocation_queue ORDER BY seq')]

    def test_edit_replaces_old_wake_without_claiming_successor(self):
        for known, mid in ((False, 'cold'), (True, 'active')):
            with self.subTest(known=known):
                self.bind(known)
                old = self.admit('new', mid, deliver=False)
                latest = self.admit('edit', mid, deliver=False)
                result = self.start_response(old)
                value = result['structuredContent']
                self.assertIs(result['isError'], False)
                self.assertEqual(json.loads(result['content'][0]['text']), value)
                self.assertEqual((value['state'], value['reason_code']), ('superseded', 'source_edited'))
                self.assertIs(value['stop'], True)
                self.assertIs(value['automatic_retry'], False)
                self.assertFalse({'source_text', 'executor_token', 'epoch', 'event_ref'} & value.keys())
                self.assertEqual(self.reactions, [])
                self.assertEqual(self.queued_refs(), [])
                if known:
                    self.assertEqual(self.start(latest)['message_id'], mid)

    def test_missing_ref_is_not_proof_of_edit_or_permission_failure(self):
        self.bind(True)
        from tool_failures import classify
        self.admit('new', 'known', deliver=False)
        with self.assertRaisesRegex(ValueError, 'Fresh invocation unavailable') as exc:
            self.start_response('f' * 32)
        result = classify('person_a__invocation_start', exc.exception)
        self.assertTrue(result['isError'])
        value = result['structuredContent']
        self.assertEqual(value['error_code'], 'INVOCATION_SOURCE_UNVERIFIED')
        self.assertIs(value['automatic_retry'], False)
        self.assertEqual(self.queued_refs(), [])

    def test_pre_activation_events_join_fifo_once(self):
        self.bind(False)
        first = self.admit('new', 'first')
        second = self.admit('new', 'second')
        self.assertEqual(self.queued_refs(), [])
        pending = self.assert_queued(first, 'route_activation')
        self.assertEqual(pending['operations']['write'], 'approved')
        self.assertEqual(self.queued_refs(), [first])
        self.bind(True)
        for _ in range(2):
            self.assert_queued(second, 'earlier_invocation')
            self.assertEqual(self.queued_refs(), [first, second])
        self.assertEqual(self.start(first)['message_id'], 'first')

    def test_cold_unverified_source_never_queued(self):
        self.bind(False)
        self.verified = False
        result = self.start_response(self.admit('new', 'invalid'))
        self.assertIs(result['isError'], True)
        self.assertEqual(result['structuredContent']['error_code'], 'INVOCATION_SOURCE_UNVERIFIED')
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        self.assertEqual(self.queued_refs(), [])
        self.assertEqual(self.reactions, [])

    def exercise(self, kind, known):
        self.bind(known)
        ref = self.admit(kind, 'first')
        self.wait(self.handler(self.chat, 'first'))
        expected = (('provider', '👀', self.chat, 'first') if known else
                    ('notice', 'eyes', self.chat, 'first', kind, self.seconds))
        self.assertEqual(self.reactions, [expected])
        if not known:
            self.assertEqual(self.start(ref)['operations']['write'], 'approved')
            self.bind(True)
            self.wait(self.handler(self.chat, 'first'))
        self.assertEqual(self.start(ref)['message_id'], 'first')
        self.wait(self.handler(self.chat, 'first'))
        self.assertEqual(self.reactions, [expected, ('provider', '🤔', self.chat, 'first')])
        self.admit(kind, 'second')
        self.assertEqual(self.reactions[2:], [('provider', '👀', self.chat, 'second')])

    def test_disabled_group_start_omits_roster_and_recovery(self):
        from owner_requests import set_permission
        set_permission(self.accounts,self.ref,self.generation,'cross_chat',True,expected=False)
        self.bind(True)
        self.group_text = 'Example create a group named Culture\n' + '\n'.join(
            f'+1555000{i:04d}' for i in range(1023))
        result = self.start_response(self.admit('new','first'))
        for value in (result['structuredContent'],json.loads(result['content'][0]['text'])):
            self.assertFalse({'request_id','resume_until','recovery_guidance','group_source_length',
                              'pending_group_draft_id'} & value.keys())
            self.assertIn('disabled',value['owner_request_guidance'])
            self.assertNotIn('create_group', value['owner_request_guidance'])
            self.assertTrue(value['owner_request_permissions']['cross_chat'])

    def test_disabled_add_start_omits_recent_group(self):
        from owner_requests import set_permission
        self.chat = '123456789@s.whatsapp.net'
        set_permission(self.accounts,self.ref,self.generation,'cross_chat',True,expected=False)
        self.bind(True)
        with closing(self.accounts.connect()) as db, db:
            db.execute("""INSERT INTO owner_request_jobs VALUES('a',?,?,'parent','123@g.us','hash',
                        0,NULL,NULL,'created','{}',?)""",(self.generation,self.chat,self.seconds-10))
        self.group_text = 'Example תוסיף לקבוצה גם את דני'
        result = self.start(self.admit('new','first'))
        self.assertNotIn('recent_group_jid',result)

    def test_first_named(self):
        self.exercise('new', False)

    def test_first_reaction(self):
        self.exercise('reaction', False)

    def test_known_named(self):
        self.exercise('new', True)

    def test_known_reaction(self):
        self.exercise('reaction', True)

    def test_lifecycle_reactions_excluded_from_trigger_snapshot(self):
        lists = SignalLists(self.accounts, {self.ref: {'signal': {'invocation_names': 'Example'}}})
        with closing(self.accounts.connect()) as db, db:
            lists.change(db, self.ref, self.generation, 'reactions', '🔔', True)
            for emoji in ('👀', '🤔', '✅', '❌'):
                for value in (emoji, emoji + '\ufe0f', '🔥,' + emoji):
                    with self.subTest(value=value), self.assertRaisesRegex(Declined, 'invalid_reaction'):
                        lists.change(db, self.ref, self.generation, 'reactions', value, True, batch=True)
        with patch('signal_lists.publish_worker_snapshot') as publish:
            path = self.root / 'reactions.json'
            allowed = lists.publish_reactions(self.ref, path, 501, {})
            self.assertEqual(set(allowed), {'🔔'})
            publish.assert_called_once_with(path, 501, allowed)

    def test_unapproved_owner_reaction_no_duplicate_notice(self):
        chat_permissions.set_account_role(self.accounts, self.ref, self.generation, 'individual')
        self.bind(False)
        ref = self.admit('reaction', 'pending')
        result = self.start(ref)
        self.assertEqual(result['operations']['write'], 'pending')
        self.wait(self.handler(self.chat, 'pending'))
        self.assertEqual([entry[1] for entry in self.reactions], ['eyes', 'thinking', 'notice'])

    def test_refuse_spoof_and_late_feedback(self):
        self.bind(False)
        self.verified = False
        self.admit('new', 'invalid')
        self.verified = True
        for mid in ('participant', 'started', 'thinking'):
            self.admit('reaction', mid, deliver=False)
            action = invocation_action_key(self.ref, self.generation, self.chat, mid, ('reaction', self.stamp))
            with closing(self.accounts.connect()) as db, db:
                if mid == 'participant':
                    db.execute('INSERT INTO participant_sources VALUES(?,?,?,?,?,?,?)',
                        (self.ref, self.generation, self.chat, mid, 'reaction', self.stamp, 'fixture'))
                elif mid == 'started':
                    db.execute("INSERT INTO invocation_delivery(action, state) VALUES(?, 'starting')", (action,))
                else:
                    db.execute("INSERT INTO invocation_approval_notices VALUES(?, 'thinking', 'accepted')", (action,))
            self.wait(self.handler(self.chat, mid))
        self.assertEqual(self.reactions, [])


if __name__ == '__main__':
    unittest.main()
