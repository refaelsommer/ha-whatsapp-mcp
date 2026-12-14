"""Offline discovery, dispatch and transactional checks for the isolated Dot member route."""
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
import member_contract as contract
from member_responder import MemberResponder, bind_member_credentials
from member_projects import Binding, MemberProjects


class MemberProjectRoute(TestCase):
    def setUp(self):
        self.projects = Mock()
        self.reviewer = Mock(return_value=True)
        self.reviewer.approve_question.return_value = True
        self.request = dict(event_ref='a'*32, policy_token='b'*64, language='en')
        self.projects.lookup.return_value = dict(state='ready', text='Approved public release')

    def test_only_injected_reviewed_dot_principal(self):
        cloud = SimpleNamespace(principals={}, catalog=Mock())
        accounts = SimpleNamespace()
        bind_member_credentials(cloud, accounts, {'dot':'d'*40,'grok':'g'*40}, Mock(),
                                self.reviewer, projects=self.projects)
        dot = cloud.principals[b'Bearer ' + b'd'*40]
        grok = cloud.principals[b'Bearer ' + b'g'*40]
        self.assertNotIn(contract.PROJECT_NAME, contract.TOOL_NAMES)
        for disabled in (grok, MemberResponder(accounts, 'dot', review_answer=self.reviewer),
                         MemberResponder(accounts, 'dot', review_answer=lambda *_: True, projects=self.projects),
                         MemberResponder(accounts, 'dot', review_answer=SimpleNamespace(approve_question=Mock()),
                                         projects=self.projects),
                         MemberResponder(accounts, 'dot', projects=self.projects)):
            self.assertEqual({t['name'] for t in disabled.list_tools()}, contract.TOOL_NAMES)
            with self.assertRaises(ValueError):
                disabled.call_tool(contract.PROJECT_NAME, self.request)
        self.projects.lookup.assert_not_called()
        tools = {t['name']: t for t in dot.list_tools()}
        self.assertEqual(set(tools), contract.TOOL_NAMES | {contract.PROJECT_NAME})
        schema = tools[contract.PROJECT_NAME]['inputSchema']
        self.assertFalse(schema['additionalProperties'])
        self.assertEqual(set(schema['properties']), set(self.request))
        self.assertEqual(set(schema['required']), set(self.request))
        schema['properties']['language']['enum'].append('fr')
        with self.assertRaises(ValueError):
            dot.call_tool(contract.PROJECT_NAME, dict(self.request, language='fr'))

    def test_exact_arguments_and_reviewed_output_only(self):
        dot = MemberResponder(None, 'dot', review_answer=self.reviewer, projects=self.projects)
        missing = [{k:v for k,v in self.request.items() if k != field} for field in self.request]
        invalid_fields = [dict(event_ref='a'*31), dict(policy_token='X'*64), dict(kind='status'),
                          dict(question='question'), dict(source='question'),
                          dict(language='fr'), dict(chat='other'), dict(project='other'),
                          dict(thread_id='other'), dict(text='question')]
        for invalid in [None, {}] + missing + [dict(self.request, **change) for change in invalid_fields]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                dot.call_tool(contract.PROJECT_NAME, invalid)
        self.projects.lookup.assert_not_called()
        for language in ('en','he'):
            request = dict(self.request, language=language)
            result = dot.call_tool(contract.PROJECT_NAME, request)
            self.projects.lookup.assert_called_with(dot, request)
            self.assertEqual(result['structuredContent'], self.projects.lookup.return_value)
            self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        for output in (None, dict(state='pending'), dict(state='ready', text=' '),
                       dict(state='ready', text='x'*3001), dict(state='ready', text='OK', hidden='not public')):
            self.projects.lookup.return_value = output
            with self.assertRaises(ValueError):
                dot.call_tool(contract.PROJECT_NAME, self.request)


