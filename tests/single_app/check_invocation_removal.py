"""Live-socket owner removal protocol against a disposable registry and fake transport."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from finish_repository import claim_next, enqueue, record_outcome
from invocation_identity import invocation_action_key, require_active_owner
from invocation_queue import next_wake, was_emptied
from invocation_session import InvocationSession
from worker_signals import InvocationSourceSocket


class Removal(unittest.TestCase):
    chat = '100@g.us'
    key = 'responder'
    token = 'a' * 32

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.accounts = Accounts(temp.name)
        self.ref = self.accounts.add('Fixture', 'gen')
        self.lib = AutomationLibrary(self.accounts, [self.ref])
        self.lib.call('automation_save', dict(key=self.key, revision=0, definition=dict(
            schema_version=1, name='Test', instructions='Reply', accounts=[self.ref], triggers=[],
            dependencies=[], routes=[], extensions={}, intended_enabled=True)))
        self.sock = Mock()
        self.receiver = InvocationSourceSocket(self.sock, self.accounts, self.ref, 'gen',
                                               queue_routes={self.chat:self.key})
        self.provider = Mock()
        self.provider.endpoint.ref = self.ref
        self.session = InvocationSession(self.lib, self.provider)
        self.session.indicator = Mock()
        self.target = self.key, 'gen', self.chat, 'first'
        self.verify = lambda: dict(verified=True)
        self.base = datetime.now(timezone.utc) - timedelta(seconds=20)
        self.stamp = self.time(0)
        self.removed = self.time(5)

    def time(self, n):
        return (self.base + timedelta(seconds=n)).strftime('%Y-%m-%dT%H:%M:%SZ')

    def emit(self, data):
        self.sock.recv.return_value = data.encode()
        self.assertEqual(self.receiver.recv(256), b'')

    def publish(self, kind='new', mid='first', stamp=None):
        event = kind, stamp or self.stamp
        self.emit(f'SOURCE1 {kind} {event[1]} {mid} {self.chat}')
        return invocation_action_key(self.ref,'gen',self.chat,mid,event)

    def remove(self):
        self.emit(f'CANCEL1 {self.removed} first {self.chat}')

    def start(self, kind='new'):
        return self.session.start(*self.target,(kind,self.stamp),self.token,0,'en',False,True,self.verify)

    def finish(self, epoch, token=None):
        return self.session.finish(*self.target,token or self.token,epoch,'🤖 Response',0,{},self.verify,release=True)

    def test_pending_survives_restart_as_tombstone_and_advances_fifo(self):
        first = self.publish('reaction')
        other = self.publish(mid='other')
        self.remove()
        self.remove()
        self.assertFalse(self.session.claim_receipt(first))
        self.assertFalse(self.session.claim_receipt(first, failed=True))
        self.receiver = InvocationSourceSocket(self.sock, self.accounts, self.ref, 'gen',
                                               queue_routes={self.chat:self.key})
        self.publish('reaction')
        self.assertEqual(next_wake(self.accounts,self.key,self.ref,'gen')[0], self.chat)
        with closing(self.accounts.connect()) as db:
            self.assertTrue(was_emptied(db,first))
            self.assertEqual(db.execute('SELECT action FROM invocation_queue').fetchall(),[(other,)])
        with self.assertRaisesRegex(ValueError,'cleared'):
            self.start('reaction')
        self.provider.reaction.assert_not_called()

    def test_direct_unqueued_pending(self):
        self.receiver.queue_routes.clear()
        action = self.publish()
        self.remove()
        self.assertFalse(self.receiver.pending_refs)
        self.assertFalse(self.session.claim_receipt(action))

    def test_during_start_never_resumes_thinking(self):
        self.publish('edit')
        self.provider.reaction.side_effect = lambda *_: self.remove()
        with self.assertRaisesRegex(ValueError,'closed during start'):
            self.start('edit')
        self.assertEqual([c.args[-1] for c in self.provider.reaction.call_args_list],['👀'])

    def test_thinking_removed_during_download_blocks_next_page(self):
        import hashlib
        import time
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'clients'))
        self.addCleanup(sys.path.pop, 0)
        from video_document_client import InvocationGuard, download_document
        from audio_transfer import page_response
        self.publish()
        started = self.start()
        self.assertEqual([c.args[-1] for c in self.provider.reaction.call_args_list], ['👀','🤔'])
        def renew():
            return self.lib.call('automation_lease',dict(key=self.key,operation='renew',
                executor_token=self.token,epoch=started['epoch']))
        guard = InvocationGuard(renew,started['epoch'],started['lease_expires'],time.time()+1800)
        offsets = []
        def page(**args):
            offsets.append(args['byte_offset'])
            self.remove()
            self.remove()
            return page_response(dict(source_kind='file', mime_type='application/zip',
                bytes=4,sha256=hashlib.sha256(b'abcd').hexdigest(), next_byte_offset=2),b'ab',0)
        with self.assertRaisesRegex(ValueError,'stale executor'):
            download_document(page,'fixture','file',client_limit=2,invocation=guard)
        self.assertEqual(offsets,[0])
        with self.assertRaises(ValueError):
            self.finish(started['epoch'])
        self.provider.send.assert_not_called()

    def test_running_fenced_newer_lane_and_children_preserved(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','','')")
        action = self.publish()
        result = self.start()
        child = 'sub.' + 'b' * 64
        with closing(self.accounts.connect()) as db, db:
            db.execute("""INSERT INTO automation_actions SELECT automation,?,'reserved','{}'
                          FROM invocation_delivery WHERE action=?""",(child,action))
        self.remove()
        self.remove()
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("""SELECT d.state,a.state,r.expires FROM invocation_delivery d
                JOIN automation_actions a ON a.action=d.action JOIN automation_runtime r ON r.key=d.automation
                WHERE d.action=?""",(action,)).fetchone(), ('cancelled','complete',0))
            self.assertEqual(db.execute("SELECT state FROM automation_actions WHERE action=?",(child,)).fetchone(),
                             ('uncertain',))
            with self.assertRaises(ValueError):
                require_active_owner(db,self.ref,'gen',self.key,dict(chat_jid=self.chat,message_id='first',
                    executor_token=self.token,epoch=result['epoch']))
        with self.assertRaises(ValueError):
            self.finish(result['epoch'])
        self.provider.send.assert_not_called()
        self.assertEqual(self.provider.reaction.call_count,2)

    def queued_finish(self, processing):
        self.publish('reaction')
        started = self.start('reaction')
        args = dict(chat_jid=self.chat,message_id='first',epoch=started['epoch'],executor_token=self.token,
                    text='🤖 Reply',checkpoint_revision=0,checkpoint={})
        enqueue(self.lib,self.ref,'gen',self.key,args,'fixture')
        claim = claim_next(self.accounts,self.ref,'fixture') if processing else None
        self.remove()
        if claim:
            with self.assertRaises(ValueError):
                self.finish(started['epoch'],claim.executor_token)
            record_outcome(self.accounts,claim)
        self.assertIsNone(claim_next(self.accounts,self.ref,'fixture'))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state,payload,receipt FROM invocation_outbox').fetchone(),
                             ('cancelled',None,None))
        self.provider.send.assert_not_called()

    def test_queued(self):
        self.queued_finish(False)

    def test_processing(self):
        self.queued_finish(True)

    def test_real_outbox_consumer_loses_claim_before_scoped_finish(self):
        from check_first_invocation import FirstInvocation
        from invocation_outbox import process_one
        # Reuse the actual hosted route fixture. Interleave removal between the
        # queue consumer's claim and its re-entry through invocation_finish.
        fixture = FirstInvocation()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.stamp = self.stamp
        fixture.seconds = int(self.base.timestamp())
        fixture.bind(True)
        event = fixture.admit('reaction', 'first', deliver=False)
        start = fixture.start(event)
        finish = {k: start[k] for k in ('chat_jid','message_id','executor_token','epoch',
                                        'checkpoint_revision','checkpoint')}
        call = fixture.catalog.call_tool
        queued = call('person_a__invocation_finish',dict(finish,queued=True,text='Done'))['structuredContent']
        self.assertEqual(queued['state'],'queued')
        consumer = InvocationSourceSocket(self.sock, fixture.accounts, fixture.ref, fixture.generation)
        self.sock.recv.return_value = f'CANCEL1 {self.removed} first {fixture.chat}'.encode()
        phases = []

        def interrupt(name, args):
            with closing(fixture.accounts.connect()) as db:
                phases.append(db.execute("""SELECT j.state,d.state,d.final_hash,a.state,a.evidence
                    FROM invocation_outbox j JOIN invocation_delivery d USING(action)
                    JOIN automation_actions a ON a.action=d.action AND a.key=d.automation""").fetchone())
            consumer.recv(256)
            return call(name,args)

        with patch.object(fixture.catalog, 'call_tool', side_effect=interrupt):
            self.assertTrue(process_one(fixture.accounts,fixture.catalog,fixture.ref,'fixture'))
        self.assertEqual(phases,[('processing','preparing',None,'reserved','{}')])
        status = call('person_a__invocation_finish_status',dict(job_id=queued['job_id'],
            executor_token=start['executor_token']))['structuredContent']
        self.assertEqual((status['job_id'],status['state'],status['receipt']), (queued['job_id'],'cancelled',None))
        self.assertEqual(status['reason_code'],'cancelled_by_user')
        self.assertIs(status['stop'],True)
        self.assertIs(status['automatic_retry'],False)
        self.assertEqual([r[1] for r in fixture.reactions],['👀','🤔'])
        self.assertFalse(process_one(fixture.accounts,fixture.catalog,fixture.ref,'fixture'))

    def test_after_final_claim_does_not_cancel_or_replay(self):
        action = self.publish()
        epoch = self.start()['epoch']
        with patch('invocation_session.mark_reply_ready', side_effect=lambda *_, **kwargs: self.remove()):
            self.provider.send.return_value = 'receipt'
            self.assertEqual(self.finish(epoch)['receipt'],'receipt')
        self.remove()
        with closing(self.accounts.connect()) as db:
            self.assertFalse(was_emptied(db,action))
            self.assertEqual(db.execute('SELECT state,receipt FROM invocation_delivery').fetchone(),('confirmed','receipt'))
        self.provider.send.assert_called_once()

    def test_wrong_target_order_identity_and_member_do_nothing(self):
        self.publish()
        for stamp in [self.stamp,self.time(-1),self.time(900),'bogus']:
            self.emit(f'CANCEL1 {stamp} first {self.chat}')
        for target in ['first 222@g.us','other '+self.chat,'first '+self.chat+' 15@lid']:
            self.emit(f'CANCEL1 {self.removed} {target}')
        self.receiver.generation = 'other'
        self.remove()
        self.receiver.generation = 'gen'
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO participant_sources VALUES(?,?,?,?,?,?,?)",
                       (self.ref,'gen',self.chat,'first','new',self.stamp,'fake'))
        self.remove()
        self.assertEqual(next_wake(self.accounts,self.key,self.ref,'gen')[0],self.chat)

    def test_ambiguous_active_target(self):
        self.publish()
        self.publish('reaction',stamp=self.time(1))
        self.remove()
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM invocation_queue').fetchone(),(2,))

    def test_delayed_removal_cannot_cancel_new_reaction(self):
        self.publish('reaction')
        self.remove()
        new = self.publish('reaction',stamp=self.time(6))
        self.remove()
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT action FROM invocation_queue').fetchall(),[(new,)])

    def test_same_second_exact_order(self):
        self.publish('reaction',stamp=self.stamp[:-1]+'.123456788Z')
        self.removed = self.stamp[:-1]+'.123456789Z'
        self.remove()
        self.assertIsNone(next_wake(self.accounts,self.key,self.ref,'gen'))

    def grant(self, actor='22@lid', revision=0):
        grant = self.accounts.approve_member(self.ref,'gen',self.chat,actor,'Group','Fixture',
                                             'Public schedule',revision,['Answer briefly'])
        with closing(self.accounts.connect()) as db, db:
            db.execute('UPDATE invocation_participants SET created_at=unixepoch()-60 WHERE id=?',(grant,))
        return grant

    def member_states(self):
        with closing(self.accounts.connect()) as db:
            return db.execute('SELECT participant,message,state FROM member_invocations ORDER BY rowid').fetchall()

    def test_member_only_own_active_target_including_name(self):
        self.grant()
        self.grant('23@lid',1)
        self.publish('reaction')
        owner_refs = self.receiver.pending_refs.copy()
        for mid, kind in [('first','reaction'),('second','new'),('third','edit')]:
            self.emit(f'SOURCE2 {kind} {self.stamp} {mid} {self.chat} 22@lid')
            self.emit(f'SOURCE2 reaction {self.stamp} {mid} {self.chat} 23@lid')
            self.emit(f'CANCEL2 {self.removed} {mid} {self.chat} 22@lid')
            self.emit(f'CANCEL2 {self.removed} {mid} {self.chat} 22@lid')
            self.emit(f'SOURCE2 {kind} {self.stamp} {mid} {self.chat} 22@lid')
            self.assertEqual(self.member_states()[-2:], [('22@lid',mid,'cancelled'),('23@lid',mid,'pending')])
        self.assertEqual(self.receiver.pending_refs,owner_refs)
        self.assertEqual(next_wake(self.accounts,self.key,self.ref,'gen')[0],self.chat)

    def test_member_requires_current_grant_and_exact_event_order(self):
        grant = self.grant()
        self.emit(f'SOURCE2 reaction {self.stamp} first {self.chat} 22@lid')
        cancel = f'CANCEL2 {self.removed} first {self.chat} 22@lid'
        for invalid in [cancel.replace('22@lid','23@lid'),cancel.replace(self.chat,'101@g.us'),
                        cancel.replace('first','other'),cancel.replace(self.removed,self.stamp),
                        cancel.replace(' 22@lid',''),cancel.replace('CANCEL2','CANCEL1')]:
            self.emit(invalid)
        self.receiver.generation = 'wrong'
        self.emit(cancel)
        self.receiver.generation = 'gen'
        self.assertEqual(self.member_states()[0][2],'pending')
        self.accounts.save_member_rules(self.ref,grant,1,['Revised'])
        self.emit(cancel)
        self.assertEqual(self.member_states()[0][2],'pending')
        self.accounts.revoke_participant(grant)
        self.emit(cancel)
        self.assertEqual(self.member_states()[0][2],'pending')

    def test_member_no_ambiguity_no_dispatch_cancellation(self):
        self.grant()
        for stage in ('sent','dispatching','ambiguous'):
            self.emit(f'SOURCE2 reaction {self.stamp} {stage} {self.chat} 22@lid')
        self.emit(f'SOURCE2 reaction {self.time(1)} ambiguous {self.chat} 22@lid')
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE member_invocations SET state=message WHERE message IN ('sent','dispatching')")
        before = self.member_states()
        for stage in ('sent','dispatching','ambiguous'):
            self.emit(f'CANCEL2 {self.removed} {stage} {self.chat} 22@lid')
        self.assertEqual(self.member_states(),before)

    def test_member_prepared_proof_invalid_before_final_dispatch(self):
        from member_responder import MemberResponder
        from member_wakes import next_wake as member_wake
        self.grant()
        self.emit(f'SOURCE2 reaction {self.stamp} first {self.chat} 22@lid')
        routes = {'dot':('fixture','')}
        _, event = member_wake(self.accounts,routes)
        member = MemberResponder(self.accounts,'dot',source_reader=Mock(return_value='Question'))
        with patch.object(member,'verify_chat_read',return_value=None):
            token = member._read_rules(event)['policy_token']
        self.emit(f'CANCEL2 {self.removed} first {self.chat} 22@lid')
        self.assertEqual(self.member_states()[0][2],'cancelled')
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM member_policy_reads').fetchone(), (0,))
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            member.finish(dict(event_ref=event,policy_token=token,decision='decline'))
        self.assertIsNone(member_wake(self.accounts,routes))


if __name__ == '__main__':
    unittest.main()
