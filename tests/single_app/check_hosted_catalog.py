"""Exercise each published hosted tool through HA with isolated accounts and simulated providers."""
from contextlib import closing
from datetime import datetime, timezone
import base64
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
import chat_permissions
from codex_sends import WorkerTextClient
from grok_runtime import GrokRuntime
from invoked_approval import InvokedApprovals
from named_archive import query
from scoped_endpoint import NativeScopedClient, configured_catalog
from worker_signals import InvocationSourceSocket
from workers import Workers


CHAT = {'person-a': '101@g.us', 'person-b': '202@g.us'}
AUTO = 'AUTO_' + 'A' * 24
JOB = 'media_' + 'a' * 32
POLL = dict(question='בדיקה?', options=['ראשון', 'שני'], multiple=True)
IMAGE = dict(kind='image', mime_type='image/jpeg', data='/9j/')
DRIVE = dict(request_key='fixture-document', filename='Meeting notes (final).pdf', mime_type='application/pdf',
             caption='Fixture', size=12, sha256='a'*64)
NATIVE = set('drive_begin drive_commit drive_status group_info list_messages message_context '
             'send_media send_message send_poll typing'.split())


class WhisperResponseTest(unittest.TestCase):
    def recognize(self, response):
        from whisper_client import recognize
        with patch('whisper_client.socket.create_connection') as connect:
            sock = connect.return_value.__enter__.return_value
            sock.makefile.return_value = BytesIO(response)
            return recognize(b'pcm', 'he')

    def test_complete_inline_and_split_replies(self):
        body = json.dumps({'text': ' שלום '}, ensure_ascii=False).encode('utf-8')
        header = json.dumps({'type': 'transcript', 'data_length': len(body)}).encode()
        for frame in (header + b'\n' + body, b'{"type":"transcript","data":' + body + b'}\n'):
            with self.subTest(frame=frame):
                self.assertEqual(self.recognize(frame), {'language': 'he', 'transcript': 'שלום'})

    def test_incomplete_reply_cannot_supply_a_transcript(self):
        from whisper_client import TranscriptionError
        body = b'{"text":"hello"}'
        header = json.dumps({'type': 'transcript', 'data_length': len(body) + 1}).encode()
        for frame in (header + b'\n' + body, b'{"type":"transcript","data":' + body + b'}'):
            with self.subTest(frame=frame), self.assertRaisesRegex(TranscriptionError, 'WHISPER_RESPONSE_UNAVAILABLE'):
                self.recognize(frame)


