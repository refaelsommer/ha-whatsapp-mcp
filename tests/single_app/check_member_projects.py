"""Temporary registry and synthetic project broker. No real projects or chats."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from member_contract import PROJECT_NAME
from member_responder import MemberResponder
from member_projects import Binding, MemberProjects, guard_disabled


class ProjectQuestions(unittest.TestCase):
    event = 'a'*32
    chat = '123@g.us'
    member = '42@lid'
    answer = 'Public test suite passed.'
    question = 'What is the development status?'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.accounts = Accounts(temp.name)
        ref = self.accounts.add('Fixture', 'generation')
        grant = self.accounts.approve_member(ref, 'generation', self.chat, self.member, 'Example',
                                             'Tester', 'Public project', 0, ['Public status, fields and link'])
        self.binding = Binding(ref, 'generation', self.chat, grant, 1, 1, 0, 'example-v1',
                               ('status','fields'), 1)
        with closing(self.accounts.connect()) as db, db:
            db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,
                 topic_revision,rule_revision,message,kind,source_time,expires)
                 VALUES(?,'generation',?,?,?,1,1,'msg','new',datetime(),unixepoch()+300)""",
                       (self.event, self.chat, self.member, grant))
        self.broker = Mock(endpoint_digest='a'*64, return_value=self.answer)
        self.projects = MemberProjects((self.binding,), self.broker)
        self.roster = [dict(jid=self.member)]
        endpoint = Mock(allowed_tools={'message_context','group_info'})
        def transport(op, args):
            return dict(structuredContent=dict(group=dict(jid=self.chat, members=self.roster),
                chat_jid=self.chat, messages=[dict(chat_jid=self.chat,id='msg')], target_index=0))
        endpoint.call_tool.side_effect = transport
        self.reader = Mock(return_value=self.question)
        self.review = Mock(return_value=True)
        self.responder = MemberResponder(self.accounts, 'dot', SimpleNamespace(endpoints={ref:endpoint}),
                                         self.reader, self.review, projects=self.projects)
        self.args = dict(event_ref=self.event, policy_token=self.token(), kind='status', language='he')

    def token(self):
        return self.responder._read_rules(self.event)['policy_token']

    def lookup(self, **changes):
        return self.projects.lookup(self.responder, dict(self.args, **changes))

    def state(self):
        with closing(self.accounts.connect()) as db:
            return db.execute('SELECT state FROM member_project_requests').fetchone()

    def finish(self, text):
        with patch('member_responder.InvocationProvider') as provider:
            provider.return_value.send.return_value = 'receipt'
            args = dict(event_ref=self.event, policy_token=self.args['policy_token'], decision='answer', text=text)
            return self.responder.finish(args)['structuredContent']

    def sql(self, query):
        with closing(self.accounts.connect()) as db, db:
            db.execute(query)

    def test_overview_requires_all_individual_grants(self):
        facts = ('status', 'fields', 'link')
        for kinds in (('overview',), facts + ('overview',)):
            with self.assertRaises(ValueError):
                replace(self.binding, kinds=kinds)
        for missing in facts:
            allowed = tuple(k for k in facts if k != missing)
            self.responder.projects = MemberProjects((replace(self.binding, kinds=allowed),), self.broker)
            with self.assertRaises(ValueError):
                self.responder.call_tool(PROJECT_NAME, dict(self.args, kind='overview'))
        self.assertIsNone(self.state())
        self.broker.assert_not_called()
        self.review.assert_not_called()

    def test_overview_one_reviewed_request_and_exact_finish(self):
        self.reader.return_value = 'Please share public status, fields and the project link.'
        self.args['policy_token'] = self.token()
        self.broker.return_value = 'Tests passed. Field label is a string. https://example.org/'
        binding = replace(self.binding, kinds=('link','fields','status'))
        self.responder.projects = MemberProjects((binding,), self.broker)
        answer = self.responder.call_tool(PROJECT_NAME, dict(self.args, kind='overview'))['structuredContent']
        self.assertEqual(answer, dict(state='ready', text=self.broker.return_value))
        self.assertEqual(self.broker.call_args.args[2:], ('overview', 'he'))
        self.assertEqual(self.review.call_count, 2)
        scope = self.review.call_args_list[0].args[2]
        for label in ('status','field names','link'):
            self.assertIn(label, scope)
        with self.assertRaises(ValueError):
            self.responder.call_tool(PROJECT_NAME, self.args)
        self.broker.assert_called_once()
        with self.assertRaises(ValueError):
            self.finish('Tests passed.')
        self.assertEqual(self.finish(answer['text'])['state'], 'sent')
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT kind,state FROM member_project_requests').fetchall(),
                             [('overview','consumed')])

    def test_minimal_dispatch_once_exact_answer_and_receipt(self):
        self.assertEqual(self.lookup(), dict(state='ready', text=self.answer))
        self.assertEqual(self.review.call_count, 2)
        self.assertEqual(self.review.call_args.args[1:], (self.question, self.answer))
        project, correlation, kind, language = self.broker.call_args.args
        self.assertRegex(correlation, '^[a-f0-9]{32}$')
        self.assertEqual((project,kind,language), ('example-v1','status','he'))
        self.assertFalse(self.broker.call_args.kwargs)
        with closing(self.accounts.connect()) as db:
            journal = str(db.execute('SELECT * FROM member_project_requests').fetchall())
            for private in (self.answer,self.question,self.args['policy_token'],self.chat,
                            self.member,self.binding.grant_id,self.binding.project,self.broker.endpoint_digest):
                self.assertNotIn(private, journal)
        with self.assertRaises(ValueError):
            self.lookup(kind='fields')
        self.broker.assert_called_once()
        with self.assertRaises(ValueError):
            self.finish(self.answer + ' appended')
        self.assertEqual(self.state(), ('ready',))
        self.assertEqual(self.finish(self.answer), dict(state='sent',receipt='receipt'))
        self.assertEqual(self.state(), ('consumed',))
        with self.assertRaises(ValueError):
            self.finish(self.answer)

    def test_invalid_request_or_binding_never_claims(self):
        for changes in (dict(kind='link'),dict(kind='command'),dict(language='fr'),dict(project='other'),
                        dict(policy_token='b'*64),dict(chat=self.chat),dict(answer='fake')):
            with self.assertRaises(ValueError):
                self.lookup(**changes)
        for changes in (dict(account='other'),dict(generation='other'),dict(chat='222@g.us'),
                        dict(grant_id='other'),dict(default_revision=1),dict(rule_revision=2),
                        dict(topic_revision=2),dict(valid_from=9999999999)):
            service = MemberProjects((replace(self.binding, **changes),), self.broker)
            with self.assertRaises(ValueError):
                service.lookup(self.responder,self.args)
        for changes in (dict(chat='1@lid'),dict(kinds=('status','status')),dict(project='../file'),
                        dict(kinds=('edit',)),dict(topic_revision=True)):
            with self.assertRaises(ValueError):
                replace(self.binding, **changes)
        with self.assertRaises(ValueError):
            MemberProjects((self.binding,self.binding), self.broker)
        self.assertIsNone(self.state())
        self.broker.assert_not_called()

    def test_pending_assignment_prevents_reservation(self):
        self.sql("INSERT INTO context_switch(id,phase,target,revision) VALUES(1,'complete','dot',0)")
        with self.assertRaises(ValueError):
            self.lookup()
        self.broker.assert_not_called()
        self.assertIsNone(self.state())

    def test_scope_denial_or_missing_review(self):
        self.responder.review_answer = None
        with self.assertRaises(ValueError):
            self.lookup()
        self.responder.review_answer = self.review
        self.review.return_value = False
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(self.state(), ('rejected',))
        self.broker.assert_not_called()

    def test_source_edit_during_review_prevents_dispatch(self):
        def edit(*args):
            self.reader.return_value = 'edited'
            return True
        self.review.side_effect = edit
        with self.assertRaises(ValueError):
            self.lookup()
        self.broker.assert_not_called()

    def test_review_must_approve_answer(self):
        self.review.side_effect = [True,False]
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(self.state(), ('rejected',))
        self.review.side_effect = None
        with self.assertRaises(ValueError):
            self.finish(self.answer)

    def test_revocation_during_broker(self):
        def revoke(*args):
            self.accounts.revoke_participant(self.binding.grant_id)
            return self.answer
        self.broker.side_effect = revoke
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(self.state(), ('rejected',))

    def test_lost_roster_during_answer_review(self):
        def check(policy, source, answer):
            if answer == self.answer:
                self.roster.clear()
            return True
        self.review.side_effect = check
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(self.state(), ('rejected',))

    def test_assignment_revision_during_broker(self):
        def change(*args):
            self.sql("UPDATE assignment_wakes SET revision=revision+1")
            return self.answer
        self.broker.side_effect = change
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(self.state(), ('rejected',))

    def test_expiry_prevents_answer_release(self):
        def expire(*args):
            self.sql('UPDATE member_invocations SET expires=0')
            return self.answer
        self.broker.side_effect = expire
        with self.assertRaises(ValueError):
            self.lookup()
        self.assertEqual(self.state(), ('rejected',))

    def test_uncertain_dispatch_fenced_on_restart_and_disabled_route(self):
        self.broker.side_effect = TimeoutError('sensitive details')
        with self.assertRaisesRegex(ValueError, '^Member project unavailable$'):
            self.lookup()
        self.assertEqual(self.state(), ('uncertain',))
        self.projects = MemberProjects((self.binding,), self.broker)
        with self.assertRaises(ValueError):
            self.lookup()
        self.broker.assert_called_once()
        self.responder.projects = None
        with self.assertRaises(ValueError):
            self.finish(self.answer)
        with closing(self.accounts.connect()) as db:
            guard_disabled(db, self.event, 'clarify')
            guard_disabled(db, self.event, 'decline')
            guard_disabled(db, 'unrelated', 'answer')
        with closing(sqlite3.connect(':memory:')) as db:
            guard_disabled(db, self.event, 'answer')

    def test_rotated_proof_invalidates_ready_answer(self):
        self.lookup()
        self.args['policy_token'] = self.token()
        with self.assertRaises(ValueError):
            self.finish(self.answer)
        with self.assertRaises(ValueError):
            self.lookup()
        self.broker.assert_called_once()

    def test_endpoint_or_binding_change_invalidates_dispatch(self):
        self.lookup()
        self.broker.endpoint_digest = 'b'*64
        with self.assertRaises(ValueError):
            self.finish(self.answer)
        self.responder.projects = MemberProjects((self.binding,), self.broker)
        with self.assertRaises(ValueError):
            self.finish(self.answer)
        self.broker.endpoint_digest = 'a'*64
        self.responder.projects = MemberProjects((replace(self.binding,project='other'),),self.broker)
        with self.assertRaises(ValueError):
            self.finish(self.answer)

    def test_second_claim_during_dispatch_never_resubmits(self):
        def race(*args):
            with self.assertRaises(ValueError):
                self.lookup()
            return self.answer
        self.broker.side_effect = race
        self.assertEqual(self.lookup()['text'], self.answer)
        self.broker.assert_called_once()


if __name__ == '__main__':
    unittest.main()
