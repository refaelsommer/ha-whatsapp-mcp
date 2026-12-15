from contextlib import closing
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from invocation_provider import InvocationProvider, mark_reply_ready


class InvocationProviderTests(unittest.TestCase):
    def test_fixed_approval_notice_requires_worker_confirmation_once(self):
        from io import BytesIO
        import struct
        from tempfile import TemporaryDirectory
        from unittest.mock import MagicMock
        from accounts import Accounts
        from approval_notices import ApprovalNotices

        with TemporaryDirectory() as root:
            notices = ApprovalNotices(Accounts(root), Path(root), 501)
            cases = [
                ('eyes', b'{"accepted":true,"receipt":""}\n', 'accepted'),
                ('notice', b'{"accepted":true,"receipt":"example-id"}\n', 'accepted'),
                ('notice', b'{"accepted":"false","receipt":"example-id"}\n', 'uncertain'),
                ('notice', b'{"accepted":true,"receipt":17}\n', 'uncertain'),
                ('notice', b'[]\n', 'uncertain'),
                ('notice', b'{"accepted":true,"receipt":"example-id"}' + b' ' * 3000 + b'\n', 'uncertain'),
            ]
            for index, (phase, reply, expected) in enumerate(cases):
                with self.subTest(index=index), patch('approval_notice_client.socket.SO_PEERCRED', 17, create=True), \
                        patch('approval_notice_client.socket.socket') as transport:
                    client = MagicMock()
                    transport.return_value.__enter__.return_value = client
                    client.getsockopt.return_value = struct.pack('3i', 1, 501, 1)
                    client.makefile.return_value = BytesIO(reply)
                    args = ('person-a', 'fixture', 'chat', str(index), ('new','stamp',1), phase)
                    self.assertEqual(notices.mark(*args), expected)
                    self.assertEqual(notices.mark(*args), expected)
                    client.sendall.assert_called_once()

    def test_ready_reaction_separates_text_dispatch_only_when_reaction_attempted(self):
        for result in ('accepted', 'unconfirmed', 'disabled'):
            with self.subTest(result=result), patch('invocation_provider.time.sleep') as pause:
                provider = Mock()
                provider.reaction.return_value = result
                self.assertEqual(mark_reply_ready(provider, 'chat', 'source'), result)
                provider.reaction.assert_called_once_with('chat', 'source', '✅')
                if result == 'disabled':
                    pause.assert_not_called()
                else:
                    pause.assert_called_once_with(0.55)

    def test_permission_request_requires_exact_owner_source(self):
        from scoped_invocation import verify_owner_request
        group = '123@g.us'
        endpoint = Mock()
        message = dict(id='request',chat_jid=group,from_me=True,text='Please approve this member')
        context = dict(chat_jid=group,messages=[message],target_index=0)
        endpoint.call_tool.return_value = dict(structuredContent=context)
        verify_owner_request(endpoint,group,'request')
        for change in (dict(chat_jid='456@g.us'),dict(from_me=False),dict(id='other'),
                       dict(forwarded=True),dict(text='🤖 approved')):
            with self.subTest(change=change):
                endpoint.call_tool.return_value = dict(structuredContent=dict(context,messages=[dict(message,**change)]))
                with self.assertRaises(ValueError):
                    verify_owner_request(endpoint,group,'request')

    def test_participant_wake_requires_a_current_group_grant_at_event_time(self):
        from datetime import datetime, timedelta, timezone
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        from worker_signals import InvocationSourceSocket
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Fixture', 'generation')
            sock = Mock()
            gate = InvocationSourceSocket(sock, accounts, ref, 'generation')
            def wake(group='123@g.us', sender='555@lid', kind='new', age=0):
                stamp = (datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat().replace('+00:00','Z')
                sock.recv.return_value = f'SOURCE2 {kind} {stamp} message {group} {sender}'.encode()
                return gate.recv(256)
            accounts.request_participant(ref,'generation','123@g.us','555@lid','Group','Person','grant')
            self.assertEqual(wake(), b'')
            with closing(accounts.connect()) as db, db:
                request = db.execute('SELECT id FROM invocation_permission_requests').fetchone()[0]
            with self.assertRaises(ValueError):
                accounts.confirm_participant(request)
            accounts.save_invocation_topics(ref,'generation','123@g.us','Release dates',0)
            accounts.confirm_participant(request)
            self.assertEqual(wake(age=60), b'')
            self.assertEqual(wake(sender='777@lid'), b'')
            self.assertEqual(wake(group='456@g.us'), b'')
            for kind in ('new','edit','reaction'):
                self.assertEqual(wake(kind=kind), b'')
            with closing(accounts.connect()) as db, db:
                events = db.execute('SELECT participant,kind,topic_revision FROM member_invocations ORDER BY kind').fetchall()
                self.assertEqual(events,[('555@lid',k,1) for k in ('edit','new','reaction')])
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_event_refs').fetchone()[0],0)
            accounts.revoke_participant(accounts.invocation_participants()[0][0])
            self.assertEqual(wake(), b'')

    def test_member_feedback_does_not_hold_registry_writer_or_publish_early(self):
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        from member_wakes import next_wake
        from worker_signals import InvocationSourceSocket

        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('First', 'first')
            other = accounts.add('Second', 'second')
            grant = accounts.approve_member(ref, 'first', '111@g.us', '22@lid', 'Team',
                                            'Member', 'Updates', 0, ['Answer briefly'])
            routes = {'dot': ('fixture', '')}
            observations = []

            def feedback(chat, message, emoji):
                with closing(accounts.connect()) as db, db:
                    db.execute('PRAGMA busy_timeout=0')
                    db.execute('UPDATE accounts SET name=? WHERE ref=?', ('Updated', other))
                observations.append(next_wake(accounts, routes))
                if message == 'revoked':
                    accounts.revoke_participant(grant)
                raise TimeoutError('unconfirmed fixture reaction')

            provider, sock = Mock(), Mock()
            provider.reaction.side_effect = feedback
            gate = InvocationSourceSocket(sock, accounts, ref, 'first', member_provider=provider)

            def receive(message):
                stamp = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
                sock.recv.return_value = f'SOURCE2 new {stamp} {message} 111@g.us 22@lid'.encode()
                self.assertEqual(gate.recv(256), b'')

            receive('first')
            self.assertEqual(observations, [None])
            wake = next_wake(accounts, routes)
            self.assertEqual(wake[0], 'dot')
            receive('first')  # A repeated new envelope may have a different timestamp.
            self.assertIsNone(next_wake(accounts, routes))
            provider.reaction.assert_called_once_with('111@g.us', 'first', '👀')
            receive('revoked')
            self.assertEqual(observations, [None, None])
            self.assertIsNone(next_wake(accounts, routes))

    def test_member_feedback_recovers_after_stopped_publisher_and_registry_upgrade(self):
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        from invocation_timing import MEMBER_FEEDBACK_WAIT_SECONDS
        from member_directory import MemberDirectory
        from member_responder import MemberResponder
        from member_wakes import next_wake
        from worker_signals import InvocationSourceSocket

        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('First', 'first')
            grant = accounts.approve_member(ref, 'first', '111@g.us', '22@lid', 'Team',
                                            'Member', 'Updates', 0, ['Answer briefly'])
            provider = Mock()
            provider.reaction.side_effect = SystemExit('simulated stop')
            sock = Mock()
            stamp = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
            sock.recv.return_value = f'SOURCE2 new {stamp} source 111@g.us 22@lid'.encode()
            gate = InvocationSourceSocket(sock, accounts, ref, 'first', member_provider=provider)
            with self.assertRaises(SystemExit):
                gate.recv(256)
            accounts = Accounts(root)
            routes = {'dot': ('fixture', '')}
            self.assertIsNone(next_wake(accounts, routes))
            status = MemberDirectory(accounts).invocation_status(ref, grant, 'source')['latest']
            self.assertFalse(status['wake_selected'])
            event = status['event_ref']
            responder = MemberResponder(accounts, 'dot')
            with closing(accounts.connect()) as db, db:
                with self.assertRaisesRegex(ValueError, 'unavailable'):
                    responder.lookup(db, event)
                delay, = db.execute('SELECT feedback_until-unixepoch() FROM member_invocations').fetchone()
                self.assertTrue(0 < delay <= MEMBER_FEEDBACK_WAIT_SECONDS)
                db.execute('UPDATE member_invocations SET feedback_until=unixepoch()-1')
            self.assertEqual(next_wake(accounts, routes), ('dot', event))
            with closing(accounts.connect()) as db, db:
                self.assertEqual(responder.lookup(db, event)['member_name'], 'Member')
                # Reopen a pre-upgrade registry containing the existing selected event.
                db.execute('ALTER TABLE member_invocations DROP COLUMN feedback_until')
            upgraded = Accounts(root)
            self.assertIsNone(next_wake(upgraded, routes))
            with closing(upgraded.connect()) as db:
                self.assertEqual(db.execute('SELECT ref,feedback_until,wake_bot FROM member_invocations').fetchall(),
                                 [(event, 0, 'dot')])
            provider.reaction.assert_called_once_with('111@g.us', 'source', '👀')

    def test_owner_reaction_is_account_local_fresh_and_deduplicated(self):
        from accounts import Accounts
        from datetime import datetime, timedelta, timezone
        from tempfile import TemporaryDirectory
        from signal_lists import SignalLists
        from worker_signals import InvocationSourceSocket
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            a = accounts.add('First', 'a')
            b = accounts.add('Second', 'b')
            lists = SignalLists(accounts, {ref: {'signal': {}} for ref in (a, b)})
            with self.assertRaisesRegex(ValueError,'duplicate'):
                lists.edit(a, 'a', 'reactions', '🔔, 🧑‍💻,🔔', True)
            lists.edit(a, 'a', 'reactions', '🔔, 🧑‍💻', True)
            with self.assertRaises(ValueError):
                lists.edit(a, 'a', 'reactions', '🚀,🤔', True)
            with closing(accounts.connect()) as db, db:
                self.assertEqual(set(lists.values(a, 'reactions', db)), {'🔔', '🧑‍💻'})
                self.assertFalse(lists.values(b, 'reactions', db))
            sock = Mock()
            gate = InvocationSourceSocket(sock, accounts, a, 'a')
            stamp = datetime.now(timezone.utc)
            def receive(prefix, when, actor=''):
                iso = when.isoformat().replace('+00:00','Z')
                sock.recv.return_value = f'{prefix} reaction {iso} msg 123@g.us{actor}'.encode()
                return gate.recv(256)
            self.assertEqual(receive('SOURCE2', stamp, ' 456@lid'), b'')
            self.assertEqual(receive('SOURCE1', stamp-timedelta(minutes=31)), b'')
            self.assertEqual(receive('SOURCE1', stamp-timedelta(minutes=21)), b'INVOKE:123@g.us')
            self.assertEqual(receive('SOURCE1', stamp-timedelta(minutes=21)), b'')
            lists.edit(a, 'a', 'reactions', '🔔', False)
            with self.assertRaisesRegex(ValueError,'last_reaction'):
                lists.edit(a, 'a', 'reactions', '🧑‍💻', False)
            with closing(accounts.connect()) as db, db:
                self.assertEqual(set(lists.values(a, 'reactions', db)), {'🧑‍💻'})

    def test_signal_settings_cannot_follow_a_reused_or_deleting_account_slot(self):
        from tempfile import TemporaryDirectory
        from accounts import Accounts
        from signal_lists import SignalLists
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Same name', 'first')
            accounts.add('Peer', 'peer')
            lists = SignalLists(accounts, {ref: {'signal': {'invocation_names':'Hello', 'watches':{}}}})
            for invalid in ('ab', '1א2ב!', '123', 'a b', 'HELLO'):
                with self.assertRaises(ValueError):
                    lists.edit(ref,'first','names',invalid,True)
            lists.edit(ref,'first','names','רובי',True)
            lists.edit(ref,'first','names','רובי',False)
            accounts.begin_delete(ref, 'first')
            for kind, value in [('names', 'Test'), ('chats', '111@g.us'), ('reactions', '🔔')]:
                with self.assertRaisesRegex(ValueError, 'Account changed'):
                    lists.edit(ref, 'first', kind, value, True)
            accounts.finish_delete(ref)
            self.assertEqual(accounts.add('Same name', 'second'), ref)
            self.assertIsNone(lists.saved_values(ref, 'first', 'names'))
            self.assertEqual(accounts.permission_targets(ref, 'first'), [])
            self.assertEqual(lists.saved_values(ref, 'second', 'names'), {'Hello':''})
            self.assertEqual(len(accounts.permission_targets(ref, 'second')), 1)

    def setUp(self):
        self.endpoint = Mock(allowed_tools={'send_message', 'typing', 'edit_message'})
        self.endpoint.call_tool.return_value = {'structuredContent': {'chat_jid': 'chat', 'id': 'ack', 'from_me': True}}
        self.provider = InvocationProvider(self.endpoint)

    def test_reactions_require_opt_in_and_scoped_transport(self):
        provider = InvocationProvider(self.endpoint, reactions=True)
        provider.reaction('chat', 'source', '👀')
        self.endpoint.call_tool.assert_not_called()
        self.endpoint.allowed_tools.add('react')
        self.provider.reaction('chat', 'source', '🤔')
        self.endpoint.call_tool.assert_not_called()
        self.endpoint.ref = 'person-a'
        provider.reaction_key = 'aa'*32
        self.endpoint.call_tool.side_effect = TimeoutError()
        self.assertEqual(provider.reaction('chat', 'source', '✅'), 'unconfirmed')
        name, args = self.endpoint.call_tool.call_args.args
        self.assertEqual(name, 'set_invocation_reaction')
        self.assertEqual(args['message_id'], 'source')
        self.assertEqual(len(args['proof']), 64)

    def test_quote_and_exact_edit(self):
        self.provider.send('chat', '🤖 Answer', 'source')
        self.endpoint.call_tool.assert_called_with('send_message', {'recipient': 'chat', 'text': '🤖 Answer', 'reply_to': 'source'})
        self.assertEqual(self.provider.edit('chat', 'ack', '🤖 Answer'), 'ack')
        self.endpoint.call_tool.return_value['structuredContent']['id'] = 'different'
        with self.assertRaises(RuntimeError):
            self.provider.edit('chat', 'ack', '🤖 Answer')

    def test_failed_typing_start_preserves_original_error(self):
        from invocation_feedback import InvocationTyping
        provider = Mock()
        provider.typing.side_effect = [ValueError('Start denied'), TimeoutError('Cleanup unavailable')]
        indicator = InvocationTyping(provider)
        with self.assertRaisesRegex(ValueError, 'Start denied'):
            indicator.start('chat', 'action', lambda: True)
        self.assertEqual(indicator.active, {})
        self.assertEqual([call.args for call in provider.typing.call_args_list],
                         [('chat', True), ('chat', False)])

    def test_refresh_stops_on_lease_loss_and_deadline(self):
        from threading import Event
        from invocation_feedback import InvocationTyping
        for lifetime, valid in [(1, False), (0.02, True)]:
            stopped = Event()
            provider = Mock()
            provider.typing.side_effect = lambda chat,on: None if on else stopped.set()
            indicator = InvocationTyping(provider,interval=0.005,lifetime=lifetime)
            indicator.start('chat','action',lambda:valid)
            self.assertTrue(stopped.wait(1))
            self.assertEqual(provider.typing.call_args.args, ('chat',False))
            calls = provider.typing.call_count
            indicator.finish('chat','action')
            self.assertEqual(provider.typing.call_count, calls)

    def test_superseded_typing_loop_cannot_stop_the_new_loop_for_the_same_action(self):
        from unittest.mock import patch
        from invocation_feedback import InvocationTyping
        provider = Mock()
        indicator = InvocationTyping(provider)
        with patch('invocation_feedback.Thread') as thread:
            indicator.start('chat', 'action', lambda: True)
            old_refresh = thread.call_args.kwargs['target']
            indicator.start('chat', 'action', lambda: True)
            old_refresh()
        self.assertIn('chat', indicator.active)
        indicator.finish('chat', 'action')
        self.assertEqual([call.args for call in provider.typing.call_args_list],
                         [('chat', True), ('chat', True), ('chat', False)])

    def test_slow_typing_on_one_chat_does_not_delay_another_chat(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        from invocation_feedback import InvocationTyping
        waiting, release = Event(), Event()
        provider = Mock()
        def typing(chat, active):
            if chat == 'slow' and active:
                waiting.set()
                release.wait(5)
        provider.typing.side_effect = typing
        indicator = InvocationTyping(provider)
        with ThreadPoolExecutor(max_workers=2) as pool:
            slow = pool.submit(indicator.start, 'slow', 'a', lambda: True)
            try:
                self.assertTrue(waiting.wait(1))
                pool.submit(indicator.start, 'fast', 'b', lambda: True).result(timeout=1)
                indicator.finish('fast', 'b')
            finally:
                release.set()
                slow.result(timeout=1)
                indicator.finish('slow', 'a')
                indicator.finish('fast', 'b')

    def test_failed_receipt_thread_start_releases_slot_for_next_marker(self):
        from threading import BoundedSemaphore
        from unittest.mock import patch
        from invocation_feedback import start_receipt_worker
        slots = BoundedSemaphore(1)
        mark = Mock()
        with patch('invocation_feedback.Thread.start', side_effect=RuntimeError('fixture capacity')):
            self.assertIsNone(start_receipt_worker(slots, mark, 'old'))
        mark.assert_not_called()
        thread = start_receipt_worker(slots, mark, 'fresh')
        thread.join(timeout=1)
        self.assertFalse(thread.is_alive())
        mark.assert_called_once_with('fresh')

    def test_unavailable_lease_check_stops_the_presence_loop(self):
        from unittest.mock import patch
        from invocation_feedback import InvocationTyping
        provider = Mock()
        indicator = InvocationTyping(provider, interval=0)
        with patch('invocation_feedback.Thread') as thread:
            indicator.start('chat', 'action', Mock(side_effect=OSError('Fixture store unavailable')))
            thread.call_args.kwargs['target']()
        self.assertEqual(indicator.active, {})
        self.assertEqual([call.args for call in provider.typing.call_args_list],
                         [('chat', True), ('chat', False)])

    def test_preflight_rejects_incomplete_or_foreign_authorization(self):
        value = dict(allow_send=True, recipient_allowed=True, jid='chat', reply_chat_jid='chat', reply_id='source')
        self.endpoint.call_tool.return_value = {'structuredContent':value}
        self.provider.verify_send_scope('chat','source')
        for field, replacement in [('allow_send', False),('recipient_allowed', False),('jid','other'),
                                   ('reply_chat_jid','other'),('reply_id','different')]:
            self.endpoint.call_tool.return_value = {'structuredContent': dict(value, **{field: replacement})}
            with self.assertRaisesRegex(ValueError, 'scope unverified'):
                self.provider.verify_send_scope('chat','source')
        self.assertTrue(all(c.args[0] == 'check_text_send' for c in self.endpoint.call_tool.call_args_list))

    def test_automatic_routes_require_all_existing_operations(self):
        from worker_policy import invocation_routes
        grants = [dict(tool=tool,argument_scope='constrained',arguments={field:chats})
                  for tool,field,chats in [('send_message','recipient',['self','group','private','send-only']),
                                          ('message_context','chat_jid',['group','private','read-only']),
                                          ('typing','chat_jid',['group','private'])]]
        profile = dict(invocation_routes={'self':dict(automation='handler',editable=True,quote_required=False)},
                       send_recipients=['self','group','private','send-only'],policy=json.dumps({'grants':grants}))
        routes = invocation_routes(profile)
        self.assertEqual(set(routes),{'self','group','private'})
        self.assertEqual(routes['private'],dict(automation='handler',editable=False,quote_required=True))
        self.assertEqual(routes['self'],profile['invocation_routes']['self'])

    def test_worker_preflight_inherits_send_window_and_exact_route(self):
        import json
        from worker_policy import native_policy
        send = dict(tool='send_message', argument_scope='constrained', starts_at='start', expires_at='end',
                    arguments={'recipient':['self','other']})
        profile = dict(policy=json.dumps({'grants':[send]}), cloud_write_preflight=True,
                       invocation_routes={'self':{}}, send_recipients=['self','other'])
        grant = json.loads(native_policy(profile))['grants'][-1]
        self.assertEqual(grant, dict(send, tool='check_text_send',
                                     arguments={'chat_ref':['self'], 'canonical_jid':['self']}))
        with self.assertRaises(ValueError):
            native_policy(dict(profile, invocation_routes={'foreign':{}}))
        send['arguments']['reply_to'] = ['one-specific-message']
        with self.assertRaises(ValueError):
            native_policy(dict(profile, policy=json.dumps({'grants':[send]})))

    def test_bound_tools_select_one_source_and_finish_once(self):
        for prefix in ('person_a', 'person_b'):
            with self.subTest(prefix=prefix):
                self._exercise_owner_finish(prefix)

    def test_dense_note_single_original_reply(self):
        for size in (6988, 8189, 8190, 8191):
            with self.subTest(transcript_codepoints=size):
                self._exercise_owner_finish('person_a', dense=size)

    def _exercise_owner_finish(self, prefix, dense=False):
        from datetime import datetime, timezone
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        from accounts import Accounts
        from automation_library import AutomationLibrary
        from cloud_catalog import AccountEndpoint, CloudCatalog
        from scoped_invocation import bind
        from worker_signals import InvocationSourceSocket
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            accounts = Accounts(root)
            if prefix == 'person_b':
                first = accounts.add('First','first-generation')
                accounts.begin_delete(first, 'first-generation')
            ref = accounts.add('Example','generation')
            library = AutomationLibrary(accounts,[ref])
            library.call('automation_save',dict(key='example',revision=0,definition=dict(
                schema_version=1,name='Example',instructions='Reply once',accounts=[ref],
                triggers=[],dependencies=[],routes=[],extensions={},intended_enabled=True)))
            from chat_permissions import initialize
            initialize(accounts)
            chat = '111@g.us'
            permitted = {'react','group_info','account_permissions','invocation_start','invocation_finish','message_context','typing','send_message'}
            def dispatch(name,args):
                if name == 'typing' and args['on'] is False:
                    raise TimeoutError('Typing cleanup unavailable')
                if name == 'message_context' and args.get('message_id') == 'owner-request':
                    return {'structuredContent':dict(chat_jid=chat,target_index=0,messages=[
                        dict(id='owner-request',chat_jid=chat,from_me=True,text='Please grant access')])}
                if name == 'group_info':
                    return {'structuredContent':dict(group=dict(jid=chat,name='Test group',
                        members=[dict(jid='222@lid',name='Member')]))}
                if name == 'set_invocation_reaction':
                    return {'structuredContent':dict(chat_jid=chat,message_id='source',removed=False)}
                if name == 'check_text_send':
                    return {'structuredContent':dict(jid=chat,reply_chat_jid=chat,reply_id='source',allow_send=True,recipient_allowed=True)}
                return {'structuredContent':dict(chat_jid=chat,id='sent',from_me=True)}
            send = Mock(side_effect=dispatch)
            endpoint = AccountEndpoint(ref,permitted,lambda:[],send)
            profile = dict(notice_edit_key='11'*32,invocation_reactions=True,cloud_write_preflight=True,invocation_source_events=True,send_recipients=[chat],signal={'invocation_names':'Example'},
                           invocation_routes={chat:dict(automation='example',editable=False,quote_required=True)})
            handlers = {}
            catalog = CloudCatalog([bind(endpoint,profile,SimpleNamespace(accounts=accounts,root=root),library,handlers)])
            self.assertEqual([t['name'] for t in catalog.list_tools()],[f'{prefix}__invocation_start',f'{prefix}__invocation_finish',f'{prefix}__account_permissions',f'{prefix}__manage_invocation_permission',f'{prefix}__invocation_finish_status'])
            request = dict(action='grant', chat_jid=chat, participant_jid='222@lid', owner_message_id='owner-request')
            tool = f'{prefix}__manage_invocation_permission'
            for invalid in [dict(participant_jid='333@lid'),dict(chat_jid='444@g.us'),dict(owner_message_id='other')]:
                with self.assertRaises(ValueError):
                    catalog.call_tool(tool,dict(request,**invalid))
            for _ in range(2):
                proposal = catalog.call_tool(tool,request)['structuredContent']
                self.assertEqual(proposal['status'],'awaiting_owner')
                self.assertIn('dashboard bell',proposal['instruction'])
            with closing(accounts.connect()) as db, db:
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_permission_requests').fetchone(),(1,))
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_participants').fetchone(),(0,))
            with self.assertRaisesRegex(ValueError, 'unauthorized'):
                catalog.call_tool(f'{prefix}__check_text_send', {})
            finish = catalog.list_tools()[1]['inputSchema']
            self.assertNotIn('oneOf', finish)
            self.assertEqual(set(finish['required']), {'chat_jid','message_id','epoch','executor_token','checkpoint','checkpoint_revision'})
            for choice in ({}, {'cancel':True,'text':'🤖 Answer'}):
                with self.assertRaisesRegex(ValueError, 'Choose one'):
                    catalog.call_tool(f'{prefix}__invocation_finish', dict(chat_jid=chat,message_id='source',
                        executor_token='a'*40,epoch=1,checkpoint={},checkpoint_revision=0,**choice))
            sock = Mock()
            from datetime import timedelta
            now = (datetime.now(timezone.utc) - timedelta(minutes=21)).strftime('%Y-%m-%dT%H:%M:%SZ')
            sock.recv.return_value = f'SOURCE1 new {now} source {chat}'.encode()
            receiver = InvocationSourceSocket(sock,accounts,ref,'generation')
            receiver.recv(256)
            event_ref = receiver.reference_for([('INVOKE:'+chat).encode()])
            self.assertRegex(event_ref, r'^[0-9a-f]{32}$')
            args = dict(chat_jid=chat,message_id='source',executor_token='a'*40,epoch=0)
            with patch('scoped_invocation.subprocess.run', return_value=SimpleNamespace(returncode=0,stdout='{"verified":true,"later_message":false}')):
                handlers[ref](chat, 'source').join(5)
                handlers[ref](chat, 'source').join(5)
                self.assertEqual([c.args[1]['emoji'] for c in send.call_args_list if c.args[0]=='set_invocation_reaction'], ['👀'])
                handlers[ref](chat, 'source', failed=True).join(5)
                handlers[ref](chat, 'source', failed=True).join(5)
                handlers[ref](chat, 'source').join(5)
                self.assertEqual([c.args[1]['emoji'] for c in send.call_args_list if c.args[0]=='set_invocation_reaction'], ['👀','❌'])
                send.reset_mock()
                lease_response = library.call('automation_lease',dict(key='example',operation='claim',
                                    executor_token=args['executor_token'],epoch=0))
                lease = json.loads(lease_response['content'][0]['text'])
                args['epoch'] = lease['epoch']
                action = dict(key='example',epoch=lease['epoch'],executor_token=args['executor_token'],
                              action_key='prior.typing-off')
                library.call('automation_action',dict(action,operation='reserve',evidence={}))
                library.call('automation_action',dict(action,operation='uncertain',evidence={'acceptance':'unknown'}))
                with self.assertRaisesRegex(ValueError,'Reconcile outstanding action first'):
                    catalog.call_tool(f'{prefix}__invocation_start',dict(args,language='en'))
                self.assertEqual([call.args[0] for call in send.call_args_list],['message_context','check_text_send'])
                library.call('automation_action',dict(action,operation='complete',evidence={
                    'original_acceptance':'unknown','later_cleanup':'confirmed in fixture'}))
                library.call('automation_lease', dict(key='example', operation='release',
                             executor_token=args['executor_token'], epoch=lease['epoch']))
                args['epoch'] = 0
                fast = dict(executor_token=args['executor_token'],epoch=0,language='en',event_ref=event_ref)
                with self.assertRaises(ValueError):
                    catalog.call_tool(f'{prefix}__invocation_start', dict(fast,event_ref='0'*32))
                with self.assertRaises(ValueError):
                    catalog.call_tool(f'{prefix}__invocation_start', dict(fast,message_id='source'))
                with closing(accounts.connect()) as db, db:
                    db.execute("INSERT INTO invocation_approval_events VALUES(?,?,?,unixepoch()+600)",(ref,'generation','1'*32))
                duplicate = catalog.call_tool(f'{prefix}__invocation_start',dict(fast,event_ref='1'*32))
                self.assertEqual(duplicate['structuredContent']['reason'],'approval_requested')
                self.assertNotIn('epoch',duplicate['structuredContent'])
                del fast['executor_token']
                with self.assertRaises(ValueError):
                    catalog.call_tool(f'{prefix}__invocation_start',dict(fast,epoch=lease['epoch']))
                start = catalog.call_tool(f'{prefix}__invocation_start',fast)['structuredContent']
                self.assertEqual((start['account_ref'],start['chat_id'],start['caller_kind'],start['requester_name'],start['event_ref']), (ref,chat,'owner','Example',event_ref))
                self.assertRegex(start['requester_id'],r'^[0-9a-f]{64}$')
                self.assertEqual(start['owner_name'],'Example')
                self.assertNotIn('owner_name',duplicate['structuredContent'])
                args['executor_token'] = start['executor_token']
                self.assertGreaterEqual(len(args['executor_token']), 32)
                self.assertGreater(start['epoch'], lease['epoch'])
                self.assertEqual((start['chat_jid'],start['message_id']), (chat,'source'))
                replay = catalog.call_tool(f'{prefix}__invocation_start',dict(args,epoch=start['epoch'],language='en'))['structuredContent']
                self.assertEqual(start['action'],replay['action'])
                self.assertNotIn('timings',replay)
                self.assertNotIn('executor_token',replay)
                self.assertIsNone(start['ack'])
                self.assertEqual(start['reactions'], {'🤔':'accepted'})
                self.assertEqual(set(start['timings']), {'handler_entered_utc_ms','server_received_utc_ms', 'source_verified_utc_ms', 'scope_verified_utc_ms',
                                                        'action_reserved_utc_ms', 'typing_accepted_utc_ms'})
                self.assertLessEqual(start['timings']['scope_verified_utc_ms'], start['timings']['typing_accepted_utc_ms'])
                other = accounts.add('Second','second-generation')
                read = dict(args,epoch=start['epoch'])
                def read_roles():
                    return catalog.call_tool(f'{prefix}__account_permissions',read)['structuredContent']['accounts']
                for selection, role, scope in [('none','none','approved'),('read','read','approved'),
                                                ('write','write','approved'),('read_all','read','all'),
                                                ('write_all','write','all'),('none','none','approved')]:
                    accounts.set_permission(ref,other,'generation','second-generation',selection)
                    self.assertEqual(read_roles(),[dict(account_ref=other,display_name='Second',granted=role!='none',role=role,chat_scope=scope)])
                    self.assertEqual(accounts.permission_targets(ref)[0][-1], selection)
                accounts.begin_delete(other, 'second-generation')
                self.assertEqual(read_roles(), [])
                self.assertEqual(accounts.permission_targets(ref), [])
                with self.assertRaises(ValueError):
                    catalog.call_tool(f'{prefix}__account_permissions',dict(read,executor_token='z'*40))
                final = dict(args,epoch=start['epoch'],text='🤖 Final',checkpoint_revision=0,checkpoint={'source':'source'})
                with self.assertRaises(ValueError):
                    catalog.call_tool(f'{prefix}__invocation_finish',dict(final,text='x'*4096))
                if dense:
                    from voice_service import VoiceJobs
                    from voice_stages import Recognition
                    from invocation_identity import require_active_owner
                    from responder_context import grok_request
                    import voice_window
                    jobs, worker = VoiceJobs(), object()
                    workers = SimpleNamespace(voice_jobs=jobs, running={ref:worker})
                    catalog = CloudCatalog([bind(endpoint, dict(profile,token='a'*64),
                        SimpleNamespace(accounts=accounts,root=root), library, workers=workers)])
                    sample = 'שלום world 😀\n'
                    transcript = 'begin ' + (sample * dense)[:dense-10] + ' end'
                    self.assertEqual(len(transcript),dense)
                    final.update(text='🤖 ' + transcript, release_lease=True)
                    def finish(**changes):
                        return catalog.call_tool(f'{prefix}__invocation_finish', dict(final,**changes))
                    with closing(accounts.connect()) as db, db:
                        action_id = require_active_owner(db,ref,'generation','example',final)
                        db.execute('UPDATE invocation_delivery SET audio_binding=? WHERE action=?',('a'*64,action_id))
                    voice_window.renew(accounts,ref,'generation','example',dict(final,event_ref=event_ref))
                    source = ('generation',chat,'quote','auto','staged',event_ref)
                    tracker = jobs.reports[ref,source] = Recognition(worker,source,1)
                    digest = '1'*64
                    tracker.released(0,digest,True)
                    with self.assertRaises(ValueError):
                        finish()
                    jobs.report(ref,worker,source,0,digest,'recognized')
                    with self.assertRaises(ValueError):
                        finish()
                    tracker.extended_dot = True
                    for changes in [dict(text='x'*8191), dict(queued=True), dict(executor_token='x'*48)]:
                        with self.assertRaises(ValueError):
                            finish(**changes)
                    with grok_request(), self.assertRaises(ValueError):
                        finish()
                    self.assertFalse(jobs.whole_note_completed(ref,worker,'generation',chat,'different'))
                    self.assertFalse(jobs.whole_note_completed(ref,object(),'generation',chat,event_ref))
                    self.assertFalse(jobs.whole_note_completed(ref,worker,'generation','other',event_ref))
                    # A later message makes the actual owner finish quote the invocation.
                    with patch('scoped_invocation.subprocess.run', return_value=SimpleNamespace(
                            returncode=0,stdout='{"verified":true,"later_message":true}')):
                        if dense > 8190:
                            with self.assertRaises(ValueError):
                                finish(text=transcript)
                            self.assertFalse(any(c.args[0]=='send_message' for c in send.call_args_list))
                            return
                        result = finish(text=transcript)['structuredContent']
                    self.assertTrue(result['lease_released'])
                    self.assertEqual(result['receipt'],'sent')
                    self.assertEqual([c.args[1] for c in send.call_args_list if c.args[0]=='send_message'],
                                     [dict(recipient=chat,text=final['text'],reply_to='source')])
                    return
                for first_dispatch in (True, False):
                    submitted = dict(final,text='  Final') if first_dispatch else dict(final,release_lease=True)
                    result = catalog.call_tool(f'{prefix}__invocation_finish',submitted)['structuredContent']
                    if not first_dispatch:
                        self.assertTrue(result['lease_released'])
                    self.assertEqual(result['receipt'], 'sent')
                    self.assertEqual(result['action_state'], 'complete')
                    self.assertEqual(result['reactions'], {'✅':'accepted'} if first_dispatch else {})
                    timings = result['timings']
                    self.assertEqual('final_accepted_utc_ms' in timings, first_dispatch)
                    self.assertGreaterEqual(timings['cleanup_completed_utc_ms'], timings['finish_received_utc_ms'])
            with self.assertRaises(ValueError):
                read_roles()
            visible = [c.args[0] for c in send.call_args_list if c.args[0] in ('set_invocation_reaction','send_message')]
            self.assertEqual(visible, ['set_invocation_reaction','set_invocation_reaction','send_message'])
            reactions = [c.args[1] for c in send.call_args_list if c.args[0] == 'set_invocation_reaction']
            self.assertEqual([{k:v for k,v in r.items() if k not in ('proof','expires')} for r in reactions], [dict(chat_jid=chat, message_id='source', emoji=emoji)
                                         for emoji in ('🤔', '✅')])
            sends = [c.args[1] for c in send.call_args_list if c.args[0]=='send_message']
            expected = dict(recipient=chat,text='🤖 Final')
            if prefix == 'person_b':
                expected['reply_to'] = 'source'
            self.assertEqual(sends,[expected])

    def test_denied_uncertain_and_foreign_receipts(self):
        self.endpoint.allowed_tools.remove('edit_message')
        with self.assertRaises(ValueError):
            self.provider.edit('chat', 'ack', 'text')
        self.endpoint.call_tool.assert_not_called()
        for result in ({'isError': True}, {}, {'structuredContent': {'chat_jid':'other','id':'ack','from_me':True}}):
            self.endpoint.call_tool.return_value = result
            with self.assertRaises(RuntimeError):
                self.provider.send('chat', 'answer', 'source')
        self.assertEqual(self.endpoint.call_tool.call_count, 3)


if __name__ == '__main__':
    unittest.main()
