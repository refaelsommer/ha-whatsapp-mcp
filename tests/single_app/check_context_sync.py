"""Synthetic local handoffs. No provider or WhatsApp connections."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import sqlite3
import sys
import unittest
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from translation import translate
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'clients'))
from accounts import Accounts
from automation_library import AutomationLibrary
from cloud_catalog import CloudCatalog
from cloud_listener import CloudServer
from context_sync import Sync
from context_repository import current, cancel
from grok_runtime import GrokRuntime
from responder import save, settings, revoke


def fixture(path):
    with closing(sqlite3.connect(':memory:')) as src, closing(sqlite3.connect(path)) as dst:
        src.executescript((Path(__file__).resolve().parents[2] / 'clients' / 'context_v4.sql').read_text())
        src.executescript("""
            INSERT INTO schema_meta VALUES ('schema_version','4');
            INSERT INTO schema_meta VALUES ('source_bot','grok');
            INSERT INTO chats(account,chat_id,created_at_utc,updated_at_utc)
                VALUES ('person-a','123@s.whatsapp.net','2026-12-13','2026-12-13');
            INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,
                              local_time,caller_kind,text,status,updated_at_utc,source_bot)
                VALUES ('person-a','123@s.whatsapp.net','event','msg','2026-12-13',1,'2026-12-13',
                        '02:00','owner','בדיקה Test','ok','2026-12-13','grok');
        """)
        src.backup(dst)
    return path.read_bytes()


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Example','example-generation')
        self.dot = CloudCatalog([],self.accounts,[self.ref])
        self.dot.library = AutomationLibrary(self.accounts,[self.ref])
        self.grok = GrokRuntime(self.dot)
        self.sync = self.dot.context_sync = self.accounts.context_sync = Sync(self.accounts)
        self.db = self.accounts.connect()
        self.addCleanup(self.db.close)
        with self.db:
            self.db.execute("INSERT INTO responder(id,mode,url,secret,accepted_id) VALUES(1,'grok','url','secret','accepted')")
            self.db.execute("INSERT INTO automation_assignments VALUES('example','dot')")
        self.data = fixture(Path(tmp.name)/'synthetic.db')
        self.server = CloudServer(0,'a'*32,self.dot)
        Thread(target=self.server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.begin()

    def acknowledge_activation(self):
        import json
        mode = settings(self.accounts)[0]
        bot = self.dot if mode=='dot' else self.grok
        snapshot = self.result_snapshot(bot)
        pending = snapshot['pending_context_activation']
        self.assertEqual(pending['switch_id'],self.sid)
        self.assertEqual(pending['target'],mode)
        reply = bot.call_tool('automation_assignment_ack',dict(revision=snapshot['revision'],switch_id=self.sid))
        self.assertTrue(json.loads(reply['content'][0]['text'])['acknowledged'])

    def begin(self,target='dot'):
        save(self.accounts,target,'','')
        self.sid = current(self.db)['sid']
        self.proof = dict(switch_id=self.sid,bytes=len(self.data),sha256=sha256(self.data).hexdigest(),schema_version=4)

    def call(self,bot,operation,**args):
        if operation=='transfer':
            token = 'f'*64
            phase = current(self.db)['phase']
            challenge = sha256(f'{self.sid}:{phase}:{token}'.encode()).hexdigest()
            args = dict(switch_id=self.sid,challenge=challenge)
        value = bot.call_tool('context_db_'+operation,args or dict(switch_id=self.sid))['structuredContent']
        if operation=='transfer':
            self.assertNotIn('bearer',value)
            value['bearer']=token
        return value

    def request(self,ticket,data=None,status=200):
        with closing(HTTPConnection(*self.server.server_address,timeout=4)) as conn:
            conn.request(ticket['method'],ticket['path'],data,{'Authorization':'Bearer '+ticket['bearer']})
            reply = conn.getresponse()
            self.assertEqual(reply.status,status)
            body = reply.read()
        # The last GET byte can arrive before the handler commits its digest.
        # Observe that transaction before simulating the restore acknowledgment.
        if ticket['method']=='GET' and status==200:
            deadline = time.monotonic()+4
            while self.db.execute('SELECT transferred FROM context_switch').fetchone()==(-1,):
                self.assertLess(time.monotonic(),deadline,'transfer did not settle')
                time.sleep(.01)
        return body

    def upload(self,source=None):
        source = source or self.grok
        ticket = self.call(source,'transfer')
        self.request(ticket,self.data)
        self.request(ticket,self.data,403)
        self.assertEqual(self.call(source,'backup_complete',**self.proof)['phase'],'restore')

    def service(self,managed=('dot',),**options):
        from context_service import ContextService, Reader
        from account_inventory import stamp
        service = ContextService(self.sync,dict(managed=managed,**options,scopes=[dict(
            account=self.ref,generation_stamp=stamp(self.ref,'example-generation'),chat='123@s.whatsapp.net',scope='owner-self')]),catalog=self.dot,
            resolve_self=lambda ref:'123@s.whatsapp.net')
        service.deployments = dict(dot='test-dot',grok='test-grok')
        self.readers = {bot:Reader(service,bot) for bot in ('dot','grok')}
        return service

    def ready(self,bot,controller=None):
        # The TLS fixture also exercises external (local-disk) responders.
        service = self.service()
        service.managed.clear()
        responder = self.readers[bot].call_tool
        proof = responder('context_db_preflight',dict(switch_id=self.sid))['structuredContent']
        if controller:
            controller.preflight(self.sid,proof['canary'],responder_call=responder)
            controller.activate(self.sid)
        else:
            responder('context_db_ready',proof)
        with self.assertRaises(ValueError):
            responder('context_db_ready',proof)
        self.sync.service=None

    def stage_dot(self):
        service = self.service()
        self.upload()
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'verify')
        self.assertEqual(settings(self.accounts)[0],'grok')
        return service

    def probe(self):
        return self.readers['dot'].call_tool('context_db_preflight',dict(switch_id=self.sid))['structuredContent']

    def test_managed_readiness(self):
        from unittest.mock import Mock
        service = self.stage_dot()
        proof = self.probe()
        with self.assertRaises(ValueError):
            self.dot.call_tool('context_db_ready',proof)
        with self.assertRaises(ValueError):
            self.readers['grok'].call_tool('context_db_ready',proof)
        for key,value in [('source_revision',52),('sha256','1'*64),('canary','2'*64)]:
            with self.assertRaises(ValueError):
                self.readers['dot'].call_tool('context_db_ready',dict(proof,**{key:value}))
        self.assertEqual(settings(self.accounts)[0],'grok')
        reader = self.readers['dot']
        reader.call_tool('context_db_ready',proof)
        self.assertEqual(settings(self.accounts)[0],'dot')
        chat='123@s.whatsapp.net'
        def record(event,text,receipt=None):
            service.record(self.ref,'example-generation',chat,'source',event*32,text,receipt)
        from account_inventory import stamp
        import json
        with self.db:
            self.db.execute('INSERT INTO assignment_accounts VALUES(?,?,?)',(
                self.ref,stamp(self.ref,'example-generation'),json.dumps(dict(invocation_names=['עוזר בדיקה']))))
        record('d','עוזר בדיקה המשפט שלי הוא ענן סגול')
        record('e','עוזר בדיקה א ב ג ד ה ו קוד 2026')
        record('a','purple cloud')
        record('a','confirmed','receipt')
        record('a','confirmed','receipt')
        record('b','previously withheld')
        record('c','what did I write?')
        record('f','later edit')
        path = service.path(self.db,'dot')
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE role='assistant'").fetchone(),(1,))
            with db:
                db.execute("UPDATE turns SET status='redacted',text=NULL WHERE event_ref=?",('b'*32,))
            self.assertEqual(db.execute("SELECT status,text FROM turns WHERE event_ref=?",('b'*32,)).fetchone(),('redacted',None))
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS invocation_event_refs(ref,account,generation,chat,message_id,kind,source_time,observed)")
            self.db.execute("INSERT INTO invocation_event_refs VALUES(?,?,?,?,?,'new','now',1)",('c'*32,self.ref,'example-generation',chat,'source'))
            self.db.execute("INSERT INTO invocation_event_refs VALUES(?,?,?,?,?,'edit','later',2)",('f'*32,self.ref,'example-generation',chat,'source'))
        endpoint = self.dot.endpoints[self.ref] = Mock()
        self.dot.local_generations[self.ref] = "example-generation"
        endpoint.call_tool.return_value = dict(structuredContent=dict(requesting_account=self.ref))
        fence = dict(chat_jid=chat,message_id='source',account_ref=self.ref,epoch=1,executor_token='a'*48)
        result = reader.call_tool('context_db_recall',fence)['structuredContent']
        self.assertTrue(result['has_hidden_turns'])
        self.assertEqual(result['answer_previous'],dict(role='user',state='redacted'))
        turns = result['turns']
        self.assertNotIn('later edit',[turn['text'] for turn in turns])
        self.assertIn('עוזר בדיקה א ב ג ד ה ו קוד 2026',[r['text'] for r in turns])
        self.assertEqual([r['text'] for r in turns][-4:],['עוזר בדיקה המשפט שלי הוא ענן סגול','עוזר בדיקה א ב ג ד ה ו קוד 2026','purple cloud','confirmed'])
        with self.assertRaises(ValueError):
            reader.call_tool('context_db_recall',dict(fence,chat_jid='other'))
        from invocation_identity import invocation_action_key
        from automation_state import digest
        identity = (self.ref,'example-generation',chat,'source')
        with self.db:
            self.db.execute('INSERT INTO invocation_edit_fences VALUES(?,?,?,?)',
                (invocation_action_key(*identity),digest(fence['executor_token']),2,
                 invocation_action_key(*identity,('edit','later'))))
        edit = reader.call_tool('context_db_recall',dict(fence,epoch=2))['structuredContent']
        self.assertEqual(edit['answer_previous']['text'],'what did I write?')
        self.assertNotIn('later edit',[turn['text'] for turn in edit['turns']])
        endpoint.call_tool.side_effect=ValueError('revoked')
        with self.assertRaises(ValueError):
            reader.call_tool('context_db_recall',fence)
        self.acknowledge_activation()
        self.begin('grok')
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'restore')
        self.assertEqual(current(self.db)['schema_version'],5)
        self.assertEqual(settings(self.accounts)[0],'dot')
        cancel(self.accounts,self.sid)
        self.sync.tick({})
        self.assertEqual(service.path(self.db,'dot'),path)
        self.assertTrue(path.exists())

    def test_linked_account_generations(self):
        from context_accounts import LinkedChats
        linked = LinkedChats(self.accounts)
        linked.register(self.ref,'example-generation','123@s.whatsapp.net')
        self.assertTrue(linked.permits(self.ref,'123@s.whatsapp.net','owner-self'))
        self.assertFalse(linked.permits(self.ref,'456@s.whatsapp.net','owner-self'))
        self.assertTrue(linked.permits(self.ref,'456@s.whatsapp.net','dm'))
        self.assertTrue(linked.permits(self.ref,'123-456@g.us','group'))
        self.assertFalse(linked.permits('person-b','123-456@g.us','group'))
        other = self.accounts.add('Other','paired')
        linked.register(other,'paired','789@s.whatsapp.net',self_only=True)
        self.assertTrue(linked.permits(other,'789@s.whatsapp.net','owner-self'))
        self.assertFalse(linked.permits(other,'123-456@g.us','group'))
        with self.assertRaises(ValueError):
            LinkedChats(self.accounts).register(self.ref,'example-generation','789@s.whatsapp.net')
        with self.assertRaises(ValueError):
            LinkedChats(self.accounts).register(self.ref,'wrong','123@s.whatsapp.net')

    def test_managed_dot_invalid_stage_keeps_source(self):
        service = self.stage_dot()
        service.dot_start_context = True
        (service.root/self.sid).write_bytes(b'invalid')
        self.sync.tick({})
        self.assertEqual(settings(self.accounts)[0],'grok')
        self.assertEqual(current(self.db)['phase'],'failed')
        self.assertNotIn('verification',self.call(self.dot,'status'))

    def test_managed_dot_cancel_during_check(self):
        service = self.stage_dot()
        service.dot_start_context = True
        with patch('context_service.read_rows',side_effect=lambda *a:cancel(self.accounts,self.sid)):
            self.sync.tick({})
        self.assertEqual(settings(self.accounts)[0],'grok')
        self.assertEqual(current(self.db)['phase'],'cancelled')

    def test_owner_start_after_restore_through_real_reservation(self):
        self._owner_restore(False)

    def test_selected_managed_owner_restore(self):
        self._owner_restore(True)

    def _managed_stage(self):
        from account_inventory import stamp
        from context_service import ContextService
        self.dot.local_generations[self.ref]='example-generation'
        entry = dict(account=self.ref,generation_stamp=stamp(self.ref,'example-generation'),self_only=False)
        config = dict(managed=['dot'],dot_start_context=True,managed_grok_return=True,managed_accounts=[entry])
        def create(**extra):
            return ContextService(self.sync,config|extra,catalog=self.dot,resolve_self=lambda ref:'123@s.whatsapp.net')
        for extra in (dict(grok_mcp_readback=True),dict(reader_tokens={}),dict(managed_grok_return=1)):
            with self.assertRaises(ValueError):
                create(**extra)
        service = create()
        self.upload()
        self.sync.tick({})
        self.sync.tick({})
        self.acknowledge_activation()
        self.begin('grok')
        self.sync.tick({})
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'verify')
        return service,create

    def _linked_migration(self):
        from account_inventory import stamp
        from context_service import ContextService
        previous,_ = self._managed_stage()
        self.sync.tick({})
        self.acknowledge_activation()
        paired = self.accounts.add('Enrolled','paired-generation')
        self.dot.local_generations[paired] = 'paired-generation'
        owners = {self.ref:'123@s.whatsapp.net',paired:'456@s.whatsapp.net'}
        self.dot.paired_phones = {paired:owners[paired]}
        entry = dict(account=self.ref,generation_stamp=stamp(self.ref,'example-generation'),self_only=False)
        config = dict(managed=['dot'],dot_start_context=True,managed_grok_return=True,
                      managed_accounts=[entry],auto_include_linked=True)
        def create(**extra):
            return ContextService(self.sync,config|extra,catalog=self.dot,resolve_self=owners.__getitem__)
        return previous,paired,owners,create

    def test_auto_linked_migration_and_restart(self):
        from context_service import read_rows
        previous,paired,owners,create = self._linked_migration()
        old,own = owners[self.ref],owners[paired]
        self.assertNotIn((paired,own),previous.scopes)
        previous.record(self.ref,'example-generation',old,'original','a'*32,'existing text')
        paths = {bot:previous.path(self.db,bot) for bot in ('dot','grok')}
        files = {bot:path.read_bytes() for bot,path in paths.items()}
        snapshot = self.result_snapshot(self.grok)
        slot = self.db.execute('SELECT * FROM context_slot').fetchone()
        service = create()
        self.assertNotEqual(service.policy,previous.policy)
        self.assertEqual(self.result_snapshot(self.grok),snapshot)
        self.assertEqual(self.db.execute('SELECT * FROM context_slot').fetchone(),slot)
        for bot,path in paths.items():
            self.assertEqual(service.path(self.db,bot),path)
            self.assertEqual(path.read_bytes(),files[bot])
        self.assertEqual(service.scopes[paired,own],'owner-self')
        self.assertEqual(service.scopes[self.ref,'123@g.us'],'group')
        for chat in (old,'123@g.us'):
            with self.assertRaises(ValueError):
                service.selected(self.db,'grok',paired,chat)
            service.record(paired,'paired-generation',chat,'wrong-chat','c'*32,'out of scope')
        service.record(paired,'other-generation',own,'stale','d'*32,'wrong generation')
        service.record(paired,'paired-generation',own,'request','b'*32,'new text')
        service.record(paired,'paired-generation',own,'request','b'*32,'new reply',receipt='receipt')
        # A later enrollment joins at runtime without another policy migration.
        later = self.accounts.add('Later','later-generation')
        owners[later] = '789@s.whatsapp.net'
        service.scopes.register(later,'later-generation',owners[later],self_only=True)
        self.dot.local_generations[later] = 'later-generation'
        self.dot.paired_phones[later] = owners[later]
        service.record(later,'later-generation',owners[later],'request','b'*32,'later text')
        self.sync = self.dot.context_sync = self.accounts.context_sync = Sync(self.accounts)
        restarted = create()
        self.assertEqual(restarted.policy,service.policy)
        self.assertEqual(restarted.selected(self.db,'grok',paired,own),paths['grok'])
        self.assertNotIn((later,own),restarted.scopes)
        restarted.record(paired,'paired-generation',own,'request','b'*32,'duplicate')
        restarted.validate(paths['grok'])
        with closing(sqlite3.connect(paths['grok'])) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM turns WHERE account=?',(paired,)).fetchone(),(2,))
            turns = read_rows(db,paired,own,None,full=True)['turns']
            self.assertEqual([(row['role'],row['text']) for row in turns],
                             [('user','new text'),('assistant','new reply')])
            original = read_rows(db,self.ref,old,None,full=True)['turns']
            self.assertEqual(original[-1]['text'],'existing text')
            later_rows = read_rows(db,later,owners[later],None,full=True)['turns']
            self.assertEqual([row['text'] for row in later_rows],['later text'])
        del self.dot.paired_phones[later]
        self.dot.invocation_providers = {later:object()}
        rebuilt = create()
        self.assertEqual(rebuilt.scopes[later,owners[later]],'owner-self')
        self.assertNotIn((later,'123@g.us'),rebuilt.scopes)
        owners[later] = old
        with self.assertRaises(ValueError):
            create()

    def test_auto_linked_paired_reader_grok(self):
        self._linked_reader('grok')

    def test_auto_linked_paired_reader_dot(self):
        self._linked_reader('dot')

    def _linked_reader(self,bot):
        import json
        from account_inventory import stamp
        from chat_permissions import initialize
        from cloud_catalog import AccountEndpoint
        from datetime import datetime, timezone
        from owner_phone_policy import route
        from scoped_invocation import bind
        from types import SimpleNamespace
        from unittest.mock import Mock
        from worker_signals import InvocationSourceSocket
        initialize(self.accounts)
        _,paired,owners,create = self._linked_migration()
        service = create()
        chat = owners[paired]
        generation = self.accounts.generation(paired)
        key = 'owner-phone-'+paired
        with self.db:
            self.db.execute('CREATE TABLE IF NOT EXISTS owner_auto_phones '
                            '(target TEXT PRIMARY KEY, generation TEXT, source TEXT, source_generation TEXT, jid TEXT)')
            self.db.execute('INSERT INTO owner_auto_phones VALUES(?,?,?,?,?)',
                            (paired,generation,self.ref,'example-generation',chat))
        self.dot.library.routes |= {paired}
        self.dot.library.call('automation_save',dict(key=key,revision=0,definition=dict(
            schema_version=1,name='Fixture',instructions='Test',accounts=[paired],
            triggers=[],dependencies=[],routes=[],extensions={},intended_enabled=True)))
        def worker(name,args):
            if name=='check_text_send':
                return dict(structuredContent=dict(jid=chat,reply_chat_jid=chat,reply_id=args['reply_to'],
                                                   allow_send=True,recipient_allowed=True))
            if name in ('message_context','typing'):
                return dict(structuredContent=dict(chat_jid=chat))
            raise AssertionError(name)
        endpoint = AccountEndpoint(paired,set(route(paired)['tools']),lambda:[],worker)
        profile = dict(cloud_write_preflight=True,invocation_source_events=True,send_recipients=[chat],
                       signal=dict(invocation_names='Example'),
                       invocation_routes={chat:dict(automation=key,editable=False,quote_required=True)})
        approvals = SimpleNamespace(accounts=self.accounts,root=self.accounts.root,
                                    pairing=SimpleNamespace(sources=set(),managed=self.dot.paired_phones))
        bound = bind(endpoint,profile,approvals,self.dot.library)
        self.dot.endpoints[paired] = bound
        for name in bound.allowed_tools:
            self.dot.routes[self.dot.name(paired,name)] = bound,name
        service.record(paired,generation,chat,'first','b'*32,'earlier request')
        service.record(paired,generation,chat,'first','b'*32,'earlier answer',receipt='receipt')
        if bot=='dot':
            self.begin('dot')
            for phase in ('restore','verify','complete'):
                self.sync.tick({})
                self.assertEqual(current(self.db)['phase'],phase)
            self.acknowledge_activation()
        active = self.grok if bot=='grok' else self.dot
        self.server.principals[self.server.authorization] = active
        sock = Mock()
        now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {now} source {chat}'.encode()
        receiver = InvocationSourceSocket(sock,self.accounts,paired,generation)
        receiver.recv(256)
        event = receiver.reference_for([('INVOKE:'+chat).encode()])
        request = dict(event_ref=event,epoch=0,language='en',account_ref=paired,generation_stamp=stamp(paired,generation))
        with patch('scoped_invocation.archive_client.query',return_value=dict(
                verified=True,later_message=False,source_text='what did I write?')):
            rpc = dict(jsonrpc='2.0',id=1,method='tools/call',
                       params=dict(name='paired_phone__invocation_start',arguments=request))
            with closing(HTTPConnection(*self.server.server_address,timeout=4)) as conn:
                conn.request('POST','/mcp',json.dumps(rpc),{'Authorization':'Bearer '+'a'*32,
                             'Content-Type':'application/json'})
                reply = json.load(conn.getresponse())
            self.assertNotIn('error',reply)
            start = reply['result']['structuredContent']
        self.assertEqual([t['text'] for t in start['owner_context']['turns']],['earlier request','earlier answer'])
        fence = {k:start[k] for k in ('chat_jid','message_id','executor_token','epoch')}
        search = dict(fence,account_ref=paired,event_ref=event)
        rows = active.call_tool('context_db_search',search)['structuredContent']['turns']
        self.assertEqual([r['text'] for r in rows],['earlier answer','earlier request'])
        for change in (dict(chat_jid=owners[self.ref]),dict(account_ref=self.ref),dict(executor_token='x'*32)):
            with self.assertRaises(ValueError):
                active.call_tool('context_db_search',search|change)

    def test_missing_identity_isolated_on_managed_restart(self):
        _,paired,owners,create = self._linked_migration()
        service = create()
        before = self.db.execute('SELECT * FROM context_account_bindings ORDER BY ref').fetchall()
        for missing,healthy in ((self.ref,paired),(paired,self.ref)):
            saved = owners[missing]
            owners[missing] = None
            degraded = create()
            self.assertEqual(degraded.policy, service.policy)
            self.assertEqual(degraded.scopes.unavailable, {missing})
            self.assertNotIn(missing, degraded.generations)
            self.assertNotIn((missing,saved), degraded.scopes)
            with self.assertRaises(ValueError):
                degraded.selected(self.db,'grok',missing,saved)
            self.assertEqual(degraded.selected(self.db,'grok',healthy,owners[healthy]),
                             service.path(self.db,'grok'))
            self.assertEqual(self.db.execute('SELECT * FROM context_account_bindings ORDER BY ref').fetchall(),before)
            owners[missing] = '999@s.whatsapp.net'
            with self.assertRaises(ValueError):
                create()
            owners[missing] = saved
            self.assertIn((missing,saved),create().scopes)
        owners.update(dict.fromkeys(owners))
        self.assertEqual(create().generations, {})

    def test_missing_identity_blocks_migration_and_standalone_backup(self):
        from context_accounts import LinkedChats
        from account_inventory import stamp
        previous,paired,owners,create = self._linked_migration()
        owners[self.ref] = None
        with self.assertRaisesRegex(ValueError, 'migration'):
            create()
        self.assertEqual(self.db.execute('SELECT DISTINCT policy FROM context_active').fetchall(),[(previous.policy,)])
        entry = dict(account=self.ref,generation_stamp=stamp(self.ref,'example-generation'),self_only=False)
        with self.assertRaisesRegex(ValueError, 'Missing linked identity'):
            LinkedChats.selected([entry],self.accounts,self.dot,owners.get)

    def test_auto_linked_migration_waits_for_activation(self):
        from context_repository import awaiting_activation
        service,create = self._managed_stage()
        with self.assertRaises(ValueError):
            create(auto_include_linked=True)
        self.sync.tick({})
        self.assertTrue(awaiting_activation(self.db))
        with self.assertRaises(ValueError):
            create(auto_include_linked=True)
        self.assertEqual(self.db.execute('SELECT DISTINCT policy FROM context_active').fetchall(),
                         [(service.policy,)])
        self.acknowledge_activation()
        self.assertNotEqual(create(auto_include_linked=True).policy,service.policy)

    def test_auto_linked_rejects_policy_or_generation_change(self):
        previous,paired,_,create = self._linked_migration()
        before = self.db.execute('SELECT * FROM context_active ORDER BY bot').fetchall()
        for extra in (dict(auto_include_linked=1),dict(managed_grok_return=False)):
            with self.assertRaises(ValueError):
                create(**extra)
        self.dot.local_generations[paired] = 'mismatched-generation'
        with self.assertRaises(ValueError):
            create()
        self.dot.local_generations[paired] = 'paired-generation'
        self.assertEqual(self.db.execute('SELECT * FROM context_active ORDER BY bot').fetchall(),before)
        with self.db:
            self.db.execute("UPDATE context_active SET policy=? WHERE bot='grok'",('f'*64,))
        with self.assertRaises(ValueError):
            create()
        self.assertEqual(self.db.execute("SELECT policy FROM context_active WHERE bot='dot'").fetchone(),
                         (previous.policy,))

    def test_managed_return_cancel_during_cold_read(self):
        service,_ = self._managed_stage()
        with patch('context_readback.cold_read',side_effect=lambda *a:cancel(self.accounts,self.sid)):
            self.sync.tick({})
        self.assertEqual(settings(self.accounts)[0],'dot')
        self.assertEqual(current(self.db)['phase'],'cancelled')
        self.assertIsNone(service.path(self.db,'grok'))

    def test_managed_return_tamper_before_selection(self):
        service,_ = self._managed_stage()
        (service.root/self.sid).write_bytes(b'invalid')
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'failed')
        self.assertEqual(settings(self.accounts)[0],'dot')

    def _member_history(self,mode='group'):
        from member_responder import MemberResponder
        from unittest.mock import Mock
        service,_ = self._managed_stage()
        self.sync.tick({})
        self.acknowledge_activation()
        chat,person,event = '123@g.us','555@lid','b'*32
        for i in range(7):
            service.record(self.ref,'example-generation',chat,str(i),str(i)*32,'topic '+str(i))
        service.record(self.ref,'example-generation','234@g.us','other','9'*32,'topic private')
        grant = self.accounts.approve_member(self.ref,'example-generation',chat,person,'Group','Member',
                                             'Release dates',0,['@history:'+mode])
        with self.db:
            self.db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,topic_revision,
                rule_revision,message,kind,source_time,expires) VALUES(?,?,?,?,?,1,1,'m','new',datetime('now'),unixepoch()+60)""",
                (event,'example-generation',chat,person,grant))
        endpoint = Mock(allowed_tools={'group_info','message_context','send_message'})
        roster = [dict(jid=person)]
        def transport(op,args):
            if op=='group_info':
                return dict(structuredContent=dict(group=dict(jid=chat,members=roster)))
            if op=='message_context':
                return dict(structuredContent=dict(chat_jid=chat,target_index=0,messages=[dict(chat_jid=chat,id='m')]))
            if op=='check_text_send':
                return dict(structuredContent=dict(jid=chat,reply_chat_jid=chat,reply_id='m',allow_send=True,recipient_allowed=True))
            if op=='send_message':
                return dict(structuredContent=dict(id='receipt',chat_jid=chat,from_me=True))
            raise AssertionError(op)
        endpoint.call_tool.side_effect = transport
        self.dot.endpoints[self.ref] = endpoint
        responder = MemberResponder(self.accounts,'grok',self.dot,lambda *a,**kw:'When is release?')
        self.grok.member = responder
        rules = self.grok.call_tool('member_invocation_rules',dict(event_ref=event))['structuredContent']
        self.assertEqual(rules['history_mode'],mode)
        return dict(event_ref=event,policy_token=rules['policy_token']),roster,grant,service

    def test_managed_member_history_scope(self):
        args,roster,grant,service = self._member_history()
        def read(**kw):
            return self.grok.call_tool('member_invocation_context',dict(args,**kw))['structuredContent']
        recent = read(history='recent')
        self.assertEqual(recent['answer_previous']['text'],'topic 6')
        self.assertEqual(len(recent['turns']),5)
        first = read(history='search',query='topic')
        second = read(history='search',query='topic',offset=first['next_offset'])
        self.assertEqual([r['text'] for r in first['turns']+second['turns']],['topic '+str(i) for i in reversed(range(7))])
        for override in (dict(chat_id='234@g.us'),dict(account_ref='person-b'),dict(policy_token='f'*64),
                         dict(offset=-1),dict(offset=True),dict(query=''),dict(query='x'*10000)):
            with self.assertRaises(ValueError):
                read(history='search',**override)
        member = roster.pop()
        with self.assertRaises(ValueError):
            read(history='recent')
        roster.append(member)
        self.accounts.save_member_rules(self.ref,grant,1,['@history:off'])
        with self.assertRaises(ValueError):
            read(history='search',offset=5)

    def test_managed_member_revoked_during_search(self):
        args,_,grant,_ = self._member_history()
        import member_history
        original = member_history.read_rows
        def revoke(*a,**kw):
            result = original(*a,**kw)
            with self.db:
                self.db.execute('DELETE FROM invocation_participants WHERE id=?',(grant,))
            return result
        with patch('member_history.read_rows',side_effect=revoke),self.assertRaises(ValueError):
            self.grok.call_tool('member_invocation_context',dict(args,history='search'))

    def test_managed_member_policy_defaults_and_conflicts(self):
        from member_history import access
        def mode(*rules,defaults=()):
            return access(dict(member_rules=list(rules),default_rules=list(defaults)))
        self.assertEqual(mode(defaults=['@history:group']),'off')
        self.assertEqual(mode('@history:group','@history:recent'),'off')
        self.assertEqual(mode('@history:group',defaults=['@history:recent']),'recent')
        self.assertEqual(mode('@history:unknown'),'off')
        self.assertEqual(mode('Discuss releases only'),'off')

    def test_managed_member_revoked_during_send(self):
        args,_,grant,service = self._member_history()
        def send(*args):
            self.accounts.save_member_rules(self.ref,grant,1,['@history:off'])
            return 'receipt'
        with patch('member_responder.InvocationProvider.send',side_effect=send):
            result = self.grok.call_tool('member_invocation_finish',dict(args,decision='decline'))
        self.assertEqual(result['structuredContent']['receipt'],'receipt')
        with closing(sqlite3.connect(service.path(self.db,'grok'))) as db:
            self.assertFalse(db.execute("SELECT 1 FROM turns WHERE message_id='receipt'").fetchone())

    def test_managed_member_recent_and_receipt(self):
        args,_,_,service = self._member_history('recent')
        with self.assertRaises(ValueError):
            self.grok.call_tool('member_invocation_context',dict(args,history='search'))
        self.grok.call_tool('member_invocation_context',dict(args,history='recent'))
        self.grok.call_tool('member_invocation_finish',dict(args,decision='decline'))
        with self.assertRaises(ValueError):
            self.grok.call_tool('member_invocation_context',dict(args,history='recent'))
        with closing(sqlite3.connect(service.path(self.db,'grok'))) as db:
            rows = db.execute("SELECT role,message_id,requester_id FROM turns WHERE caller_kind='member' ORDER BY id").fetchall()
            self.assertEqual(rows,[('user','m',None),('assistant','receipt',None)])

    def test_managed_member_record_only(self):
        args,_,_,service = self._member_history('record-only')
        with self.assertRaises(ValueError):
            self.grok.call_tool('member_invocation_context',args)
        for mode in ('recent','search'):
            with self.assertRaises(ValueError):
                self.grok.call_tool('member_invocation_context',dict(args,history=mode))
        with closing(sqlite3.connect(service.path(self.db,'grok'))) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE caller_kind='member'").fetchone(),(1,))

    def test_managed_return_lost_candidate_recovery(self):
        from context_repository import dashboard_state
        from sync_views import card
        from sync_view_model import SyncViewModel
        service,create = self._managed_stage()
        source = service.path(self.db,'dot')
        archive = self.sync.root/self.db.execute('SELECT sid FROM context_prior_slot').fetchone()[0]
        original = archive.read_bytes()
        self.sync.tick({})
        self.sync.tick({})
        state = dashboard_state(self.db)
        panel = card(SyncViewModel(state),None,'fixture',translate)
        self.assertIn('context-cancel',panel)
        self.assertIn('Cancel the switch to GrokBot?',panel)
        self.assertIn('Return to Dot',panel)
        self.assertIn('Keep switching',panel)
        self.assertIn('data-popup="cancel-confirm"',panel)
        rev = self.result_snapshot(self.grok)['revision']
        service.path(self.db,'grok').unlink()
        self.sync = self.dot.context_sync = self.accounts.context_sync = Sync(self.accounts)
        service = create()
        with self.assertRaises(ValueError):
            self.acknowledge_activation()
        with self.assertRaises(ValueError):
            cancel(self.accounts,'f'*64)
        cancel(self.accounts,self.sid)
        self.assertEqual(settings(self.accounts)[0],'dot')
        self.assertEqual(self.result_snapshot(self.dot)['revision'],rev+1)
        self.assertEqual(service.path(self.db,'dot'),source)
        self.assertIsNone(service.path(self.db,'grok'))
        self.sync.tick({})
        self.assertEqual(archive.read_bytes(),original)
        with self.assertRaises(ValueError):
            self.grok.call_tool('automation_assignment_ack',dict(revision=rev,switch_id=self.sid))
        self.assertEqual(current(self.db)['phase'],'cancelled')

    def test_managed_return_restore_prior_target(self):
        service,_ = self._managed_stage()
        original = service.path(self.db,'dot')
        self.sync.tick({})
        self.acknowledge_activation()
        with self.assertRaises(ValueError):
            cancel(self.accounts,self.sid)
        self.begin('dot')
        for _ in range(4):
            self.sync.tick({})
        self.assertNotEqual(service.path(self.db,'dot'),original)
        cancel(self.accounts,self.sid)
        self.assertEqual(service.path(self.db,'dot'),original)
        self.assertNotIn('context_binding',self.result_snapshot(self.dot))
        self.assertEqual(self.result_snapshot(self.grok)['context_binding']['switch_id'],service.path(self.db,'grok').name)
        self.assertEqual(settings(self.accounts)[0],'grok')

    def test_repeated_managed_switches_after_cancel(self):
        self._managed_stage()
        self.sync.tick({})
        self.acknowledge_activation()
        source = self.result_snapshot(self.grok)['revision']
        stale = None
        for target, incoming in [('dot', self.dot), ('dot', self.dot),
                                 ('grok', self.grok), ('dot', self.dot)]:
            self.begin(target)
            for _ in range(4):
                self.sync.tick({})
            snapshot = self.result_snapshot(incoming)
            job = snapshot['pending_context_activation']
            self.assertEqual(job['source_revision'], source)
            self.assertEqual(snapshot['revision'], source + 1)
            self.assertEqual(snapshot['context_binding']['switch_id'], self.sid)
            status = self.call(incoming, 'status')
            self.assertEqual(status['phase'], 'complete')
            # HA stages locally. The external HTTP completion bit stays clear even at ACK.
            self.assertEqual(status['verification'], 'ha_managed')
            self.assertIs(status['transferred'], False)
            self.assertRegex(status['staged_sha256'], r'^[0-9a-f]{64}$')
            self.assertEqual({key: status[key] for key in job}, job)
            if stale is None:
                stale = dict(revision=snapshot['revision'], switch_id=self.sid)
                cancel(self.accounts, self.sid)
                source = self.result_snapshot(self.grok)['revision']
                self.assertGreater(source, stale['revision'])
                continue
            if target == 'dot':
                for revision in (stale['revision'], snapshot['revision']):
                    with self.assertRaises(ValueError):
                        self.dot.call_tool('automation_assignment_ack', dict(stale, revision=revision))
                self.assertEqual(self.result_snapshot(self.dot)['pending_context_activation'], job)
            self.acknowledge_activation()
            active = self.result_snapshot(incoming)
            self.assertEqual(active['context_binding']['state'], 'active')
            self.assertNotIn('pending_context_activation', active)
            source = active['revision']

    def test_managed_timer_waits_for_ack_and_survives_restart(self):
        from context_repository import save_interval
        service,create = self._managed_stage()
        self.sync.tick({})
        # Simulate an interval already configured before the handoff.
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO context_schedule VALUES(1,24)")
            self.db.execute('UPDATE context_slot SET updated=unixepoch()-86401')
        with patch('responder_transport.post_webhook') as post:
            self.sync.schedule_backup()
            self.assertEqual(current(self.db)['sid'],self.sid)
            self.acknowledge_activation()
            service.record(self.ref,'example-generation','123@s.whatsapp.net','timer','d'*32,'newest managed turn')
            self.sync = self.accounts.context_sync = self.dot.context_sync = Sync(self.accounts)
            service = create()
            self.sync.schedule_backup()
            job = current(self.db)
            self.assertEqual((job['phase'],job['source'],job['target']),('backup','grok','grok'))
            self.sync.tick({})
            self.sync.schedule_backup()
            self.assertEqual((current(self.db)['phase'],current(self.db)['sid']),('backed_up',job['sid']))
            self.assertEqual(self.result_snapshot(self.grok)['context_binding']['switch_id'],self.sid)
            post.assert_not_called()
        with closing(sqlite3.connect((self.sync.root/job['sid']).as_uri()+'?mode=ro',uri=True)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE text='newest managed turn'").fetchone(),(1,))
        save_interval(self.accounts,'0','24')
        with self.db:
            self.db.execute('UPDATE context_slot SET updated=unixepoch()-86401')
            self.db.execute('UPDATE context_backup_clock SET last_attempt=unixepoch()-86401')
        self.sync.schedule_backup()
        self.assertEqual(current(self.db)['sid'],job['sid'])

    def test_return_notice_reconciles_pending_binding_until_ack(self):
        import json
        from account_inventory import stamp
        from assignments import _notify_current, RESPONDER
        from context_repository import awaiting_activation
        # Model the directory already published by the logged-in worker before the switch.
        generation = stamp(self.ref, 'example-generation')
        route = dict(account_ref=self.ref, generation_stamp=generation, scope='approved_routes')
        with self.db:
            self.db.execute('INSERT INTO assignment_accounts VALUES(?,?,?)',
                            (self.ref, generation, json.dumps(route)))
        self._managed_stage()
        self.sync.tick({})

        def assignments():
            reply = self.grok.call_tool('automation_assignments', {})
            return json.loads(reply['content'][0]['text'])

        with patch('responder.post_webhook') as webhook:
            _notify_current(self.accounts, 'grok', {})
            pending = assignments()
            revision = pending['revision']
            self.assertEqual(webhook.call_args.args[2], dict(
                kind='automation_assignments_changed', revision=revision,
                direct_replies=dict(key=RESPONDER, owner='grok', role='active')))
            self.assertEqual(pending['context_binding'], dict(
                storage='ha_managed', state='pending', switch_id=self.sid))
            job = pending['pending_context_activation']
            self.assertEqual(job['source_revision'] + 1, revision)
            self.assertEqual(job['switch_id'], self.sid)
            self.assertEqual(job['verification'], 'ha_managed')
            status = self.call(self.grok, 'status')
            self.assertEqual(status['phase'], 'complete')
            self.assertEqual({field: status[field] for field in job}, job)
            self.assertEqual(pending['accounts'], [route])
            self.assertEqual(pending['caller'], pending['default'])
            self.assertEqual(pending['direct_responder'], 'grok')
            self.assertTrue(awaiting_activation(self.db))
            _notify_current(self.accounts, 'grok', {})
            self.assertEqual(webhook.call_count, 1)
            with self.db:
                self.db.execute("UPDATE assignment_sync SET next_notice=0 WHERE bot='grok'")
            _notify_current(self.accounts, 'grok', {})
            self.assertEqual(webhook.call_count, 2)
            self.assertEqual(webhook.call_args_list[0], webhook.call_args_list[1])
            self.assertEqual(assignments(), pending)
            self.acknowledge_activation()
            active = assignments()
            self.assertEqual(active['context_binding'], pending['context_binding'] | dict(state='active'))
            self.assertNotIn('pending_context_activation', active)
            with self.db:
                self.db.execute("UPDATE assignment_sync SET next_notice=0 WHERE bot='grok'")
            _notify_current(self.accounts, 'grok', {})
            self.assertEqual(webhook.call_count, 2)

    def test_managed_return_restart_and_ack(self):
        from context_repository import awaiting_activation
        from responder import ResponderStatus
        service,create = self._managed_stage()
        with self.assertRaises(ValueError):
            self.call(self.grok,'grok_ready',switch_id=self.sid)
        self.sync.tick({})
        self.assertTrue(awaiting_activation(self.db))
        selected = service.path(self.db,'grok')
        original = selected.read_bytes()
        binding = dict(storage='ha_managed',switch_id=self.sid,state='pending')
        self.assertEqual(self.result_snapshot(self.grok)['context_binding'],binding)
        self.assertNotIn('context_binding',self.result_snapshot(self.dot))
        self.sync = self.dot.context_sync = self.accounts.context_sync = Sync(self.accounts)
        service = create()
        selected.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.acknowledge_activation()
        self.assertTrue(awaiting_activation(self.db))
        selected.write_bytes(original)
        self.acknowledge_activation()
        self.assertFalse(awaiting_activation(self.db))
        binding['state'] = 'active'
        self.assertEqual(self.result_snapshot(self.grok)['context_binding'],binding)
        service.record(self.ref,'example-generation','123@s.whatsapp.net','on-grok','a'*32,'after return')
        with patch('responder_transport.post_webhook') as post:
            self.sync.request_backup(ResponderStatus.read(self.db).review_stamp)
            self.sync.tick({})
            post.assert_not_called()
        self.assertEqual(current(self.db)['phase'],'backed_up')
        with closing(sqlite3.connect(self.sync.root/current(self.db)['sid'])) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE text='after return'").fetchone(),(1,))
        self.assertEqual(self.result_snapshot(self.grok)['context_binding'],binding)
        self.assertNotIn('context_binding',self.result_snapshot(self.dot))
        # Repeat after bootstrap. A stale external DB can no longer become the source.
        self.begin('dot')
        with self.assertRaises(ValueError):
            self.call(self.grok,'transfer')
        with patch('responder_transport.post_webhook') as post:
            for phase in ('restore','verify','complete'):
                self.sync.tick({})
                self.assertEqual(current(self.db)['phase'],phase)
            post.assert_not_called()
        self.acknowledge_activation()
        with closing(sqlite3.connect(service.path(self.db,'dot').as_uri()+'?mode=ro',uri=True)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE text='after return'").fetchone(),(1,))
        with self.db:
            self.db.execute("DELETE FROM context_active WHERE bot='grok'")
        with self.assertRaises(ValueError):
            create()

    def test_managed_return_owner_restore(self):
        self._owner_restore(True,return_to_grok=True)

    def test_dot_queued_reply_survives_managed_return(self):
        self._owner_restore(True, delivery='queued')

    def test_dot_direct_reply_survives_managed_return(self):
        self._owner_restore(True, delivery='direct')

    def _owner_restore(self,selected,return_to_grok=False,delivery=None):
        deliver_reply = delivery is not None
        import json
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import Mock
        from cloud_catalog import AccountEndpoint
        from scoped_invocation import bind
        from worker_signals import InvocationSourceSocket
        from chat_permissions import initialize
        initialize(self.accounts)
        chat = '123@s.whatsapp.net'
        generation = 'example-generation'
        from context_service import ContextService
        second = self.accounts.add('Other','other-generation')
        self.begin()
        self.dot.local_generations.update({self.ref:generation,second:'other-generation'})
        from account_inventory import stamp
        entry = dict(account=self.ref,generation_stamp=stamp(self.ref,generation),self_only=False)
        config = dict(managed=['dot'],dot_start_context=True,managed_grok_return=return_to_grok or deliver_reply)
        if selected:
            config.update(managed_accounts=[entry])
            for extra in (dict(managed=[]),dict(dot_start_context=False),dict(all_linked_chats=True),
                          dict(scopes=[]),dict(backup_accounts=[entry]),dict(managed_accounts=[])):
                with self.assertRaises(ValueError):
                    ContextService(self.sync,config|extra,catalog=self.dot,resolve_self=lambda ref:chat)
        else:
            config.update(all_linked_chats=True)
        service = ContextService(self.sync,config,
            catalog=self.dot,resolve_self=lambda ref:chat if ref==self.ref else '999@s.whatsapp.net')
        if selected:
            self.assertNotIn((second,chat),service.scopes)
            self.assertFalse(service.all_linked)
            self.assertTrue(service.full_history)
        source = self.accounts.root/'grok-source.db'
        with closing(sqlite3.connect(source)) as db, db:
            db.executescript((Path(__file__).resolve().parents[2]/'clients'/'context_v5.sql').read_text())
            db.execute("INSERT INTO schema_meta VALUES ('schema_version','5')")
            db.execute("""INSERT INTO chats(account,chat_id,created_at_utc,updated_at_utc)
                          VALUES (?,?,datetime('now'),datetime('now'))""",(self.ref,chat))
            for kind,phrase in [('owner','purple cloud'),('member','private member turn')]:
                db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,
                    israel_date,local_time,caller_kind,text,status,updated_at_utc,source_bot)
                    VALUES (?,?,?,?,datetime('now','-1 minute'),unixepoch()-60,date('now'),
                    time('now'),?,?,'ok',datetime('now'),'grok')""",
                    (self.ref,chat,sha256(kind.encode()).hexdigest()[:32],kind,kind,phrase))
            for account,jid,scope in [(self.ref,'123@g.us','group'),(second,chat,'dm')]:
                db.execute("""INSERT INTO chats(account,chat_id,chat_scope,created_at_utc,updated_at_utc)
                              VALUES (?,?,?,datetime('now'),datetime('now'))""",(account,jid,scope))
            for i,(account,jid) in enumerate([(self.ref,chat)]*7+[(self.ref,'123@g.us'),(second,chat)]):
                db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,
                    israel_date,local_time,caller_kind,text,status,updated_at_utc,source_bot)
                    VALUES (?,?,?,?,'2010-01-01',?,'2010-01-01','00:00','owner',?,'ok','2010-01-01','grok')""",
                    (account,jid,str(i),str(i),i,'older message '+str(i)))
        if selected:
            with self.assertRaises(ValueError):
                service.validate(source)
            with closing(sqlite3.connect(source)) as db, db:
                db.execute('DELETE FROM turns WHERE account=?',(second,))
                db.execute('DELETE FROM chats WHERE account=?',(second,))
        self.data = source.read_bytes()
        self.proof.update(bytes=len(self.data),sha256=sha256(self.data).hexdigest(),schema_version=5)
        self.upload()
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'verify')
        with self.assertRaises(ValueError):
            service.preflight('dot',dict(switch_id=self.sid),False)
        with patch('slack_transport.post_signal') as post:
            self.sync.tick({})
            post.assert_not_called()
        snapshot = self.result_snapshot(self.dot)
        status = self.call(self.dot,'status')
        self.assertEqual(status['phase'],'complete',status)
        pending = snapshot['pending_context_activation']
        self.assertEqual(pending['verification'],'ha_managed')
        self.assertEqual(pending['staged_sha256'],sha256((service.root/self.sid).read_bytes()).hexdigest())
        self.assertEqual(pending,{k:status[k] for k in pending})
        with self.assertRaises(ValueError):
            self.dot.call_tool('automation_assignment_ack',dict(revision=snapshot['revision']))
        key = 'fixture-owner'
        self.dot.library.call('automation_save',dict(key=key,revision=0,definition=dict(
            schema_version=1,name='Fixture',instructions='Test',accounts=[self.ref],
            triggers=[],dependencies=[],routes=[],extensions={},intended_enabled=True)))
        with self.assertRaisesRegex(ValueError,'Pending context activation'):
            self.dot.library.reserve_verified_invocation(key,self.ref,generation,chat,'source',None,0)
        self.acknowledge_activation()
        if return_to_grok:
            service.record(self.ref,generation,chat,'on-dot','e'*32,'known on Dot')
            self.begin('grok')
            with patch('responder_transport.post_webhook') as post:
                for phase in ('restore','verify','complete'):
                    self.sync.tick({})
                    self.assertEqual(current(self.db)['phase'],phase)
                post.assert_not_called()
            status = self.call(self.grok,'status')
            self.assertEqual(status['verification'],'ha_managed')
            self.assertEqual(status['staged_sha256'],sha256(service.path(self.db,'grok').read_bytes()).hexdigest())
            self.acknowledge_activation()
            self.server.principals[self.server.authorization]=self.grok
        def worker(name,args):
            if name=='message_context' and return_to_grok:
                self.assertEqual((args['chat_jid'],args['before'],args['after']),(chat,0,0))
                mid = args['message_id']
                row = dict(id=mid,chat_jid=chat,reply_to='quoted')
                if mid=='quoted':
                    row.update(text='earlier reply',reply_to='nested')
                else:
                    self.assertEqual(mid,'source')
                return dict(structuredContent=dict(chat_jid=chat,target_index=0,messages=[row]))
            if name=='send_message' and deliver_reply:
                return dict(structuredContent=dict(chat_jid=chat,id='dot-receipt',from_me=True))
            if name=='check_text_send':
                return dict(structuredContent=dict(jid=chat,reply_chat_jid=chat,reply_id=args['reply_to'],
                                                   allow_send=True,recipient_allowed=True))
            if name in ('message_context','typing'):
                return dict(structuredContent=dict(chat_jid=chat))
            raise AssertionError(name)
        endpoint = AccountEndpoint(self.ref,{'account_permissions','invocation_start','invocation_finish',
            'message_context','typing','send_message'},lambda:[],worker)
        profile = dict(cloud_write_preflight=True,invocation_source_events=True,send_recipients=[chat],
                       signal=dict(invocation_names='Example'),
                       invocation_routes={chat:dict(automation=key,editable=False,quote_required=True)})
        approvals = SimpleNamespace(accounts=self.accounts,root=self.accounts.root)
        if deliver_reply:
            profile['token'] = 'fixture-only'
        bound = bind(endpoint,profile,approvals,self.dot.library)
        self.dot.endpoints[self.ref] = bound
        self.dot.local_generations[self.ref] = generation
        for name in bound.allowed_tools:
            self.dot.routes[self.dot.name(self.ref,name)] = bound,name
        sock = Mock()
        now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {now} source {chat}'.encode()
        receiver = InvocationSourceSocket(sock,self.accounts,self.ref,generation)
        receiver.recv(256)
        event = receiver.reference_for([('INVOKE:'+chat).encode()])
        def rpc(operation,args,*,repeated=False):
            request = dict(jsonrpc='2.0',id=1,method='tools/call',
                           params=dict(name=operation if operation=='context_db_search' else self.dot.name(self.ref,operation),arguments=args))
            with closing(HTTPConnection(*self.server.server_address,timeout=4)) as conn:
                conn.request('POST','/mcp',json.dumps(request),{'Authorization':'Bearer '+'a'*32,
                             'Content-Type':'application/json'})
                reply = json.load(conn.getresponse())
                if repeated and return_to_grok:
                    self.assertEqual(reply['result']['structuredContent']['reason'],'Invocation already journaled')
                    return reply
                self.assertNotIn('error',reply)
                return reply['result']['structuredContent']
        with patch('scoped_invocation.archive_client.query',return_value=dict(
                verified=True,later_message=False,source_text='what did I write?')):
            start = rpc('invocation_start',dict(event_ref=event,epoch=0,language='en'))
            if return_to_grok:
                self.assertEqual(start['reply_to'],dict(message_id='quoted',status='available',text='earlier reply'))
            self.assertTrue(start['owner_context']['has_earlier_rows'])
            self.assertIn('context_db_search',start['owner_context']['history_hint'])
            self.assertLessEqual(len(start['owner_context']['turns']),5)
            self.assertEqual(start['owner_context']['switch_id'],self.sid)
            self.assertEqual(start['owner_context']['answer_previous']['text'],'known on Dot' if return_to_grok else 'purple cloud')
            self.assertNotIn('private member turn',json.dumps(start))
            fence = {k:start[k] for k in ('chat_jid','message_id','executor_token','epoch')}
            search = dict(fence,account_ref=self.ref,event_ref=event,query='older message')
            self.assertIn('context_db_search',[t['name'] for t in self.dot.list_tools()])
            self.assertEqual('context_db_search' in [t['name'] for t in self.grok.list_tools()],return_to_grok or deliver_reply)
            page = rpc('context_db_search',search)
            self.assertEqual(page['next_offset'],5)
            tail = rpc('context_db_search',dict(search,offset=page['next_offset']))
            self.assertIsNone(tail['next_offset'])
            self.assertEqual([r['text'] for r in page['turns']+tail['turns']],
                             ['older message '+str(i) for i in reversed(range(7))])
            self.assertFalse(rpc('context_db_search',dict(search,query='member'))['turns'])
            active,other = (self.grok,self.dot) if return_to_grok else (self.dot,self.grok)
            for wrong in [dict(account_ref=second),dict(chat_jid='123@g.us'),dict(event_ref='0'*32)]:
                with self.assertRaises(ValueError):
                    active.call_tool('context_db_search',dict(search,**wrong))
            with self.assertRaises(ValueError):
                other.call_tool('context_db_search',search)
            self.assertNotIn('owner_context',rpc('invocation_start',dict(fence,language='en'),repeated=True))
            if deliver_reply:
                from invocation_outbox import process_one, status
                answer = '🤖 בפנייה הקודמת אמרת לי שהמשפט שלך הוא ענן סגול code 2026'
                outcome = rpc('invocation_finish',dict(fence,text=answer,queued=delivery=='queued',
                              release_lease=True,checkpoint_revision=0,checkpoint={}))
                if delivery=='queued':
                    self.assertEqual(outcome['state'],'queued')
                    self.assertTrue(process_one(self.accounts,self.dot,self.ref,profile['token']))
                    outcome = status(self.accounts,self.ref,generation,outcome['job_id'],fence['executor_token'])
                    self.assertEqual(outcome['state'],'sent')
                self.assertEqual(outcome['receipt'],'dot-receipt')
                self.begin('grok')
                for phase in ('restore','verify','complete'):
                    self.sync.tick({})
                    self.assertEqual(current(self.db)['phase'],phase)
                self.acknowledge_activation()
                with closing(sqlite3.connect(service.path(self.db,'grok'))) as db:
                    self.assertEqual(db.execute('SELECT role,source_bot,text FROM turns WHERE reply_to_event_ref=?',
                                                (event,)).fetchall(),[('assistant','dot',answer)])
                from context_audit import self_audit
                epoch = int(datetime.now(timezone.utc).timestamp())
                window = f'account={self.ref}&start={epoch-60}&end={epoch+60}'
                report = self_audit(self.accounts,window)
                self.assertEqual(report['active'],'grok')
                self.assertIn(('dot','assistant','ok'),[(r['source_bot'],r['role'],r['status']) for r in report['rows']])
                self.assertNotIn('text',str(report))
                for invalid in (window+'&chat=other',window+'&account=other','account=other&start=0&end=1',f'account={self.ref}&start=0&end=3601'):
                    with self.assertRaises(ValueError):
                        self_audit(self.accounts,invalid)
                self.server.principals[self.server.authorization]=self.grok
                if delivery=='direct':
                    for i in range(6):
                        service.record(self.ref,generation,chat,f'newer-{i}',f'{i+100:032x}',f'newer user turn {i}')
                sock.recv.return_value = f'SOURCE1 new {now} next {chat}'.encode()
                receiver = InvocationSourceSocket(sock,self.accounts,self.ref,generation)
                receiver.recv(256)
                followup = receiver.reference_for([('INVOKE:'+chat).encode()])
                self.assertNotEqual(followup,event)
                with patch('scoped_invocation.archive_client.query',return_value=dict(
                        verified=True,later_message=False,source_text='Example הסט גם אתמול')):
                    fresh = rpc('invocation_start',dict(event_ref=followup,epoch=0,language='en'))
                self.assertEqual(fresh['source_text'],'Example הסט גם אתמול')
                if delivery=='queued':
                    self.assertEqual(fresh['steer'],dict(state='linked',instruction='גם אתמול',
                                    previous_event_ref=event,previous_source_text='what did I write?'))
                else:
                    self.assertEqual(fresh['steer']['state'],'no_context')
                turns = fresh['owner_context']['turns']
                if delivery=='direct':
                    self.assertIn('context_db_search',fresh['owner_context']['history_hint'])
                    self.assertTrue(all(t['source_bot']=='grok' for t in turns))
                    request = {k:fresh[k] for k in search if k!='query'}
                    page = rpc('context_db_search',request)
                    self.assertEqual(page['next_offset'],5)
                    older = rpc('context_db_search',dict(request,offset=page['next_offset']))
                    self.assertIn(('assistant','dot',answer),[(r['role'],r['source_bot'],r['text']) for r in older['turns']])
                    return
                self.assertEqual([(t['role'],t['source_bot'],t['text']) for t in turns[-2:]],
                                 [('user','dot','what did I write?'),('assistant','dot',answer)])
                request = {k:fresh[k] for k in search if k!='query'}
                first = rpc('context_db_search',request)['turns'][0]
                self.assertEqual(first,turns[-1])
                self.assertEqual(rpc('context_db_search',dict(request,query='ענן'))['turns'],[first])
                return
            rpc('invocation_finish',dict(fence,cancel=True,release_lease=True,
                                        checkpoint_revision=0,checkpoint={}))
            with self.assertRaises(ValueError):
                active.call_tool('context_db_search',search)

    def test_dot_start_context_in_authenticated_response(self):
        import json
        from invocation_identity import requester_identity
        from unittest.mock import Mock
        service = self.stage_dot()
        self.readers['dot'].call_tool('context_db_ready',self.probe())
        chat = '123@s.whatsapp.net'
        generation = 'example-generation'
        event = 'c'*32
        service.record(self.ref,generation,chat,'previous','a'*32,'purple cloud')
        service.record(self.ref,generation,chat,'source',event,'what did I write?')
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS invocation_event_refs(ref,account,generation,chat,message_id,kind,source_time,observed)")
            self.db.execute("INSERT INTO invocation_event_refs VALUES(?,?,?,?,?,'new','now',1)",(event,self.ref,generation,chat,'source'))
        endpoint = self.dot.endpoints[self.ref] = Mock()
        self.dot.local_generations[self.ref] = generation
        allowed = dict(structuredContent=dict(requesting_account=self.ref))
        endpoint.call_tool.return_value = allowed
        op = self.dot.name(self.ref,'invocation_start')
        start = dict(account_ref=self.ref,chat_id=chat,chat_jid=chat,message_id='source',
                     event_ref=event,caller_kind='owner',executor_token='a'*48,epoch=1,
                     state='preparing',timings={})
        start.update(requester_identity(self.ref,generation,chat,'owner',None,None,event))
        def request(**changes):
            body = dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name=op,arguments=dict(
                event_ref=event,epoch=0,language='en')))
            response = dict(structuredContent={**start,**changes},content=[])
            with patch.object(self.dot,'call_tool',return_value=response), closing(
                    HTTPConnection(*self.server.server_address,timeout=4)) as conn:
                conn.request('POST','/mcp',json.dumps(body),{'Authorization':'Bearer '+'a'*32,
                             'Content-Type':'application/json'})
                result = json.load(conn.getresponse())['result']
            value = result['structuredContent']
            self.assertEqual(json.loads(result['content'][0]['text']),value)
            self.assertEqual(value['executor_token'],start['executor_token'])
            return value.get('owner_context')
        service.dot_start_context = True
        self.assertIsNone(request())
        self.acknowledge_activation()
        service.dot_start_context = False
        self.assertIsNone(request())
        service.dot_start_context = True
        self.assertIsNone(request(requester_id='0'*64))
        self.assertIsNone(request(caller_kind='member'))
        self.assertIsNone(request(chat_jid='other'))
        self.assertIsNone(request(state='cancelled'))
        wrong = start.copy()
        service.attach_owner_context(self.grok,op,wrong)
        self.assertNotIn('owner_context',wrong)
        endpoint.call_tool.assert_not_called()
        self.assertIsNone(request(event_ref='f'*32))
        self.assertEqual(request()['answer_previous']['text'],'purple cloud')
        endpoint.call_tool.side_effect = [allowed,ValueError('revoked')]
        self.assertIsNone(request())

    def test_slack_verify_is_no_send_while_standby(self):
        from unittest.mock import Mock
        service = self.stage_dot()
        endpoint = self.dot.endpoints[self.ref] = Mock()
        self.dot.local_generations[self.ref] = 'example-generation'
        with patch('slack_transport.post_signal') as post:
            self.sync.tick({self.ref:dict(signal=dict(webhook='fixture'))})
            self.sync.tick({self.ref:dict(signal=dict(webhook='fixture'))})
            post.assert_called_once_with('fixture','DOT-HA-CONTEXT','','',context_notice=('verify',self.sid))
        reader = self.readers['dot']
        for op in ('person_a__invocation_start','person_a__write_approved_chat','automation_lease',
                   'paired_phone__invocation_finish','context_db_transfer','automation_assignment_ack'):
            with self.assertRaises(ValueError):
                reader.call_tool(op,{})
        with self.assertRaises(ValueError):
            reader.call_tool('context_db_recall',dict(account_ref=self.ref,chat_jid='123@s.whatsapp.net',
                             message_id='source',epoch=1,executor_token='x'*48))
        proof = self.probe()
        self.assertEqual(set(proof),{'switch_id','source_revision','sha256','canary'})
        self.assertEqual(settings(self.accounts)[0],'grok')
        cancel(self.accounts,self.sid)
        with self.assertRaises(ValueError):
            reader.call_tool('context_db_ready',proof)
        endpoint.call_tool.assert_not_called()
        self.assertEqual(settings(self.accounts)[0],'grok')

    def test_private_reader_auth_and_round_trip(self):
        import json
        service = self.stage_dot()
        service.deployments.clear()
        with self.assertRaises(ValueError):
            service.bind('dot',self.server,'a'*32)
        service.bind('dot',self.server,'y'*48)
        with self.assertRaises(ValueError):
            service.bind('grok',self.server,'y'*48)
        service.bind('grok',self.server,'z'*48)
        def call(bot,name,args):
            request = dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name='context_db_'+name,arguments=args))
            key = 'y'*48 if bot=='dot' else 'z'*48
            with closing(HTTPConnection(*self.server.server_address,timeout=4)) as conn:
                conn.request('POST','/mcp',json.dumps(request),{'Authorization':'Bearer '+key,'Content-Type':'application/json'})
                return json.load(conn.getresponse())['result']['structuredContent']
        proof = call('dot','preflight',dict(switch_id=self.sid))
        self.assertEqual(call('dot','ready',proof)['phase'],'complete')
        service.record(self.ref,'example-generation','123@s.whatsapp.net','msg','1'*32,'test question')
        service.record(self.ref,'example-generation','123@s.whatsapp.net','msg','1'*32,'test answer','signed-receipt')
        self.acknowledge_activation()
        self.begin('grok')
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'restore')
        ticket = self.call(self.grok,'transfer')
        received = self.request(ticket)
        dest = self.accounts.root/'received.db'
        dest.write_bytes(received)
        with closing(sqlite3.connect(dest)) as db:
            self.assertEqual(db.execute('SELECT role,text FROM turns WHERE event_ref=? OR reply_to_event_ref=? ORDER BY id',
                ('1'*32,'1'*32)).fetchall(),[('user','test question'),('assistant','test answer')])
        self.call(self.grok,'restore_complete',switch_id=self.sid,sha256=sha256(received).hexdigest(),
                  bytes=len(received),schema_version=5,integrity_ok=True)
        self.assertEqual(settings(self.accounts)[0],'dot')
        proof = call('grok','preflight',dict(switch_id=self.sid))
        self.assertEqual(call('grok','ready',proof)['phase'],'complete')
        self.assertEqual(settings(self.accounts)[0],'grok')

    def test_managed_cancel_during_verify(self):
        service = self.stage_dot()
        proof = self.probe()
        cancel(self.accounts,self.sid)
        with self.assertRaises(ValueError):
            self.readers['dot'].call_tool('context_db_ready',proof)
        self.assertEqual(settings(self.accounts)[0],'grok')
        self.assertIsNone(service.path(self.db,'dot'))

    def test_changed_staging_cannot_activate(self):
        service = self.stage_dot()
        proof = self.probe()
        with closing(sqlite3.connect(service.root/self.sid)) as db,db:
            db.execute("UPDATE chats SET revision=99")
        with self.assertRaises(ValueError):
            self.readers['dot'].call_tool('context_db_ready',proof)
        self.assertEqual(settings(self.accounts)[0],'grok')

    def test_fresh_activity_stops_preflight(self):
        self.stage_dot()
        proof = self.probe()
        self.accounts.add('Another','different')
        self.assertEqual(current(self.db)['phase'],'failed')
        with self.assertRaises(ValueError):
            self.readers['dot'].call_tool('context_db_ready',proof)

    def test_switch_both_ways(self):
        for source,target,name in [(self.grok,self.dot,'dot'),(self.dot,self.grok,'grok')]:
            if name=='grok':
                self.acknowledge_activation()
                self.begin(name)
            self.assertIn('context_db_transfer',[t['name'] for t in source.list_tools()])
            with self.assertRaises(ValueError):
                self.call(target,'transfer')
            self.upload(source)
            self.assertNotEqual(settings(self.accounts)[0],name)
            with self.assertRaises(ValueError):
                self.call(target,'restore_complete',integrity_ok=True,**self.proof)
            self.assertEqual(self.request(self.call(target,'transfer')),self.data)
            self.assertNotEqual(settings(self.accounts)[0],name)
            self.assertEqual(self.call(target,'restore_complete',integrity_ok=True,**self.proof)['phase'],'verify')
            self.assertNotEqual(settings(self.accounts)[0],name)
            self.ready(name)
            self.assertEqual(settings(self.accounts)[0],name)
            with self.assertRaises(ValueError):
                self.call(target,'restore_complete',integrity_ok=True,**self.proof)
        self.assertEqual(self.db.execute('SELECT selection FROM automation_assignments WHERE key="example"').fetchone(),('dot',))
        self.assertEqual(self.db.execute('SELECT max(revision) FROM assignment_wakes').fetchone(),(2,))

    def test_grok_cannot_reserve_before_activation_ack(self):
        from responder_context import grok_request
        from assignments import RESPONDER
        self.dot.library.call('automation_save',dict(key=RESPONDER,revision=0,definition=dict(
            schema_version=1,name='Fixture',instructions='Test',accounts=[self.ref],
            triggers=[],dependencies=[],routes=[],extensions={},intended_enabled=True)))
        self.upload(self.grok)
        self.request(self.call(self.dot,'transfer'))
        self.call(self.dot,'restore_complete',integrity_ok=True,**self.proof)
        self.ready('dot')
        self.acknowledge_activation()
        self.begin('grok')
        self.upload(self.dot)
        self.request(self.call(self.grok,'transfer'))
        self.call(self.grok,'restore_complete',integrity_ok=True,**self.proof)
        self.ready('grok')
        from invocation_identity import invocation_action_key
        from invocation_queue import enqueue, next_wake
        origin = (self.ref,'example-generation','123@s.whatsapp.net')
        with self.db:
            now, = self.db.execute('SELECT unixepoch()').fetchone()
            enqueue(self.db,RESPONDER,*origin,invocation_action_key(*origin,'new'),'e'*32,now+60)
        def wake():
            return next_wake(self.accounts,RESPONDER,*origin[:2])
        self.assertIsNone(wake())
        self.assertEqual(self.db.execute('SELECT next_wake,deadline FROM invocation_queue').fetchone(),(0,now+60))
        def reserve():
            with grok_request(source=True):
                return self.dot.library.reserve_verified_invocation(
                    RESPONDER,self.ref,'example-generation','123@s.whatsapp.net','new','a'*64,0)
        with self.assertRaisesRegex(ValueError,'Pending context activation'):
            reserve()
        self.assertEqual(self.db.execute('SELECT count(*) FROM invocation_delivery').fetchone()[0],0)
        self.acknowledge_activation()
        self.assertEqual(wake(),(origin[2],'e'*32))
        self.assertIsNone(wake())
        self.assertTrue(reserve()['may_execute'])

    def test_pending_activation_preserves_handoff(self):
        from context_repository import dashboard_state
        from responder_settings_views import panels
        from types import SimpleNamespace
        self.stage_dot()
        self.readers['dot'].call_tool('context_db_ready',self.probe())
        server = SimpleNamespace(accounts=self.accounts,form_token='test')
        self.assertEqual(dashboard_state(self.db)['phase'],'activating')
        page = panels(server,translate)
        self.assertIn('Waiting for activation acknowledgment',page)
        self.assertIn('fieldset class="bot-choice" disabled',page)
        self.assertNotIn('Cancel switch',page)
        with self.assertRaises(ValueError):
            save(self.accounts,'grok','','')
        with self.assertRaises(ValueError):
            cancel(self.accounts,self.sid)
        self.assertEqual(current(self.db)['sid'],self.sid)
        self.assertNotIn('pending_context_activation',self.result_snapshot(self.grok))
        revision = self.result_snapshot(self.dot)['revision']
        for extra in ({},dict(switch_id='f'*64)):
            with self.assertRaises(ValueError):
                self.dot.call_tool('automation_assignment_ack',dict(revision=revision,**extra))
        self.grok.call_tool('automation_assignment_ack',dict(revision=self.result_snapshot(self.grok)['revision']))
        self.assertEqual(dashboard_state(self.db)['phase'],'activating')
        self.acknowledge_activation()
        self.assertEqual(dashboard_state(self.db)['phase'],'complete')
        self.assertIn('Sync complete',panels(server,translate))
        self.assertNotIn('pending_context_activation',self.result_snapshot(self.dot))
        with self.assertRaises(ValueError):
            self.dot.call_tool('automation_assignment_ack',dict(revision=revision,switch_id=self.sid))
        self.begin('grok')

    def test_pinned_direct_responder_does_not_move_context(self):
        from assignments import RESPONDER
        cancel(self.accounts,self.sid)
        for bot in ('grok','dot'):
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO automation_assignments VALUES(?,?)',(RESPONDER,bot))
            with self.assertRaisesRegex(ValueError,'pinned'):
                self.begin()
            self.assertEqual(current(self.db)['phase'],'cancelled')
            self.assertEqual(settings(self.accounts)[0],'grok')

    def test_cancel_and_conflicts(self):
        with self.assertRaises(ValueError):
            self.begin()
        with self.assertRaises(ValueError):
            revoke(self.accounts)
        ticket = self.call(self.grok,'transfer')
        cancel(self.accounts,self.sid)
        self.request(ticket,self.data,403)
        old = self.sid
        self.begin()
        with self.assertRaises(ValueError):
            cancel(self.accounts,old)
        self.upload()
        self.request(self.call(self.dot,'transfer'))
        cancel(self.accounts,self.sid)
        with self.assertRaises(ValueError):
            self.call(self.dot,'restore_complete',integrity_ok=True,**self.proof)
        self.assertEqual(settings(self.accounts)[0],'grok')
        self.assertTrue((self.sync.root/self.sid).exists())

    def test_errors(self):
        self.request(self.call(self.grok,'transfer'),b'SQLite format 3\0bad',403)
        self.assertEqual(current(self.db)['phase'],'failed')
        self.begin()
        self.request(self.call(self.grok,'transfer'),self.data)
        self.proof['sha256']='a'*64
        self.assertEqual(self.call(self.grok,'backup_complete',**self.proof)['phase'],'failed')
        self.assertFalse(self.db.execute('SELECT 1 FROM context_slot').fetchone())
        self.begin()
        with self.db:
            self.db.execute('UPDATE context_switch SET deadline=0')
        self.sync.tick({})
        self.assertEqual(current(self.db)['reason'],'Timed out')
        self.begin()
        Sync(self.accounts)
        self.assertEqual(current(self.db)['reason'],'App restarted')
        self.begin()
        with self.db:
            self.db.execute("INSERT INTO invocation_delivery(action) VALUES ('new')")
        self.assertEqual(current(self.db)['phase'],'failed')
        self.begin()
        self.accounts.add('New','new-generation')
        self.assertEqual(current(self.db)['phase'],'failed')
        self.assertEqual(settings(self.accounts)[0],'grok')

    def result_snapshot(self,bot):
        import json
        return json.loads(bot.call_tool('automation_list',{})['content'][0]['text'])['assignment_snapshot']

    def test_v4_merge(self):
        from context_merge import merge_v4, scope_validator
        from datetime import datetime,timezone
        root=self.accounts.root
        original=root/'synthetic.db'
        incoming=root/'other.db'
        fixture(incoming)
        today=datetime.now(timezone.utc).date().isoformat()
        with closing(sqlite3.connect(original)) as db, db:
            db.execute('UPDATE turns SET israel_date=?',(today,))
            db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,
                       local_time,caller_kind,text,status,updated_at_utc,source_bot)
                       SELECT account,chat_id,'local','msg2',ts_utc,ts_epoch,israel_date,
                       local_time,caller_kind,'local only',status,updated_at_utc,'dot' FROM turns""")
        with closing(sqlite3.connect(incoming)) as db, db:
            db.execute("UPDATE turns SET text=NULL,status='deleted',israel_date=?",(today,))
        with self.assertRaises(ValueError):
            scope_validator({('person-b','fixture'):'owner-self'})(incoming)
        validate=scope_validator({('person-a','123@s.whatsapp.net'):'owner-self'})
        for name,previous,source in [('first',original,incoming),('second',root/'first',original)]:
            result=root/name
            merge_v4(previous,'dot',validate)(source,result)
            with closing(sqlite3.connect(result)) as db:
                self.assertEqual(db.execute('SELECT event_ref,status,text FROM turns ORDER BY event_ref').fetchall(),
                                 [('event','deleted',None),('local','ok','local only')])
                self.assertEqual(db.execute("SELECT count(*) FROM turns_fts WHERE turns_fts MATCH 'Test'").fetchone(),(0,))
        with closing(sqlite3.connect(original)) as db:
            self.assertEqual(db.execute("SELECT status FROM turns WHERE event_ref='event'").fetchone(),('ok',))

    def tls_receivers(self):
        from context_worker import Controller
        from http.client import HTTPSConnection
        import json, ssl, subprocess, os, secrets
        root=self.accounts.root
        cert=root/'cert.pem'
        key=root/'fixture.key'
        config=root/'fixture.cnf'
        config.write_text('[req]\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\n[ext]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:true\n')
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost',
                        '-config',str(config),'-keyout',str(key),'-out',str(cert)],check=True,stderr=subprocess.DEVNULL)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert,key)
        tokens={bot:secrets.token_hex(32) for bot in ('grok','dot')}
        server=CloudServer(0,tokens['dot'],self.dot)
        server.extra_principal=(sha256(('Bearer '+tokens['grok']).encode()).hexdigest(),self.grok)
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port=server.server_address[1]
        def rpc(bot):
            def call(tool,args):
                request=dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name=tool,arguments=args))
                with closing(HTTPSConnection('127.0.0.1',port,timeout=5)) as conn:
                    conn.request('POST','/mcp',json.dumps(request),{'Authorization':'Bearer '+tokens[bot],
                        'Content-Type':'application/json'})
                    return json.load(conn.getresponse())['result']
            return call
        with closing(sqlite3.connect(root/'synthetic.db')) as db,db:
            db.execute("UPDATE turns SET israel_date=date('now')")
        receivers={}
        for bot in tokens:
            directory=root/bot
            directory.mkdir(mode=0o700)
            receivers[bot]=Controller(bot,directory,f'https://127.0.0.1:{port}',rpc(bot),
                {('person-a','123@s.whatsapp.net'):'owner-self'},lambda path:True,root/'synthetic.db' if bot=='grok' else None)
        trust = patch.dict(os.environ,SSL_CERT_FILE=str(cert))
        trust.start()
        self.addCleanup(trust.stop)
        return receivers,server,tokens,rpc

    def test_managed_dot_external_grok_tls(self):
        self.return_tls(False)

    def test_grok_mcp_disabled(self):
        self.service()
        self.assertNotIn('context_db_grok_ready',{t['name'] for t in self.grok.list_tools()})
        with self.assertRaises(ValueError):
            self.call(self.grok,'grok_ready')
        with self.assertRaises(ValueError):
            self.service(grok_mcp_readback=True)

    def test_grok_mcp_tls(self):
        self.return_tls(True)

    def return_tls(self,mcp):
        from dataclasses import replace
        import secrets
        receivers,server,tokens,rpc = self.tls_receivers()
        worker = receivers['grok']
        service = self.service(dot_start_context=True,grok_mcp_readback=mcp)
        service.deployments.clear()
        if not mcp:
            tokens['reader'] = secrets.token_hex(32)
            service.bind('grok',server,tokens['reader'])
        def deliver(phase):
            return worker.handle(dict(kind=f'context_db_{phase}_request',switch_id=self.sid),verified=True)
        self.assertEqual(deliver('backup')['phase'],'restore')
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'verify')
        self.sync.tick({})
        self.assertEqual(self.call(self.dot,'status')['verification'],'ha_managed')
        self.acknowledge_activation()
        chat = '123@s.whatsapp.net'
        source = (self.ref,'example-generation',chat,'fresh','2'*32)
        service.record(*source,'question on Dot')
        service.record(*source,'reply from Dot','confirmed')
        self.begin('grok')
        self.sync.tick({})
        self.assertEqual(deliver('restore')['phase'],'verify')
        self.assertEqual(settings(self.accounts)[0],'dot')
        from context_readiness import ResponderVerifier
        def readback(path):
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM turns").fetchone(),(3,))
            return sha256(path.read_bytes()).hexdigest()
        import subprocess
        def cold(path):
            return subprocess.check_output([sys.executable,'-c','''from pathlib import Path
from hashlib import sha256
import sqlite3, sys
with sqlite3.connect(Path(sys.argv[1]).as_uri()+'?mode=ro',uri=True) as db:
    assert db.execute("SELECT count(*) FROM turns").fetchone()==(3,)
    assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
    opened = Path(db.execute("PRAGMA database_list").fetchone()[2])
    print(sha256(opened.read_bytes()).hexdigest())
''',str(path)],text=True).strip()
        if mcp:
            reader = ResponderVerifier(worker.origin,None,cold)
            status = self.call(self.grok,'status')
            self.assertEqual(status['verification'],'grok_mcp')
            self.assertIn('accounts',worker._assignment())
            proof = {k:status[k] for k in ('switch_id','source_revision','sha256','staged_sha256')}
            proof.update(reopened=True,integrity_ok=True)
            for key,value in dict(sha256='f'*64,staged_sha256='e'*64,source_revision=-1,
                                  switch_id='d'*64,reopened=False,integrity_ok=False).items():
                with self.assertRaises(ValueError):
                    self.call(self.grok,'grok_ready',**dict(proof,**{key:value}))
            with self.assertRaises(ValueError):
                replace(reader,readback=lambda path:'0'*64).verify(worker,self.sid)
            self.assertEqual(settings(self.accounts)[0],'dot')
        else:
            reader = ResponderVerifier(worker.origin,lambda:tokens['reader'],readback)
            for invalid in (replace(reader,origin='https://unexpected.invalid'),
                            replace(reader,credential=lambda:tokens['grok']),
                            replace(reader,readback=lambda path:'0'*64)):
                with self.assertRaisesRegex(ValueError,'readiness not confirmed') as caught:
                    invalid.verify(worker,self.sid)
                self.assertNotIn(tokens['reader'],str(caught.exception))
                self.assertEqual(settings(self.accounts)[0],'dot')
            for key in ('sha256','switch_id','source_revision'):
                fake = dict(self.call(self.grok,'status'),canary='a'*64)
                fake[key] = 'f'*64
                with patch.object(ResponderVerifier,'_exchange',return_value=fake) as calls:
                    with self.assertRaises(ValueError):
                        reader.verify(worker,self.sid)
                    self.assertEqual(calls.call_count,1)
        staged_digest = readback(worker.verified_stage(self.sid)[1])
        if mcp:
            submit = worker._call
            submitted = []
            def lost_reply(instance,name,args):
                result = submit(name,args)
                if name=='context_db_grok_ready':
                    submitted.append(name)
                    raise TimeoutError
                return result
            with patch.object(type(worker),'_call',lost_reply):
                result = reader.verify(worker,self.sid)
            self.assertEqual(submitted,['context_db_grok_ready'])
        else:
            result = reader.verify(worker,self.sid)
        self.assertEqual(set(result),{'switch_id','phase','bytes','sha256'})
        self.assertEqual(result['phase'],'complete')
        with self.assertRaises(ValueError):
            reader.verify(worker,self.sid)
        worker.activate(self.sid)
        committed = self.sid
        worker = replace(worker,expected_switch=lambda:committed)
        selected = worker.database_path()
        self.assertNotEqual(selected,worker.database)
        # A fresh process must independently reopen the same selected file before ack.
        restarted = replace(reader,readback=cold)
        for invalid,digest in ((replace(worker,expected_switch=None),staged_digest),
                               (replace(worker,expected_switch=lambda:'f'*64),staged_digest),
                               (worker,'0'*64)):
            with self.assertRaisesRegex(ValueError,'keep traffic fenced'):
                restarted.confirm_selection(invalid,committed,digest)
        with self.assertRaises(ValueError):
            replace(reader,readback=lambda path:'f'*64).confirm_selection(worker,committed,staged_digest)
        snapshot = worker._assignment()
        with patch.object(type(worker),'_assignment',side_effect=[snapshot,dict(snapshot,direct_responder='dot')]):
            with self.assertRaises(ValueError):
                restarted.confirm_selection(worker,committed,staged_digest)
        wal = selected.with_name(selected.name+'-wal')
        wal.write_bytes(b'uncommitted-sidecar')
        try:
            with self.assertRaises(ValueError):
                restarted.confirm_selection(worker,committed,staged_digest)
        finally:
            wal.unlink()
        receipt = restarted.confirm_selection(worker,committed,staged_digest)
        self.assertEqual(receipt,dict(switch_id=committed,revision=snapshot['revision'],readback_verified=True))
        if mcp:
            args = dict(revision=snapshot['revision'],switch_id=self.sid)
            for extra in ({},dict(selected_sha256='f'*64)):
                with self.assertRaises(ValueError):
                    self.grok.call_tool('automation_assignment_ack',dict(args,**extra))
            self.grok.call_tool('automation_assignment_ack',dict(args,selected_sha256=staged_digest))
        else:
            self.acknowledge_activation()
        with self.assertRaises(ValueError):
            restarted.confirm_selection(worker,committed,staged_digest)
        backup = worker.backup('9'*64)
        self.assertEqual(backup['phase'],'backed_up')
        self.assertEqual(settings(self.accounts)[0],'grok')
        for path in (selected,self.sync.root/backup['switch_id']):
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                self.assertEqual(db.execute('SELECT role,text FROM turns ORDER BY ts_epoch,id').fetchall(),
                    [('user','בדיקה Test'),('user','question on Dot'),('assistant','reply from Dot')])

        # A cold host with an empty worker volume must never reuse the original.
        worker.root.rename(worker.root.with_name('offline-worker'))
        worker.root.mkdir(mode=0o700)
        with self.assertRaisesRegex(ValueError,'selection mismatch'):
            worker.backup('8'*64)
        self.assertEqual(current(self.db)['sid'],backup['switch_id'])

    def test_tls_receivers(self):
        from context_worker import slack_wake
        receivers,_,_,_ = self.tls_receivers()
        root = self.accounts.root
        for source,target in [('grok','dot'),('dot','grok')]:
            if target=='grok':
                self.acknowledge_activation()
                self.begin(target)
            for bot,phase in [(source,'backup'),(target,'restore')]:
                payload=(dict(kind=f'context_db_{phase}_request',switch_id=self.sid) if bot=='grok'
                         else f'DOT-HA-CONTEXT\nphase={phase}\nswitch_id={self.sid}')
                with self.assertRaises(ValueError):
                    receivers[bot].handle(payload,verified=False)
                if bot=='dot':
                    event=dict(type='message',bot_id='dummy-bot',channel='fixture',text=payload)
                    def deliver(message):
                        return slack_wake(receivers[bot],dict(type='event_callback',team_id='test',event=message),
                            subscription_verified=True,publisher=('test','fixture','dummy-bot'))
                    for invalid in [dict(event,thread_ts='1'),dict(event,bot_id='wrong'),dict(event,text=payload+'\nextra')]:
                        with self.assertRaises(ValueError):
                            deliver(invalid)
                    result=deliver(event)
                else:
                    result=receivers[bot].handle(payload,verified=True)
                self.assertEqual(result['phase'],'restore' if bot==source else 'verify')
                if phase=='restore':
                    self.ready(bot,receivers[bot])
                self.assertEqual(settings(self.accounts)[0],bot)
                with self.assertRaises(ValueError):
                    receivers[bot].handle(payload,verified=True)
            with closing(sqlite3.connect(root/target/'active.sqlite')) as db:
                self.assertEqual(db.execute('SELECT text FROM turns').fetchall(),[('בדיקה Test',)])

    def test_dashboard_backup_interval(self):
        from context_repository import backup_hours, save_interval
        from responder_settings_views import panels
        from types import SimpleNamespace
        server = SimpleNamespace(accounts=self.accounts,form_token='test')
        with self.assertRaises(ValueError):
            save_interval(self.accounts,'24','0')
        cancel(self.accounts,self.sid)
        before = self.result_snapshot(self.grok)
        for invalid in ('-1','8761','1.5','1e3','', ' 1'):
            with self.assertRaises(ValueError):
                save_interval(self.accounts,invalid,'0')
        save_interval(self.accounts,'24','0')
        self.assertIn('Setup required',panels(server,translate))
        with self.assertRaises(ValueError):
            save_interval(self.accounts,'3','0')
        service = self.service(managed=())
        service.backup_hours = 12
        with closing(self.accounts.connect()) as fresh:
            self.assertEqual(backup_hours(fresh,service),24)
        self.assertIn('Waiting for first backup',panels(server,translate))
        save_interval(self.accounts,'0','24')
        self.assertEqual(backup_hours(self.db,service),0)
        self.assertEqual(before,self.result_snapshot(self.grok))

    def test_switch_blocked_without_disabling_backup(self):
        from responder_settings_views import panels
        from types import SimpleNamespace
        cancel(self.accounts,self.sid)
        server = SimpleNamespace(accounts=self.accounts,form_token='test')
        self.accounts.require_context_sync = True
        self.assertIn('Configure private context readers',panels(server,translate))
        self.service(managed=())
        page = panels(server,translate,selected='dot')
        self.assertIn('fieldset class="bot-choice" disabled',page)
        self.assertIn('value="grok" checked',page)
        self.assertIn('disabled aria-describedby="switch-reason">Switch responder',page)
        self.assertNotIn('id="switch-confirm"',page)
        self.assertIn('Backup only.',page)
        self.assertIn('action="context-backup"',page)
        self.assertIn('data-locked="0"',page)
        self.service()
        page = panels(server,translate)
        self.assertIn('data-popup="switch-confirm"',page)
        self.assertIn('data-target="dot"',page)
        self.assertIn('Pinned automations stay',page)
        self.assertNotIn('switch-reason',page)
        self.assertNotIn('fieldset class="bot-choice" disabled',page)

    def test_manual_backup_wakes_once_without_switch(self):
        from responder import ResponderStatus
        from responder_settings_views import panels
        from types import SimpleNamespace
        server = SimpleNamespace(accounts=self.accounts,form_token='test')
        cancel(self.accounts,self.sid)
        before = self.result_snapshot(self.grok)
        stamp = ResponderStatus.read(self.db).review_stamp
        with self.assertRaises(ValueError):
            self.sync.request_backup(stamp)
        page = panels(server,translate)
        self.assertNotIn('action="context-backup"',page)
        self.assertIn('disabled aria-describedby="backup-reason">Back up now',page)
        self.assertIn('Connect the GrokBot backup service',page)
        from sync_view_model import SyncViewModel
        model = SyncViewModel(current(self.db))
        self.assertNotEqual(model.dashboard_stamp('first'),model.dashboard_stamp('restart'))
        self.service(managed=())
        self.assertIn('action="context-backup"',panels(server,translate))
        self.sid = self.sync.request_backup(stamp)
        self.assertNotIn('action="context-backup"',panels(server,translate))
        with patch('responder_transport.post_webhook') as wake:
            self.sync.tick({})
            self.sync.tick({})
            wake.assert_called_once_with('url','secret',dict(kind='context_db_backup_request',switch_id=self.sid))
        self.request(self.call(self.grok,'transfer'),self.data)
        self.proof['switch_id'] = self.sid
        self.assertEqual(self.call(self.grok,'backup_complete',**self.proof)['phase'],'backed_up')
        with self.assertRaises(ValueError):
            self.sync.request_backup(stamp)
        self.assertEqual(before,self.result_snapshot(self.grok))
        self.assertEqual(self.db.execute('SELECT sid FROM context_slot').fetchone(),(self.sid,))

    def test_scheduled_grok_backup_once(self):
        cancel(self.accounts,self.sid)
        service = self.service(managed=())
        self.sync.schedule_backup()
        self.assertIsNone(self.db.execute('SELECT 1 FROM context_backup_clock').fetchone())
        from context_repository import save_interval
        save_interval(self.accounts,'24','0')
        self.sync.schedule_backup()
        self.assertEqual(current(self.db)['phase'],'cancelled')
        self.assertIsNone(self.db.execute('SELECT 1 FROM context_backup_clock').fetchone())
        with self.db:
            self.db.execute('INSERT INTO context_backup_clock VALUES(1,unixepoch()-86401)')
        self.sync.schedule_backup()
        self.assertEqual(current(self.db)['phase'],'cancelled')
        self.sid = self.grok.call_tool('context_db_backup_start',dict(request_id='1'*64))['structuredContent']['switch_id']
        self.proof['switch_id'] = self.sid
        self.request(self.call(self.grok,'transfer'),self.data)
        self.assertEqual(self.call(self.grok,'backup_complete',**self.proof)['phase'],'backed_up')
        with self.db:
            self.db.execute('UPDATE context_backup_clock SET last_attempt=unixepoch()-86401')
        self.sync.schedule_backup()
        self.assertEqual(current(self.db)['phase'],'backed_up')
        with self.db:
            self.db.execute('UPDATE context_slot SET updated=unixepoch()-86401')
        self.sync.schedule_backup()
        s = current(self.db)
        self.assertEqual((s['source'],s['target'],s['phase']),('grok','grok','backup'))
        with patch('responder_transport.post_webhook') as wake:
            self.sync.tick({})
            self.sync.schedule_backup()
            self.sync.tick({})
            wake.assert_called_once_with('url','secret',dict(kind='context_db_backup_request',switch_id=s['sid']))
        cancel(self.accounts,s['sid'])
        self.sync.schedule_backup()
        self.assertEqual(current(self.db)['phase'],'cancelled')

    def test_reaction_target_record(self):
        from datetime import datetime, timezone, timedelta
        service = self.stage_dot()
        self.readers['dot'].call_tool('context_db_ready',self.probe())
        chat = '123@s.whatsapp.net'
        stamp = datetime.now(timezone.utc)-timedelta(minutes=5)
        target = dict(chat_jid=chat,id='source',text='original message',
                      timestamp=stamp.isoformat(),sender_name='Example writer')
        def record(key,**fields):
            service.record(self.ref,'example-generation',chat,'source',key*32,'🔔',reaction=dict(target,**fields))
        record('a')
        record('a')
        record('b',chat_jid='other')
        record('c',deleted=True)
        record('d',text='')
        record('e',sender_name=None)
        record('f',id='other')
        with closing(sqlite3.connect(service.path(self.db,'dot'))) as db:
            rows = db.execute("SELECT message_id,text,requester_name,ts_epoch FROM turns WHERE message_id='source' ORDER BY id").fetchall()
            self.assertEqual(rows,[('source','original message',name,stamp.timestamp()) for name in ('Example writer',None)])

    def test_managed_dot_skips_daily_backup_even_after_ack(self):
        service = self.stage_dot()
        self.readers['dot'].call_tool('context_db_ready',self.probe())
        service.backup_hours = 24
        with self.db:
            self.db.execute('UPDATE context_slot SET updated=unixepoch()-86401')
        self.sync.schedule_backup()
        self.assertEqual(current(self.db)['phase'],'complete')
        with self.db:
            self.db.execute("UPDATE assignment_sync SET ack_revision=(SELECT max(revision) FROM assignment_wakes) WHERE bot='dot'")
        before = self.result_snapshot(self.dot)
        slot = self.db.execute('SELECT * FROM context_slot').fetchone()
        self.sync.schedule_backup()
        service.record(self.ref,'example-generation','123@s.whatsapp.net','msg','4'*32,'concurrent turn')
        with patch('responder_transport.post_webhook') as wake, patch('slack_transport.post_signal') as signal:
            self.sync.tick({})
            wake.assert_not_called()
            signal.assert_not_called()
        self.assertEqual(current(self.db)['phase'],'complete')
        self.assertEqual(self.db.execute('SELECT * FROM context_slot').fetchone(),slot)
        with closing(sqlite3.connect(service.path(self.db,'dot'))) as db:
            self.assertEqual(db.execute('SELECT text FROM turns WHERE event_ref=?',('4'*32,)).fetchone(),('concurrent turn',))
        self.assertEqual(before,self.result_snapshot(self.dot))

    def test_backup_without_handoff(self):
        from context_worker import Controller
        name = 'context_db_backup_start'
        request = dict(request_id='a'*64)
        self.assertNotIn(name,[t['name'] for t in self.grok.list_tools()])
        self.service(managed=())
        self.assertIn(name,[t['name'] for t in self.grok.list_tools()])
        self.assertNotIn(name,[t['name'] for t in self.dot.list_tools()])
        with self.assertRaises(ValueError):
            self.grok.call_tool(name,request)
        cancel(self.accounts,self.sid)
        live = self.result_snapshot(self.grok)
        root = self.accounts.root/'private'
        root.mkdir(mode=0o700)
        worker = Controller('grok',root,'https://fixture.invalid',self.grok.call_tool,
            self.sync.service.scopes,lambda p:True,self.accounts.root/'synthetic.db')
        with patch('context_handoff.HTTPSConnection',side_effect=lambda *a,**kw: HTTPConnection(*self.server.server_address,timeout=4)):
            result = worker.backup(request['request_id'])
            self.assertEqual(result['phase'],'backed_up')
            self.assertEqual(worker.backup(request['request_id']),result)
        self.assertEqual(list(root.iterdir()),[])
        with patch('responder_transport.post_webhook') as wake:
            self.sync.tick({})
            wake.assert_not_called()
        self.assertEqual(live,self.result_snapshot(self.grok))
        self.assertEqual(self.db.execute('SELECT sid,digest FROM context_slot').fetchone(),
                         (result['switch_id'],result['sha256']))
        self.sid = self.grok.call_tool(name,dict(request_id='b'*64))['structuredContent']['switch_id']
        with self.assertRaises(ValueError):
            self.grok.call_tool(name,request)
        with self.assertRaises(ValueError):
            self.call(self.dot,'transfer')
        self.request(self.call(self.grok,'transfer'),b'not a database',403)
        self.sync.tick({})
        self.assertEqual(current(self.db)['phase'],'failed')
        self.assertEqual(self.db.execute('SELECT sid FROM context_slot').fetchone(),(result['switch_id'],))
        self.assertTrue((self.sync.root/result['switch_id']).is_file())
        self.assertEqual(live,self.result_snapshot(self.grok))

    def test_damaged_upload_before_completion_preserves_last_good(self):
        self.service(managed=())
        self.upload()
        cancel(self.accounts,self.sid)
        saved = self.db.execute('SELECT * FROM context_slot').fetchone()
        good = self.sync.root/self.sid
        for key in ('a','b'):
            result = self.grok.call_tool('context_db_backup_start',dict(request_id=key*64))
            self.sid = result['structuredContent']['switch_id']
            self.request(self.call(self.grok,'transfer'),self.data)
            path = self.sync.root/self.sid
            if key=='a':
                path.unlink()
            else:
                path.write_bytes(self.data[:-1]+bytes([self.data[-1]^1]))
            proof = dict(self.proof,switch_id=self.sid)
            self.assertEqual(self.call(self.grok,'backup_complete',**proof)['phase'],'failed')
            self.sync.tick({})
            self.assertEqual(self.db.execute('SELECT * FROM context_slot').fetchone(),saved)
            self.assertEqual(good.read_bytes(),self.data)
            self.assertEqual(settings(self.accounts)[0],'grok')

    def test_cancel_during_backup_readback(self):
        self.request(self.call(self.grok,'transfer'),self.data)
        verify = self.sync.transport.verify_upload
        def interrupt(snapshot):
            stamp = verify(snapshot)
            cancel(self.accounts,self.sid)
            return stamp
        with patch.object(self.sync.transport,'verify_upload',side_effect=interrupt):
            with self.assertRaisesRegex(ValueError,'Inactive context transfer'):
                self.call(self.grok,'backup_complete',**self.proof)
        self.assertEqual(current(self.db)['phase'],'cancelled')
        self.assertIsNone(self.db.execute('SELECT sid FROM context_slot').fetchone())
        self.assertEqual(settings(self.accounts)[0],'grok')

    def test_bad_layout_preserves_verified_slot(self):
        self.service()
        self.upload()
        cancel(self.accounts,self.sid)
        saved = self.db.execute('SELECT * FROM context_slot').fetchone()
        for i,ddl in enumerate(['ALTER TABLE turns DROP COLUMN updated_at_utc',
                                'CREATE TABLE unrelated(private_notes TEXT)']):
            with self.subTest(ddl=ddl):
                path = self.accounts.root/f'invalid-{i}.sqlite'
                path.write_bytes(self.data)
                with closing(sqlite3.connect(path)) as db, db:
                    db.execute('DROP INDEX idx_turns_chat_updated')
                    db.execute(ddl)
                    self.assertEqual(db.execute('PRAGMA quick_check').fetchone(),('ok',))
                self.sid = self.grok.call_tool('context_db_backup_start',
                    dict(request_id=str(i)*64))['structuredContent']['switch_id']
                self.request(self.call(self.grok,'transfer'),path.read_bytes(),403)
                self.sync.tick({})
                self.assertEqual(self.db.execute('SELECT * FROM context_slot').fetchone(),saved)
                self.assertEqual((self.sync.root/saved[1]).read_bytes(),self.data)
                self.assertFalse((self.sync.root/self.sid).exists())

    def test_scope_refusal_before_upload_preserves_last_good(self):
        from context_handoff import HistoryScopeError
        from context_worker import Controller
        self.service()
        self.upload()
        cancel(self.accounts,self.sid)
        saved = self.db.execute('SELECT * FROM context_slot').fetchone()
        root = self.accounts.root/'private'
        root.mkdir(mode=0o700)
        worker = Controller('grok',root,'https://fixture.invalid',self.grok.call_tool,
                            {},lambda p:True,self.accounts.root/'synthetic.db')
        with patch('context_handoff.HTTPSConnection') as transport:
            with self.assertRaises(HistoryScopeError):
                worker.backup('f'*64)
            transport.assert_not_called()
        self.sid = current(self.db)['sid']
        result = self.call(self.grok,'status')
        self.assertEqual((result['phase'],result['reason']),('failed','scope_review'))
        self.sync.tick({})
        self.assertEqual(self.db.execute('SELECT * FROM context_slot').fetchone(),saved)
        self.assertEqual((self.sync.root/saved[1]).read_bytes(),self.data)
        self.assertEqual(settings(self.accounts)[0],'grok')
        self.assertEqual(list(root.iterdir()),[])

    def test_inactive_and_out_of_scope_backup(self):
        cancel(self.accounts,self.sid)
        self.service()
        name = 'context_db_backup_start'
        with self.db:
            self.db.execute("UPDATE responder SET mode='dot'")
        with self.assertRaises(ValueError):
            self.grok.call_tool(name,dict(request_id='a'*64))
        with self.db:
            self.db.execute("UPDATE responder SET mode='grok'")
        self.sid = self.grok.call_tool(name,dict(request_id='c'*64))['structuredContent']['switch_id']
        with self.assertRaises(ValueError):
            self.call(self.grok,'failed',switch_id=self.sid,reason='not-a-public-category')
        path = self.accounts.root/'synthetic.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE chats SET chat_id='456@s.whatsapp.net'")
        self.request(self.call(self.grok,'transfer'),path.read_bytes(),403)
        self.assertIsNone(self.db.execute('SELECT sid FROM context_slot').fetchone())
        self.assertEqual(self.call(self.grok,'status')['reason'],'scope_review')

    def test_standalone_account_backup(self):
        from account_inventory import stamp
        from context_service import ContextService
        cancel(self.accounts,self.sid)
        self.dot.local_generations[self.ref] = 'example-generation'
        owner = '123@s.whatsapp.net'
        entry = dict(account=self.ref,generation_stamp=stamp(self.ref,'example-generation'),self_only=False)
        def setup(items,**extra):
            return ContextService(self.sync,dict(managed=[],backup_accounts=items)|extra,
                                  catalog=self.dot,resolve_self=lambda ref:owner)
        for items in ([],[entry,entry],[dict(entry,self_only=0)],[dict(entry,generation_stamp='old')]):
            with self.assertRaises(ValueError):
                setup(items)
        for extra in (dict(managed=['dot']),dict(backup_scopes=[]),dict(all_linked_chats=True),
                      dict(reader_tokens={}),dict(scopes=[])):
            with self.assertRaises(ValueError):
                setup([entry],**extra)
        service = setup([entry])
        self.assertFalse(service.managed or service.all_linked or service.scopes or service.deployments)
        other = self.accounts.add('Other','another-generation')
        self.dot.local_generations[other] = 'another-generation'
        self.assertEqual(service.generations,{self.ref:'example-generation'})
        path = self.accounts.root/'synthetic.db'
        for i,ref in enumerate((self.ref,other)):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM chats WHERE chat_scope='group'")
                db.execute("INSERT INTO chats(account,chat_id,chat_scope,created_at_utc,updated_at_utc) VALUES (?,'888@g.us','group','t','t')",(ref,))
            self.sid = self.grok.call_tool('context_db_backup_start',dict(request_id=str(i)*64))['structuredContent']['switch_id']
            self.request(self.call(self.grok,'transfer'),path.read_bytes(),403 if i else 200)
            if not i:
                cancel(self.accounts,self.sid)
        self.dot.paired_phones = {self.ref:True}
        with self.assertRaises(ValueError):
            setup([entry])
        setup([dict(entry,self_only=True)])

    def test_standalone_exact_backup(self):
        from account_inventory import stamp
        from context_service import ContextService
        cancel(self.accounts,self.sid)
        owner, group = '123@s.whatsapp.net','555@g.us'
        def entry(chat,scope):
            return dict(account=self.ref,generation_stamp=stamp(self.ref,'example-generation'),
                        chat_sha256=sha256(chat.encode()).hexdigest(),scope=scope)
        entries = [entry(owner,'owner-self'),entry(group,'group')]
        def setup(items,**extra):
            return ContextService(self.sync,dict(managed=[],backup_scopes=items)|extra,
                                  catalog=self.dot,resolve_self=lambda ref:owner)
        for items in ([],entries*2,[entry('456@s.whatsapp.net','owner-self')],
                      [entry(owner,'dm')],[dict(entries[0],generation_stamp='stale')]):
            with self.assertRaises(ValueError):
                setup(items)
        for extra in (dict(managed=['dot']),dict(all_linked_chats=True),dict(reader_tokens={}),dict(scopes=[])):
            with self.assertRaises(ValueError):
                setup(entries,**extra)
        service = setup(entries)
        from responder import FormError
        self.accounts.require_context_sync = True
        with self.assertRaisesRegex(FormError,'Configure private context readers'):
            save(self.accounts,'dot','','')
        self.assertEqual(settings(self.accounts)[0],'grok')
        self.assertFalse(service.managed or service.scopes or service.deployments)
        self.assertNotIn('context_db_search',[t['name'] for t in self.dot.list_tools()])
        path = self.accounts.root/'synthetic.db'
        before = self.result_snapshot(self.grok)
        for i,groups in enumerate(((group,),('888@g.us',),(),(group,'888@g.us'))):
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("DELETE FROM chats WHERE chat_scope='group'")
                for chat in groups:
                    db.execute("INSERT INTO chats(account,chat_id,chat_scope,created_at_utc,updated_at_utc) VALUES (?,?,'group','t','t')",(self.ref,chat))
            self.sid = self.grok.call_tool('context_db_backup_start',dict(request_id=str(i)*64))['structuredContent']['switch_id']
            data = path.read_bytes()
            self.request(self.call(self.grok,'transfer'),data,403 if i else 200)
            if not i:
                self.assertEqual(self.call(self.grok,'backup_complete',switch_id=self.sid,
                    sha256=sha256(data).hexdigest(),bytes=len(data),schema_version=4)['phase'],'backed_up')
                good = self.sid
            else:
                self.assertEqual(self.call(self.grok,'status')['reason'],'scope_review')
            self.assertEqual(self.db.execute('SELECT sid FROM context_slot').fetchone(),(good,))
            self.assertEqual(before,self.result_snapshot(self.grok))

    def test_standby_controllers(self):
        from context_handoff import run_controller
        from context_merge import merge_v4,scope_validator
        root=self.accounts.root
        def scope(path):
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM turns').fetchone(),(1,))
        with closing(sqlite3.connect(root/'synthetic.db')) as db, db:
            db.execute("UPDATE turns SET israel_date=date('now')")
        def run(bot,stage):
            name = 'dot' if bot is self.dot else 'grok'
            def call(tool,args):
                value = bot.call_tool(tool,args)['structuredContent']
                if tool=='context_db_restore_complete':
                    raise TimeoutError('lost completion')
                return value
            def assignment():
                return self.result_snapshot(bot)
            working=root/name
            working.mkdir(mode=0o700)
            return run_controller(bot=name,sid=self.sid,phase=stage,root=working,
                origin='https://fixture.invalid',call=call,assignment=assignment,
                validate_scope=scope,source=root/'synthetic.db',
                merge=merge_v4(None,name,scope_validator({('person-a','123@s.whatsapp.net'):'owner-self'})))
        with patch('context_handoff.HTTPSConnection',side_effect=lambda *a,**kw: HTTPConnection(*self.server.server_address,timeout=4)):
            self.assertEqual(run(self.grok,'backup')['phase'],'restore')
            self.assertEqual(run(self.dot,'restore')['phase'],'verify')
            self.ready('dot')
            from context_handoff import activate
            activate(root/'dot',self.sid,'dot',self.call(self.dot,'status'),self.result_snapshot(self.dot),validate_scope=scope)
        scope(root/'dot'/'active.sqlite')

    def test_worker_roundtrip(self):
        from context_handoff import Handoff as Worker, activate, successor
        from time import sleep
        root = self.accounts.root
        source = root/'synthetic.db'
        stage = root/'target'
        backup = root/'source'
        stage.mkdir(mode=0o700)
        backup.mkdir()

        def scope(path):
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT text FROM turns').fetchall(),[('בדיקה Test',)])
                for term in ['בדיקה','Test']:
                    self.assertEqual(db.execute('SELECT count(*) FROM turns_fts WHERE turns_fts MATCH ?', (term,)).fetchone(),(1,))

        with patch('context_handoff.HTTPSConnection',side_effect=lambda *a,**kw: HTTPConnection(*self.server.server_address,timeout=4)):
            sender = Worker(backup,'https://fixture.invalid',self.sid,'backup')
            grant = self.grok.call_tool('context_db_transfer',sender.challenge())['structuredContent']
            proof = sender.exchange(grant,source=source,validate_scope=scope)
            self.call(self.grok,'backup_complete',**proof)
            receiver = Worker(stage,'https://fixture.invalid',self.sid,'restore')
            grant = self.dot.call_tool('context_db_transfer',receiver.challenge())['structuredContent']
            proof = receiver.exchange(grant,validate_scope=scope)
            ack = receiver.stage(proof,merge=successor(None,None),validate_scope=scope)
            self.assertFalse((stage/'active.sqlite').exists())
            assignment = dict(default='dot',caller='dot',revision=1)
            with self.assertRaises(ValueError):
                activate(stage,self.sid,'dot',self.call(self.dot,'status'),assignment,validate_scope=scope)
            for _ in range(30):
                if self.call(self.dot,'status')['transferred']:
                    break
                sleep(.01)
            self.call(self.dot,'restore_complete',**ack)
            self.ready('dot')
            path=stage/self.sid/'ready.sha256'
            good=path.read_text()
            path.write_text('0'*64)
            with self.assertRaises(ValueError):
                activate(stage,self.sid,'dot',self.call(self.dot,'status'),assignment,validate_scope=scope)
            self.assertFalse((stage/'active.sqlite').exists())
            path.write_text(good)
            activate(stage,self.sid,'dot',self.call(self.dot,'status'),assignment,validate_scope=scope)
            scope(stage/'active.sqlite')
            with self.assertRaises(ValueError):
                successor(source,'a'*64)(receiver.file,stage/'second.sqlite')

    def test_stale_dashboard_and_bad_challenge(self):
        from responder import ResponderStatus
        from assignments import select
        stamp=ResponderStatus.read(self.db).review_stamp
        with self.assertRaises(ValueError):
            select(self.accounts,'example','default','0')
        ticket=self.call(self.grok,'transfer')
        self.request(dict(ticket,bearer='0'*64),self.data,403)
        self.request(ticket,self.data)
        cancel(self.accounts,self.sid)
        with self.assertRaises(ValueError):
            save(self.accounts,'dot','','',expected=stamp)
        self.assertEqual(current(self.db)['phase'],'cancelled')

    def test_identity_rejected(self):
        path=self.accounts.root/'synthetic.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE turns SET requester_id='invalid'")
        self.request(self.call(self.grok,'transfer'),path.read_bytes(),403)
        self.assertEqual(current(self.db)['phase'],'failed')
        self.assertIsNone(self.db.execute('SELECT sid FROM context_slot').fetchone())

    def test_cancel_during_upload(self):
        from unittest.mock import Mock
        ticket=self.call(self.grok,'transfer')
        request=Mock(command='PUT',headers={'Authorization':'Bearer '+ticket['bearer'],'Content-Length':str(len(self.data))})
        def interrupted(size):
            cancel(self.accounts,self.sid)
            return self.data[:size]
        request.rfile.read.side_effect=interrupted
        with self.assertRaises(ValueError):
            self.sync.stream(request)
        self.sync.tick({})
        self.assertFalse((self.sync.root/self.sid).exists())
        self.assertEqual(current(self.db)['phase'],'cancelled')

    def test_assignment_change(self):
        self.upload()
        self.request(self.call(self.dot,'transfer'))
        with self.db:
            self.db.execute('UPDATE assignment_wakes SET revision=revision+1')
        with self.assertRaises(ValueError):
            self.call(self.dot,'restore_complete',integrity_ok=True,**self.proof)
        self.assertEqual(current(self.db)['phase'],'failed')
        self.assertEqual(settings(self.accounts)[0],'grok')

    def test_notifications_once(self):
        with patch('responder_transport.post_webhook') as grok, patch('slack_transport.post_signal') as dot:
            for _ in range(2):
                self.sync.tick({})
            grok.assert_called_once_with('url','secret',dict(kind='context_db_backup_request',switch_id=self.sid))
            self.upload()
            for _ in range(2):
                self.sync.tick({'example':{'signal':{'webhook':'fake'}}})
            dot.assert_called_once_with('fake','DOT-HA-CONTEXT','','',context_notice=('restore',self.sid))
            self.assertEqual(self.call(self.dot,'failed')['phase'],'failed')


if __name__=='__main__':
    unittest.main()