class MemberProjectFinish(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Fixture', 'gen')
        self.chat, self.member = '123@g.us', '456@lid'
        self.event = 'a'*32
        self.grant = self.accounts.approve_member(self.ref, 'gen', self.chat, self.member,
            'Fixture', 'Member', 'Project information', 0, ['Published updates'])
        with closing(self.accounts.connect()) as db, db:
            db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,
                topic_revision,rule_revision,message,kind,source_time,expires)
                VALUES(?,'gen',?,?,?,1,1,'source','new',datetime('now'),unixepoch()+600)""",
                (self.event, self.chat, self.member, self.grant))
        endpoint = Mock(allowed_tools={'message_context','group_info','send_message'})
        self.roster = [dict(jid=self.member)]
        self.sent = []
        def transport(op, args):
            if op == 'group_info':
                value = dict(group=dict(jid=self.chat, members=self.roster))
            elif op == 'message_context':
                value = dict(chat_jid=self.chat, target_index=0, messages=[dict(id='source',chat_jid=self.chat)])
            elif op == 'check_text_send':
                value = dict(jid=self.chat,reply_chat_jid=self.chat,reply_id='source',
                             allow_send=True,recipient_allowed=True)
            else:
                self.assertEqual(op, 'send_message')
                self.sent.append(args)
                value = dict(id='receipt',chat_jid=self.chat,from_me=True)
            return dict(structuredContent=value)
        endpoint.call_tool.side_effect = transport
        self.catalog = SimpleNamespace(endpoints={self.ref:endpoint})
        self.reader = Mock(return_value='What is the status?')
        self.reviewer = Mock(return_value=True)
        self.reviewer.approve_question.return_value = True
        self.projects = Mock()
        self.dot = MemberResponder(self.accounts, 'dot', self.catalog, self.reader,
                                   self.reviewer, projects=self.projects)
        self.answer = dict(event_ref=self.event, decision='answer', text='Released', policy_token=self.token(self.dot))

    def token(self, responder):
        return responder.call_tool(contract.RULES_NAME, {'event_ref':self.event})['structuredContent']['policy_token']

    def upgrade_from_previous_registry(self):
        # Recreate the previous schema with a real pending policy proof.
        with closing(self.accounts.connect()) as db, db:
            before = db.execute('SELECT * FROM member_policy_reads').fetchall()
            self.assertEqual(len(before), 1)
            db.execute('DROP TRIGGER member_policy_default_pin')
            db.execute('DROP TABLE member_policy_default_reads')
            db.execute('DROP TABLE member_project_requests')
        for _ in range(2):
            self.accounts = Accounts(self.accounts.root)
            with closing(self.accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT * FROM member_policy_reads').fetchall(), before)
                self.assertFalse(db.execute('SELECT * FROM member_policy_default_reads').fetchall())
                self.assertFalse(db.execute('SELECT * FROM member_project_requests').fetchall())
                self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())

    def test_upgrade_preserves_ordinary_finish_when_unconfigured(self):
        self.upgrade_from_previous_registry()
        dot = MemberResponder(self.accounts, 'dot', self.catalog, self.reader, self.reviewer)
        self.assertNotIn(contract.PROJECT_NAME, [tool['name'] for tool in dot.list_tools()])
        self.assertEqual(dot.finish(self.answer)['structuredContent'], dict(state='sent', receipt='receipt'))
        self.assertEqual(len(self.sent), 1)

    def test_upgrade_never_elevates_an_existing_member_proof(self):
        self.upgrade_from_previous_registry()
        broker = Mock(endpoint_digest='a'*64, return_value='Reviewed')
        dot = MemberResponder(self.accounts, 'dot', self.catalog, self.reader, self.reviewer,
            projects=MemberProjects((Binding(self.ref, 'gen', self.chat, 'demo', 0),), broker))
        request = dict(event_ref=self.event, policy_token=self.answer['policy_token'], language='en')
        with self.assertRaises(ValueError):
            dot.call_tool(contract.PROJECT_NAME, request)
        broker.assert_not_called()
        self.assertFalse(self.sent)

    def assert_preparing(self, db):
        self.assertTrue(db.in_transaction)
        row = db.execute('SELECT state,receipt FROM member_invocations WHERE ref=?',(self.event,)).fetchone()
        self.assertEqual(row[0], 'preparing')
        self.assertFalse(row[1])

    def test_guard_before_dispatch_and_only_one_scoped_receipt(self):
        def guard(responder, db, event, token, decision, text):
            self.assert_preparing(db)
            self.assertIs(responder, self.dot)
            self.assertEqual((event,token,decision),(self.event,self.answer['policy_token'],'answer'))
            if text != 'Released':
                raise ValueError('Changed answer')
        self.projects.guard.side_effect = guard
        with self.assertRaisesRegex(ValueError, 'Changed answer'):
            self.dot.finish(dict(self.answer, text='Changed'))
        self.assertFalse(self.sent)
        result = self.dot.finish(self.answer)
        self.assertEqual(result['structuredContent'],dict(state='sent',receipt='receipt'))
        with self.assertRaises(ValueError):
            self.dot.finish(self.answer)
        self.assertEqual(self.sent,[dict(recipient=self.chat,reply_to='source',text='🤖 Released')])

    def test_existing_checks_still_apply(self):
        self.reviewer.return_value = False
        with self.assertRaises(ValueError):
            self.dot.finish(self.answer)
        self.reviewer.return_value = True
        self.roster.clear()
        with self.assertRaises(ValueError):
            self.dot.finish(self.answer)
        self.roster.append(dict(jid=self.member))
        self.reader.return_value = 'Edited'
        with self.assertRaises(ValueError):
            self.dot.finish(self.answer)
        self.projects.guard.assert_not_called()
        self.assertFalse(self.sent)

    def test_guidance_only_for_bound_current_unclaimed_text(self):
        broker = Mock(endpoint_digest='b'*64, return_value='Reviewed')
        def rules(account=None, generation='gen', chat=None, stamp=0, kind='new'):
            with closing(self.accounts.connect()) as db, db:
                db.execute('UPDATE member_invocations SET kind=? WHERE ref=?', (kind, self.event))
            binding = Binding(account or self.ref, generation, chat or self.chat, 'demo', stamp)
            self.dot.projects = MemberProjects((binding,), broker)
            return self.dot.call_tool(contract.RULES_NAME, {'event_ref': self.event})['structuredContent']
        for args in [dict(account='other'), dict(generation='other'), dict(chat='999@g.us'),
                     dict(stamp=4102444800), dict(kind='reaction')]:
            with self.subTest(args=args):
                result = rules(**args)
                self.assertNotIn('project_lookup_available', result)
                self.assertNotIn(contract.PROJECT_NAME, result['member_instructions'])
        for kind in ('new', 'edit'):
            result = rules(kind=kind)
            self.assertIs(result['project_lookup_available'], True)
            self.assertIn('Do not refresh rules', result['member_instructions'])
        broker.assert_not_called()
        self.dot.call_tool(contract.PROJECT_NAME, dict(event_ref=self.event,
                           policy_token=result['policy_token'], language='he'))
        self.assertNotIn('project_lookup_available', rules(kind='edit'))
        broker.assert_called_once()

    def test_multi_question_signed_round_trip(self):
        # Real registry, grant, source proof, broker signatures and private journal.
        # Stub only the external services. No project, model or chat is contacted.
        from check_project_relay import RelayTest
        transport = RelayTest()
        self.addCleanup(transport.doCleanups)
        transport.setUp()
        question = 'What changed last? Which fields does the schedule use? What is its link?'
        response = 'Toolbar changed. Title and category. '+transport.link
        self.reader.return_value = question
        transport.answer = response
        binding = Binding(self.ref, 'gen', self.chat, 'demo', 0)
        dot = MemberResponder(self.accounts, 'dot', self.catalog, self.reader,
                              self.reviewer, projects=MemberProjects((binding,), transport.client))
        token = self.token(dot)
        request = dict(event_ref=self.event, policy_token=token, language='en')
        value = dot.call_tool(contract.PROJECT_NAME, request)['structuredContent']
        self.assertEqual(value, dict(state='ready', text=response))
        self.assertEqual(transport.app.run.call_count, 1)
        payload = json.loads(transport.app.run.call_args.args[0].splitlines()[-1])
        self.assertEqual(payload, {'question':question})
        with self.assertRaises(ValueError):
            dot.call_tool(contract.PROJECT_NAME, request)
        with self.assertRaises(ValueError):
            dot.finish(dict(self.answer, policy_token=token, text='Other answer'))
        self.assertFalse(self.sent)
        result = dot.finish(dict(self.answer, policy_token=token, text=value['text']))
        self.assertEqual(result['structuredContent'], dict(state='sent', receipt='receipt'))
        self.assertEqual(self.sent, [dict(recipient=self.chat,reply_to='source',text='🤖 '+response)])
        self.assertEqual(transport.app.run.call_count, 1)

    def prepare_project(self):
        broker = Mock(endpoint_digest='a'*64, return_value='Released')
        binding = Binding(self.ref, 'gen', self.chat, 'example', 0)
        projects = MemberProjects((binding,), broker)
        dot = MemberResponder(self.accounts, 'dot', self.catalog, self.reader, self.reviewer, projects=projects)
        request = dict(event_ref=self.event, policy_token=self.answer['policy_token'], language='en')
        result = dot.call_tool(contract.PROJECT_NAME, request)
        self.assertEqual(result['structuredContent'], dict(state='ready', text='Released'))
        self.reviewer.approve_question.assert_called_once()
        self.reviewer.assert_called_once()
        broker.assert_called_once()
        self.assertEqual(broker.call_args.args[2:], (self.reader.return_value, 'en'))
        self.assertFalse(self.sent)
        return dot

    def test_real_claim_requires_exact_answer(self):
        dot = self.prepare_project()
        with self.assertRaises(ValueError):
            dot.finish(dict(self.answer, text='Other answer'))
        self.assertFalse(self.sent)
        self.assertEqual(dot.finish(self.answer)['structuredContent'], dict(state='sent', receipt='receipt'))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state FROM member_project_requests').fetchone(), ('consumed',))
        self.assertEqual(len(self.sent), 1)

    def test_guard_after_disabled_restart_or_grok_handoff(self):
        self.prepare_project()
        for bot in ('dot','grok'):
            with closing(self.accounts.connect()) as db, db:
                db.execute("INSERT OR REPLACE INTO responder(id,mode,url,secret) VALUES(1,?,'','')",(bot,))
            restarted = MemberResponder(self.accounts, bot, self.catalog, self.reader, self.reviewer)
            args = dict(self.answer, policy_token=self.token(restarted))
            with self.assertRaisesRegex(ValueError, 'Member project unavailable'):
                restarted.finish(args)
        self.assertFalse(self.sent)
        result = restarted.finish(dict(event_ref=self.event, policy_token=args['policy_token'], decision='decline'))
        self.assertEqual(result['structuredContent'], dict(state='sent',receipt='receipt'))


if __name__ == '__main__':
    main()
