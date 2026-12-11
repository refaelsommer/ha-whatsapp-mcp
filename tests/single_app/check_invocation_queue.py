"""Two account workers receive before either reply; reopen the same durable registry."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from invocation_provider import InvocationProvider
from invocation_queue import next_wake, cancel_expired_preparations
from invocation_session import InvocationSession
from worker_signals import InvocationSourceSocket


class ConcurrentRequests(unittest.TestCase):
    def test_duplicate_new_and_terminal_rejection_preserve_next_edit(self):
        from invocation_queue import retire_unreserved_ref
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            account = accounts.add('A', 'genA')
            AutomationLibrary(accounts, [account])
            chat = '100@g.us'
            sock = Mock()
            receiver = InvocationSourceSocket(sock, accounts, account, 'genA', queue_routes={chat:'responder'})
            def publish(kind, age):
                stamp = (datetime.now(timezone.utc)-timedelta(seconds=age)).strftime('%Y-%m-%dT%H:%M:%SZ')
                sock.recv.return_value = f'SOURCE1 {kind} {stamp} msg {chat}'.encode()
                receiver.recv(256)
            publish('new', 5)
            first = next_wake(accounts, 'responder', account, 'genA')[1]
            publish('new', 2)
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT event_ref FROM invocation_queue').fetchall(), [(first,)])
            retire_unreserved_ref(accounts, account, 'genA', first)
            self.assertIsNone(next_wake(accounts, 'responder', account, 'genA'))
            publish('edit', 1)
            retire_unreserved_ref(accounts, account, 'genA', first)
            self.assertNotEqual(next_wake(accounts, 'responder', account, 'genA')[1], first)

    def test_confirmed_resend_reuses_exact_pending_trigger_once(self):
        from invocation_queue import enqueue, queue_cards, resend_target, resend_trigger
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Example','g')
            AutomationLibrary(accounts,[ref])
            with closing(accounts.connect()) as db, db:
                for key in ('first','second'):
                    enqueue(db,'handler',ref,'g','chat',key,key+'-ref',2**31)
                anchor, = db.execute('SELECT max(seq) FROM invocation_queue').fetchone()
            self.assertEqual(next_wake(accounts,'handler',ref,'g'),('chat','first-ref'))
            self.assertIsNone(next_wake(accounts,'handler',ref,'g'))
            target = resend_target(accounts,anchor)
            self.assertEqual(queue_cards(accounts)[0].resend, target)
            self.assertTrue(resend_trigger(accounts,*target))
            self.assertEqual(next_wake(accounts,'handler',ref,'g'),('chat','first-ref'))
            self.assertFalse(resend_trigger(accounts,*target))
            self.assertIsNone(next_wake(accounts,'handler',ref,'g'))
            target = resend_target(accounts,anchor)
            with closing(accounts.connect()) as db, db:
                db.execute("INSERT INTO automation_actions VALUES('handler','first','uncertain','{}')")
            self.assertFalse(resend_trigger(accounts,*target))
            self.assertIsNone(resend_target(accounts,anchor))
            self.assertIsNone(queue_cards(accounts)[0].resend)
            with closing(accounts.connect()) as db, db:
                db.execute("UPDATE automation_actions SET state='complete' WHERE action='first'")
                db.execute("UPDATE invocation_queue SET deadline=0 WHERE action='second'")
            self.assertIsNone(resend_target(accounts,anchor))
            self.assertFalse(resend_trigger(accounts,*target))

    def test_empty_queue_only_discards_displayed_waiting_entries(self):
        from invocation_queue import active_queues, empty_queue, enqueue, was_emptied
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            account = accounts.add('Alice','generation')
            AutomationLibrary(accounts,[account])
            with closing(accounts.connect()) as db, db:
                deadline, = db.execute('SELECT unixepoch()+300').fetchone()
                for chat, action in [('one','started'),('one','waiting'),('two','other')]:
                    enqueue(db,'handler',account,'generation',chat,action,'ref-'+action,deadline)
                db.execute("INSERT INTO automation_actions VALUES('handler','started','reserved','{}')")
            queues = active_queues(accounts)
            self.assertEqual(queues[0][1:5], ('Alice','one',1,2))
            with closing(accounts.connect()) as db, db:
                enqueue(db,'handler',account,'generation','one','later','ref-later',deadline)
            empty_queue(accounts, queues[0][-1])
            empty_queue(accounts, queues[0][-1])
            with closing(accounts.connect()) as db, db:
                enqueue(db,'handler',account,'generation','one','waiting','ref-waiting',deadline)
                self.assertTrue(was_emptied(db,'waiting'))
                self.assertEqual({r[0] for r in db.execute('SELECT action FROM invocation_queue')},
                                 {'started','other','later'})

    def test_reset_fences_only_the_displayed_chat_snapshot(self):
        from invocation_queue import active_queues, enqueue, reset_queue, was_emptied
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('Alice','gen')
            library = AutomationLibrary(accounts,[ref])
            InvocationSession(library,Mock())
            with closing(accounts.connect()) as db, db:
                deadline, = db.execute('SELECT unixepoch()+300').fetchone()
                for chat,action in [('one','waiting'),('one','busy'),('two','other')]:
                    enqueue(db,'handler',ref,'gen',chat,action,'ref-'+action,deadline)
                db.execute("INSERT INTO automation_actions VALUES('handler','busy','reserved','{}')")
                db.execute("INSERT INTO automation_runtime(key,epoch,expires) VALUES('handler',13,9999999999)")
                db.execute("INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES('busy','handler',13,'finishing')")
            through = active_queues(accounts)[0][-1]
            with closing(accounts.connect()) as db, db:
                enqueue(db,'handler',ref,'gen','one','later','new-ref',deadline)
            terminal = Mock(side_effect=OSError('marker unavailable'))
            with self.assertRaisesRegex(ValueError,'in progress'):
                reset_queue(accounts,through,set(),terminal)
            with closing(accounts.connect()) as db:
                self.assertFalse(was_emptied(db,'waiting'))
            terminal.assert_not_called()
            reset_queue(accounts,through,{('busy',13)},terminal)
            reset_queue(accounts,through,set(),terminal)
            terminal.assert_called_once_with(ref,'gen','one','ref-busy','❌')
            with closing(accounts.connect()) as db:
                self.assertEqual(set(db.execute('SELECT action FROM invocation_queue')),{('other',),('later',)})
                self.assertTrue(was_emptied(db,'busy'))
                self.assertEqual(db.execute('SELECT state FROM automation_actions').fetchone(),('complete',))
                self.assertEqual(db.execute('SELECT expires FROM automation_runtime').fetchone(),(0,))

    def test_reset_preserves_child_evidence_and_wakes_next_source(self):
        from invocation_queue import enqueue, lane_key, reset_queue
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('A', 'gen')
            library = AutomationLibrary(accounts, [ref])
            InvocationSession(library, Mock())
            lane = lane_key('handler', ref, 'gen', 'chat')
            child = 'sub.' + 'a' * 64
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)', (lane, 'handler', ref, 'gen', 'chat'))
                db.execute('INSERT INTO automation_runtime(key,epoch,expires) VALUES(?,2,unixepoch()+60)', (lane,))
                db.execute("INSERT INTO automation_actions VALUES(?,'old','reserved','{}')", (lane,))
                db.execute("INSERT INTO automation_actions VALUES(?,?,'reserved',?)", (lane, child, '{"job":"fixture"}'))
                db.execute("INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES('old',?,2,'preparing')", (lane,))
                enqueue(db, 'handler', ref, 'gen', 'chat', 'old', 'old-ref', 2**31)
                anchor, = db.execute('SELECT seq FROM invocation_queue').fetchone()
                enqueue(db, 'handler', ref, 'gen', 'chat', 'new', 'new-ref', 2**31)
            reset_queue(accounts, anchor, set())
            self.assertEqual(next_wake(accounts, 'handler', ref, 'gen'), ('chat', 'new-ref'))
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT state,evidence FROM automation_actions WHERE key=? AND action=?',
                                            (lane, child)).fetchone(), ('uncertain', '{"job":"fixture"}'))

    def test_reset_of_an_earlier_epoch_preserves_newer_lane_reservation(self):
        from invocation_queue import enqueue, lane_key, reset_queue
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('A', 'gen')
            library = AutomationLibrary(accounts, [ref])
            InvocationSession(library, Mock())
            lane = lane_key('handler', ref, 'gen', 'chat')
            child = 'sub.' + 'b' * 64
            with closing(accounts.connect()) as db, db:
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)', (lane, 'handler', ref, 'gen', 'chat'))
                db.execute("INSERT INTO automation_runtime(key,epoch,owner,expires) VALUES(?,3,'new',2147483648)", (lane,))
                db.execute("INSERT INTO automation_actions VALUES(?,'old','uncertain','{}')", (lane,))
                db.execute("INSERT INTO automation_actions VALUES(?,?,'reserved','{}')", (lane, child))
                db.execute("INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES('old',?,2,'interrupted')", (lane,))
                enqueue(db, 'handler', ref, 'gen', 'chat', 'old', 'old-ref', 2**31)
                seq, = db.execute('SELECT seq FROM invocation_queue').fetchone()
            reset_queue(accounts, seq, set())
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT epoch,owner,expires FROM automation_runtime WHERE key=?',
                                            (lane,)).fetchone(), (3, 'new', 2**31))
                self.assertEqual(db.execute('SELECT state FROM automation_actions WHERE key=? AND action=?',
                                            (lane, child)).fetchone(), ('reserved',))

    def test_expired_reserved_global_head_stays_visible_for_reset(self):
        from invocation_queue import active_queues, enqueue, reset_queue
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('A', 'gen')
            library = AutomationLibrary(accounts, [ref])
            InvocationSession(library, Mock())
            with closing(accounts.connect()) as db, db:
                enqueue(db, 'handler', ref, 'gen', 'one', 'old', 'old-ref', 1)
                enqueue(db, 'handler', ref, 'gen', 'two', 'new', 'new-ref', 2**31)
                db.execute("INSERT INTO automation_actions VALUES('handler','old','uncertain','{}')")
                db.execute("INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES('old','handler',2,'interrupted')")
            self.assertIsNone(next_wake(accounts, 'handler', ref, 'gen'))
            queues = active_queues(accounts)
            self.assertEqual([row[2] for row in queues], ['one', 'two'])
            reset_queue(accounts, queues[0][-1], set())
            self.assertEqual(next_wake(accounts, 'handler', ref, 'gen'), ('two', 'new-ref'))

    def test_other_automation_journal_cannot_claim_or_hide_a_queued_source(self):
        from invocation_queue import enqueue, queue_cards, resend_trigger, reset_queue
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('A', 'gen')
            library = AutomationLibrary(accounts, [ref])
            InvocationSession(library, Mock())
            with closing(accounts.connect()) as db, db:
                for action, state in [('first', 'complete'), ('second', 'reserved')]:
                    enqueue(db, 'handler', ref, 'gen', 'chat', action, action + '-ref', 2**31)
                    db.execute("INSERT INTO automation_actions VALUES('other',?,?,?)", (action, state, '{}'))
            card, = queue_cards(accounts)
            self.assertEqual((card.waiting, card.total), (2, 2))
            self.assertTrue(resend_trigger(accounts, *card.resend))
            reset_queue(accounts, card.through, set())
            self.assertEqual(queue_cards(accounts), [])
            with closing(accounts.connect()) as db:
                self.assertEqual(dict(db.execute("SELECT action,state FROM automation_actions WHERE key='other'")),
                                 {'first': 'complete', 'second': 'reserved'})

    def test_dot_handoff_isolates_outstanding_grok_chat(self):
        from invocation_queue import enqueue, lane_key
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            account = accounts.add('A', 'genA')
            AutomationLibrary(accounts, [account])
            lane = lane_key('responder', account, 'genA', 'old-chat')
            with closing(accounts.connect()) as db, db:
                now, = db.execute('SELECT unixepoch()').fetchone()
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',
                           (lane, 'responder', account, 'genA', 'old-chat'))
                db.execute("INSERT INTO automation_actions VALUES(?,'old','uncertain','{}')", (lane,))
                enqueue(db, 'responder', account, 'genA', 'new-chat', 'new', 'event', now + 120)
                enqueue(db, 'responder', account, 'genA', 'old-chat', 'later', 'held', now + 120)
            self.assertEqual(next_wake(accounts, 'responder', account, 'genA'), ('new-chat', 'event'))
            self.assertIsNone(next_wake(accounts, 'responder', account, 'genA'))
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT state FROM automation_actions WHERE key=?', (lane,)).fetchone(), ('uncertain',))

    def test_chat_heads_are_account_qualified_and_preserve_local_fifo(self):
        from invocation_queue import enqueue, chat_heads, lane_key
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            a, b = accounts.add('A','genA'), accounts.add('B','genB')
            AutomationLibrary(accounts,[a,b])
            with closing(accounts.connect()) as db, db:
                events = [(a,'shared','a1'),(a,'shared','a2'),(b,'shared','b1'),(a,'other','a3')]
                for account, chat, action in events:
                    enqueue(db,'responder',account,accounts.generation(account),chat,action,'ref'+action,200)
                heads = lambda: [r[3] for r in chat_heads(db,'responder',100)]
                self.assertEqual(heads(),['a1','b1','a3'])
                lane = lane_key('responder',a,accounts.generation(a),'shared')
                db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',(lane,'responder',a,accounts.generation(a),'shared'))
                db.execute("INSERT INTO automation_actions VALUES(?,'a1','reserved','{}')",(lane,))
                self.assertEqual(heads(),['b1','a3'])
                db.execute("UPDATE automation_actions SET state='complete' WHERE action='a1'")
                self.assertEqual(heads(),['a2','b1','a3'])
                db.execute("INSERT INTO automation_actions VALUES(?,'sub.file','reserved','{}')",(lane,))
                self.assertEqual(heads(),['b1','a3'])
                db.execute("UPDATE automation_actions SET state='complete' WHERE key=? AND action='sub.file'",(lane,))
                self.assertEqual(heads(),['a2','b1','a3'])

    def test_overlapping_finishes_and_recovery(self):
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            a,b = accounts.add('A','genA'),accounts.add('B','genB')
            lib = AutomationLibrary(accounts,[a,b])
            key = 'responder'
            lib.call('automation_save',dict(key=key,revision=0,definition=dict(schema_version=1,
                name='Replies',instructions='Reply once',accounts=[a,b],triggers=[],dependencies=[],
                routes=[],extensions={},intended_enabled=True)))
            events=[(a,'100@g.us','first'),(a,'100@g.us','second'),(b,'100@g.us','third'),(a,'200@g.us','fourth')]
            sends=[]
            def provider(ref):
                p=Mock()
                p.endpoint.ref=ref
                def send(chat,text,quote):
                    sends.append((ref,chat,quote))
                    return 'receipt-'+text
                p.send.side_effect=send
                return p
            sessions={ref:InvocationSession(lib,provider(ref)) for ref in (a,b)}
            with closing(accounts.connect()) as db, db:
                db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','','')")
            stamp=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            for i,(ref,chat,source) in enumerate(events):
                sock=Mock()
                receiver=InvocationSourceSocket(sock,accounts,ref,accounts.generation(ref),queue_routes={chat:key})
                kind='edit' if i==1 else 'new'
                sock.recv.return_value=f'SOURCE1 {kind} {stamp} {source} {chat}'.encode()
                receiver.recv(256)
                receiver.recv(256)
            self.assertEqual(next_wake(accounts,key,a,accounts.generation(a))[0],'100@g.us')
            self.assertEqual(next_wake(accounts,key,a,accounts.generation(a))[0],'200@g.us')
            self.assertEqual(next_wake(accounts,key,b,accounts.generation(b))[0],'100@g.us')
            self.assertIsNone(next_wake(accounts,key,a,accounts.generation(a)))
            verify=lambda:dict(verified=True,later_message=False)
            def target(i):
                ref,chat,source=events[i]
                return key,accounts.generation(ref),chat,source
            def start(i):
                return sessions[events[i][0]].start(*target(i),('edit' if i==1 else 'new',stamp),str(i)*32,0,'en',False,False,verify)
            starts={}
            for i in (0,2,3):
                if i == 2:
                    with closing(accounts.connect()) as db, db:
                        db.execute("UPDATE responder SET mode='dot' WHERE id=1")
                starts[i]=start(i)
            with self.assertRaises(ValueError):
                start(1)
            import json
            def journal(action, operation):
                result = lib.call('automation_action', dict(key=key,executor_token='0'*32,epoch=starts[0]['epoch'],
                    action_key=action,operation=operation,evidence={'outcome':'fixture'}))
                return json.loads(result['content'][0]['text'])
            self.assertTrue(journal('photo','reserve')['may_execute'])
            self.assertFalse(journal('photo','reserve')['may_execute'])
            with self.assertRaises(ValueError):
                journal('second','reserve')
            journal('photo','complete')
            self.assertEqual(journal('photo','reserve')['state'],'complete')
            journal('file','reserve')
            journal('file','uncertain')
            def finish(i,token):
                return sessions[events[i][0]].finish(*target(i),token,starts[i]['epoch'],'🤖 '+events[i][2],
                    starts[i]['checkpoint_revision'],dict(answered=events[i][2]),lambda:dict(verified=True,later_message=i==0))
            with self.assertRaises(ValueError):
                finish(2,'0'*32)
            for i in (3,2,0,1):
                if i==1:
                    self.assertIsNotNone(next_wake(accounts,key,a,accounts.generation(a)))
                    starts[i]=start(i)
                    with self.assertRaisesRegex(ValueError,"outstanding"):
                        lib.call("automation_action",dict(key=key,executor_token="1"*32,epoch=starts[i]["epoch"],operation="reserve",action_key="retry-file",evidence={}))
                    self.assertEqual(starts[i]['checkpoint'],dict(answered='first'))
                for _ in range(2):
                    self.assertEqual(finish(i,str(i)*32)['receipt'],'receipt-🤖 '+events[i][2])
                lib.call('automation_lease',dict(key=key,operation='release',epoch=starts[i]['epoch'],executor_token=str(i)*32))
            self.assertEqual(sends,[(events[i][0],events[i][1],events[i][2] if i==0 or events[i][0]==b else None) for i in (3,2,0,1)])

    def test_expired_preparation_recovery_excludes_inflight_and_current(self):
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            library = AutomationLibrary(accounts, [])
            InvocationSession(library, Mock())
            with closing(accounts.connect()) as db, db:
                for key, state, expiry in [('expired','preparing',0), ('live','preparing',4102444800),
                                           ('uncertain','finishing',0), ('confirmed','confirmed',0)]:
                    db.execute('INSERT INTO automation_runtime(key,epoch,expires) VALUES(?,1,?)',(key,expiry))
                    db.execute("INSERT INTO automation_actions VALUES(?,?,'reserved','{}')",(key,key))
                    db.execute('INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES(?,?,1,?)',
                               (key,key,state))
                    cancel_expired_preparations(db,key)
                states = dict(db.execute('SELECT key,state FROM automation_actions'))
                self.assertEqual(states,dict(expired='complete',live='reserved',uncertain='reserved',confirmed='reserved'))

    def test_expired_media_child_allows_next_fresh_wake_without_replaying_child(self):
        from invocation_queue import enqueue, lane_key
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            ref = accounts.add('A','gen')
            lib = AutomationLibrary(accounts,[ref])
            InvocationSession(lib,Mock())
            lane = lane_key('responder',ref,'gen','one')
            child = 'sub.'+'a'*64
            with closing(accounts.connect()) as db, db:
                deadline, = db.execute('SELECT unixepoch()+600').fetchone()
                db.execute("INSERT INTO invocation_lanes VALUES(?,?,?,?,?)",(lane,'responder',ref,'gen','one'))
                db.execute("INSERT INTO automation_runtime(key,epoch,expires) VALUES(?,2,0)",(lane,))
                db.execute("INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES('old',?,2,'preparing')",(lane,))
                for action in ('old',child):
                    db.execute("INSERT INTO automation_actions VALUES(?,?,'reserved','{}')",(lane,action))
                for action in ('old','next'):
                    enqueue(db,'responder',ref,'gen','one',action,action,deadline)
            self.assertEqual(next_wake(accounts,'responder',ref,'gen'),('one','next'))
            with closing(accounts.connect()) as db:
                self.assertEqual(dict(db.execute('SELECT action,state FROM automation_actions')),
                                 {'old':'complete',child:'uncertain'})
            self.assertIsNone(next_wake(accounts,'responder',ref,'gen'))

    def test_two_accounts_restart_and_duplicate_wakes(self):
        with TemporaryDirectory() as root:
            accounts = Accounts(root)
            refs = [accounts.add('One','gen1'),accounts.add('Two','gen2')]
            library = AutomationLibrary(accounts,refs)
            key = 'responder'
            library.call('automation_save',dict(key=key,revision=0,definition=dict(schema_version=1,
                name='Replies',instructions='Reply once',accounts=refs,triggers=[],dependencies=[],
                routes=[],extensions={},intended_enabled=True)))
            gate = Barrier(2)
            stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            chats = ['100@g.us','200@g.us']
            def record(i):
                ref,chat = refs[i],chats[i]
                sock = Mock()
                receiver = InvocationSourceSocket(sock,accounts,ref,accounts.generation(ref),
                                                  queue_routes={chat:key})
                sock.recv.return_value = f'SOURCE1 new {stamp} msg{i} {chat}'.encode()
                gate.wait()
                receiver.recv(256)
                receiver.recv(256)
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(record,range(2)))
            accounts = Accounts(root)
            library = AutomationLibrary(accounts,refs)
            with closing(accounts.connect()) as db:
                rows = list(db.execute('SELECT account,generation,chat,event_ref FROM invocation_queue ORDER BY seq'))
            self.assertEqual(len(rows),2)
            sent = []
            def process_send(name,args):
                if name=='check_text_send':
                    return dict(structuredContent=dict(jid=args['canonical_jid'],reply_chat_jid=args['canonical_jid'],
                        reply_id=args['reply_to'],allow_send=True,recipient_allowed=True))
                if name=='send_message':
                    sent.append((endpoint.ref,args['recipient'],args['reply_to']))
                    return dict(structuredContent=dict(chat_jid=args['recipient'],from_me=True,id='receipt'+str(len(sent))))
                return dict(structuredContent={})
            for n,(ref,generation,chat,event_ref) in enumerate(rows):
                i=refs.index(ref)
                token='t'*32+str(i)
                if n==0:
                    other=rows[1]
                    self.assertIsNone(next_wake(accounts,key,*other[:2]))
                    with self.assertRaisesRegex(ValueError,'Earlier invocation queued'):
                        library.reserve_verified_invocation(key,*other[:3],'msg'+str(refs.index(other[0])),token,0)
                self.assertEqual(next_wake(accounts,key,ref,generation),(chat,event_ref))
                self.assertIsNone(next_wake(accounts,key,ref,generation))
                endpoint=Mock(ref=ref,allowed_tools={'typing','send_message'},call_tool=process_send)
                session=InvocationSession(library,InvocationProvider(endpoint))
                source='msg'+str(i)
                target=(key,generation,chat,source)
                verify=lambda: dict(verified=True,later_message=True)
                start=session.start(*target,('new',stamp),token,0,'en',False,True,verify)
                child=dict(key=key,epoch=start['epoch'],executor_token=token,
                           action_key='upload.zip',evidence={'kind':'document'})
                from json import loads
                def child_action(operation):
                    reply=library.call('automation_action',dict(child,operation=operation))
                    return loads(reply['content'][0]['text'])
                self.assertTrue(child_action('reserve')['may_execute'])
                self.assertFalse(child_action('reserve')['may_execute'])
                self.assertEqual(child_action('complete')['state'],'complete')
                for _ in range(2):
                    result=session.finish(*target,token,start['epoch'],'🤖 Hello',n,{'i':n},verify)
                    self.assertEqual(result['receipt'],'receipt'+str(n+1))
                if n==0:
                    self.assertIsNone(next_wake(accounts,key,*rows[1][:2]))
                library.call('automation_lease',dict(key=key,operation='release',epoch=start['epoch'],executor_token=token))
            self.assertCountEqual(sent,[(refs[i],chats[i],'msg'+str(i)) for i in range(2)])
            self.assertIsNone(next_wake(accounts,key,*rows[1][:2]))

if __name__=='__main__':
    unittest.main()
