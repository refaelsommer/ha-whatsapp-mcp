"""Two account workers receive before either reply; reopen the same durable registry."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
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
                verify=lambda: dict(verified=True,later_message=False)
                start=session.start(*target,('new',stamp),token,0,'en',False,True,verify)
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
