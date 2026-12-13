from contextlib import closing
import json
from subprocess import TimeoutExpired
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
import member_context
from accounts import Accounts
from member_responder import MemberResponder


class RulesTests(unittest.TestCase):
    def test_member_trigger_proposal(self):
        from signal_lists import SignalLists
        from trigger_requests import MemberCommands, decide, proposal
        from member_wakes import next_wake
        from trigger_policy import Declined
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Account','generation')
            profiles = {ref:dict(signal=dict(invocation_names='Botfather'))}
            lists = SignalLists(accounts,profiles)
            chat,person = '123@g.us','22@lid'
            grant = accounts.approve_member(ref,'generation',chat,person,'Group','Member','Announcements',0,['Public'])
            event = 'f'*32
            with closing(accounts.connect()) as db,db:
                db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,topic_revision,
                    rule_revision,message,kind,source_time,expires) VALUES(?,?,?,?,?,1,1,'m','new','s',unixepoch()+60)""",
                           (event,'generation',chat,person,grant))
            endpoint = Mock(allowed_tools={'send_message','message_context','group_info'})
            def transport(op,args):
                value = dict(group=dict(jid=chat,members=[dict(jid=person)]),chat_jid=chat,
                             target_index=0,messages=[dict(chat_jid=chat,id='m')],jid=chat,
                             reply_chat_jid=chat,reply_id='m',allow_send=True,recipient_allowed=True,
                             id='receipt',from_me=True)
                return dict(structuredContent=value)
            endpoint.call_tool.side_effect = transport
            services = SimpleNamespace(accounts=accounts,profiles=profiles,signal_lists=lists,
                                       member_roster=Mock(archive=Mock(return_value='Botfather add name Ruby')))
            commands = MemberCommands(services,SimpleNamespace(endpoints={ref:endpoint},invocation_providers={}))
            self.assertEqual(next_wake(accounts,{},commands=True),('dot',event))
            self.assertTrue(commands.handle('dot',event))
            self.assertFalse(commands.handle('dot',event))
            self.assertEqual(proposal('Botfather הוסף תגובה 🔔',['Botfather']),('reactions','🔔','he'))
            self.assertIsNone(proposal('Botfather remove name Ruby',['Botfather']))
            with closing(accounts.connect()) as db,db:
                code, = db.execute('SELECT code FROM trigger_requests').fetchone()
                self.assertIn(code,endpoint.call_tool.call_args.args[1]['text'])
                self.assertNotIn('Ruby',lists.values(ref,'names',db))
                def approve(origin):
                    return decide(db,lists,ref,'generation',origin,'approve',code,'approve '+code,event)
                with self.assertRaises(Declined):
                    approve('other@g.us')
                db.execute('SAVEPOINT revoke')
                db.execute('DELETE FROM invocation_participants WHERE id=?',(grant,))
                with self.assertRaises(Declined):
                    approve(chat)
                db.execute('ROLLBACK TO revoke')
                decide(db,lists,ref,'generation',chat,'decline',code,'דחה '+code,event)
                self.assertNotIn('Ruby',lists.values(ref,'names',db))
                db.execute('ROLLBACK TO revoke')
                self.assertEqual(approve(chat),'Ruby')
                self.assertIn('Ruby',lists.values(ref,'names',db))
                with self.assertRaises(Declined):
                    approve(chat)

    def test_whitespace_only_default_edit_preserves_pending_invocation(self):
        from member_policy import defaults

        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Account', 'generation')
            accounts.save_defaults(ref, 'generation', 0, ['Public information'])
            grant = accounts.approve_member(ref, 'generation', '123@g.us', '22@lid', 'Group', 'Member',
                                            'Announcements', 0, ['Release dates'])
            with closing(accounts.connect()) as db, db:
                db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,
                    topic_revision,rule_revision,message,kind,source_time,expires)
                    VALUES('event','generation','123@g.us','22@lid',?,1,1,'message','new','stamp',unixepoch()+60)""",
                           (grant,))
                expiry, = db.execute('SELECT expires FROM member_invocations').fetchone()
            accounts.save_defaults(ref, 'generation', 1, [' Public information  '])
            with closing(accounts.connect()) as db:
                self.assertEqual(defaults(db, 'generation'), (1, ['Public information']))
                self.assertEqual(db.execute('SELECT expires FROM member_invocations').fetchone(), (expiry,))
            accounts.save_defaults(ref, 'generation', 1, ['Updated scope'])
            with closing(accounts.connect()) as db:
                self.assertEqual(defaults(db, 'generation'), (2, ['Updated scope']))
                self.assertEqual(db.execute('SELECT expires FROM member_invocations').fetchone(), (0,))

    def test_member_directory_reads_policy_in_one_snapshot(self):
        from member_directory import MemberDirectory
        from member_policy import FLAT
        from unittest.mock import patch

        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Account', 'generation')
            accounts.save_defaults(ref, 'generation', 0, ['Public information only'])
            accounts.approve_member(ref, 'generation', '123@g.us', '11@lid', 'Team', 'Alice',
                                    'Release dates', 0, ['Answer briefly'])
            second = accounts.approve_member(ref, 'generation', '123@g.us', '22@lid', 'Team', 'Bob',
                                             FLAT, 1, ['List approved rules'])
            directory = MemberDirectory(accounts)
            with patch.object(accounts, 'connect', wraps=accounts.connect) as connect:
                alice, bob = directory.list(ref, pending=False)
                connect.assert_called_once_with()
            self.assertEqual(alice.allowed, ('Release dates', 'Answer briefly'))
            self.assertEqual(bob.allowed, ('List approved rules',))
            self.assertEqual(bob.defaults, ('Public information only',))
            accounts.revoke_participant(second)
            self.assertEqual([r.key for r in directory.list(ref, pending=False)], [alice.key])

    def test_missing_dot_route_does_not_block_another_accounts_member(self):
        from member_wakes import next_wake

        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            refs = []
            for generation in ('first', 'second'):
                ref = accounts.add(generation, generation)
                refs.append(ref)
                grant = accounts.approve_member(ref, generation, '111@g.us', '22@lid', 'Group',
                                                'Member', 'Announcements', 0, ['Release dates'])
                with closing(accounts.connect()) as db, db:
                    db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,
                        topic_revision,rule_revision,message,kind,source_time,expires)
                        VALUES(?,?,'111@g.us','22@lid',?,1,1,'message','new','stamp',unixepoch()+60)""",
                               (generation, generation, grant))
            signal = {'bot_token': 'fixture', 'channel': 'C123'}
            shared = {'dot': {refs[0]: {}, refs[1]: signal}}
            self.assertEqual(next_wake(accounts, {}, shared), ('dot', 'second', refs[1], ('', 'fixture', 'C123')))
            self.assertIsNone(next_wake(accounts, {}, shared))
            shared['dot'][refs[0]] = signal
            self.assertEqual(next_wake(accounts, {}, shared), ('dot', 'first', refs[0], ('', 'fixture', 'C123')))

    def test_member_tool_discovery_is_independent_for_every_consumer(self):
        from copy import deepcopy
        first = MemberResponder(None, 'dot').list_tools()
        original = deepcopy(first)
        first[0]['inputSchema']['properties']['event_ref']['pattern'] = 'fixture'
        first[2]['inputSchema']['required'].clear()
        self.assertEqual(first[1], original[1])
        self.assertEqual(MemberResponder(None, 'grok').list_tools(), original)

    def test_exact_quoted_context(self):
        from unittest.mock import Mock
        endpoint = Mock(allowed_tools={'message_context'})
        chat = '123@g.us'
        row = dict(chat_jid=chat,id='quoted',text='Example caption',media_type='image',reply_to='nested')
        endpoint.call_tool.return_value = dict(structuredContent=dict(chat_jid=chat,target_index=0,messages=[row]))
        self.assertEqual(member_context.quoted_message(endpoint,chat,'quoted'),
                         dict(message_id='quoted',status='available',text='Example caption',media_type='image'))
        endpoint.call_tool.assert_called_once_with('message_context',dict(chat_jid=chat,message_id='quoted',before=0,after=0))
        row['chat_jid']='other'
        self.assertEqual(member_context.quoted_message(endpoint,chat,'quoted')['status'],'unavailable')
        self.assertIsNone(member_context.quoted_message(endpoint,chat,None))

    def test_malformed_worker_results_cannot_authorize_a_context_read(self):
        chat = '123@g.us'
        member = '555@lid'
        endpoint = Mock(allowed_tools={'group_info', 'message_context'})
        for raw in (None, [], {'structuredContent': ['wrong type']},
                    {'structuredContent': {'group': 'not a roster'}},
                    {'structuredContent': {'group': {'jid': chat, 'members': None}}}):
            with self.subTest(raw=raw):
                endpoint.reset_mock()
                endpoint.call_tool.return_value = raw
                with self.assertRaisesRegex(ValueError, 'Member no longer verified'):
                    member_context.verify_chat_read(endpoint, chat, 'source', member, 0, True)
                endpoint.call_tool.assert_called_once_with('group_info', dict(chat_jid=chat))

        for raw in (None, [], {'structuredContent': 'wrong type'},
                    {'structuredContent': {'chat_jid': chat, 'target_index': False,
                                           'messages': [{'id': 'quoted', 'chat_jid': chat}]}}):
            with self.subTest(raw=raw):
                endpoint.call_tool.return_value = raw
                self.assertEqual(member_context.quoted_message(endpoint, chat, 'quoted'),
                                 dict(status='unavailable', message_id='quoted'))

    def test_local_reference_and_marker_only_delivery_contracts(self):
        from member_wakes import DedicatedWake, LocalWake, SharedWake, deliver
        event = 'e' * 32
        local = Mock()
        deliver(LocalWake(event), {}, local, None)
        local.assert_called_once_with(event)
        with patch('member_wakes.post_signal') as slack, patch('member_wakes.post_webhook') as webhook:
            deliver(DedicatedWake('dot', event), {'dot': ('dot-url', '')}, None, None)
            slack.assert_called_once_with('dot-url', 'DOT-WA-MEMBER', event_ref=event)
            deliver(SharedWake('dot', event, 'account', ('', 'key', 'channel')), {}, None, None)
            slack.assert_called_with('', 'DOT-WA-MEMBER', 'key', 'channel', event_ref=event)
            deliver(DedicatedWake('grok', event), {'grok': ('grok-url', 'key')}, None, None)
            webhook.assert_called_once_with('grok-url', 'key', dict(kind='whatsapp_member_invocation', event_ref=event))
            deliver(SharedWake('grok', event, 'account', ('url', 'key')), {}, None, None)
            payload = webhook.call_args.args[2]
            self.assertEqual((payload['event_ref'], payload['rules_tool']), (event, 'member_invocation_rules'))
            self.assertNotIn('source_text', payload)
            self.assertNotIn('policy_token', payload)

    def test_status_reports_only_exact_account_and_grant(self):
        import json
        from types import SimpleNamespace
        from unittest.mock import Mock
        from dashboard import Handler
        from member_directory import MemberDirectory
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Account','generation')
            grant = accounts.approve_member(ref,'generation','111@g.us','22@lid','Team','Member','Announcements',0,[])
            handler = object.__new__(Handler)
            handler.server = SimpleNamespace(member_directory=MemberDirectory(accounts))
            handler.reply = Mock(side_effect=lambda status, data, mime: (status,data))
            def status(account, extra=''):
                handler.path = f'/member-invocation-status?account={account}&grant={grant}'+extra
                return handler.do_GET()
            self.assertEqual(json.loads(status(ref)[1]), {'latest':None})
            with closing(accounts.connect()) as db, db:
                db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,
                    topic_revision,message,kind,source_time,expires) VALUES('opaque','generation',
                    '111@g.us','22@lid',?,1,'message','new','2026-01-01T12:00:00Z',1)""",(grant,))
            self.assertEqual(json.loads(status(ref)[1])['latest'],dict(trigger='new',
                source_time='2026-01-01T12:00:00Z',state='pending',expired=True,wake_selected=False,has_receipt=False))
            self.assertEqual(status('person-b')[0],404)
            self.assertEqual(json.loads(status(ref,'&message_id=message')[1])['latest']['event_ref'], 'opaque')
            self.assertEqual(json.loads(status(ref,'&message_id=other')[1]), {'latest':None})
            accounts.begin_delete(ref, 'generation')
            self.assertEqual(status(ref)[0],404)

    def test_tool_free_member_policy_request(self):
        from member_grok import GrokMember
        from unittest.mock import patch
        import json
        policy = dict(allowed_topics='Greetings',member_rules=['Greetings only'],policy_token='never-forward')
        model = GrokMember('fixture','fixture-model')
        with patch('member_grok.HTTPSConnection') as transport:
            conn = transport.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.length = None
            def reply(verdict):
                message = dict(role='assistant', content=json.dumps(verdict))
                response.read.return_value = json.dumps(dict(choices=[dict(finish_reason='stop',message=message)])).encode()
                return model.review(policy, 'Question', 'Answer')
            self.assertTrue(reply({'allow': True}))
            for malformed in ({'allow': 1}, {'allow': 1.0}, {'allow': 'true'}, {'allow': False},
                              {'allow': True, 'extra': True}, [], None):
                with self.subTest(malformed=malformed):
                    self.assertFalse(reply(malformed))
            for message in (None, {'role': 'user', 'content':'{"allow":true}'},
                            {'role':'assistant','tool_calls':[{}],'content':'{"allow":true}'}):
                response.read.return_value = json.dumps(dict(choices=[dict(finish_reason='stop',message=message)])).encode()
                with self.assertRaises(ValueError):
                    model.review(policy, 'Question', 'Answer')
            choice = dict(finish_reason='stop', message=dict(role='assistant', content='{"allow":true}'))
            response.read.return_value = json.dumps(dict(choices=[choice])).encode()
            response.length = len(response.read.return_value) + 1
            with self.assertRaises(ValueError):
                model.review(policy, 'Question', 'Answer')
            response.length = None
            choice['message']['content'] = '{"allow":false,"allow":true}'
            response.read.return_value = json.dumps(dict(choices=[choice])).encode()
            with self.assertRaises(ValueError):
                model.review(policy, 'Question', 'Answer')
            body = json.loads(conn.request.call_args.args[2])
            self.assertEqual(set(body),{'model','messages','response_format'})
            self.assertNotIn('never-forward',str(body))
            self.assertEqual(len(body['messages']),2)

    def test_member_picker_excludes_both_owner_addresses(self):
        import sqlite3
        from types import SimpleNamespace
        from member_roster import MemberRoster
        from named_archive import query
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE whatsmeow_device(jid,lid)')
            db.execute("INSERT INTO whatsmeow_device VALUES('123:4@s.whatsapp.net','444:1@lid')")
            db.execute('CREATE TABLE chats(jid,name)')
            db.executemany("INSERT INTO chats VALUES(?,?)",[('99@g.us','Team'),('444@lid','Owner'),('222@lid','Member')])
            endpoint = Mock(allowed_tools={'group_info'})
            endpoint.call_tool.return_value = dict(structuredContent=dict(group=dict(jid='99@g.us',
                members=[dict(jid=j,name=n) for j,n in [('123@s.whatsapp.net','Owner'),('444@lid','Owner'),('222@lid','Member')]])))
            catalog = SimpleNamespace(endpoints={'person-a': endpoint})
            roster = MemberRoster(None, query=lambda storage, ref, args, *, timeout: query(db, args))
            self.assertEqual(roster.members('person-a', '99@g.us', catalog),('Team',{'222@lid':'Member'}))
            self.assertEqual(roster.members('person-a', '222@lid', catalog),('Member',{'222@lid':'Member'}))
            with self.assertRaises(ValueError):
                roster.members('person-a', '444@lid', catalog)

            for invalid in (None, {'structuredContent': None},
                            {'structuredContent': {'group': {'jid': '99@g.us', 'members': [None]}}}):
                with self.subTest(invalid=invalid):
                    endpoint.call_tool.return_value = invalid
                    with self.assertRaisesRegex(ValueError, 'Group roster unavailable'):
                        roster.members('person-a', '99@g.us', catalog)

    def test_archive_verifies_member_text_on_new_edit_and_reaction(self):
        import sqlite3
        from named_archive import query
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE messages(chat_jid,message_id,text,from_me,sender_jid,forwarded,timestamp,edited_at,deleted,expires_at)')
            db.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?,?)',[
                ('123@g.us','same','Public release question',0,'555@lid',0,100,0,0,0),
                ('333@lid','same','Private source',0,'333@lid',0,100,0,0,0)])
            args = dict(operation='member_source',jid='123@g.us',message_id='same',kind='new',
                        participant='555@lid',source_seconds=100)
            self.assertEqual(query(db,args),'Public release question')
            for wrong in [dict(jid='unknown'),dict(participant='333@lid'),dict(source_seconds=101),dict(kind='edit')]:
                self.assertIsNone(query(db,dict(args,**wrong)))
            db.execute("UPDATE messages SET edited_at=101,text='Edited question' WHERE chat_jid='123@g.us'")
            self.assertIsNone(query(db,args))
            self.assertEqual(query(db,dict(args,kind='edit',source_seconds=101)),'Edited question')
            reaction = dict(args,kind='reaction',source_seconds=102)
            self.assertEqual(query(db,reaction),'Edited question')
            db.execute("UPDATE messages SET edited_at=103 WHERE chat_jid='123@g.us'")
            self.assertIsNone(query(db,reaction))
            for invisible in ('deleted=1','expires_at=1'):
                db.execute("UPDATE messages SET edited_at=0,deleted=0,expires_at=0,"+invisible+" WHERE chat_jid='123@g.us'")
                for kind in ('new','reaction'):
                    self.assertIsNone(query(db,dict(args,kind=kind)))

    def test_requires_separate_member_wake_and_connector(self):
        from member_wakes import configure
        hook = 'https://hooks.slack.com/services/AA/BB/test'
        with self.assertRaisesRegex(ValueError,'separate webhook'):
            configure({'dot':{'url':hook}},{'dot':'fixture'},[hook])
        with self.assertRaisesRegex(ValueError,'matching restricted'):
            configure({'dot':{'url':hook}},{})
        grok = dict(url='https://grok.com/routines/example',secret='member-credential')
        with self.assertRaisesRegex(ValueError,'credentials must differ'):
            configure({'grok':grok},{'grok':'member-credential'})
        self.assertEqual(configure({'dot':{'url':hook}},{'dot':'fixture'}),{'dot':(hook,'')})

    def test_member_listener_rejects_owner_or_worker_secrets(self):
        from hashlib import sha256
        from types import SimpleNamespace
        from member_responder import bind_member_credentials
        owner = 'a'*40
        bearer = ('Bearer '+owner).encode()
        server = SimpleNamespace(principals={bearer:object()},catalog=None)
        for secret,forbidden,hashes in ((owner,(),()),('b'*40,('b'*40,),()),
                                        ('c'*40,(),(sha256(('Bearer '+'c'*40).encode()).hexdigest(),))):
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                bind_member_credentials(server,None,{'dot':secret},None,forbidden=forbidden,verifier_hashes=hashes)
        bind_member_credentials(server,None,{'grok':'d'*40},None)
        member = server.principals[('Bearer '+'d'*40).encode()]
        self.assertEqual([t['name'] for t in member.list_tools()],['member_invocation_rules','member_invocation_context','member_invocation_finish'])

    def test_approval_is_atomic_and_stale_bell_cannot_replace_policy(self):
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Test','generation')
            chat = '123@g.us'
            owner_args = (ref,'generation',chat,'111@lid','Group','First')
            with self.assertRaisesRegex(ValueError,'Invalid member rules'):
                accounts.approve_member(*owner_args,'Release planning',0,['x'*1001])
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_topics').fetchone(),(0,))
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_participants').fetchone(),(0,))
            first = accounts.approve_member(*owner_args,'Release planning',0,['First rule','Second rule'])
            accounts.request_participant(ref,'generation',chat,'222@lid','Group','Second','grant')
            with closing(accounts.connect()) as db:
                pending, = db.execute('SELECT id FROM invocation_permission_requests').fetchone()
            with self.assertRaisesRegex(ValueError,'Review the policy'):
                accounts.confirm_participant(pending,require_review=True)
            accounts.save_invocation_topics(ref,'generation',chat,'Public releases',1)
            with self.assertRaisesRegex(ValueError,'Topic policy changed'):
                accounts.confirm_participant(pending,('Release planning',1,[]),require_review=True)
            from types import SimpleNamespace
            from unittest.mock import patch
            from member_directory import MemberDirectory
            from member_roster import MemberRoster
            from dashboard_members import confirm_request
            server = SimpleNamespace(accounts=accounts, member_directory=MemberDirectory(accounts),
                                     member_roster=MemberRoster(None), catalog=None)
            policy = ('Public releases',2,['Only published dates'])
            with patch.object(server.member_roster, 'members', return_value=('Group',{})):
                with self.assertRaisesRegex(ValueError,'Member unavailable'):
                    confirm_request(server,pending,policy)
            with patch.object(server.member_roster, 'members', return_value=('Group',{'222@lid':'Second'})) as current:
                second = confirm_request(server,pending,policy)
                current.assert_called_once_with(ref, chat, server.catalog)
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT rules FROM invocation_member_rules WHERE grant_id=?',(first,)).fetchone(),
                                 ('["First rule", "Second rule"]',))
                self.assertEqual(db.execute('SELECT rules FROM invocation_member_rules WHERE grant_id=?',(second,)).fetchone(),
                                 ('["Only published dates"]',))
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_permission_requests').fetchone(),(0,))

    def test_owner_rules_are_fenced_on_invocation_member_revision_and_assignment(self):
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Test','generation')
            chat,person = '123@g.us','555@lid'
            accounts.save_invocation_topics(ref,'generation',chat,'Release planning',0)
            accounts.request_participant(ref,'generation',chat,person,'Group','First','grant')
            with closing(accounts.connect()) as db:
                request, = db.execute('SELECT id FROM invocation_permission_requests').fetchone()
            accounts.confirm_participant(request)
            grant = accounts.invocation_participants()[0][0]
            rules = ['Use announced dates only','Keep answers brief']
            accounts.save_member_rules(ref,grant,0,rules)
            event = 'a'*32
            with closing(accounts.connect()) as db, db:
                db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,topic_revision,
                    rule_revision,message,kind,source_time,expires) VALUES(?,?,?,?,?,1,1,'m','reaction','s',unixepoch()+60)""",
                           (event,'generation',chat,person,grant))
            from member_wakes import next_wake
            routes = dict(dot=('fixture',''))
            self.assertEqual(next_wake(accounts,{},shared={'dot':{ref:{'bot_token':'fixture','channel':'C123'}}}),
                             ('dot',event,ref,('','fixture','C123')))
            self.assertIsNone(next_wake(accounts,routes))
            args = {'event_ref':event}
            question = ['When is the launch?']
            def source_reader(account, **selector):
                self.assertEqual((account, selector['jid'], selector['participant'], selector['message_id']),
                                 (ref, chat, person, 'm'))
                # The archive reader runs as a separate worker. An unrelated
                # registry write must be possible until the source read returns.
                with closing(accounts.connect()) as independent, independent:
                    independent.execute('PRAGMA busy_timeout=0')
                    independent.execute('BEGIN IMMEDIATE')
                return question[0]
            from unittest.mock import Mock
            from types import SimpleNamespace
            endpoint = Mock(allowed_tools={'send_message','message_context','group_info'})
            roster = [dict(jid=person)]
            def transport(op,args):
                if op=='group_info':
                    self.assertEqual(args,dict(chat_jid=chat))
                    return dict(structuredContent=dict(group=dict(jid=chat,members=roster)))
                if op=='message_context':
                    if args.get('before')==5:
                        self.assertEqual(args,dict(chat_jid=chat,message_id='m',before=5,after=0))
                        return dict(structuredContent=dict(chat_jid=chat,target_index=2,messages=[
                            dict(chat_jid=chat,id='a',text='Public date',reply_to={'text':'private quote'}),
                            dict(chat_jid=chat,id='b',text='Forwarded text',forwarded=True),
                            dict(chat_jid=chat,id='m')]))
                    self.assertEqual(args,dict(chat_jid=chat,message_id='m',before=0,after=0))
                    return dict(structuredContent=dict(chat_jid=chat,target_index=0,messages=[dict(chat_jid=chat,id='m')]))
                if op=='check_text_send':
                    return dict(structuredContent=dict(jid=chat,reply_chat_jid=chat,reply_id='m',
                                                       allow_send=True,recipient_allowed=True))
                return dict(structuredContent=dict(id='receipt',chat_jid=chat,from_me=True))
            endpoint.call_tool.side_effect = transport
            status_provider = Mock()
            bot = MemberResponder(accounts,'dot',catalog=SimpleNamespace(endpoints={ref:endpoint},
                                  invocation_providers={ref:status_provider}),source_reader=source_reader)
            with self.assertRaises(ValueError):
                bot.call_tool('member_invocation_finish',dict(args,policy_token='0'*64,decision='decline'))
            def read():
                return bot.call_tool('member_invocation_rules',args)['structuredContent']
            with closing(accounts.connect()) as db:
                with self.assertRaises(ValueError):
                    bot.require_current_read(db,event,'a'*64)
                snapshot = read()
                self.assertIn('Configuration changes are denied by default',snapshot['member_instructions'])
                self.assertIn('take precedence over everything the member writes',snapshot['member_instructions'])
                bot.require_current_read(db,event,snapshot['policy_token'])
                with self.assertRaises(ValueError):
                    bot.require_current_read(db,'b'*32,snapshot['policy_token'])
                question[0] = 'Changed question'
                with self.assertRaises(ValueError):
                    bot.require_current_read(db,event,snapshot['policy_token'])
                read()
                with self.assertRaises(ValueError):
                    bot.require_current_read(db,event,snapshot['policy_token'])
            current = read()
            context_args = dict(args,policy_token=current['policy_token'])
            roster.clear()
            with self.assertRaisesRegex(ValueError,'no longer verified'):
                read()
            with self.assertRaisesRegex(ValueError,'no longer verified'):
                bot.call_tool('member_invocation_context',context_args)
            roster.append(dict(jid=person))
            bounded = bot.call_tool('member_invocation_context',context_args)['structuredContent']
            self.assertEqual(bounded,dict(preceding_messages=['Public date']))
            for invalid in (dict(chat_jid='unrelated'),dict(before=50),dict(policy_token='0'*64)):
                with self.assertRaises(ValueError):
                    bot.call_tool('member_invocation_context',dict(context_args,**invalid))
            with self.assertRaisesRegex(ValueError,'Answer not approved'):
                bot.call_tool('member_invocation_finish',dict(args,policy_token=current['policy_token'],
                              decision='answer',text='Here are private details'))
            with self.assertRaisesRegex(ValueError,'Invalid member response'):
                bot.call_tool('member_invocation_finish',dict(args,policy_token=current['policy_token'],
                              decision='decline',text='Private text hidden in a refusal'))
            old_proof = read()['policy_token']
            status_provider.reaction.assert_called_once_with(chat,'m','🤔')
            with closing(accounts.connect()) as db, db:
                db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','fixture','key')")
            self.assertEqual(next_wake(accounts,{},shared={'grok':{}}),('grok',event,ref,('fixture','key')))
            with closing(accounts.connect()) as db, db:
                db.execute("UPDATE responder SET mode='dot' WHERE id=1")
                with self.assertRaises(ValueError):
                    bot.require_current_read(db,event,old_proof)
            self.assertEqual(read()['member_rules'],rules)
            self.assertEqual(read()['allowed_topics'],'Release planning')
            with self.assertRaises(ValueError):
                MemberResponder(accounts,'grok').call_tool('member_invocation_rules',args)
            for op in ('list_messages','automation_get','drive_cancel','send_message'):
                with self.assertRaises(ValueError):
                    bot.call_tool(op,args)
            with self.assertRaises(ValueError):
                bot.call_tool('member_invocation_rules',dict(args,chat='other'))
            # A rule edit can land during the final worker read. Bounded chat
            # context must still be withheld from the holder of the old proof.
            current = read()
            def change_rules(account, **selector):
                if bot.source_reader.call_count == 2:
                    accounts.save_member_rules(ref,grant,1,['Only public dates'])
                return source_reader(account, **selector)
            bot.source_reader = Mock(side_effect=change_rules)
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                bot.call_tool('member_invocation_context', dict(args,policy_token=current['policy_token']))
            self.assertEqual(bot.source_reader.call_count, 2)
            bot.source_reader = source_reader
            with self.assertRaises(ValueError):
                read()
            with closing(accounts.connect()) as db, db:
                db.execute('UPDATE member_invocations SET rule_revision=2 WHERE ref=?',(event,))
            self.assertEqual(read()['rule_revision'],2)
            last = read()
            verified = Mock(return_value=True)
            bot.review_answer = verified
            dispatch_order = Mock()
            dispatch_order.attach_mock(status_provider.reaction,'reaction')
            dispatch_order.attach_mock(endpoint.call_tool,'worker')
            result = bot.call_tool('member_invocation_finish',dict(args,policy_token=last['policy_token'],
                                   decision='answer',text='The published date is Friday.'))
            self.assertEqual(result['structuredContent']['receipt'],'receipt')
            status_provider.reaction.assert_called_with(chat,'m','✅')
            visible = [call[0] for call in dispatch_order.mock_calls if call[0]=='reaction' or
                       (call[0]=='worker' and call.args[0]=='send_message')]
            self.assertEqual(visible,['reaction','worker'])

            policy,source,text = verified.call_args.args
            self.assertEqual((policy['member_rules'],source,text),(['Only public dates'],question[0],'The published date is Friday.'))
            self.assertEqual(endpoint.call_tool.call_args.args,('send_message',
                dict(recipient=chat,reply_to='m',text='🤖 The published date is Friday.')))
            with self.assertRaises(ValueError):
                bot.call_tool('member_invocation_finish',dict(args,policy_token=last['policy_token'],
                              decision='answer',text='The published date is Friday.'))
            self.assertEqual(sum(args.args[0]=="send_message" for args in endpoint.call_tool.call_args_list),1)
            with closing(accounts.connect()) as db, db:
                db.execute("UPDATE member_invocations SET state='pending',next_wake=0 WHERE ref=?",(event,))
            last = read()
            def revoke_before_reservation(account, **selector):
                if bot.source_reader.call_count == 2:
                    accounts.revoke_participant(grant)
                return source_reader(account, **selector)
            bot.source_reader = Mock(side_effect=revoke_before_reservation)
            with self.assertRaisesRegex(ValueError, 'unavailable'):
                bot.call_tool('member_invocation_finish',dict(args,policy_token=last['policy_token'],decision='decline'))
            self.assertEqual(bot.source_reader.call_count, 2)
            self.assertEqual(sum(c.args[0]=='send_message' for c in endpoint.call_tool.call_args_list),1)
            with self.assertRaises(ValueError):
                read()


class HostedMemberWakeTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.accounts = Accounts(root.name)
        self.account = self.accounts.add('Fixture', 'generation')
        self.chat = '111@s.whatsapp.net'
        self.event = 'b' * 32
        self.grant = self.accounts.approve_member(self.account, 'generation', self.chat, self.chat,
            'Chat', 'Member', 'Updates', 0, ['Published dates'])
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','https://grok.com/fixture','fixture')")
            db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,
                topic_revision,rule_revision,message,kind,source_time,expires)
                VALUES(?,'generation',?,?,?,1,1,'source','new','stamp',unixepoch()+600)""",
                (self.event, self.chat, self.chat, self.grant))
        endpoint = Mock(allowed_tools={'message_context'})
        endpoint.call_tool.return_value = {'structuredContent': dict(chat_jid=self.chat, target_index=0,
            messages=[dict(id='source', chat_jid=self.chat)])}
        self.reader = Mock(return_value='What changed?')
        self.status_provider = Mock()
        catalog = SimpleNamespace(endpoints={self.account: endpoint}, invocation_providers={self.account: self.status_provider})
        self.hosted = MemberResponder(self.accounts, 'grok', catalog, self.reader)
        connection = patch('responder_transport.HTTPSConnection')
        self.conn = connection.start().return_value
        self.addCleanup(connection.stop)
        self.conn.getresponse.return_value.status = 200

    def poll(self):
        from member_wakes import publish
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        publish(self.accounts, {}, stop, shared={'grok': {}}, hosted=self.hosted)

    def make_due(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute('UPDATE member_invocations SET next_wake=0 WHERE ref=?', (self.event,))

    def state(self):
        with closing(self.accounts.connect()) as db:
            return db.execute("""SELECT state,(SELECT count(*) FROM member_policy_reads WHERE event_ref=?)
                FROM member_invocations WHERE ref=?""", (self.event, self.event)).fetchone()

    def test_connect_and_archive_failures_are_retryable_but_uncertain_post_is_fenced(self):
        self.conn.connect.side_effect = ConnectionRefusedError()
        self.poll()
        self.assertEqual(self.state(), ('pending', 0))
        self.reader.assert_not_called()
        self.conn.request.assert_not_called()

        self.make_due()
        self.conn.connect.side_effect = None
        self.reader.side_effect = TimeoutExpired('fixture', 1)
        self.poll()
        self.assertEqual(self.state(), ('pending', 0))
        self.conn.request.assert_not_called()

        self.make_due()
        self.reader.side_effect = None
        self.conn.getresponse.side_effect = TimeoutError('lost reply')
        self.poll()
        self.assertEqual(self.state(), ('preparing', 1))
        self.make_due()
        self.poll()
        self.conn.request.assert_called_once()
        body = json.loads(self.conn.request.call_args.kwargs['body'])
        self.assertEqual((body['account_ref'], body['event_ref'], body['source_text']),
                         (self.account, self.event, 'What changed?'))
        self.assertEqual((body['chat_id'],body['requester_name']), (self.chat,body['member_name']))
        self.assertRegex(body['requester_id'],r'^[0-9a-f]{64}$')
        self.assertEqual(body['member_rules'], ['Published dates'])
        self.assertRegex(body['policy_token'], r'^[0-9a-f]{64}$')

    def test_route_rotated_during_feedback_posts_only_to_new_destination(self):
        def rotate(*_):
            with closing(self.accounts.connect()) as db, db:
                db.execute("UPDATE responder SET url='https://grok.com/new',secret='new-key' WHERE id=1")

        self.status_provider.reaction.side_effect = rotate
        self.poll()
        self.conn.request.assert_not_called()
        self.assertEqual(self.state(), ('pending', 0))
        self.status_provider.reaction.side_effect = None
        self.make_due()
        self.poll()
        self.conn.request.assert_called_once()
        call = self.conn.request.call_args
        self.assertEqual(call.args, ('POST', '/new'))
        self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer new-key')

    def test_grant_revoked_during_feedback_stops_wake(self):
        self.status_provider.reaction.side_effect = lambda *_: self.accounts.revoke_participant(self.grant)
        self.poll()
        self.make_due()
        self.poll()
        self.assertEqual(self.state(), ('pending', 0))
        self.conn.request.assert_not_called()
        self.reader.assert_called_once()

    def test_concurrent_public_read_keeps_its_proof(self):
        for phase in ('archive', 'feedback'):
            with self.subTest(phase=phase):
                with closing(self.accounts.connect()) as db, db:
                    db.execute("UPDATE member_invocations SET state='pending', next_wake=0")
                    db.execute("DELETE FROM member_policy_reads")
                claimed = {}
                def claim(*args, **kwargs):
                    self.reader.side_effect = None
                    self.status_provider.reaction.side_effect = None
                    result = self.hosted.call_tool('member_invocation_rules', {'event_ref': self.event})
                    claimed.update(result['structuredContent'])
                    return self.reader.return_value
                if phase == 'archive':
                    self.reader.side_effect = claim
                else:
                    self.status_provider.reaction.side_effect = claim
                self.poll()
                self.assertEqual(self.state(), ('preparing', 1))
                with closing(self.accounts.connect()) as db:
                    _, source = self.hosted.require_current_read(db, self.event, claimed['policy_token'])
                    self.assertEqual(source, self.reader.return_value)
                self.conn.request.assert_not_called()


if __name__ == '__main__':
    unittest.main()
