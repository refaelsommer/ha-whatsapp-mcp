"""Real member admission, restricted rules, current source proofs and mock sends."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock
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
        event = self.add('next')
        with self.assertRaisesRegex(ValueError,'pending'):
            self.read(event)
        self.finish(original)
        value = self.read(event)
        self.assertEqual(value['steer'],dict(state='linked',instruction='והחזרה?',
                                             previous_source_text=self.text['first']))
        self.assertEqual(value['source_text'], self.text['next'])
        self.finish(value)
        self.assertEqual(json.loads(self.review.call_args.args[1])['steer'],value['steer'])
        with self.assertRaises(ValueError):
            self.finish(value)
        self.assertEqual(self.sent,['first','next'])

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
        self.assertEqual(self.bot.call_tool('member_invocation_rules',dict(event_ref=self.first)),
                         invocation_cancelled())
        self.assertFalse(self.sent)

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
        self.assertEqual(self.read(self.first)['steer']['state'],'no_context')
        self.text['next'] = 'Bot steering wheel'
        self.assertNotIn('steer',self.read(self.add('next')))
        self.text['reaction'] = 'Bot steer something'
        self.assertNotIn('steer',self.read(self.add('reaction',kind='reaction')))


if __name__=='__main__':
    unittest.main()