class HostedCatalog(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.accounts = Accounts(root)
        chat_permissions.initialize(self.accounts)
        self.jobs = {}
        self.events = {}
        self.voice_quotes = set()
        self.progress_edits = []
        self.text_sends = []
        self.approvals = {}
        self.archives = {}
        profiles = {}
        routes = []
        sessions = {}
        self.exercised = set()
        self.nested = set()
        self.now = int(time.time())
        for index, (ref, jid) in enumerate(CHAT.items()):
            self.assertEqual(self.accounts.add(ref, ref), ref)
            rules = [dict(tool=op, argument_scope='constrained', arguments={field:[jid]})
                     for op,field in [('list_messages','chat_jid'), ('message_context','chat_jid'),
                                      ('typing','chat_jid'), ('send_message','recipient')]]
            profiles[ref] = dict(notice_edit_key="ab"*32,token=str(index+1)*48, policy=json.dumps(dict(account=ref,grants=rules)),
                                 signal={'invocation_names':'Assistant'}, send_recipients=[jid],
                                 cloud_write_preflight=True, invocation_source_events=True,
                                 invocation_routes={jid:dict(automation='fixture',editable=False,quote_required=True)})
            (root/'account-config'/ref).mkdir(parents=True)
            (root/'account-config'/ref/'slack-watch-chats.json').write_text(json.dumps({AUTO:jid}))
            ops = NATIVE | {'approve_invoked_chat', 'resolve_chat_by_name', 'named_chat_read_status',
                            'invocation_start', 'invocation_finish'}
            if ref == 'person-a':
                # This production route still names a pilot reader absent from native discovery.
                ops |= {'account_permissions','edit_message','drive_report_upload','message_reactions'}
            routes.append(dict(ref=ref, tools=sorted(ops)))
            sessions[ref] = SimpleNamespace(process=SimpleNamespace(poll=lambda:None),token=ref*8)
            archive = sqlite3.connect(':memory:', check_same_thread=False)
            self.addCleanup(archive.close)
            archive.executescript('CREATE TABLE chats(jid,name); CREATE TABLE messages(seq INTEGER,chat_jid,'
                'message_id,text,timestamp,edited_at,deleted,expires_at,from_me,sender_jid,forwarded);')
            archive.execute('INSERT INTO chats VALUES(?,?)',(jid,'Fixture'))
            archive.execute('INSERT INTO messages VALUES(1,?,?,?, ?,0,0,0,1,?,0)',
                            (jid,'source','Assistant fixture',self.now,'123@lid'))
            archive.execute("ALTER TABLE messages ADD COLUMN media_type TEXT DEFAULT 'audio'")
            archive.execute('CREATE TABLE reactions(chat_jid,message_id,reactor_jid,emoji,event_at,event_id,conflicted)')
            archive.executemany('INSERT INTO reactions VALUES(?,?,?,?,1,1,?)', [
                (jid,'source','reactor-1','✅',0), (jid,'source','reactor-2','✅',0),
                (jid,'source','reactor-3','',0), (jid,'source','reactor-4','❌',1),
                ('other','source','reactor-1','❌',0)])
            self.archives[ref] = archive
            sock = Mock()
            stamp = datetime.fromtimestamp(self.now, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            sock.recv.return_value = f'SOURCE1 new {stamp} source {jid}'.encode()
            receiver = InvocationSourceSocket(sock,self.accounts,ref,ref)
            receiver.recv(256)
            self.events[ref] = receiver.reference_for([('INVOKE:'+jid).encode()])

        approvals = InvokedApprovals(self.accounts,root,profiles,{})
        for ref,jid in CHAT.items():
            self.approvals[ref] = approvals.issue(ref,ref,AUTO,jid)
        self.accounts.set_permission('person-a','person-b','person-a','person-b','write_all')
        library = AutomationLibrary(self.accounts, CHAT)
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','','')")
        workers = self.workers = Workers(self.accounts, root/'workers')
        workers.running.update(sessions)
        def archive_call(argv, **kw):
            ref = list(CHAT)[kw['user']-63000]
            return SimpleNamespace(returncode=0,stdout=json.dumps(query(self.archives[ref], json.loads(kw['input']))))
        self.enterContext(patch('archive_client.subprocess', wraps=subprocess)).run.side_effect = archive_call
        schemas = {entry['name']:entry for entry in json.loads((ROOT/'docs/pinned-tool-catalog.json').read_text())}
        def transport(client, method, params):
            ref = client.ref
            jid = CHAT[ref]
            if method == 'tools/list':
                ops = NATIVE | ({'edit_message'} if ref=='person-a' else set())
                return {'tools':[schemas.get(op,dict(name=op,inputSchema={'type':'object','properties':{}})) for op in sorted(ops)]}
            op, args = params['name'], params['arguments']
            if op.startswith('drive_'):
                if op == 'drive_begin':
                    self.assertEqual(args,dict(DRIVE,recipient=jid))
                    self.jobs[ref] = JOB
                else:
                    self.assertEqual(args,dict(job=self.jobs[ref]))
                value = dict(job=JOB,declared_bytes=12,media_state='receiving')
            elif op == 'check_text_send':
                self.assertEqual(args['canonical_jid'],jid)
                value = dict(jid=jid,reply_chat_jid=jid,reply_id=args.get('reply_to','source'),allow_send=True,recipient_allowed=True)
            elif op == 'edit_transfer_notice':
                self.progress_edits.append((ref,args['text']))
                self.assertEqual(args['message_id'],'receipt')
                self.assertEqual(args['reply_to'],'source')
                value = dict(chat_jid=jid,id='receipt',from_me=True)
            elif op == 'get_media':
                self.assertEqual(args,dict(chat_jid=jid,message_id='source'))
                return {'content':[{'type':'audio','mimeType':'audio/ogg','data':'YQ=='}]}
            elif op == 'get_profile_picture':
                self.assertEqual(args['jid'],jid)
                return {'content':[{'type':'image','mimeType':'image/jpeg','data':'/9j/'}]}
            else:
                self.assertEqual(args.get('recipient',args.get('chat_jid')),jid)
                if op in ('send_poll','send_media','edit_message','delete_message','react','typing','group_info','message_context'):
                    self.assertIsInstance(client,WorkerTextClient, f'{op} fell back to pilot scope')
                if op == 'delete_message':
                    self.assertEqual(args,dict(chat_jid=jid,message_id='source'))
                if op == 'send_poll':
                    self.assertEqual(args,dict(POLL,recipient=jid))
                if op == 'send_media':
                    self.assertNotIn('path',args)
                    self.assertNotIn('source_url',args)
                if op == 'send_message' and ref=='person-b':
                    self.assertTrue(args.get('reply_to') and args['text'].startswith('🤖'))
                self.assertIn(op, NATIVE | {'edit_message','delete_message','react'})
                value = dict(chat_jid=jid,id='receipt',from_me=True)
                if op=='send_message':
                    self.text_sends.append(dict(args))
                    if args.get('reply_to') == 'child':
                        value['id'] = 'child-receipt'
                if op=='message_context':
                    mid = args['message_id'] if args['message_id'] in ('child','later') else 'source'
                    source, = self.archives[ref].execute(
                        "SELECT text FROM messages WHERE message_id=?",(mid,)).fetchone()
                    value = dict(chat_jid=jid,target_index=0,messages=[dict(chat_jid=jid,id=mid,
                                 from_me=True,text=source)])
                    if ref in self.voice_quotes:
                        row = value['messages'][0]
                        if args['message_id']=='voice':
                            row.update(id='voice',text='',media_type='audio',from_me=False)
                        else:
                            row['reply_to'] = 'voice'
                if op=='group_info':
                    value = dict(group=dict(jid=jid,name='Fixture',members=[dict(jid='333@lid',name='Member')]))
            return {'structuredContent':value,'content':[{'type':'text','text':json.dumps(value)}]}
        self.enterContext(patch.object(NativeScopedClient,'request',transport))
        self.policy_fixture = routes, profiles, approvals, library
        catalog = configured_catalog(routes,profiles,approvals,library,workers=workers)
        catalog.library = library
        self.runtime = GrokRuntime(catalog)
        self.schema = {t['name']:t for t in self.runtime.list_tools()}

    def invoke(self, name, /, **args):
        with self.subTest(tool=name,operation=args.get('operation')):
            self.assertIn(name, self.schema)
            res = self.runtime.call_tool(name,args)
            self.assertFalse(res.get('isError'), (name,res))
            self.exercised.add(name)
            nested = args.get('target_arguments',args).get('operation')
            if nested:
                self.nested.add((name,nested))
            if 'structuredContent' in res:
                return res['structuredContent']
            item = res['content'][0]
            if item['type']=='text' and item['text'].startswith('{'):
                return json.loads(item['text'])
            return item
        raise AssertionError(f'Unable to continue without successful {name}')

    def test_owner_phone_tool_requires_current_executor(self):
        routes, profiles, approvals, library = self.policy_fixture
        name = 'person_a__pair_owner_phone'
        self.assertNotIn(name,self.schema)
        pairing = approvals.pairing = SimpleNamespace(automatic=True,sources=('person-a',),target='person-c',
                                                     run=Mock(return_value={'state':'waiting'}))
        catalog = configured_catalog(routes,profiles,approvals,library,workers=self.workers)
        catalog.library = library
        self.runtime = GrokRuntime(catalog)
        self.schema = {t['name']:t for t in self.runtime.list_tools()}
        self.assertIn(name,self.schema)
        self.assertIn('Add a WhatsApp account',self.schema[name]['description'])
        self.assertIn('שלח פה קוד לסריקה',self.schema[name]['description'])
        self.assertNotIn('person_b__pair_owner_phone',self.schema)
        start = self.start_fixture_reply()
        fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token')}
        with self.assertRaises(ValueError):
            self.runtime.call_tool(name,dict(fields,operation='begin',executor_token='x'*48))
        with self.assertRaises(ValueError):
            self.runtime.call_tool(name,dict(fields,operation='begin',recipient='elsewhere'))
        pairing.run.assert_not_called()
        self.assertEqual(self.invoke(name,operation='begin',**fields),{'state':'waiting'})
        pairing.run.assert_called_once()
        self.invoke('person_a__invocation_finish',**start,cancel=True)
        with self.assertRaises(ValueError):
            self.runtime.call_tool(name,dict(fields,operation='status'))

    def test_dot_pairing_uses_only_invoking_owner_and_request_language(self):
        routes, profiles, approvals, library = self.policy_fixture
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE responder SET mode='dot' WHERE id=1")
        pairing = approvals.pairing = SimpleNamespace(automatic=True, sources=tuple(CHAT), target='person-c',
                                                     run=Mock(return_value={'state':'waiting'}))
        self.runtime = configured_catalog(routes,profiles,approvals,library,workers=self.workers)
        self.runtime.library = library
        self.schema = {t['name']:t for t in self.runtime.list_tools()}
        for prefix in ('person_a', 'person_b'):
            tool = self.schema[prefix + '__pair_owner_phone']
            self.assertIn('verified self-chat of the invoking account',tool['description'])
            self.assertNotIn('recipient',tool['inputSchema']['properties'])
        self.archives['person-b'].execute("UPDATE messages SET text='Assistant שלח לי QR להוספת החשבון שלי'")
        start = self.start_fixture_reply('person-b')
        fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token')}
        with self.assertRaises(ValueError):
            self.runtime.call_tool('person_a__pair_owner_phone',dict(fields,operation='begin'))
        pairing.run.assert_not_called()
        self.invoke('person_b__pair_owner_phone',operation='begin',**fields)
        pairing.run.assert_called_once()
        endpoint, generation, chat = pairing.run.call_args.args[:3]
        self.assertEqual((endpoint.ref,generation,chat),('person-b','person-b',CHAT['person-b']))
        self.assertEqual(pairing.run.call_args.kwargs['language'],'he')
        self.invoke('person_b__invocation_finish',**start,cancel=True)

    def test_dot_same_chat_member_approval(self):
        from signal_lists import SignalLists
        from trigger_requests import submit
        routes, profiles, approvals, library = self.policy_fixture
        lists = SignalLists(self.accounts,profiles)
        ref,chat = 'person-a',CHAT['person-a']
        grant = self.accounts.approve_member(ref,ref,chat,'333@lid','Room','Member','Public',0,['Public'])
        event = 'd'*32
        with closing(self.accounts.connect()) as db,db:
            db.execute("UPDATE responder SET mode='dot' WHERE id=1")
            db.execute("""INSERT INTO member_invocations(ref,generation,chat,participant,grant_id,topic_revision,
                rule_revision,message,kind,source_time,expires,state,receipt)
                VALUES(?,?,?,'333@lid',?,1,1,'source','new','stamp',unixepoch()+60,'sent','receipt')""",
                (event,ref,chat,grant))
            submit(db,lists,ref,ref,chat,event,'reactions','🌻','en','Assistant')
            code, = db.execute('SELECT code FROM trigger_requests').fetchone()
        self.runtime = configured_catalog(routes,profiles,approvals,library,lists,workers=self.workers)
        self.runtime.library = library
        self.schema = {t['name']:t for t in self.runtime.list_tools()}
        self.archives[ref].execute("UPDATE messages SET text=?",('Assistant אשר '+code,))
        start = self.start_fixture_reply(ref)
        args = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token')}
        tool = 'person_a__manage_invocation_trigger'
        self.assertFalse(lists.saved_values(ref,ref,'reactions'))
        self.assertEqual(self.invoke(tool,operation='decline',kind='request',value=code,**args)['status'],'declined')
        self.assertEqual(self.invoke(tool,operation='approve',kind='request',value=code,**args)['status'],'approved')
        self.assertIn('🌻',lists.saved_values(ref,ref,'reactions'))
        self.invoke('person_a__invocation_finish',**start,cancel=True)

    def test_owner_removal_lists_and_last_trigger(self):
        from signal_lists import SignalLists
        from trigger_policy import apply
        ref = 'person-a'
        lists = SignalLists(self.accounts,self.policy_fixture[1])
        lists.edit(ref,ref,'reactions','🔔,🌻',True)
        with closing(self.accounts.connect()) as db, db:
            def remove(action, kind, value):
                db.execute("INSERT INTO invocation_delivery(action,language) VALUES(?,'en')",(action,))
                return apply(db,lists,ref,ref,CHAT[ref],'Assistant delete '+kind+' '+value,
                             ['Assistant'],dict(operation='remove',kind=kind,value=value),action,None)
            result = remove('first','reaction','🔔')
            self.assertEqual(result['reactions'],['🌻'])
            self.assertEqual(result['names'],['Assistant'])
            self.assertIn('Approved.',result['message'])
            self.assertIn('🌻',result['message'])
            for kind,value in [('reaction','🌻'),('name','Assistant')]:
                result = remove(kind,kind,value)
                self.assertEqual(result['status'],'declined')
                self.assertIn('Keep at least one',result['message'])
                self.assertIn(value,result['message'])

    def test_dot_manage_triggers(self):
        from signal_lists import SignalLists
        routes, profiles, approvals, library = self.policy_fixture
        lists = SignalLists(self.accounts,profiles)
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE responder SET mode='dot' WHERE id=1")
        approvals.pairing = SimpleNamespace(automatic=True,sources=tuple(CHAT),target='person-c',managed={})
        with patch(__name__+'.NATIVE',NATIVE | {'manage_invocation_trigger'}):
            self.runtime = configured_catalog(routes,profiles,approvals,library,lists,workers=self.workers)
            self.runtime.library = library
            self.runtime.paired_phones = {}
            self.runtime.paired_enrollment = True
            self.schema = {t['name']:t for t in self.runtime.list_tools()}
            for prefix in ('person_a','person_b','paired_phone'):
                fields = self.schema[prefix+'__manage_invocation_trigger']['inputSchema']['required']
                self.assertIn('executor_token',fields)
                self.assertIn('operation',fields)
        self.archives['person-b'].execute("UPDATE messages SET text='Assistant תוסיף את רובי וגם רו ואת התגובה 🔔'")
        start = self.start_fixture_reply('person-b')
        fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token')}
        tool = 'person_b__manage_invocation_trigger'
        def edit(kind,value):
            return self.invoke(tool,operation='add',kind=kind,value=value,**fields)
        with self.assertRaises(ValueError):
            self.runtime.call_tool('person_a__manage_invocation_trigger',dict(fields,operation='add',kind='name',value='רובי'))
        self.assertEqual(edit('name','רו')['reason'],'short')
        self.assertEqual(edit('name','Stranger')['reason'],'explicit')
        lists.edit('person-b','person-b','reactions','🔔',True)
        self.assertEqual(edit('reaction','🔔')['reason'],'duplicate')
        result = edit('name','רובי')
        self.assertEqual(result['status'],'approved')
        self.assertEqual(result['names'],['Assistant','רובי'])
        self.assertIn('Assistant, רובי',result['message'])
        self.assertIn('🔔',result['message'])
        self.assertEqual(edit('name','רובי')['reason'],'one')
        self.assertEqual(edit('name','וגם')['reason'],'one')
        self.assertTrue(lists.replying('person-b'))
        self.assertEqual(set(lists.saved_values('person-b','person-b','names')),{'Assistant','רובי'})
        self.assertNotIn('רובי',lists.saved_values('person-a','person-a','names'))
        self.invoke('person_b__invocation_finish',**start,cancel=True)
        self.assertFalse(lists.replying('person-b'))
        with self.assertRaises(ValueError):
            self.runtime.call_tool(tool,dict(fields,operation='add',kind='name',value='רובי'))

    def prepare_fixture_reply(self, ref):
        call = self.invoke
        prefix = ref.replace('-', '_') + '__'
        doc = dict(schema_version=1,name='Fixture',instructions='Test',intended_enabled=True,
                   accounts=[ref],dependencies=[],routes=[],extensions={},triggers=[])
        call('automation_save',key='fixture',revision=0,definition=doc)
        call(prefix + 'approve_invoked_chat',alias=AUTO,approval_ref=self.approvals[ref])
        alias = call(prefix + 'resolve_chat_by_name',name='Fixture')['alias']
        call(prefix + 'request_chat_permissions',alias=alias,operations=['write'])
        with closing(self.accounts.connect()) as db:
            perm, = db.execute('SELECT id FROM shared_chat_permissions WHERE account=?',(ref,)).fetchone()
        chat_permissions.decide(self.accounts,perm,'approve')

    def test_image_with_individual_write(self):
        self.image_with_write('person-a')

    def test_second_account_image_with_individual_write(self):
        self.image_with_write('person-b')

    def image_with_write(self,ref):
        from owner_requests import set_permission
        self.prepare_fixture_reply(ref)
        set_permission(self.accounts,ref,self.accounts.generation(ref),'image_reply',True,expected=False)
        prefix = ref.replace('-', '_') + '__'
        start = self.invoke(prefix+'invocation_start',event_ref=self.events[ref],epoch=0,language='en')
        self.assertTrue(start['image_reply_allowed'])
        fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token','checkpoint_revision','checkpoint')}
        png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+X3/Z7wAAAABJRU5ErkJggg=='
        result = self.invoke(prefix+'invocation_finish',**fields,text='🤖 Image',image_png_base64=png,release_lease=True)
        self.assertEqual(result['receipt'],'receipt')
        self.assertTrue(result['lease_released'])

    def start_fixture_reply(self, ref='person-a'):
        HostedCatalog.prepare_fixture_reply(self, ref)
        start = self.invoke(ref.replace('-', '_') + '__invocation_start',event_ref=self.events[ref],epoch=0,language='en')
        self.assertEqual(start['owner_request_permissions'], dict(cross_chat=False,schedule=False,image_reply=False))
        self.assertEqual(len(start['generation_stamp']), 64)
        fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token','checkpoint_revision','checkpoint')}
        return fields

    def enqueue_fixture_reply(self):
        fields = self.start_fixture_reply()
        call = self.invoke
        args = dict(fields,text='🤖 fixture',queued=True)
        queued = call('person_a__invocation_finish',**args)
        check = dict(job_id=queued['job_id'],executor_token=fields['executor_token'])
        return args, check

    def owner_signal(self, kind='CANCEL1', fraction='100', mid='source'):
        ref = 'person-a'
        sock = Mock()
        stamp = datetime.fromtimestamp(self.now, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')
        sock.recv.return_value = f'{kind} {stamp}.{fraction}Z {mid} {CHAT[ref]}'.encode()
        receiver = InvocationSourceSocket(sock,self.accounts,ref,ref)
        receiver.recv(256)
        return receiver.reference_for([('INVOKE:' + CHAT[ref]).encode()])

    def assert_user_stop(self, operation, args):
        with patch.object(NativeScopedClient,'request') as native, patch.object(WorkerTextClient,'request') as worker:
            reply = self.runtime.call_tool('person_a__' + operation, args)
            worker.assert_not_called()
            native.assert_not_called()
        self.assertIs(reply['isError'], False)
        value = reply['structuredContent']
        self.assertEqual(json.loads(reply['content'][0]['text']), value)
        self.assertEqual(value['state'], 'cancelled')
        self.assertEqual(value['reason_code'], 'cancelled_by_user')
        self.assertIs(value['stop'], True)
        self.assertIs(value['automatic_retry'], False)
        self.assertTrue(value['reason'].strip())
        self.assertIn('stop', value['next_step'].lower())
        self.assertIsNone(value.get('receipt'))
        self.assertNotIn('executor_token', value)
        return value

    def test_owner_removed_eyes_before_start(self):
        self.prepare_fixture_reply('person-a')
        self.owner_signal()
        start = dict(event_ref=self.events['person-a'],epoch=0,language='en')
        self.assert_user_stop('invocation_start', start)
        with self.assertRaises(ValueError):
            self.runtime.call_tool('person_a__invocation_start',dict(start,event_ref=self.events['person-b']))

    def test_closed_without_reaction_evidence_is_not_a_user_stop(self):
        args = dict(self.start_fixture_reply(), text='🤖 fixture')
        # A generic closure may have both a tombstone and a cancelled delivery.
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO emptied_invocations SELECT action,unixepoch()+60 FROM invocation_delivery")
            db.execute("UPDATE invocation_delivery SET state='cancelled'")
        with self.assertRaisesRegex(ValueError, 'Invocation closed'):
            self.runtime.call_tool('person_a__invocation_finish', args)

    def test_owner_removed_thinking_before_finish(self):
        args = dict(self.start_fixture_reply(), text='🤖 fixture')
        self.owner_signal()
        self.assert_user_stop('invocation_finish', args)
        self.assert_user_stop('invocation_finish', dict(args,queued=True))
        for bad in (dict(executor_token='0'*64), dict(epoch=args['epoch']+1)):
            with self.subTest(field=next(iter(bad))), self.assertRaises(ValueError):
                self.runtime.call_tool('person_a__invocation_finish',dict(args,**bad))
        # A new trigger on the exact same message must not absorb a late answer.
        newer = self.owner_signal('SOURCE1 reaction', '500')
        self.assertTrue(newer)
        self.assertNotEqual(newer, self.events['person-a'])
        self.assert_user_stop('invocation_finish', args)
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state,receipt FROM invocation_delivery').fetchall(), [('cancelled',None)])
            self.assertFalse(db.execute('SELECT 1 FROM invocation_outbox').fetchone())

    def test_owner_stop_after_enqueue_before_dispatch(self):
        from invocation_outbox import process_one
        args, check = self.enqueue_fixture_reply()
        self.owner_signal()
        self.assert_user_stop('invocation_finish', args)
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        result = self.assert_user_stop('invocation_finish_status', check)
        self.assertEqual(result['job_id'], check['job_id'])
        self.assertIsNone(result['receipt'])
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT state,payload FROM invocation_outbox').fetchall(), [('cancelled',None)])

    def queue_owner_event(self, mid, event):
        from invocation_identity import invocation_action_key
        from invocation_queue import enqueue
        from invocation_timing import INVOCATION_WINDOW_SECONDS
        route = ('person-a','person-a',CHAT['person-a'])
        action = invocation_action_key(*route,mid)
        with closing(self.accounts.connect()) as db, db:
            enqueue(db,'fixture',*route,action,event,self.now+INVOCATION_WINDOW_SECONDS)

    def active_parent(self):
        archive = self.archives['person-a']
        archive.execute("ALTER TABLE messages ADD COLUMN reply_to TEXT")
        archive.execute("UPDATE messages SET media_type=''")
        self.queue_owner_event('source',self.events['person-a'])
        fields = self.start_fixture_reply()
        fence = {key:fields[key] for key in ('chat_jid','message_id','executor_token','epoch')}
        self.assertEqual(self.invoke('person_a__invocation_steer',**fence)['state'],'idle')
        self.assertFalse(self.text_sends)
        return fields, fence

    def queue_followup(self, text='Assistant steer add Tuesday', *, mid='child'):
        seq, = self.archives['person-a'].execute('SELECT max(seq)+1 FROM messages').fetchone()
        self.archives['person-a'].execute("""INSERT INTO messages
            VALUES(?,?,?,?,?,0,0,0,1,'123@lid',0,'',NULL)""", (seq,CHAT['person-a'],mid,text,self.now))
        event = self.owner_signal('SOURCE1 new',f'{seq:03d}',mid)
        self.assertTrue(event)
        self.queue_owner_event(mid,event)
        return event

    def assert_steer_pending(self, result, event, instruction='add Tuesday'):
        self.assertEqual(result['state'],'steer_pending')
        self.assertEqual(result['event_ref'],event)
        self.assertEqual(result['instruction'],instruction)
        for field in ('receipt','job_id','executor_token','lease_released'):
            self.assertNotIn(field,result)
        self.assertFalse(self.text_sends)

    def test_active_steer_blocks_stale_finishes_and_preserves_original_lease(self):
        fields, fence = self.active_parent()
        event = self.queue_followup()
        for extra in ({'queued':True},{'release_lease':True}):
            result = self.invoke('person_a__invocation_finish',**fields,text='🤖 outdated',**extra)
            self.assert_steer_pending(result,event)
        with closing(self.accounts.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM invocation_outbox').fetchone())
            self.assertEqual(db.execute('SELECT state,final_hash FROM invocation_delivery').fetchall(),
                             [('preparing',None)])
        self.assert_steer_pending(self.invoke('person_a__invocation_steer',**fence), event)
        ack = dict(fence,ack_event_ref=event)
        self.assertEqual(self.invoke('person_a__invocation_steer',**ack)['state'],'accepted')
        self.assertEqual(self.invoke('person_a__invocation_steer',**fence)['state'],'idle')
        self.assertFalse(self.text_sends)
        final = self.invoke('person_a__invocation_finish',**fields,text='🤖 Tuesday included',release_lease=True)
        self.assertTrue(final['lease_released'])
        self.assertEqual(self.text_sends,[dict(recipient=CHAT['person-a'],reply_to='source',text='🤖 Tuesday included')])
        from invocation_queue import next_wake
        self.assertIsNone(next_wake(self.accounts,'fixture','person-a','person-a'))

    def test_active_steer_reactions_once_on_combined_reply(self):
        from invocation_provider import InvocationProvider
        fields, fence = self.active_parent()
        event = self.queue_followup('Assistant הסט וגם כמה זה 5 פלוס 5')
        poll = 'person_a__invocation_steer'
        finish = 'person_a__invocation_finish'
        chat = CHAT['person-a']
        marks = []
        def mark(target, mid, emoji):
            marks.append((target, mid, emoji))
            return 'accepted'
        with patch.object(InvocationProvider,'reaction',side_effect=mark), \
                patch('invocation_provider.wait_after_reaction') as delay:
            self.assertTrue(self.invoke(poll,**fence,pending_only=True)['pending'])
            self.assertEqual(marks,[])
            result = self.invoke(finish,**fields,text='🤖 old',queued=True)
            self.assert_steer_pending(result,event,'וגם כמה זה 5 פלוס 5')
            self.invoke(poll,**fence)
            self.assertEqual(marks,[(chat,'child','🤔')])
            for _ in range(2):
                self.assertEqual(self.invoke(poll,**fence,ack_event_ref=event)['state'],'accepted')
            self.assertEqual(marks,[(chat,'child','🤔'),(chat,'child','✅')])
            delay.assert_not_called()
            self.invoke(finish,**fields,text='🤖 revised',release_lease=True)
            delay.assert_called_once_with()
            self.assertEqual(marks[-1],(chat,'source','✅'))
            self.assertEqual(len(self.text_sends),1)

    def test_active_steer_question_spaces_only_the_first_answer(self):
        from invocation_provider import InvocationProvider
        _, fence = self.active_parent()
        event = self.queue_followup()
        poll = 'person_a__invocation_steer'
        with patch.object(InvocationProvider,'reaction',return_value='unconfirmed') as mark, \
                patch('invocation_provider.wait_after_reaction') as delay:
            self.invoke(poll,**fence)
            for _ in range(2):
                self.invoke(poll,**fence,ack_event_ref=event,answer='🤖 status')
            self.assertEqual([call.args[1:] for call in mark.call_args_list],[('child','🤔'),('child','✅')])
            delay.assert_called_once_with()
            self.assertEqual(len(self.text_sends),1)

    def test_active_steer_answer_quotes_child_only_once(self):
        fields, fence = self.active_parent()
        event = self.queue_followup('Assistant, הסט מה המצב?')
        tool = 'person_a__invocation_steer'
        self.assert_steer_pending(self.invoke(tool,**fence),event,'מה המצב?')
        ack = dict(fence,ack_event_ref=event,answer='🤖 בבדיקה')
        for _ in range(2):
            result = self.invoke(tool,**ack)
            self.assertEqual(result['state'],'answered')
            self.assertEqual(result['receipt'],'child-receipt')
        self.assertEqual(self.text_sends,[dict(recipient=CHAT['person-a'],reply_to='child',text=ack['answer'])])
        self.assertEqual(self.invoke(tool,**fence)['state'],'idle')
        final = self.invoke('person_a__invocation_finish',**fields,text='🤖 Done',release_lease=True)
        self.assertEqual(final['receipt'],'receipt')
        self.assertEqual(len(self.text_sends),2)
        self.assertEqual(self.text_sends[-1]['reply_to'],'source')

    def test_active_steer_arriving_after_poll_before_final_claim(self):
        import live_steer
        fields, fence = self.active_parent()
        # A stable ordinary head must not hide changes behind it from either finish guard.
        self.queue_followup('Assistant unrelated question',mid='ordinary')
        check = live_steer.check
        for mid in ('child','later'):
            received = []
            def interleave(*args, **kwargs):
                result = check(*args,**kwargs)
                received.append(self.queue_followup(mid=mid))
                return result
            with patch.object(live_steer,'check',side_effect=interleave):
                blocked = self.invoke('person_a__invocation_finish',**fields,text='🤖 outdated',
                                      **({'queued':True} if mid=='child' else {}))
            self.assertEqual(blocked['state'],'steer_pending')
            self.assertFalse(self.text_sends)
            event, = received
            pending = self.invoke('person_a__invocation_steer',**fence)
            self.assert_steer_pending(pending,event)
            self.assertEqual(self.invoke('person_a__invocation_steer',**fence,ack_event_ref=event)['state'],'accepted')
        self.assertEqual(self.invoke('person_a__invocation_finish',**fields,text='🤖 Updated')['receipt'],'receipt')
        self.assertEqual(len(self.text_sends),1)

    def test_active_steer_arithmetic_across_an_ordinary_request(self):
        from invocation_queue import next_wake
        self.archives['person-a'].execute("UPDATE messages SET text='Assistant כמה זה 5 כפול 6'")
        fields, fence = self.active_parent()
        tool = 'person_a__invocation_steer'
        changes = ['פלוס 12 ותענה עכשיו','פלוס 9','פלוס 2','פלוס 10','פלוס 19']
        expected = [(self.queue_followup('Assistant הסט '+text,mid=f'add{i}'),text)
                    for i,text in enumerate(changes)]
        ordinary = self.queue_followup('Assistant מה שלומך?',mid='ordinary')
        expected.append((self.queue_followup('Assistant הסט פחות 19',mid='subtract'),'פחות 19'))
        total = 5*6
        for event, instruction in expected:
            self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':True})
            update = self.invoke(tool,**fence)
            self.assert_steer_pending(update,event,instruction)
            op, amount, *_ = update['instruction'].split()
            total += {'פלוס':1,'פחות':-1}[op]*int(amount)
            self.assertEqual(self.invoke(tool,**fence,ack_event_ref=event)['state'],'accepted')
        self.assertEqual(total,63)
        self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':False})
        self.invoke('person_a__invocation_finish',**fields,text=f'🤖 {total}',release_lease=True)
        self.assertEqual(self.text_sends,[dict(recipient=CHAT['person-a'],reply_to='source',text='🤖 63')])
        self.assertEqual(next_wake(self.accounts,'fixture','person-a','person-a'),(CHAT['person-a'],ordinary))

    def test_active_steer_bypasses_waiters_in_order_without_reordering_them(self):
        from invocation_queue import next_wake
        fields, fence = self.active_parent()
        tool = 'person_a__invocation_steer'
        first = self.queue_followup('Assistant unrelated question',mid='first')
        second = self.queue_followup('Assistant another task',mid='second')
        self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':False})
        a = self.queue_followup()
        third = self.queue_followup('Assistant third task',mid='third')
        b = self.queue_followup('Assistant steer add Wednesday',mid='later')
        self.assert_steer_pending(self.invoke(tool,**fence),a)
        with self.assertRaises(ValueError):
            self.runtime.call_tool(tool,dict(fence,ack_event_ref=b))
        self.assertEqual(self.invoke(tool,**fence,ack_event_ref=a)['state'],'accepted')
        self.assert_steer_pending(self.invoke(tool,**fence),b,'add Wednesday')
        self.assertEqual(self.invoke(tool,**fence,ack_event_ref=a)['state'],'accepted')
        self.assertEqual(self.invoke(tool,**fence,ack_event_ref=b)['state'],'accepted')
        self.assertEqual(self.invoke(tool,**fence)['state'],'idle')
        self.assertIsNone(next_wake(self.accounts,'fixture','person-a','person-a'))
        self.invoke('person_a__invocation_finish',**fields,text='🤖 Done',release_lease=True)
        self.assertEqual(next_wake(self.accounts,'fixture','person-a','person-a'),(CHAT['person-a'],first))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT event_ref FROM invocation_queue ORDER BY seq').fetchall(),
                             [(first,),(second,),(third,)])

    def test_active_steer_cancelled_child_behind_waiter_cannot_be_acknowledged(self):
        from invocation_queue import next_wake
        fields, fence = self.active_parent()
        tool = 'person_a__invocation_steer'
        first = self.queue_followup('Assistant unrelated question',mid='first')
        event = self.queue_followup()
        self.assert_steer_pending(self.invoke(tool,**fence),event)
        self.owner_signal(fraction='800',mid='child')
        with self.assertRaises(ValueError):
            self.runtime.call_tool(tool,dict(fence,ack_event_ref=event,answer='🤖 stale'))
        self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':False})
        self.assertFalse(self.text_sends)
        self.invoke('person_a__invocation_finish',**fields,text='🤖 Done',release_lease=True)
        self.assertEqual(next_wake(self.accounts,'fixture','person-a','person-a'),(CHAT['person-a'],first))

    def test_active_steer_priority_is_bound_to_original_responder(self):
        _, fence = self.active_parent()
        tool = 'person_a__invocation_steer'
        self.queue_followup('Assistant ordinary request',mid='waiting')
        other = self.queue_followup('Assistant steer other responder',mid='foreign')
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE invocation_queue SET responder='other' WHERE event_ref=?",(other,))
        self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':False})
        event = self.queue_followup()
        self.assert_steer_pending(self.invoke(tool,**fence),event)
        self.assertEqual(self.invoke(tool,**fence,ack_event_ref=event)['state'],'accepted')
        self.assertEqual(self.invoke(tool,**fence)['state'],'idle')
        with closing(self.accounts.connect()) as db:
            self.assertTrue(db.execute('SELECT 1 FROM invocation_queue WHERE event_ref=?',(other,)).fetchone())

    def test_active_steer_beyond_first_page_never_wakes_as_another_request(self):
        from invocation_queue import next_wake
        from invocation_text import STEER_PAGE
        fields, fence = self.active_parent()
        waiting = [self.queue_followup('Assistant ordinary request',mid=f'request{i}')
                   for i in range(STEER_PAGE)]
        event = self.queue_followup()
        tool = 'person_a__invocation_steer'
        self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':True})
        self.assert_steer_pending(self.invoke(tool,**fence),event)
        self.assertEqual(self.invoke(tool,**fence,ack_event_ref=event)['state'],'accepted')
        self.assertEqual(self.invoke(tool,**fence,pending_only=True),{'pending':False})
        self.assertIsNone(next_wake(self.accounts,'fixture','person-a','person-a'))
        self.invoke('person_a__invocation_finish',**fields,text='🤖 Done',release_lease=True)
        self.assertEqual(next_wake(self.accounts,'fixture','person-a','person-a'),(CHAT['person-a'],waiting[0]))
        with closing(self.accounts.connect()) as db:
            rows = db.execute('SELECT event_ref,wake_attempt FROM invocation_queue ORDER BY seq').fetchall()
            self.assertEqual(rows,[(ref,int(i==0)) for i,ref in enumerate(waiting)])
        self.assertEqual(len(self.text_sends),1)

    def test_active_steer_invalidated_fence_or_source_never_sends(self):
        _, fence = self.active_parent()
        event = self.queue_followup()
        tool = 'person_a__invocation_steer'
        self.assert_steer_pending(self.invoke(tool,**fence),event)
        ack = dict(fence,ack_event_ref=event,answer='🤖 Checking')
        for change in (dict(epoch=fence['epoch']+1),dict(executor_token='0'*64),
                       dict(ack_event_ref=self.events['person-b']),dict(message_id='child')):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                self.runtime.call_tool(tool,dict(ack,**change))
        self.archives['person-a'].execute("UPDATE messages SET text='Assistant steer changed' WHERE message_id='child'")
        with self.assertRaises(ValueError):
            self.runtime.call_tool(tool,ack)
        self.assertFalse(self.text_sends)

    def test_active_steer_lost_answer_never_repeats_dispatch(self):
        from invocation_provider import InvocationProvider
        _, fence = self.active_parent()
        event = self.queue_followup()
        tool = 'person_a__invocation_steer'
        ack = dict(fence,ack_event_ref=event,answer='🤖 Checking')
        with self.assertRaises(ValueError):
            self.runtime.call_tool(tool,ack)  # no prior offer
        self.assert_steer_pending(self.invoke(tool,**fence),event)
        with patch.object(InvocationProvider,'send',side_effect=TimeoutError) as send:
            for _ in range(2):
                result = self.invoke(tool,**ack)
                self.assertEqual(result['state'],'uncertain')
                self.assertIs(result['automatic_retry'],False)
                self.assertIsNone(result.get('receipt'))
            send.assert_called_once_with(CHAT['person-a'],ack['answer'],'child')

    def test_active_steer_ignores_quoted_media_and_untrusted_sources(self):
        _, fence = self.active_parent()
        self.queue_followup()
        for change in ("reply_to='source'", "media_type='image'", "from_me=0", "forwarded=1", "deleted=1"):
            with self.subTest(change=change):
                db = self.archives['person-a']
                db.execute("UPDATE messages SET reply_to=NULL,media_type='',from_me=1,forwarded=0,deleted=0 WHERE message_id='child'")
                db.execute("UPDATE messages SET " + change + " WHERE message_id='child'")
                result = self.invoke('person_a__invocation_steer',**fence)
                self.assertEqual(result['state'],'idle')
                self.assertNotIn('instruction',result)
        self.assertFalse(self.text_sends)

    def test_active_steer_minimal_heartbeat(self):
        _, fence = self.active_parent()
        name = 'person_a__invocation_steer'
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE automation_runtime SET expires=unixepoch()+5 WHERE owner!=''")
        self.assertEqual(self.invoke(name,**fence,pending_only=True),{'pending':False})
        with closing(self.accounts.connect()) as db:
            self.assertTrue(db.execute("SELECT 1 FROM automation_runtime WHERE expires>unixepoch()+5").fetchone())
        event = self.queue_followup()
        self.assertEqual(self.invoke(name,**fence,pending_only=True),{'pending':True})
        with self.assertRaises(ValueError):
            self.runtime.call_tool(name,dict(fence,pending_only=True,ack_event_ref=event))
        self.assert_steer_pending(self.invoke(name,**fence),event)
        self.assertFalse(self.text_sends)

    def test_active_steer_parent_cancel_blocks_pending_answer(self):
        _, fence = self.active_parent()
        waiting = self.queue_followup('Assistant unrelated question',mid='waiting')
        event = self.queue_followup()
        self.assert_steer_pending(self.invoke('person_a__invocation_steer',**fence),event)
        self.owner_signal(fraction='500')
        self.assert_user_stop('invocation_steer',dict(fence,ack_event_ref=event,answer='🤖 Checking'))
        with closing(self.accounts.connect()) as db:
            self.assertFalse(db.execute('SELECT 1 FROM invocation_queue WHERE event_ref=?',(event,)).fetchone())
            self.assertTrue(db.execute('SELECT 1 FROM invocation_queue WHERE event_ref=?',(waiting,)).fetchone())
        self.assertFalse(self.text_sends)

    def test_legacy_trial_discovery_and_source_binding_stay_separate(self):
        from grok_trial import GrokTrial
        trial = GrokTrial(self.runtime.catalog, CHAT['person-a'], 'person-a')
        trial_tools = {tool['name']: tool['inputSchema'] for tool in trial.list_tools()}
        self.assertEqual(set(trial_tools), {'person_a__invocation_start', 'person_a__invocation_finish',
                                           'automation_get', 'automation_revision', 'automation_lease', 'checkpoint_get'})
        self.assertEqual(trial_tools['automation_lease']['properties']['operation']['enum'], ['release'])
        self.assertNotIn('queued', trial_tools['person_a__invocation_finish']['properties'])
        self.assertIn('queued', self.schema['person_a__invocation_finish']['inputSchema']['properties'])
        for event in (self.events['person-b'], {}, []):
            with self.subTest(event_type=type(event)), self.assertRaises(ValueError):
                trial.call_tool('person_a__invocation_start', dict(event_ref=event, epoch=0, language='en'))
        self.assertIsNone(trial.active)

    def test_overlapping_consumers_cannot_retire_an_active_reply(self):
        from invocation_outbox import process_one

        _, check = self.enqueue_fixture_reply()
        catalog = self.runtime.catalog
        finish = catalog.call_tool
        second = Mock()
        second.call_tool.side_effect = TimeoutError
        observed = []
        def overlap(name, args):
            # A second consumer wakes after claim but before the provider handoff.
            process_one(self.accounts, second, 'person-a', '1' * 48)
            with closing(self.accounts.connect()) as db:
                observed.append(db.execute("SELECT state FROM invocation_outbox WHERE job=?",
                                           (check['job_id'],)).fetchone()[0])
            return finish(name, args)

        with patch.object(catalog, 'call_tool', side_effect=overlap) as dispatch:
            process_one(self.accounts, catalog, 'person-a', '1' * 48)
        self.assertEqual(observed, ['processing'])
        dispatch.assert_called_once()
        second.call_tool.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='sent', receipt='receipt'))

    def test_worker_drains_ready_jobs_before_its_next_idle_poll(self):
        from invocation_outbox import consume
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("""INSERT INTO invocation_outbox(job,account,state,created)
                VALUES('orphaned-fixture','person-a','processing',0)""")
        stop = Mock()
        stop.wait.side_effect = [False, True]
        stop.is_set.return_value = False
        consume(self.accounts, self.runtime.catalog, 'person-a', '1' * 48, stop)
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("SELECT state FROM invocation_outbox WHERE job='orphaned-fixture'").fetchone(),
                             ('needs_reconciliation',))
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='sent', receipt='receipt'))

    def test_idle_consumer_needs_only_a_read_connection(self):
        from invocation_outbox import process_one
        connect = self.accounts.connect
        def no_wait():
            db = connect()
            db.execute('PRAGMA busy_timeout=0')
            return db
        with closing(connect()) as writer, writer, patch.object(self.accounts, 'connect', side_effect=no_wait):
            writer.execute('BEGIN IMMEDIATE')
            self.assertFalse(process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48))

    def test_old_job_cannot_release_a_newer_lease(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("""UPDATE automation_runtime SET epoch=epoch+1,owner='successor',expires=unixepoch()+500
                WHERE key=(SELECT runtime FROM invocation_outbox WHERE job=?)""", (check['job_id'],))
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("""SELECT r.owner,r.expires>unixepoch() FROM automation_runtime r
                JOIN invocation_outbox j ON r.key=j.runtime WHERE j.job=?""",
                (check['job_id'],)).fetchone(), ('successor', 1))

    def test_pre_upgrade_job_can_finish_using_its_original_lease(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute('UPDATE invocation_outbox SET worker_owner=NULL WHERE job=?', (check['job_id'],))
        process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='sent', receipt='receipt'))

    def test_worker_credential_rotation_releases_only_its_undispatched_job(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', 'rotated fixture credential')
            dispatch.assert_not_called()
        status = self.invoke('person_a__invocation_finish_status', **check)
        self.assertEqual(status, dict(job_id=check['job_id'], state='failed_before_dispatch', receipt=None))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("""SELECT r.expires FROM invocation_outbox j JOIN automation_runtime r
                ON r.key=j.runtime WHERE j.job=?""", (check['job_id'],)).fetchone(), (0,))

    def test_changed_queue_payload_is_never_dispatched(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            payload = json.loads(db.execute('SELECT payload FROM invocation_outbox WHERE job=?',
                                            (check['job_id'],)).fetchone()[0])
            payload['text'] = '🤖 replaced text'
            db.execute('UPDATE invocation_outbox SET payload=? WHERE job=?',
                       (json.dumps(payload, sort_keys=True), check['job_id']))
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check)['state'], 'failed_before_dispatch')

    def test_preparing_with_a_final_dispatch_fingerprint_remains_fenced(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("""UPDATE invocation_delivery SET final_hash='recorded-dispatch'
                WHERE action=(SELECT action FROM invocation_outbox WHERE job=?)""", (check['job_id'],))
        self.owner_signal()  # A removal after the final claim cannot prove a user stop.
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check)['state'], 'needs_reconciliation')
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("""SELECT a.state FROM invocation_outbox j JOIN automation_actions a
                ON a.action=j.action AND a.key=j.runtime WHERE j.job=?""", (check['job_id'],)).fetchone(),
                ('reserved',))

    def test_new_consumer_recovers_a_processing_reply_before_dispatch(self):
        from invocation_outbox import process_one

        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE invocation_outbox SET state='processing' WHERE job=?", (check['job_id'],))
        process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='sent', receipt='receipt'))

    def test_legacy_finish_receipts_get_one_retention_window_after_upgrade(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute('DROP TABLE invocation_outbox')
            db.execute("""CREATE TABLE invocation_outbox (
                job TEXT PRIMARY KEY, account TEXT, generation TEXT, chat TEXT, message TEXT, epoch INTEGER,
                holder TEXT, action TEXT UNIQUE, runtime TEXT, fingerprint TEXT, payload TEXT,
                state TEXT NOT NULL, receipt TEXT, created INTEGER DEFAULT (unixepoch()))""")
            db.executemany('INSERT INTO invocation_outbox(job,state,receipt,created) VALUES(?,?,?,0)',
                           [('keep','sent','verified'), ('expire','cancelled',None), ('pending','processing',None)])
        with patch('schedule_dispatch.install', side_effect=RuntimeError('interrupted')):
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                AutomationLibrary(self.accounts, CHAT)
        with closing(self.accounts.connect()) as db:
            columns = {r[1] for r in db.execute('PRAGMA table_info(invocation_outbox)')}
            self.assertTrue({'finished_at', 'worker_owner'}.isdisjoint(columns))
        AutomationLibrary(self.accounts, CHAT)
        with closing(self.accounts.connect()) as db, db:
            self.assertEqual(dict(db.execute('SELECT job,finished_at IS NULL FROM invocation_outbox')),
                             {'keep':0, 'expire':0, 'pending':1})
            db.execute("UPDATE invocation_outbox SET finished_at=1 WHERE job='expire'")
        AutomationLibrary(self.accounts, CHAT)
        self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("SELECT job,receipt FROM invocation_outbox WHERE created=0 ORDER BY job").fetchall(),
                             [('keep','verified'), ('pending',None)])

    def test_queue_without_journal_remains_inspectable(self):
        self.check_missing_finish_evidence('automation_actions')

    def test_queue_without_delivery_record_remains_inspectable(self):
        self.check_missing_finish_evidence('invocation_delivery')

    def test_queue_keeps_confirmed_worker_receipt_if_journal_is_missing(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE invocation_delivery SET state='confirmed', receipt='fixture-receipt' "
                       "WHERE action IN (SELECT action FROM invocation_outbox)")
            db.execute("DELETE FROM automation_actions WHERE action IN (SELECT action FROM invocation_outbox)")
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='needs_reconciliation', receipt='fixture-receipt'))

    def test_disagreeing_receipts_remain_available_for_review(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("""UPDATE invocation_delivery SET state='confirmed',receipt='worker-receipt'
                WHERE action=(SELECT action FROM invocation_outbox WHERE job=?)""", (check['job_id'],))
            db.execute("""UPDATE automation_actions SET state='complete',evidence=?
                WHERE action=(SELECT action FROM invocation_outbox WHERE job=?)""",
                (json.dumps(dict(receipt='different-receipt')), check['job_id']))
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='needs_reconciliation', receipt='worker-receipt'))

    def test_completed_journal_without_terminal_delivery_does_not_prove_cancellation(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE automation_actions SET state='complete' "
                       "WHERE action IN (SELECT action FROM invocation_outbox)")
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='needs_reconciliation', receipt=None))

    def test_preparing_job_with_existing_receipt_is_not_dispatched(self):
        from invocation_outbox import process_one
        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE invocation_delivery SET receipt='fixture-receipt' "
                       "WHERE action IN (SELECT action FROM invocation_outbox)")
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        self.assertEqual(self.invoke('person_a__invocation_finish_status', **check),
                         dict(job_id=check['job_id'], state='needs_reconciliation', receipt='fixture-receipt'))

    def check_missing_finish_evidence(self, table):
        from invocation_outbox import process_one

        _, check = self.enqueue_fixture_reply()
        with closing(self.accounts.connect()) as db, db:
            db.execute(f'DELETE FROM {table} WHERE action IN (SELECT action FROM invocation_outbox)')
        with patch.object(self.runtime.catalog, 'call_tool') as dispatch:
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            process_one(self.accounts, self.runtime.catalog, 'person-a', '1' * 48)
            dispatch.assert_not_called()
        status = self.invoke('person_a__invocation_finish_status', **check)
        self.assertEqual(status, dict(job_id=check['job_id'], state='needs_reconciliation', receipt=None))

    def test_queue_lost_provider_response_is_never_resent(self):
        from invocation_provider import InvocationProvider
        from invocation_outbox import process_one
        call = self.invoke
        ref = 'person-a'
        args, check = self.enqueue_fixture_reply()
        with self.assertRaises(ValueError):
            self.runtime.call_tool('person_b__invocation_finish_status',check)
        with self.assertRaises(ValueError):
            self.runtime.call_tool('person_a__invocation_finish_status',dict(check,executor_token='x'*48))
        with patch.object(InvocationProvider,'send',side_effect=TimeoutError) as send:
            process_one(self.accounts,self.runtime.catalog,ref,'1'*48)
            self.assertEqual(call('person_a__invocation_finish_status',**check)['state'],'needs_reconciliation')
            call('person_a__invocation_finish',**args)
            process_one(self.accounts,self.runtime.catalog,ref,'1'*48)
            send.assert_called_once()
        with closing(self.accounts.connect()) as db:
            self.assertIsNone(db.execute('SELECT payload FROM invocation_outbox').fetchone()[0])

    def test_failed_recovery_marker_leaves_confirmed_admin_closure_readable(self):
        from invocation_outbox import process_one
        from invocation_provider import InvocationProvider
        from invocation_queue import close_uncertain

        args, _ = self.enqueue_fixture_reply()
        ref = 'person-a'
        with patch.object(InvocationProvider, 'send', side_effect=TimeoutError) as dispatch:
            process_one(self.accounts, self.runtime.catalog, ref, '1' * 48)
            marker = Mock(side_effect=OSError('marker unavailable'))
            recovery = (self.accounts, ref, self.events[ref], args['message_id'], frozenset(), marker)
            closed = close_uncertain(*recovery)
            self.assertEqual((closed['journal'], closed['delivery'], closed['reaction']),
                             ('complete', 'unknown', 'unconfirmed'))
            repeated = close_uncertain(*recovery)
            self.assertEqual(repeated['lease_expires'], 0)
            self.assertNotIn('reaction', repeated)
            marker.assert_called_once()
            dispatch.assert_called_once()

    def test_reaction_scope_republishes_after_clock_rollback(self):
        from reaction_scope import publish

        ref = 'person-b'
        path = self.accounts.root / 'reaction-observation.json'
        with patch('os.fchown'), patch('reaction_scope.time.time', return_value=1000) as clock:
            original = publish(self.accounts, ref, path, 63001, None)
            self.assertTrue(original[0])
            clock.return_value = 500
            updated = publish(self.accounts, ref, path, 63001, original)
        self.assertEqual(updated[2], 500 + (original[2] - 1000))
        self.assertEqual(json.loads(path.read_text())['expires'], updated[2])

    def test_deleting_account_publishes_empty_invocation_reaction_list(self):
        from signal_lists import SignalLists

        ref = 'person-a'
        lists = SignalLists(self.accounts, {ref: {'signal': {}}})
        path = self.accounts.root / 'invocation-reactions.json'
        lists.edit(ref, ref, 'reactions', '🔔', True)
        with patch('os.fchown'):
            before = lists.publish_reactions(ref, path, 63000, None)
            self.assertIn('🔔', before)
            self.accounts.begin_delete(ref, ref)
            self.assertEqual(lists.publish_reactions(ref, path, 63000, before), {})
        self.assertEqual(json.loads(path.read_text()), {})

    def test_cross_account_discovery_has_stable_operation_order(self):
        names = [name for name in self.schema if name.startswith('person_a_on_person_b__')]
        self.assertGreater(len(names), 1)
        self.assertEqual(names, sorted(names))

    def test_every_qualified_operation(self):
        call = self.invoke
        doc = dict(schema_version=1,name='Fixture',instructions='Respond to fixture.',intended_enabled=True,
                   accounts=list(CHAT),dependencies=[],routes=[],extensions={},triggers=[])
        assignments = call('automation_assignments')
        self.assertIn('automations',assignments)
        self.assertTrue(call('automation_assignment_ack',revision=assignments['revision'])['acknowledged'])
        call('automation_save',key='fixture',revision=0,definition=doc)
        self.assertEqual(call('automation_list',keys=['fixture'],summary=True)['automations'],[dict(key='fixture',revision=1)])
        self.assertTrue(call('automation_get',key='fixture',if_revision_matches=1)['unchanged'])
        self.assertEqual(call('automation_get',key='fixture',if_revision_matches=0)['definition'],doc)
        rules_key = 'grok-routine-personal-whatsapp-assistant'
        call('automation_save',key=rules_key,revision=0,definition=doc)
        metadata = call('automation_revision',key=rules_key)
        call('checkpoint_get',key='fixture')
        token = 'a'*40
        key = dict(key='fixture',executor_token=token)
        epoch = call('automation_lease',**key,operation='claim',epoch=0)['epoch']
        fence = dict(key,epoch=epoch)
        call('automation_lease',**fence,operation='renew')
        for op in ('reserve','uncertain','complete'):
            call('automation_action',**fence,action_key='test',operation=op,evidence={'test':True})
        call('checkpoint_save',**fence,revision=0,checkpoint={'fixture':1})
        call('automation_lease',**fence,operation='release')
        snapshot = call('automation_backup',key='fixture')
        self.assertFalse(call('automation_restore',key='fixture',definition_sha256=snapshot['definition_sha256'],
            checkpoint_sha256=snapshot['checkpoint_sha256'],available_capabilities=[])['restore_enabled'])
        self.assertEqual(len(call('list_accounts')['accounts']),2)
        starts = {}
        for ref,jid in CHAT.items():
            prefix = ref.replace('-','_')+'__'
            call(prefix+'approve_invoked_chat',alias=AUTO,approval_ref=self.approvals[ref])
            alias = call(prefix+'resolve_chat_by_name',name='Fixture')['alias']
            requested = call(prefix+'request_chat_permissions',alias=alias,operations=['write'])
            self.assertEqual(requested['operations']['write'],'pending')
            with closing(self.accounts.connect()) as db:
                perm, = db.execute('SELECT id FROM shared_chat_permissions WHERE account=?',(ref,)).fetchone()
            chat_permissions.decide(self.accounts,perm,'approve')
            # Confirm the specific chat grant, and separately exercise account-wide ranking.
            self.assertEqual(call(prefix+'named_chat_read_status',alias=alias)['access'],'standing')
            self.check_chat(prefix,ref,alias)
            self.archives[ref].execute("ALTER TABLE messages ADD COLUMN reply_to TEXT")
            self.archives[ref].execute("UPDATE messages SET reply_to='quoted' WHERE message_id='source'")
            self.assertEqual(call(prefix+'search_history', chats=[alias], thread_id='source',
                sql="SELECT id,reply_to FROM messages WHERE reply_to='quoted'")['rows'],
                [{'id':'source','reply_to':'quoted'}])
            self.archives[ref].executescript("""
                ALTER TABLE messages ADD COLUMN media_ref BLOB;
                CREATE TABLE receipts(chat_jid,message_id,participant_jid,delivered_at,read_at,played_at);
                CREATE TABLE poll_votes(chat_jid,poll_id,voter_jid,selected);
                INSERT INTO receipts SELECT chat_jid,message_id,'321@lid',10,20,0 FROM messages;
                UPDATE messages SET media_type='poll',media_ref=x'1201511a030a01411a030a01422001';
            """)
            flags = dict(include_read_receipts=True,include_poll_results=True)
            for operation in ('list_messages','search_history'):
                props = self.schema[prefix+operation]['inputSchema']['properties']
                for flag in flags:
                    self.assertEqual(props[flag]['type'],'boolean')
            for target in (alias,jid):
                item = call(prefix+'list_messages',chat_jid=target,limit=1,**flags)['messages'][0]
                self.assertEqual(item['read_receipts']['read_count'],1)
                self.assertEqual(item['poll_results']['question'],'Q')
                self.assertNotIn('chat_jid',item)
            response = call(prefix+'list_messages',chat_jid=alias,limit=1,include_read_receipts=False)
            self.assertEqual(response['chat_permission'],'allowed')
            default = response['messages'][0]
            self.assertNotIn('read_receipts',default)
            self.assertNotIn('poll_results',default)
            enriched = call(prefix+'search_history',chats=[alias],thread_id='source',**flags)['rows'][0]
            for key in ('read_receipts','poll_results'):
                self.assertEqual(enriched[key],item[key])
            self.archives[ref].execute("UPDATE messages SET media_type='audio'")
            self.archives[ref].execute('ALTER TABLE messages DROP COLUMN media_ref')
            search = call(prefix+'search_history', chats=[alias], sql="SELECT id FROM messages WHERE text LIKE '%FIXTURE%'")
            self.assertIn({'id':'source'},search['rows'])
            chat_permissions.set_account_role(self.accounts,ref,ref,'write')
            ranking = call(prefix+'rank_outgoing_chats',since=self.now-60,until=self.now+1)
            self.assertEqual(ranking['chats'][0]['count'],1)
            activity = call(prefix+'list_active_chats', since=self.now-60, until=self.now+1)
            self.assertEqual(activity['chats'][0]['chat_jid'],jid)
            self.assertEqual(activity['chats'][0]['alias'],alias)
            self.assertEqual(activity['chats'][0]['messages_sent'],1)
            self.assertTrue(activity['chats'][0]['alias_resolved'])
            self.assertEqual(activity['chats'][0]['participant_count'],1)
            self.assertIsInstance(activity['chats'][0]['participant_count_observed_at'],int)
            proposal = dict(chat_jid=jid,participant_jid='333@lid',owner_message_id='source')
            tool = prefix+'manage_invocation_permission'
            self.assertEqual(call(tool,action='grant',**proposal)['status'],'awaiting_owner')
            self.assertEqual(call(tool,action='revoke',**proposal)['status'],'revoked')
            self.voice_quotes.add(ref)
            self.archives[ref].execute("INSERT INTO messages VALUES(0,?,'voice','',?,0,0,0,0,NULL,0,'audio',NULL)",
                                       (jid,self.now-1))
            starts[ref] = call(prefix+'invocation_start',event_ref=self.events[ref],epoch=0,language='en')
            self.assertEqual(starts[ref]['responder_rules'],metadata)
            fence = {k:starts[ref][k] for k in ('epoch','chat_jid','message_id','executor_token','event_ref')}
            self.assertEqual(call(prefix+'invocation_steer',
                                  **{k:v for k,v in fence.items() if k!='event_ref'})['state'],'idle')
            progress = prefix+'invocation_audio_progress'
            def report(stage, percent):
                return call(progress, **fence, stage=stage, percent=percent)
            with self.assertRaises(ValueError):
                self.runtime.call_tool(progress,dict(fence, stage='downloading', percent=3))
            for invalid in [dict(epoch=fence['epoch']+1),dict(event_ref='f'*32),dict(executor_token='b'*48)]:
                rejected = self.runtime.call_tool(progress, dict(fence,**invalid,stage='downloading',percent=0))
                self.assertTrue(rejected['isError'])
            direct = prefix+'get_invocation_audio'
            self.assertIn(direct,self.schema)
            self.assertEqual(call(direct,**fence,progress_action='preflight'),
                             dict(state='preflight',notice_confirmed=True))
            self.assertEqual(report('downloading',0)['state'],'duplicate')
            for invalid in (dict(stage='downloading'), dict(stage='done',percent=100),
                            dict(stage='failed',reason='arbitrary text'),dict(stage='cancelled',reason='ASR_BUSY')):
                with self.assertRaises(ValueError):
                    self.runtime.call_tool(progress,dict(fence,**invalid))
            rejected = self.runtime.call_tool(progress,dict(fence,stage='done'))
            self.assertEqual(rejected['structuredContent']['error_code'],'AUDIO_PROGRESS_INVALID')
            with patch('voice_audio.prepare',return_value=(b'fixture',)) as prepare, \
                 patch('voice_transcription.transcribe_stream',side_effect=AssertionError('HA ASR')):
                page = call(direct,**fence,progress_action='read',part=0,byte_offset=0,byte_limit=196608)
                self.assertEqual(page['audio_base64'],'Zml4dHVyZQ==')
                self.assertTrue(prepare.call_args.kwargs['whole_short'])
                self.assertNotIn('extended_dot',prepare.call_args.kwargs)
                self.assertEqual(self.schema[prefix+'invocation_finish']['inputSchema']['properties']['text']['maxLength'],4096)
                part = dict(fence,part=0,part_sha256=page['part_sha256'])
                self.assertEqual(call(direct,**part,progress_action='verify')['state'],'authorized')
            self.assertEqual(report('downloading',100)['state'],'updated')
            self.assertEqual(report('transcribing',0)['state'],'updated')
            self.assertEqual(call(direct,**part,progress_action='verify')['state'],'authorized')
            self.assertEqual(call(direct,**part,progress_action='recognized')['completed'],1)
            self.assertEqual(report('transcribing',100)['state'],'updated')
            if ref == 'person-a':
                self.assertEqual(call(progress, **fence,stage='done')['state'],'updated')
                self.assertEqual(call(progress, **fence,stage='done')['state'],'duplicate')
                self.assertEqual(self.progress_edits[-1],(ref,'🤖 Transcription complete.'))
            self.assertNotIn(prefix+'transcribe_invocation_audio',self.schema)
            with self.assertRaises(ValueError):
                self.runtime.call_tool(prefix+'transcribe_invocation_audio',fence)
            self.voice_quotes.remove(ref)
            self.assertEqual(starts[ref]['source_text'],'Assistant fixture')
            self.assertEqual((starts[ref]['chat_jid'], starts[ref]['chat_alias']), (jid, alias))
        start = starts['person-a']
        self.origin = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token')}
        self.assertTrue(call('person_a__account_permissions',**self.origin)['accounts'][0]['granted'])
        target_ref = 'person-b'
        prefix = 'person_a_on_person_b__'
        alias = self.paired(prefix,'resolve_chat_by_name',dict(name='Fixture'))['alias']
        self.assertEqual(self.paired(prefix,'request_chat_permissions',dict(alias=alias,operations=['write']))['operations']['write'],'approved')
        self.paired(prefix,'named_chat_read_status',dict(alias=alias))
        self.paired(prefix,'list_active_chats',dict(since=self.now-60,until=self.now+1))
        self.paired(prefix,'rank_outgoing_chats',dict(since=self.now-60,until=self.now+1))
        self.check_chat(prefix,target_ref,alias)
        rows = call('person_a__delegated_list_messages',**self.origin,target_account=target_ref,target_chat=alias,limit=1)
        self.assertEqual(len(rows['messages']),1)
        completed_jobs = {}
        for ref,start in starts.items():
            fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token','checkpoint_revision','checkpoint')}
            prefix = ref.replace('-','_')+'__'
            from invocation_outbox import process_one
            queued = call(prefix+'invocation_finish',**fields,text='🤖 fixture',queued=True)
            self.assertEqual(call(prefix+'invocation_finish',**fields,text='🤖 fixture',queued=True),queued)
            self.assertEqual(queued['state'],'queued')
            check = dict(job_id=queued['job_id'],executor_token=fields['executor_token'])
            self.assertEqual(call(prefix+'invocation_finish_status',**check),queued)
            from concurrent.futures import ThreadPoolExecutor
            for invalid in (-1,16):
                with self.assertRaises(ValueError):
                    self.runtime.call_tool(prefix+'invocation_finish_status',dict(check,wait_seconds=invalid))
            self.assertEqual(call(prefix+'invocation_finish_status',**check,wait_seconds=1),queued)
            with closing(self.accounts.connect()) as db, db:
                db.execute('UPDATE invocation_outbox SET created=0 WHERE job=?', (queued['job_id'],))
            with ThreadPoolExecutor(max_workers=1) as pool:
                waiting = pool.submit(self.runtime.call_tool,prefix+'invocation_finish_status',dict(check,wait_seconds=3))
                process_one(self.accounts,self.runtime.catalog,ref,('1' if ref=='person-a' else '2')*48)
                end = waiting.result()['structuredContent']
            self.assertEqual(end['state'],'sent')
            self.assertEqual(end['receipt'],'receipt')
            if ref == 'person-a':
                self.assertNotIn((ref,'🤖 Processing ended.'),self.progress_edits)
                self.assertEqual(self.progress_edits.count((ref,'🤖 Transcription complete.')),1)
            else:
                self.assertIn((ref,'🤖 Processing ended.'), self.progress_edits)
            late = dict(stage='transcribing',percent=100,**{k:start[k] for k in
                       ('epoch','chat_jid','message_id','executor_token','event_ref')})
            self.assertTrue(self.runtime.call_tool(prefix+'invocation_audio_progress',late)['isError'])
            completed_jobs[prefix] = check
            with closing(self.accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT expires FROM automation_runtime JOIN invocation_outbox ON runtime=key WHERE job=?',(queued['job_id'],)).fetchone(),(0,))
        # The second enqueue ran retention cleanup after the first delayed job finished.
        for prefix, check in completed_jobs.items():
            self.assertEqual(call(prefix+'invocation_finish_status', **check)['receipt'], 'receipt')
        control = self.invoke('check_audio_playback',byte_limit=196608)
        self.assertEqual(control['next_byte_offset'],196608)
        sample = self.invoke('check_audio_transfer', byte_limit=5242880)
        raw = base64.b64decode(sample['base64'], validate=True)
        self.assertEqual(len(raw), 5242880)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), sample['sha256'])
        self.assertEqual(self.exercised,set(self.schema))
        for name,tool in self.schema.items():
            props = tool['inputSchema']['properties']
            for op in props.get('target_arguments',{'properties':props})['properties'].get('operation',{}).get('enum',[]):
                self.assertIn((name,op),self.nested)
        if manifest := os.environ.get('WA_DISCOVERED_TOOL_NAMES'):
            self.assertEqual(self.exercised,set(json.loads(Path(manifest).read_text())))
        for name in sorted(self.exercised):
            ops = sorted(op for tool,op in self.nested if tool==name)
            print('PASS',name,', '.join(ops))

    def test_poll_decisions_and_revocation(self):
        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name',name='Fixture')['alias']
        args = dict(alias=alias,operation='send_poll',arguments=POLL)
        def submit(payload):
            return self.runtime.call_tool('person_a__write_approved_chat',payload)
        self.assertEqual(submit(args)['structuredContent']['error_code'],'WRITE_NOT_GRANTED')
        self.invoke('person_a__request_chat_permissions',alias=alias,operations=['read','write'])
        with closing(self.accounts.connect()) as db:
            keys = dict(db.execute('SELECT operation,id FROM shared_chat_permissions WHERE account=?',(ref,)))
        chat_permissions.decide(self.accounts,keys['read'],'approve')
        self.assertEqual(submit(args)['structuredContent']['error_code'],'WRITE_NOT_GRANTED')
        chat_permissions.decide(self.accounts,keys['write'],'approve')
        self.assertEqual(submit(args)['structuredContent']['id'],'receipt')
        staged = dict(args, operation='send_media', arguments=dict(stage='begin', kind='document'))
        self.assertEqual(submit(staged)['structuredContent']['error_code'],'VIDEO_DOCUMENT_UNAVAILABLE')
        with patch('video_document.unavailable_reason',return_value=None):
            self.assertEqual(submit(staged)['structuredContent']['error_code'],'INVALID_VIDEO_STAGE')
        old_sdk = dict(IMAGE,path='',source_url='')
        self.assertEqual(self.invoke('person_a__send_media',recipient=CHAT[ref],**old_sdk)['id'],'receipt')
        self.assertEqual(submit(dict(args,operation='send_media',arguments=old_sdk))['structuredContent']['id'],'receipt')
        for options in (['only one'], ['duplicate','duplicate'], [None, 'option']):
            bad = submit(dict(args,arguments=dict(POLL,options=options)))
            self.assertEqual(bad['structuredContent']['error_code'],'INVALID_ARGUMENT')
        with self.assertRaises(ValueError):
            submit(dict(args,arguments=dict(POLL,recipient=CHAT['person-b'])))
        chat_permissions.decide(self.accounts,keys['write'],'revoke')
        self.assertEqual(submit(staged)['structuredContent']['error_code'],'WRITE_NOT_GRANTED')
        self.assertEqual(submit(args)['structuredContent']['error_code'],'WRITE_NOT_GRANTED')
        chat_permissions.set_account_role(self.accounts,ref,ref,'write')
        self.assertEqual(submit(args)['structuredContent']['id'],'receipt')
        with closing(self.accounts.connect()) as db, db:
            db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                       (ref,ref,'send_poll','recipient',CHAT[ref]))
        denied = submit(args)
        self.assertTrue(denied['isError'])
        self.assertEqual(denied['structuredContent']['error_code'],'OPERATION_REVOKED')
        self.assertEqual(denied['structuredContent']['chat_permission'],'denied')
        self.assertNotIn('tool',denied['structuredContent']['next_step'])

    def test_media_read_discards_content_if_access_changes_during_worker_read(self):
        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name', name='Fixture')['alias']
        chat_permissions.set_account_role(self.accounts, ref, ref, 'read')

        def revoke_during_read(*args):
            with closing(self.accounts.connect()) as db, db:
                db.execute('PRAGMA busy_timeout=0')
                db.execute('BEGIN IMMEDIATE')
                chat_permissions.store_account_role(db, ref, 'individual')
            return {'content': [{'type': 'image', 'data': 'fixture-image'}]}

        with patch.object(WorkerTextClient, 'request', side_effect=revoke_during_read) as worker:
            value = self.runtime.call_tool('person_a__get_approved_chat_profile_picture', {'alias': alias})
        self.assertEqual(value['structuredContent']['error_code'], 'READ_NOT_GRANTED')
        self.assertNotIn('fixture-image', str(value))
        worker.assert_called_once()

    def test_native_chat_reads_drop_inflight_result_after_revocation(self):
        ref = 'person-a'
        for op, fields in [('group_info', {}), ('message_context', {'message_id': 'source'}),
                           ('list_messages', {'limit': 1})]:
            with self.subTest(operation=op):
                chat_permissions.set_account_role(self.accounts, ref, ref, 'read')

                def revoke(*args):
                    with closing(self.accounts.connect()) as db, db:
                        db.execute('PRAGMA busy_timeout=0')
                        db.execute('BEGIN IMMEDIATE')
                        chat_permissions.store_account_role(db, ref, 'individual')
                    return {'structuredContent': {'data': 'fixture-private-result'}}

                with patch.object(WorkerTextClient, 'request', side_effect=revoke) as worker:
                    reply = self.runtime.call_tool('person_a__' + op, dict(fields, chat_jid=CHAT[ref]))
                self.assertEqual(reply['structuredContent']['error_code'], 'READ_NOT_GRANTED')
                self.assertNotIn('fixture-private-result', str(reply))
                worker.assert_called_once()

    def test_replaced_slot_requires_a_fresh_endpoint_for_approved_drive_write(self):
        from chat_alias import alias_for_chat

        ref, replacement = 'person-a', 'replacement'
        self.accounts.begin_delete(ref, ref)
        self.accounts.finish_delete(ref)
        self.assertEqual(self.accounts.add('Replacement', replacement), ref)
        alias = alias_for_chat('1' * 48, ref, replacement, CHAT[ref])
        with closing(self.accounts.connect()) as db, db:
            db.execute('INSERT INTO named_aliases VALUES(?,?,?,?)', (ref, replacement, alias, CHAT[ref]))
            db.execute('INSERT INTO named_read_labels VALUES(?,?,?,?)', (ref, replacement, alias, 'Fixture'))
        chat_permissions.set_account_role(self.accounts, ref, replacement, 'write')
        with patch.object(NativeScopedClient, 'request') as dispatch:
            with self.assertRaisesRegex(ValueError, 'Account unavailable'):
                self.runtime.call_tool('person_a__write_approved_chat',
                    dict(alias=alias, operation='drive_begin', arguments=DRIVE))
        dispatch.assert_not_called()

    def test_registry_available_while_worker_returns_a_standing_write_receipt(self):
        from http.client import HTTPConnection
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Event, Thread
        from concurrent.futures import ThreadPoolExecutor
        from scoped_client import ScopedClient

        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name', name='Fixture')['alias']
        accounts = self.accounts
        seen = []
        signed = []
        self.workers.running[ref].standing_text_key = '01' * 32
        peer_alias = self.invoke('person_b__resolve_chat_by_name', name='Fixture')['alias']
        chat_permissions.set_account_role(accounts, 'person-b', 'person-b', 'write')
        awaiting_receipt, allow_receipt = Event(), Event()

        class FixtureWorker(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                method = body['method']
                is_first = self.headers['Authorization'] in ('Bearer ' + ref*8, 'Bearer ' + '1'*48)
                if is_first:
                    signed.append(tuple(k for k in ('Text','Media','Action') if self.headers.get('X-HA-Standing-'+k)))
                    with closing(accounts.connect()) as db, db:
                        db.execute('PRAGMA busy_timeout=500' if method == 'tools/call' else 'PRAGMA busy_timeout=0')
                        try:
                            db.execute('BEGIN IMMEDIATE')
                        except sqlite3.OperationalError as exc:
                            status = str(exc)
                        else:
                            status = 'available'
                            if method == 'tools/call':
                                chat_permissions.store_account_role(db, ref, 'individual')
                    seen.append((method, status))
                    if method == 'tools/call':
                        awaiting_receipt.set()
                        allow_receipt.wait(5)
                data = json.dumps({'jsonrpc': '2.0', 'id': body.get('id'), 'result': {
                    'structuredContent': {'id': 'fixture-receipt', 'status':'sent'}}}).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        with ThreadingHTTPServer(('127.0.0.1', 0), FixtureWorker) as server:
            listener = Thread(target=server.serve_forever)
            listener.start()
            try:
                with patch.object(NativeScopedClient, 'request', ScopedClient.request), patch.object(
                        NativeScopedClient, 'connection', lambda _: HTTPConnection(*server.server_address, timeout=4)):
                    pdf = dict(kind='document',file_name='fixture.pdf',mime_type='application/pdf',data='QUJD'*(210528//3))
                    for op, fields in [('send_poll', POLL), ('drive_begin', DRIVE), ('send_message', {'text': 'שלום'}),
                                       ('send_media',pdf), ('send_media',IMAGE)]:
                        with self.subTest(operation=op):
                            seen.clear()
                            signed.clear()
                            chat_permissions.set_account_role(accounts, ref, ref, 'write')
                            args = dict(alias=alias, operation=op, arguments=fields)
                            awaiting_receipt.clear()
                            allow_receipt.clear()
                            with ThreadPoolExecutor(max_workers=2) as pool:
                                first = pool.submit(self.runtime.call_tool, 'person_a__write_approved_chat', args)
                                try:
                                    self.assertTrue(awaiting_receipt.wait(2))
                                    peer = pool.submit(self.runtime.call_tool, 'person_b__write_approved_chat',
                                        dict(alias=peer_alias, operation='send_poll', arguments=POLL))
                                    self.assertEqual(peer.result(timeout=2)['structuredContent']['id'], 'fixture-receipt')
                                finally:
                                    allow_receipt.set()
                                reply = first.result(timeout=2)
                            self.assertEqual(reply['structuredContent']['id'], 'fixture-receipt')
                            self.assertEqual(reply['structuredContent']['chat_permission'],'allowed')
                            self.assertEqual(json.loads(reply['content'][0]['text']),reply['structuredContent'])
                            self.assertEqual(seen, [('initialize', 'database is locked'),
                                ('notifications/initialized', 'database is locked'), ('tools/call', 'available')])
                            expected = {'send_message': ('Text',), 'send_media': ('Media',), 'send_poll': ('Action',)}.get(op, ())
                            self.assertEqual(signed, [(), (), expected])
                            next_call = self.runtime.call_tool('person_a__write_approved_chat', args)
                            self.assertEqual(next_call['structuredContent']['chat_permission'],'denied')
                            self.assertEqual(next_call['structuredContent']['error_code'], 'TEXT_NOT_GRANTED' if op == 'send_message' else 'WRITE_NOT_GRANTED')
                            self.assertEqual(len(seen), 3)
            finally:
                server.shutdown()
                listener.join()

    def test_inline_image_checks_declared_type_against_bytes_before_dispatch(self):
        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name', name='Fixture')['alias']
        chat_permissions.set_account_role(self.accounts, ref, ref, 'write')
        for raw in (False, True):
            for encoded, mime in [(IMAGE['data'], 'image/png'), ('iVBORw0KGgo=', 'image/jpeg')]:
                with self.subTest(raw=raw, mime=mime), patch.object(WorkerTextClient, 'request') as worker:
                    image = dict(kind='image', data=encoded, mime_type=mime)
                    if raw:
                        reply = self.runtime.call_tool('person_a__send_media', dict(image, recipient=CHAT[ref]))
                    else:
                        reply = self.runtime.call_tool('person_a__write_approved_chat',
                            dict(alias=alias, operation='send_media', arguments=image))
                    worker.assert_not_called()
                    self.assertEqual(reply['structuredContent']['error_code'], 'INVALID_ARGUMENT')
        for image in (IMAGE, dict(kind='image', data='iVBORw0KGgo=', mime_type='image/png'),
                      dict(kind='image', data=IMAGE['data'])):
            with self.subTest(image=image):
                reply = self.invoke('person_a__write_approved_chat', alias=alias, operation='send_media', arguments=image)
                self.assertEqual(reply['id'], 'receipt')

    def test_inline_opus_preserves_audio_on_both_native_accounts(self):
        voice = (ROOT / 'whatsapp_mcp' / 'audio_check_wide.ogg').read_bytes()
        audio = dict(kind='audio', data=base64.b64encode(voice).decode(),
                     mime_type='audio/ogg', file_name='recording.ogg')
        for ref, prefix in [('person-a', 'person_a__'), ('person-b', 'person_b__')]:
            alias = self.invoke(prefix + 'resolve_chat_by_name', name='Fixture')['alias']
            args = dict(alias=alias, operation='send_media', arguments=audio)
            with self.subTest(account=ref), patch.object(WorkerTextClient, 'request') as worker:
                chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
                denied = self.runtime.call_tool(prefix + 'write_approved_chat', args)
                self.assertEqual(denied['structuredContent']['error_code'], 'WRITE_NOT_GRANTED')
                worker.assert_not_called()
                chat_permissions.set_account_role(self.accounts, ref, ref, 'write')
                worker.return_value = dict(structuredContent=dict(id='receipt'))
                self.assertEqual(self.invoke(prefix + 'write_approved_chat', **args)['id'], 'receipt')
                worker.assert_called_once_with('tools/call', dict(name='send_media',
                    arguments=dict(audio, recipient=CHAT[ref])))

    def test_approved_video_audio_on_both_native_accounts(self):
        def download(client, jid, mid, source, kind, mimes):
            self.assertEqual((jid, mid, kind, mimes), (CHAT[client.ref], 'source', 'VIDEO', {'video/mp4'}))
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=s=32x32:r=5',
                            '-f','lavfi','-i','sine=d=1:r=16000','-t','1','-c:v','mpeg4','-c:a','aac',
                            '-f','mp4','-fd','1','fd:'], stdout=source, check=True)
            source.seek(0)
            raw = source.read()
            source.seek(0)
            return len(raw), hashlib.sha256(raw).hexdigest()

        worker = self.enterContext(patch('audio_transfer.download', side_effect=download))
        for ref, prefix in (('person-a', 'person_a__'), ('person-b', 'person_b__')):
            self.archives[ref].execute("UPDATE messages SET media_type='video' WHERE message_id='source'")
            name = prefix + 'get_approved_chat_media'
            props = self.schema[name]['inputSchema']['properties']
            self.assertIn('video_audio', props['audio_output']['enum'])
            alias = self.invoke(prefix + 'resolve_chat_by_name', name='Fixture')['alias']
            args = dict(alias=alias, message_id='source', audio_output='video_audio', byte_limit=2048, byte_offset=0)
            data = b''
            for index in range(2):
                chat_permissions.set_account_role(self.accounts, ref, ref, 'individual')
                denied = self.runtime.call_tool(name, args)['structuredContent']
                self.assertEqual(denied['error_code'], 'READ_NOT_GRANTED')
                self.assertNotIn('base64', denied)
                chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
                response = self.runtime.call_tool(name, args)
                p = response['structuredContent']
                self.assertEqual([item['type'] for item in response['content']], ['text'])
                self.assertEqual(json.loads(response['content'][0]['text']),
                                 {k:v for k,v in p.items() if k != 'base64'})
                self.assertNotIn("error_code", p, p.get("error_code"))
                self.assertEqual((p['source_kind'],p['mime_type'],p['duration_ms']), ('video','audio/ogg',1000))
                part = base64.b64decode(p['base64'], validate=True)
                self.assertEqual((p['byte_offset'],p['byte_count']), (len(data),len(part)))
                self.assertEqual(p['chunk_sha256'], hashlib.sha256(part).hexdigest())
                data += part
                self.assertEqual(p['complete'], index == 1)
                if not index:
                    args['byte_offset'] = p['next_byte_offset']
            self.assertEqual(data[:4], b'OggS')
            self.assertIn(b'OpusHead', data)
            self.assertEqual((len(data),hashlib.sha256(data).hexdigest()), (p['bytes'],p['sha256']))
        self.assertEqual(worker.call_count, 2)

    def test_approved_original_document(self):
        data = bytes(range(256)) * 9
        def download(client, jid, mid, source, kind, mimes, *, metadata, original, progress=None):
            self.assertTrue(original)
            self.assertEqual((jid, mid, kind, mimes), (CHAT[client.ref], 'source', 'FILE', None))
            metadata['mime'] = 'application/zip'
            source.write(data)
            return len(data), hashlib.sha256(data).hexdigest()
        worker = self.enterContext(patch('audio_transfer.download', side_effect=download))
        for ref, prefix in (('person-a', 'person_a__'), ('person-b','person_b__')):
            self.archives[ref].execute("UPDATE messages SET media_type='document' WHERE message_id='source'")
            self.archives[ref].commit()
            chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
            alias = self.invoke(prefix + 'resolve_chat_by_name', name='Fixture')['alias']
            tool = prefix + 'get_approved_chat_media'
            args = dict(alias=alias, message_id='source', file_output='original',byte_offset=0,byte_limit=1024)
            def read():
                return self.runtime.call_tool(tool,args)['structuredContent']
            first = read()
            self.assertEqual(first['mime_type'],'application/zip')
            self.assertEqual(base64.b64decode(first['base64']),data[:1024])
            args['byte_offset']=first['next_byte_offset']
            chat_permissions.set_account_role(self.accounts, ref, ref, 'individual')
            denied = read()
            self.assertEqual(denied['error_code'],'READ_NOT_GRANTED')
            self.assertNotIn('base64',denied)
            chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
            self.archives[ref].execute("UPDATE messages SET deleted=1 WHERE message_id='source'")
            self.archives[ref].commit()
            self.assertEqual(read()['error_code'],'ATTACHMENT_UNAVAILABLE')
            # Restore visibility only in the disposable fixture and finish the same cursor.
            self.archives[ref].execute("UPDATE messages SET deleted=0 WHERE message_id='source'")
            self.archives[ref].commit()
            args['byte_limit']=5242880
            final = read()
            self.assertTrue(final['complete'])
            self.assertEqual(base64.b64decode(final['base64']), data[1024:])
        self.assertEqual(worker.call_count,2)

    def test_approved_audio_pages_follow_native_and_delegated_permissions(self):
        from account_inventory import paired_tools
        paired = {tool['name'] for tool in paired_tools(enrollment=True, triggers=True)}
        self.assertIn('paired_phone__get_invocation_audio', paired)
        self.assertNotIn('paired_phone__get_approved_chat_media', paired)
        limit = 5 * 1024 * 1024
        payloads = {ref: bytes([i]) * (limit + 17) for i, ref in enumerate(CHAT, 1)}

        def download(client, jid, mid, source, kind, mimes, *, metadata, original, progress=None):
            self.assertTrue(original)
            self.assertEqual((jid, mid, kind), (CHAT[client.ref], 'source', 'AUDIO'))
            data = payloads[client.ref]
            metadata['mime'] = 'audio/ogg'
            source.write(data)
            source.seek(0)
            return len(data), hashlib.sha256(data).hexdigest()

        worker = self.enterContext(patch('audio_transfer.download', side_effect=download))
        self.enterContext(patch('audio_transfer.inspect_audio'))
        for ref, prefix in (('person-a', 'person_a__'), ('person-b', 'person_b__'),
                            ('person-b', 'person_a_on_person_b__')):
            name = prefix + 'get_approved_chat_media'
            props = self.schema[name]['inputSchema']['properties']
            delegated = '_on_' in prefix
            if delegated:
                fields = self.start_fixture_reply()
                self.origin = {k:fields[k] for k in ('epoch','chat_jid','message_id','executor_token')}
                props = props['target_arguments']['properties']
                alias = self.paired(prefix, 'resolve_chat_by_name', dict(name='Fixture'))['alias']
            else:
                alias = self.invoke(prefix + 'resolve_chat_by_name', name='Fixture')['alias']
                chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
            self.assertEqual(props['byte_limit']['maximum'], limit)
            self.assertIn('video_audio', props['audio_output']['enum'])
            self.assertEqual(props['byte_offset']['maximum'], 2_000_000_000 - 1)
            self.assertEqual(props['file_output']['enum'], ['original'])
            args = dict(alias=alias, message_id='source', audio_output='base64', byte_limit=limit, byte_offset=0)
            request = dict(self.origin, target_arguments=args) if delegated else args
            data = payloads[ref]
            for offset in (0, limit):
                self.assertEqual(args['byte_offset'], offset)
                response = self.runtime.call_tool(name, request)
                page = response['structuredContent']
                self.assertNotIn('base64', json.loads(response['content'][0]['text']))
                chunk = base64.b64decode(page['base64'], validate=True)
                self.assertEqual(chunk, data[offset:offset + limit])
                self.assertEqual((page['byte_offset'], page['byte_count']), (offset, len(chunk)))
                self.assertEqual(page['chunk_sha256'], hashlib.sha256(chunk).hexdigest())
                self.assertEqual(page['sha256'], hashlib.sha256(data).hexdigest())
                self.assertEqual(page['complete'], offset == limit)
                if offset == 0:
                    args['byte_offset'] = page['next_byte_offset']
                    if delegated:
                        with self.assertRaises(ValueError):
                            self.runtime.call_tool(name, dict(request, executor_token='x' * 64))
                    else:
                        chat_permissions.set_account_role(self.accounts, ref, ref, 'individual')
                        denied = self.runtime.call_tool(name, request)['structuredContent']
                        self.assertEqual(denied['error_code'], 'READ_NOT_GRANTED')
                        self.assertNotIn('base64', denied)
                        chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
            if delegated:
                self.invoke('person_a__invocation_finish', **fields, cancel=True)
                with self.assertRaises(ValueError):
                    self.runtime.call_tool(name, request)
            else:
                chat_permissions.set_account_role(self.accounts, ref, ref, 'individual')
        self.assertEqual(worker.call_count, 3)

    def test_image_json_survives_text_only_host(self):
        from cloud_listener import CloudServer
        from http.client import HTTPConnection
        from threading import Thread
        # 16x16 blue JPEG with two legal comment segments to match a phone photo size.
        jpg = base64.b64decode(
            '/9j/4AAQSkZJRgABAgAAAQABAAD//gAPTGF2YzYzLjEuMTAxAP/bAEMACAQEBAQEBQUFBQUFBgYGBgYGBgYGBgYGBgcHBwgI'
            'CAcHBwYGBwcICAgICQkJCAgICAkJCgoKDAwLCw4ODhERFP/EAEwAAQEAAAAAAAAAAAAAAAAAAAAHAQEBAAAAAAAAAAAAAAAAAA'
            'AFBxABAAAAAAAAAAAAAAAAAAAAABEBAAAAAAAAAAAAAAAAAAAAAP/AABEIABAAEAMBIgACEQADEQD/2gAMAwEAAhEDEQA/AI4Av4p//9k=')
        def comment(n):
            return b'\xff\xfe' + (n+2).to_bytes(2,'big') + b'x'*n
        raw = jpg[:2] + comment(46000) + comment(93779-len(jpg)-46008) + jpg[2:]
        self.assertEqual(len(raw), 93779)
        image = dict(type='image', mimeType='image/jpeg', data=base64.b64encode(raw).decode())
        native = dict(content=[dict(type='text',text='image, image/jpeg, 93779 bytes'), image])
        token = 'a'*40
        with CloudServer(0,token,self.runtime) as server:
            thread = Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                for ref, prefix in [('person-a','person_a__'), ('person-b','person_b__')]:
                    name = prefix+'get_approved_chat_media'
                    self.assertIn('image_output', self.schema[name]['inputSchema']['properties'])
                    alias = self.invoke(prefix+'resolve_chat_by_name',name='Fixture')['alias']
                    self.archives[ref].execute("UPDATE messages SET media_type='image' WHERE message_id='source'")
                    args = dict(alias=alias,message_id='source')
                    chat_permissions.set_account_role(self.accounts,ref,ref,'read')
                    with patch.object(WorkerTextClient,'request',return_value=native) as worker:
                        self.assertEqual(self.runtime.call_tool(name,args)['content'],native['content'])
                        for field in ('image_output','audio_output'):
                            params = dict(name=name,arguments=dict(args,**{field:'base64'}))
                            with closing(HTTPConnection(*server.server_address,timeout=5)) as conn:
                                conn.request('POST','/mcp',json.dumps(dict(jsonrpc='2.0',id=1,method='tools/call',params=params)),
                                             headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                                reply = json.load(conn.getresponse())['result']
                            self.assertFalse(reply.get('isError'))
                            obj = json.loads(reply['content'][0]['text'])
                            self.assertEqual(obj,reply['structuredContent'])
                            self.assertEqual((obj['mime_type'],obj['bytes'],obj['sha256']),
                                             ('image/jpeg',93779,hashlib.sha256(raw).hexdigest()))
                            self.assertEqual(base64.b64decode(obj['base64'],validate=True),raw)
                        self.assertEqual(worker.call_count,3)
                        self.assertEqual(worker.call_args.args[-1]['arguments'],dict(chat_jid=CHAT[ref],message_id='source'))
            finally:
                server.shutdown()
                thread.join()

    def test_image_output_rejects_wrong_or_unavailable_source(self):
        ref = 'person-a'
        name = 'person_a__get_approved_chat_media'
        alias = self.invoke('person_a__resolve_chat_by_name',name='Fixture')['alias']
        args = dict(alias=alias,message_id='source',image_output='base64')
        chat_permissions.set_account_role(self.accounts,ref,ref,'read')
        with patch.object(WorkerTextClient,'request') as worker:
            self.assertEqual(self.runtime.call_tool(name,args)['structuredContent']['error_code'],'IMAGE_FORMAT_UNSUPPORTED')
            for extra in (dict(byte_offset=0), dict(byte_limit=1), dict(audio_output='base64')):
                with self.assertRaises(ValueError):
                    self.runtime.call_tool(name,dict(args,**extra))
            worker.assert_not_called()
            self.archives[ref].execute("UPDATE messages SET media_type='image' WHERE message_id='source'")
            image = dict(type='image',mimeType='image/jpeg',data='/9j/')
            png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='
            worker.return_value = dict(content=[dict(image,mimeType='image/png',data=png)])
            payload = self.runtime.call_tool(name,args)['structuredContent']
            self.assertEqual((payload['mime_type'],payload['base64']),('image/png',png))
            for blocks in ([],[image,image],[dict(image,data='bad')],[dict(image,mimeType='image/png')]):
                worker.return_value = dict(content=blocks)
                value = self.runtime.call_tool(name,args)
                self.assertTrue(value['isError'])
                self.assertNotIn('/9j/',str(value))
            def revoke(*_):
                chat_permissions.set_account_role(self.accounts,ref,ref,'individual')
                return dict(content=[image])
            worker.side_effect = revoke
            denied = self.runtime.call_tool(name,args)
            self.assertEqual(denied['structuredContent']['error_code'],'READ_NOT_GRANTED')
            self.assertNotIn('/9j/',str(denied))

    def test_attachment_read_checks_message_and_worker_again_before_returning(self):
        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name', name='Fixture')['alias']
        chat_permissions.set_account_role(self.accounts, ref, ref, 'read')
        args = dict(alias=alias, message_id='source')
        content = {'content': [{'type': 'image', 'mimeType': 'image/jpeg', 'data': 'fixture-image'}]}

        def delete_source(*_):
            self.archives[ref].execute('UPDATE messages SET deleted=1 WHERE message_id=?', ('source',))
            return content

        def replace_worker(*_):
            self.workers.running[ref] = SimpleNamespace(process=SimpleNamespace(poll=lambda: None), token='new-worker')
            return content

        with patch.object(WorkerTextClient, 'request', side_effect=delete_source) as worker:
            value = self.runtime.call_tool('person_a__get_approved_chat_media', args)
        self.assertEqual(value['structuredContent']['error_code'], 'ATTACHMENT_UNAVAILABLE')
        self.assertNotIn('fixture-image', str(value))
        worker.assert_called_once()
        self.archives[ref].execute('UPDATE messages SET deleted=0 WHERE message_id=?', ('source',))
        with patch.object(WorkerTextClient, 'request', side_effect=replace_worker) as worker:
            with self.assertRaisesRegex(ValueError, 'Account unavailable'):
                self.runtime.call_tool('person_a__get_approved_chat_media', args)
        worker.assert_called_once()

    def test_reaction_read_rechecks_permission_after_archive_returns(self):
        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name', name='Fixture')['alias']
        for target in (alias, CHAT[ref]):
            with self.subTest(target=target):
                chat_permissions.set_account_role(self.accounts, ref, ref, 'read')

                def read(*args):
                    with closing(self.accounts.connect()) as db, db:
                        db.execute('PRAGMA busy_timeout=0')
                        db.execute('BEGIN IMMEDIATE')
                        chat_permissions.store_account_role(db, ref, 'individual')
                    return {'reactions': [{'emoji': 'fixture-reaction', 'count': 1}]}

                with patch('archive_client.query', side_effect=read) as archive:
                    response = self.runtime.call_tool('person_a__message_reactions',
                        dict(chat_jid=target, message_id='source'))
                self.assertEqual(response['structuredContent']['error_code'], 'READ_NOT_GRANTED')
                self.assertNotIn('fixture-reaction', str(response))
                archive.assert_called_once()

    def test_reaction_read_grants_and_visibility(self):
        from reaction_scope import observation_scope
        ref = 'person-a'
        alias = self.invoke('person_a__resolve_chat_by_name', name='Fixture')['alias']
        def reactions(mid='source',limit=100):
            return self.runtime.call_tool('person_a__message_reactions',
                dict(chat_jid=alias,message_id=mid,limit=limit))['structuredContent']
        self.assertEqual(reactions()['error_code'],'READ_NOT_GRANTED')
        self.invoke('person_a__request_chat_permissions',alias=alias,operations=['read'])
        self.assertEqual(reactions()['error_code'],'READ_NOT_GRANTED')
        with closing(self.accounts.connect()) as db:
            key, = db.execute('select id from shared_chat_permissions where account=? and operation=?',(ref,'read')).fetchone()
        chat_permissions.decide(self.accounts,key,'approve')
        canonical = self.runtime.call_tool('person_a__message_reactions',dict(chat_jid=CHAT[ref],message_id='source'))
        self.assertEqual(canonical['structuredContent'],reactions())
        self.assertEqual(observation_scope(self.accounts,ref),(False,{CHAT[ref]:True}))
        self.assertEqual(observation_scope(self.accounts,'person-b'),(True,{}))
        self.accounts.set_permission('person-a','person-b','person-a','person-b','read')
        self.assertEqual(observation_scope(self.accounts,'person-b'),(False,{}))
        archive = self.archives[ref]
        archive.execute('insert into reactions values(?,?,?,?,1,1,0)',(CHAT[ref],'source','other','👍🏽'))
        self.assertTrue(reactions(limit=1)['reactions_truncated'])
        self.assertEqual(reactions('missing')['error_code'],'MESSAGE_UNAVAILABLE')
        for col in ('deleted','expires_at'):
            archive.execute(f'update messages set {col}=1')
            self.assertEqual(reactions()['error_code'],'MESSAGE_UNAVAILABLE')
            archive.execute(f'update messages set {col}=0')
        archive.execute('drop table reactions')
        self.assertEqual(reactions()['reaction_coverage'],'unavailable')
        chat_permissions.decide(self.accounts,key,'revoke')
        self.assertEqual(reactions()['error_code'],'READ_NOT_GRANTED')
        self.assertEqual(observation_scope(self.accounts,ref),(False,{}))

    def paired(self,prefix,op,args):
        return self.invoke(prefix+op,**self.origin,target_arguments=args)

    def check_chat(self,prefix,ref,alias):
        def call(op, **args):
            if '_on_' in prefix:
                return self.paired(prefix,op,args)
            return self.invoke(prefix+op,**args)
        jid = CHAT[ref]
        signature = dict(text='🤖 fixture',reply_to='source')
        items = call('list_messages',chat_jid=alias,limit=1)['messages']
        self.assertEqual(items[0]['message_id'], 'source')
        observed = call('message_reactions',chat_jid=alias,message_id=items[0]['message_id'])
        self.assertEqual(observed['reaction_coverage'], 'observed_only')
        self.assertEqual(observed['reactions'], [{'emoji':'✅','count':2}])
        self.assertEqual(items[0]['reactions'], observed['reactions'])
        call('group_info',chat_jid=jid)
        call('message_context',chat_jid=jid,message_id='source')
        self.assertEqual(items[0]['media_type'],'audio')
        call('get_approved_chat_media',alias=alias,message_id='source')
        with patch('voice_transcription.transcribe_stream',return_value={'language':'he','transcript':'בדיקה'}) as decoder:
            self.assertEqual(call('transcribe_message',chat_jid=jid,message_id='source',language='he')['transcript'],'בדיקה')
            self.assertEqual(call('transcribe_message',chat_jid=alias,message_id='source',language='he')['transcript'],'בדיקה')
            self.assertLessEqual(decoder.call_count,1)
            with closing(self.accounts.connect()) as db, db:
                db.execute("UPDATE voice_transcripts SET result='invalid-json'")
            previous = decoder.call_count
            self.assertEqual(call('transcribe_message',chat_jid=alias,message_id='source',language='he')['transcript'],'בדיקה')
            self.assertEqual(decoder.call_count, previous+1)
            with closing(self.accounts.connect()) as db, db:
                db.execute('UPDATE voice_transcripts SET expires=0')
            previous = decoder.call_count
            call('transcribe_message',chat_jid=alias,message_id='source',language='he')
            self.assertEqual(decoder.call_count, previous+1)

        call('get_approved_chat_profile_picture',alias=alias)
        call('send_approved_chat_text',alias=alias,**signature)
        operations = {'send_message':signature,'send_poll':POLL,'send_media':IMAGE,'typing':{'on':True},'drive_begin':DRIVE}
        if ref=='person-a':
            operations.update(delete_message=dict(message_id='source'),edit_message=dict(message_id='receipt',text='edited'),react=dict(message_id='source',emoji='👍'))
        for op,args in operations.items():
            if op not in ('react','delete_message'):
                dest = 'chat_jid' if op in ('typing','edit_message') else 'recipient'
                call(op,**{dest:jid},**args)
            call('write_approved_chat',alias=alias,operation=op,arguments=args)
        call('drive_status',job=JOB)
        if ref=='person-a':
            call('drive_report_upload',job=JOB,acknowledged_bytes=12)
        call('drive_commit',job=JOB)
        if '_on_' not in prefix:
            with patch('drive_admin.cancel',return_value=dict(job=JOB,drive_state='cancelled_deleted',receipt=None)) as cancel:
                self.assertEqual(call('drive_cancel',job=JOB)['drive_state'],'cancelled_deleted')
                cancel.assert_called_once_with(ref,JOB)


if __name__ == '__main__':
    unittest.main()
