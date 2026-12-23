"""Real member admission, restricted rules, current source proofs and mock sends."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
import datetime
import json
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from member_admission import admit
from member_responder import MemberResponder


class MemberSteer(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.accounts = Accounts(root.name)
        self.ref = self.accounts.add('Fixture','gen')
        self.chat, self.actor = '123@g.us','111@lid'
        self.grant = self.accounts.approve_member(self.ref,'gen',self.chat,self.actor,
            'Group','A','School',0,['Published dates'])
        self.text = {'first':'רובי מתי הטיול?', 'next':'רובי הסט והחזרה?'}
        self.sent = []
        self.endpoint = Mock(allowed_tools={'group_info','message_context','send_message'})
        self.endpoint.call_tool.side_effect = self.transport
        self.review = Mock(return_value=True)
        self.bot = MemberResponder(self.accounts,'dot',SimpleNamespace(endpoints={self.ref:self.endpoint}),
            lambda ref,**kw:self.text[kw['message_id']], self.review,
            profiles={self.ref:dict(signal=dict(invocation_names='רובי,Bot'))})
        self.first = self.add('first')

    def add(self, mid, actor=None, kind='new'):
        stamp = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        with closing(self.accounts.connect()) as db,db:
            event = admit(db,self.ref,'gen',self.chat,actor or self.actor,mid,kind,
                          stamp.isoformat().replace('+00:00','Z'),int(stamp.timestamp()),feedback=False)
            self.assertIsNotNone(event)
            return event

    def transport(self, tool, args):
        if tool=='group_info':
            reply = dict(group=dict(jid=self.chat,members=[dict(jid=self.actor),dict(jid='222@lid')]))
        elif tool=='message_context':
            mids = (['first'] if args['before'] else [])+[args['message_id']]
            reply = dict(chat_jid=self.chat,target_index=len(mids)-1,
                         messages=[dict(chat_jid=self.chat,id=m,text=self.text[m]) for m in mids])
        elif tool=='check_text_send':
            reply = dict(allow_send=True,recipient_allowed=True,jid=self.chat,
                         reply_chat_jid=self.chat,reply_id=args['reply_to'])
        else:
            self.assertEqual(tool,'send_message')
            self.sent.append(args['reply_to'])
            reply = dict(chat_jid=self.chat,from_me=True,id='reply'+args['reply_to'])
        return dict(structuredContent=reply)

    def read(self,event):
        return self.bot.call_tool('member_invocation_rules',dict(event_ref=event))['structuredContent']

    def finish(self, value, decision='answer'):
        args = dict(event_ref=value['event_ref'],policy_token=value['policy_token'],decision=decision)
        if decision=='answer':
            args['text']='Friday'
        return self.bot.finish(args)

    def test_fifo_verified_and_only_one_new_answer(self):
        original = self.read(self.first)
        self.finish(original)
        event = self.add('next')
        value = self.read(event)
        self.assertEqual(value['steer'],dict(state='linked',instruction='והחזרה?',
                                             previous_source_text=self.text['first']))
        self.assertEqual(value['source_text'], self.text['next'])
        self.finish(value)
        self.assertEqual(json.loads(self.review.call_args.args[1])['steer'],value['steer'])
        with self.assertRaises(ValueError):
            self.finish(value)
        self.assertEqual(self.sent,['first','next'])

    def submit(self, original):
        return self.bot.call_tool('member_invocation_finish',dict(event_ref=original['event_ref'],
            policy_token=original['policy_token'],decision='answer',text='Friday'))

    def test_active_steer_updates_one_review_and_claim(self):
        from member_wakes import next_wake
        status = Mock()
        self.bot.catalog.invocation_providers = {self.ref:status}
        original = self.read(self.first)
        child = self.add('next')
        self.assertIsNone(next_wake(self.accounts,{'dot':('fixture','')}))
        with self.assertRaisesRegex(ValueError,'pending'):
            self.read(child)
        with self.assertRaises(ValueError):
            self.submit(dict(original,policy_token='0'*64))
        stale = self.submit(original)
        self.assertFalse(stale['isError'])
        self.assertEqual(stale['structuredContent']['state'],'steer_pending')
        self.assertFalse(stale['structuredContent']['automatic_retry'])
        self.assertNotIn(self.text['next'],str(stale))
        self.review.assert_not_called()
        self.assertFalse(self.sent)
        fresh = self.read(self.first)
        self.assertEqual(fresh['source_text'],self.text['first'])
        self.assertEqual(fresh['active_steers'],['והחזרה?'])
        self.assertNotEqual(fresh['policy_token'],original['policy_token'])
        fresh = self.read(self.first)
        self.assertEqual(status.reaction.call_args_list,
                         [call(self.chat,'first','🤔'),call(self.chat,'next','🤔')])
        with self.assertRaises(ValueError):
            self.submit(original)
        status.reaction.return_value = 'accepted'
        with patch('invocation_provider.wait_after_reaction') as gap:
            self.submit(fresh)
            gap.assert_called_once_with()
        self.assertEqual(status.reaction.call_args_list,
                         [call(self.chat,'first','🤔'),call(self.chat,'next','🤔'),
                          call(self.chat,'next','✅'),call(self.chat,'first','✅')])
        self.assertEqual(json.loads(self.review.call_args.args[1])['active_steers'],fresh['active_steers'])
        self.assertEqual(self.sent,['first'])
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state FROM member_invocations ORDER BY rowid').fetchall(),
                [('sent',),('steered',)])
        self.assertIsNone(next_wake(self.accounts,{'dot':('fixture','')}))
        with self.assertRaises(ValueError):
            self.read(child)

    def test_during_review_local_member_revises_in_order(self):
        from member_grok import GrokMember
        model = GrokMember('fixture','fixture')
        model.ask = Mock(return_value=dict(decision='answer',text='Friday'))
        def changed(*args):
            self.add('next')
            self.text['third'] = 'Bot steer include locations'
            self.add('third')
            self.review.side_effect = None
            return True
        self.review.side_effect = changed
        self.assertEqual(model.run(self.bot,self.first)['structuredContent']['state'],'sent')
        self.assertEqual(self.sent,['first'])
        self.assertEqual(model.ask.call_count,2)
        self.assertEqual(model.ask.call_args.args[1]['active_steers'],['והחזרה?','include locations'])
        self.assertEqual(self.review.call_count,2)

    def test_active_ordinary_and_other_member_are_not_joined(self):
        status = Mock()
        self.bot.catalog.invocation_providers = {self.ref:status}
        self.accounts.approve_member(self.ref,'gen',self.chat,'222@lid','Group','B','School',1,['Published dates'])
        original = self.read(self.first)
        self.add('next','222@lid')
        self.text['normal'] = 'Bot separate question'
        self.add('normal')
        self.submit(original)
        self.assertEqual(self.review.call_args.args[1],self.text['first'])
        self.assertEqual(self.sent,['first'])
        self.assertEqual(status.reaction.call_args_list,
                         [call(self.chat,'first','🤔'),call(self.chat,'first','✅')])

    def test_steers_pass_waiting_questions_and_only_join_current_turn(self):
        from member_wakes import next_wake
        def wake():
            return next_wake(self.accounts,{'dot':('fixture','')})
        self.text.update(waiting='Bot separate question',later='Bot steer include locations',
                         waiting2='Bot another question',last='רובי הסט פחות 19',after='Bot steer new detail')
        mids = list(self.text)
        def window(tool,args):
            result = self.transport(tool,args)
            if tool=='message_context' and args['before']:
                i = mids.index(args['message_id'])
                visible = mids[max(0,i-args['before']):i+1]
                result['structuredContent'].update(target_index=len(visible)-1,
                    messages=[dict(chat_jid=self.chat,id=m,text=self.text[m]) for m in visible])
            return result
        self.endpoint.call_tool.side_effect = window
        original = self.read(self.first)
        queued = {mid:self.add(mid) for mid in mids[1:-1]}
        self.assertIsNone(wake())
        with self.assertRaisesRegex(ValueError,'pending'):
            self.read(queued['waiting'])
        self.assertEqual(self.submit(original)['structuredContent']['state'],'steer_pending')
        fresh = self.read(self.first)
        self.assertEqual(fresh['active_steers'],['והחזרה?','include locations','פחות 19'])
        self.submit(fresh)
        self.assertEqual(json.loads(self.review.call_args.args[1])['active_steers'],fresh['active_steers'])
        self.assertEqual(wake().event_ref,queued['waiting'])
        self.assertNotIn('active_steers',self.read(queued['waiting']))
        self.add('after')
        refreshed = self.read(queued['waiting'])
        self.assertEqual(refreshed['active_steers'],['new detail'])
        self.submit(refreshed)
        self.assertEqual(wake().event_ref,queued['waiting2'])
        self.finish(self.read(queued['waiting2']))
        self.assertIsNone(wake())
        self.assertEqual(self.sent,['first','waiting','waiting2'])

    def test_context_checkpoint_and_member_clear(self):
        original = self.read(self.first)
        self.add('next')
        result = self.bot.call_tool('member_invocation_context',dict(event_ref=self.first,
            policy_token=original['policy_token']))
        self.assertEqual(result['structuredContent']['state'],'steer_pending')
        fresh = self.read(self.first)
        self.clear_first()
        self.assertEqual(self.submit(fresh)['structuredContent']['state'],'cancelled')
        self.assertFalse(self.sent)
        from member_wakes import next_wake
        self.assertIsNone(next_wake(self.accounts,{'dot':('fixture','')}))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state FROM member_invocations ORDER BY rowid').fetchall(),
                [('cancelled',),('steer_closed',)])

    def test_clear_after_overtake_keeps_waiting_request(self):
        from member_wakes import next_wake
        self.read(self.first)
        self.text['normal'] = 'Bot separate question'
        waiting = self.add('normal')
        self.add('next')
        self.assertEqual(self.read(self.first)['active_steers'],['והחזרה?'])
        self.clear_first()
        self.assertEqual(next_wake(self.accounts,{'dot':('fixture','')}).event_ref,waiting)
        self.assertNotIn('active_steers',self.read(waiting))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state FROM member_invocations ORDER BY rowid').fetchall(),
                [('cancelled',),('preparing',),('steer_closed',)])
        self.assertFalse(self.sent)

    def test_overtake_does_not_extend_authorized_window(self):
        import member_contract
        self.read(self.first)
        for n in range(member_contract.MAX_CONTEXT_MESSAGES):
            self.text[str(n)] = 'Bot separate question'
            self.add(str(n))
        self.add('next')
        self.assertNotIn('active_steers',self.read(self.first))
        self.assertFalse(any(c.args[0]=='message_context' and c.args[1]['message_id']=='next'
                             for c in self.endpoint.call_tool.call_args_list))

    def test_child_clear_only_removes_its_own_instruction(self):
        from invocation_removal import _cancel_member
        status = Mock()
        self.bot.catalog.invocation_providers = {self.ref:status}
        self.read(self.first)
        self.add('next')
        self.text['third'] = 'Bot steer include locations'
        self.add('third')
        draft = self.read(self.first)
        with closing(self.accounts.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            _cancel_member(db,self.ref,'gen',self.chat,'next',self.actor,
                           (int(datetime.datetime.now().timestamp()),1))
        self.assertEqual(self.submit(draft)['structuredContent']['state'],'steer_pending')
        revised = self.read(self.first)
        self.assertEqual(revised['active_steers'],['include locations'])
        self.submit(revised)
        self.assertEqual(self.sent,['first'])
        self.assertEqual(status.reaction.call_args_list,
                         [call(self.chat,'first','🤔'),call(self.chat,'next','🤔'),
                          call(self.chat,'third','🤔'),call(self.chat,'third','✅'),
                          call(self.chat,'first','✅')])
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state FROM member_invocations ORDER BY rowid').fetchall(),
                [('sent',),('cancelled',),('steered',)])

    def test_new_source_between_last_read_and_claim(self):
        import member_steer
        from unittest.mock import patch
        original = self.read(self.first)
        active = member_steer.active
        calls = []
        def race(*args):
            batch = active(*args)
            calls.append(1)
            if len(calls)==2:
                self.add('next')
            return batch
        with patch.object(member_steer,'active',side_effect=race):
            self.assertEqual(self.submit(original)['structuredContent']['state'],'steer_pending')
        self.assertFalse(self.sent)

    def test_active_media_excluded_and_revocation_blocks(self):
        status = Mock()
        self.bot.catalog.invocation_providers = {self.ref:status}
        self.read(self.first)
        self.add('next')
        def media(tool,args):
            result = self.transport(tool,args)
            if tool=='message_context' and args['message_id']=='next':
                result['structuredContent']['messages'][-1]['media_type']='image'
            return result
        self.endpoint.call_tool.side_effect = media
        self.assertNotIn('active_steers',self.read(self.first))
        status.reaction.assert_called_once_with(self.chat,'first','🤔')
        self.endpoint.call_tool.side_effect = self.transport
        fresh = self.read(self.first)
        self.accounts.revoke_participant(self.grant)
        with self.assertRaises(ValueError):
            self.submit(fresh)
        self.assertFalse(self.sent)
        self.assertEqual(status.reaction.call_args_list,
                         [call(self.chat,'first','🤔'),call(self.chat,'next','🤔')])

    def test_steer_column_upgrade_keeps_existing_events(self):
        from registry_schema import install
        with closing(self.accounts.connect()) as db,db:
            db.execute('DROP TRIGGER close_member_steers')
            db.execute('ALTER TABLE member_invocations DROP COLUMN steer_parent')
            install(db)
            install(db)
            self.assertEqual(db.execute('SELECT ref,state,steer_parent FROM member_invocations').fetchall(),
                             [(self.first,'pending',None)])
        self.submit(self.read(self.first))
        self.assertEqual(self.sent,['first'])

    def test_no_other_member(self):
        self.finish(self.read(self.first))
        self.accounts.approve_member(self.ref,'gen',self.chat,'222@lid','Group','B','School',1,['Published dates'])
        value = self.read(self.add('next','222@lid'))
        self.assertEqual(value['steer']['state'],'no_context')
        with self.assertRaisesRegex(ValueError,'clarify'):
            self.finish(value)
        self.finish(value,'clarify')
        self.assertEqual(self.sent,['first','next'])

    def clear_first(self, *args):
        from invocation_removal import _cancel_member
        with closing(self.accounts.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            _cancel_member(db,self.ref,'gen',self.chat,'first',self.actor,
                           (int(datetime.datetime.now().timestamp()),1))

    def test_member_cancelled_only_for_current_session(self):
        from tool_failures import invocation_cancelled
        previous = self.read(self.first)
        current = self.read(self.first)
        self.clear_first()
        self.endpoint.call_tool.reset_mock()
        self.bot.source_reader = Mock(side_effect=AssertionError('Unexpected source read'))
        ref = dict(event_ref=self.first)
        context = dict(ref,policy_token=current['policy_token'])
        finish = dict(context,decision='decline')
        for operation,args in [('rules',ref),('context',context),('finish',finish)]:
            result = self.bot.call_tool('member_invocation_'+operation,args)
            self.assertEqual(result,invocation_cancelled())
            self.assertEqual(result['structuredContent']['reason_code'],'cancelled_by_user')
            self.assertFalse(result['isError'])
        for stale in ('0'*64, previous['policy_token']):
            with self.assertRaises(ValueError):
                self.bot.call_tool('member_invocation_finish',dict(finish,policy_token=stale))
        with self.assertRaises(ValueError):
            MemberResponder(self.accounts,'grok').call_tool('member_invocation_rules',ref)
        with closing(self.accounts.connect()) as db,db:
            db.execute('UPDATE invocation_topics SET revision=revision+1')
        with self.assertRaises(ValueError):
            self.bot.call_tool('member_invocation_finish',finish)
        self.endpoint.call_tool.assert_not_called()
        self.assertFalse(self.sent)

    def test_cancel_while_thinking_or_reviewing(self):
        from member_grok import GrokMember
        from tool_failures import invocation_cancelled
        model = GrokMember('fixture','fixture')
        model.ask = Mock(return_value=dict(decision='answer',text='Friday'))
        self.review.side_effect = self.clear_first
        self.assertEqual(model.run(self.bot,self.first),invocation_cancelled())
        self.assertEqual(model.run(self.bot,self.first),invocation_cancelled())
        model.ask.assert_called_once()
        self.assertFalse(self.sent)

    def test_cancel_during_marker_does_not_release_source(self):
        from tool_failures import invocation_cancelled
        provider = Mock()
        provider.reaction.side_effect = self.clear_first
        self.bot.catalog.invocation_providers = {self.ref:provider}
        self.add('next')
        self.assertEqual(self.bot.call_tool('member_invocation_rules',dict(event_ref=self.first)),
                         invocation_cancelled())
        provider.reaction.assert_called_once_with(self.chat,'first','🤔')
        self.assertFalse(self.sent)

    def test_child_initial_feedback_precedes_thinking(self):
        provider = Mock()
        self.bot.catalog.invocation_providers = {self.ref:provider}
        self.read(self.first)
        child = self.add('next')
        with closing(self.accounts.connect()) as db,db:
            db.execute('UPDATE member_invocations SET feedback_until=unixepoch()+60 WHERE ref=?',(child,))
        self.assertEqual(self.read(self.first)['state'],'steer_pending')
        provider.reaction.assert_called_once_with(self.chat,'first','🤔')
        with closing(self.accounts.connect()) as db,db:
            db.execute('UPDATE member_invocations SET feedback_until=0 WHERE ref=?',(child,))
        self.read(self.first)
        provider.reaction.assert_called_with(self.chat,'next','🤔')

    def test_no_skipping_cancelled(self):
        self.finish(self.read(self.first))
        event = self.add('cancelled')
        with closing(self.accounts.connect()) as db,db:
            db.execute("UPDATE member_invocations SET state='cancelled' WHERE ref=?",(event,))
        self.assertEqual(self.read(self.add('next'))['steer']['state'],'no_context')

    def test_current_proof_checked_again(self):
        self.finish(self.read(self.first))
        value = self.read(self.add('next'))
        self.text['first'] = 'changed'
        with self.assertRaises(ValueError):
            self.finish(value)
        self.assertEqual(self.sent,['first'])

    def test_changed_default(self):
        self.finish(self.read(self.first))
        self.accounts.save_defaults(self.ref,'gen',0,['Only public holidays'])
        self.assertEqual(self.read(self.add('next'))['steer']['state'],'no_context')

    def test_history_off(self):
        self.finish(self.read(self.first))
        self.accounts.save_member_rules(self.ref,self.grant,1,['@history:off'])
        self.assertEqual(self.read(self.add('next'))['steer']['state'],'no_context')
        self.assertFalse(any(c.args[0]=='message_context' and c.args[1]['before']
                             for c in self.endpoint.call_tool.call_args_list))

    def test_new_command_only(self):
        self.text['first'] = 'Bot steer something'
        current = self.read(self.first)
        self.assertEqual(current['steer']['state'],'no_context')
        self.finish(current,'clarify')
        self.text['next'] = 'Bot steering wheel'
        self.assertNotIn('steer',self.read(self.add('next')))
        self.text['reaction'] = 'Bot steer something'
        self.assertNotIn('steer',self.read(self.add('reaction',kind='reaction')))


if __name__=='__main__':
    unittest.main()
