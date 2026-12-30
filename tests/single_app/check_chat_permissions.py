from contextlib import closing
import base64
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
import chat_permissions as grants
from cloud_catalog import AccountEndpoint
from named_chats import bind, RESOLVE, STATUS


class SharedPermissions(unittest.TestCase):
    def test_media_limits_distinguish_preview_inline_and_total(self):
        from cloud_catalog import cross_account_call
        from named_chat_reads import ApprovedChatReads, CHAT_MEDIA
        from scoped_client import InlineMediaTooLarge
        from worker_download import MAX_BYTES, MAX_DOCUMENT_BYTES

        reader = ApprovedChatReads(None,None,'person-a','gen',None,Mock(return_value='video'),None)
        reader._authorized_worker = Mock(return_value=Mock(token='fixture'))
        binding = ('person-a','gen','alias')
        def read(**extra):
            reply = reader.read_media(CHAT_MEDIA,dict(alias='alias',message_id='mid',**extra),binding,'1@g.us')
            self.assertTrue(reply['isError'])
            self.assertEqual(json.loads(reply['content'][0]['text']),reply['structuredContent'])
            return reply['structuredContent']
        reader.videos.read = Mock(return_value=dict(isError=True, structuredContent=dict(
            error_code='VIDEO_TOO_LARGE', limit_bytes=MAX_BYTES, bytes=MAX_BYTES+1)))
        preview = read()
        self.assertEqual(preview['limit_scope'],'video_preview')
        self.assertIn('file_output=original',preview['next_step'])
        self.assertNotIn('older direct',preview['next_step'])
        reader.videos.read.return_value['structuredContent']['bytes'] = MAX_DOCUMENT_BYTES+1
        self.assertNotIn('file_output',read()['next_step'])
        reader.audio.read = Mock()
        for kind,mode in [('video',dict(video_output='original')),('file',dict(file_output='original')),
                          ('audio',dict(audio_output='base64'))]:
            reader.archive.return_value = 'document' if kind=='file' else kind
            reader.audio.read.return_value = dict(isError=True, structuredContent=dict(
                error_code=kind.upper()+'_TOO_LARGE', limit_bytes=MAX_DOCUMENT_BYTES, bytes=MAX_DOCUMENT_BYTES+1))
            total = read(**mode)
            self.assertEqual(total['limit_scope'],'original_file')
            self.assertNotIn('file_output',total['next_step'])
        with patch('codex_sends.WorkerTextClient.request',side_effect=InlineMediaTooLarge):
            self.assertIn('audio_output=base64',read()['next_step'])
            reader.archive.return_value='document'
            token = cross_account_call.set(True)
            try:
                scoped = read()
                self.assertNotIn('file_output',scoped['next_step'])
                self.assertNotIn('byte_offset',scoped['next_step'])
            finally:
                cross_account_call.reset(token)
            reader.archive.side_effect = ['document',None]
            self.assertEqual(read(),dict(error_code='ATTACHMENT_UNAVAILABLE'))

    def test_legacy_document_pages_share_authorization_and_original_limits(self):
        from cloud_catalog import cross_account_call, requesting_only, all_chats_binding
        from named_chat_catalog import CHAT_MEDIA
        from responder_context import grok_request
        from scoped_client import MAX_RESPONSE_BYTES
        from tool_failures import classify

        root = Path(self.enterContext(TemporaryDirectory()))
        accounts = Accounts(root)
        ref = accounts.add('Example','generation')
        grants.initialize(accounts)
        worker = SimpleNamespace(token='fixture',process=SimpleNamespace(poll=lambda:None))
        workers = SimpleNamespace(account_locks={ref:RLock()},running={ref:worker})
        native = AccountEndpoint(ref,{RESOLVE,STATUS,'list_messages'},lambda:[],Mock())
        endpoint = bind(native,{'token':'fixture'},SimpleNamespace(root=root,accounts=accounts),workers)
        with patch('named_chats.archive_client.query', return_value=['1@g.us']):
            alias = endpoint.call_tool(RESOLVE,dict(name='Fixture'))['structuredContent']['alias']
        archive = self.enterContext(patch('named_chats.archive_client.query', return_value='document'))
        data = b'a' * MAX_RESPONSE_BYTES + b'b'
        def download(client, jid, mid, file, kind, mimes, *, metadata, original):
            self.assertTrue(original)
            self.assertEqual((jid, mid, kind, mimes), ('1@g.us','fixture','FILE',None))
            metadata['mime'] = 'application/zip'
            file.write(data)
            return len(data), hashlib.sha256(data).hexdigest()
        stream = self.enterContext(patch('audio_transfer.download',side_effect=download))
        inline = self.enterContext(patch('codex_sends.WorkerTextClient.request'))
        fields = dict(alias=alias,message_id='fixture',byte_offset=0,byte_limit=MAX_RESPONSE_BYTES)
        def read(**changes):
            return endpoint.call_tool(CHAT_MEDIA,dict(fields,**changes))['structuredContent']
        self.assertEqual(read()['error_code'],'READ_NOT_GRANTED')
        grants.set_account_role(accounts,ref,'generation','read')
        for context, value in ((cross_account_call,True),(requesting_only,True),(all_chats_binding,('source','target'))):
            token = context.set(value)
            try:
                with self.assertRaises(ValueError):
                    read()
            finally:
                context.reset(token)
        for kind in ('audio','image','video'):
            archive.return_value = kind
            self.assertEqual(read()['error_code'],'INVALID_ARGUMENT')
        archive.return_value = 'document'
        for extra in (dict(audio_output='native'),dict(byte_limit=5242881),dict(byte_offset=2_000_000_000),
                      dict(byte_limit=False),dict(transfer_key='a'*64),dict(parallel=True)):
            with self.assertRaises(ValueError) as rejected:
                read(**extra)
            detail = classify('tools/call',rejected.exception)['structuredContent']
            self.assertEqual(detail['error_code'],'INVALID_ARGUMENT')
            self.assertFalse(detail['automatic_retry'])
            self.assertIn('file_output=original',detail['next_step'])
            self.assertNotIn('a'*64,str(detail))
        stream.assert_not_called()
        first = read()
        self.assertEqual(first['source_kind'],'file')
        self.assertFalse(first['complete'])
        self.assertEqual(first['next_byte_offset'],MAX_RESPONSE_BYTES)
        with grok_request():
            self.assertEqual(read(byte_offset=first['next_byte_offset'])['error_code'],'AUDIO_BUSY')
        self.assertEqual(read(file_output='original',byte_offset=first['next_byte_offset'])['error_code'],'AUDIO_BUSY')
        second = read(byte_offset=first['next_byte_offset'])
        self.assertTrue(second['complete'])
        for page in (first,second):
            raw = base64.b64decode(page['base64'],validate=True)
            self.assertEqual(raw,data[page['byte_offset']:page['byte_offset']+page['byte_count']])
            self.assertEqual(page['chunk_sha256'],hashlib.sha256(raw).hexdigest())
            self.assertEqual(page['sha256'],hashlib.sha256(data).hexdigest())
        stream.assert_called_once()
        grants.set_account_role(accounts,ref,'generation','individual')
        self.assertEqual(read()['error_code'],'READ_NOT_GRANTED')
        inline.assert_not_called()

    def test_late_invocation_remembers_the_original_approval_request(self):
        import invocation_queue
        from invocation_timing import INVOCATION_WINDOW_SECONDS
        with TemporaryDirectory() as directory:
            accounts = Accounts(directory)
            ref = accounts.add('Example', 'generation')
            grants.initialize(accounts)
            with closing(accounts.connect()) as db, db:
                invocation_queue.install(db)
                now, = db.execute('SELECT unixepoch()').fetchone()
            binding = (ref, 'generation', 'CHAT_example')
            stamp = now - INVOCATION_WINDOW_SECONDS + 60
            args = (accounts, binding, 'Example', stamp, 'a' * 32)
            self.assertEqual(grants.request_invocation_write(*args), {'write':'pending'})
            self.assertEqual(grants.request_invocation_write(*args), {'write':'already_handled'})

    def test_deleting_account_does_not_create_new_permission_requests(self):
        with TemporaryDirectory() as directory:
            accounts = Accounts(directory)
            ref = accounts.add('Example', 'generation')
            grants.initialize(accounts)
            accounts.begin_delete(ref, 'generation')
            binding = (ref, 'generation', 'CHAT_example')
            with self.assertRaisesRegex(ValueError, 'Account'):
                grants.request(accounts, binding, 'Example', ['write'])
            with self.assertRaisesRegex(ValueError, 'Account'):
                grants.request_invocation_write(accounts, binding, 'Example', 0)
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM shared_chat_permissions').fetchone(), (0,))

    def test_only_newer_owner_invocation_reopens_revoked_write(self):
        with TemporaryDirectory() as directory:
            accounts = Accounts(Path(directory))
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            binding = (ref,accounts.generation(ref),'CHAT_example')
            request = lambda stamp: grants.request_invocation_write(accounts,binding,'Example',stamp)['write']
            self.assertEqual(request(0),'pending')
            with closing(accounts.connect()) as db:
                key, = db.execute('SELECT id FROM shared_chat_permissions').fetchone()
            grants.decide(accounts,key,'approve')
            grants.decide(accounts,key,'revoke')
            with closing(accounts.connect()) as db:
                revoked, = db.execute('SELECT updated FROM shared_chat_permissions').fetchone()
            self.assertEqual(request(revoked),'revoked')
            self.assertEqual(request(revoked+1),'pending')
            self.assertEqual(request(revoked+1),'pending')
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT id,state FROM shared_chat_permissions').fetchall(),[(key,'pending')])

    def test_approve_all_uses_requested_role_only_until_revoked(self):
        with TemporaryDirectory() as directory:
            accounts = Accounts(Path(directory))
            first, other = [accounts.add(label,gen) for label,gen in [('First','gen1'),('Other','gen2')]]
            grants.initialize(accounts)
            def request(ref, alias, ops):
                return grants.request(accounts,(ref,accounts.generation(ref),alias),alias,ops)
            self.assertEqual(request(first,'chat1',['read','write']),{'read':'pending','write':'pending'})
            def approve(role):
                with closing(accounts.connect()) as db:
                    key, = db.execute('SELECT id FROM shared_chat_permissions WHERE operation=? AND account=?',
                                      (role,first)).fetchone()
                grants.approve_all_for_request(accounts,key)
                with self.assertRaises(ValueError):
                    grants.approve_all_for_request(accounts,key)
            approve('read')
            self.assertEqual(request(first,'chat2',['read']),{'read':'approved'})
            self.assertEqual(request(other,'chat2',['read']),{'read':'pending'})
            self.assertEqual(request(first,'chat1',['write']),{'write':'pending'})
            approve('write')
            self.assertEqual(request(first,'chat2',['write']),{'write':'approved'})
            grants.set_account_role(accounts,first,'gen1','individual')
            self.assertEqual(request(first,'chat2',['write']),{'write':'pending'})
            with self.assertRaises(ValueError):
                grants.set_account_role(accounts,first,'gen2','write')

    def test_pending_source_is_consumed_even_if_write_is_later_approved(self):
        from invocation_queue import install
        import time
        with TemporaryDirectory() as directory:
            accounts = Accounts(Path(directory))
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            binding = (ref,'generation','CHAT_example')
            now = int(time.time())
            with closing(accounts.connect()) as db, db:
                install(db)
                db.execute("INSERT INTO invocation_queue(responder,account,generation,chat,action,event_ref,deadline) VALUES('r',?,'generation','chat','action','first',?)",(ref,now+600))
            self.assertEqual(grants.request_invocation_write(accounts,binding,'Example',now,'first'),{'write':'pending'})
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM invocation_queue').fetchone()[0],0)
                key, = db.execute('SELECT id FROM shared_chat_permissions').fetchone()
            grants.decide(accounts,key,'approve')
            self.assertEqual(grants.request_invocation_write(accounts,binding,'Example',now,'first'),{'write':'already_handled'})
            self.assertEqual(grants.request_invocation_write(accounts,binding,'Example',now,'second'),{'write':'approved'})

    def test_existing_policy_inventory_and_revocation(self):
        import json
        from legacy_permissions import inventory, revoke, guard
        with TemporaryDirectory() as directory:
            accounts = Accounts(Path(directory))
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            operation = dict(tool='send_message', argument_scope='constrained',
                starts_at='2020-01-01T00:00:00Z',expires_at='2099-01-01T00:00:00Z',
                arguments={'recipient':['1@g.us','2@g.us']})
            profile = {'policy':json.dumps({'grants':[operation]})}
            approvals = SimpleNamespace(profile=lambda r:profile)
            server = SimpleNamespace(accounts=accounts,workers=SimpleNamespace(approvals=approvals),
                catalog=SimpleNamespace(endpoints={ref:SimpleNamespace(allowed_tools={'send_message'})}))
            entries = inventory(server)
            self.assertEqual(len(entries),2)
            key = next(k for k,v in entries.items() if v[0][-1]=='1@g.us')
            revoke(server,key)
            self.assertEqual(len(inventory(server)),1)
            # Another dashboard may have just committed the same decision.
            with patch('legacy_permissions.inventory', return_value=entries):
                with self.assertRaisesRegex(ValueError, 'Permission unavailable'):
                    revoke(server,key)
            with self.assertRaises(ValueError):
                guard(accounts,ref,'send_message',{'recipient':'1@g.us'})
            guard(accounts,ref,'send_message',{'recipient':'2@g.us'})
            guard(accounts,ref,'list_messages',{'chat_jid':'1@g.us'})
            remaining = inventory(server)
            accounts.begin_delete(ref, 'generation')
            with patch('legacy_permissions.inventory', return_value=remaining):
                with self.assertRaisesRegex(ValueError, 'Permission unavailable'):
                    revoke(server, next(iter(remaining)))
            with closing(accounts.connect()) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM revoked_legacy_scopes').fetchone(), (1,))

    def test_wide_write_directory_is_not_a_worker_manifest(self):
        import json
        import invocation_queue
        from runtime_config import MAX_DYNAMIC_OWNER_CHATS
        from automation_library import AutomationLibrary
        with TemporaryDirectory() as directory:
            accounts = Accounts(directory)
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            AutomationLibrary(accounts,[ref])
            grants.set_account_role(accounts,ref,'generation','write')
            profile = dict(token='fixture',invocation_source_events=True,invocation_routes={'1@g.us':{}},
                policy=json.dumps({'grants':[dict(tool=tool,argument_scope='constrained',arguments={field:['1@g.us']})
                    for tool,field in [('send_message','recipient'),('typing','chat_jid'),('message_context','chat_jid')]]}))
            chats = [f'{100000000000000000+i}@g.us' for i in range(1000)]
            def routes():
                return grants.invocation_write_bindings(accounts,ref,profile)
            with closing(accounts.connect()) as db, db:
                invocation_queue.install(db)
                db.executemany('INSERT INTO named_aliases VALUES(?,?,?,?)',
                    [(ref,'generation',grants.alias_for_chat('fixture',ref,'generation',jid),jid) for jid in chats])
            self.assertEqual(routes(),{})
            with closing(accounts.connect()) as db, db:
                for i,jid in enumerate(chats[:MAX_DYNAMIC_OWNER_CHATS+2]):
                    db.execute("INSERT INTO dashboard_action_sources VALUES('key',?,?,?,?,?,?,?)",
                        (str(i),ref,'generation',jid,'m','new','now'))
                    db.execute("INSERT INTO dashboard_action_history(key,action,state,stamp) VALUES('key',?,'complete','now')",(str(i),))
                for index,gen,ttl in [(-1,'generation',300),(-2,'old',300),(-3,'generation',-1)]:
                    db.execute("""INSERT INTO invocation_queue(responder,account,generation,chat,action,event_ref,deadline)
                        VALUES('key',?,?,?,?,?,unixepoch()+?)""",(ref,gen,chats[index],str(index),'event',ttl))
            selected = routes()
            self.assertEqual(len(selected),MAX_DYNAMIC_OWNER_CHATS)
            self.assertEqual(next(iter(selected)),chats[-1])
            self.assertFalse(set(chats[-3:-1]+chats[:3]) & selected.keys())
            self.assertIn(chats[MAX_DYNAMIC_OWNER_CHATS+1],selected)
            grants.set_account_role(accounts,ref,'generation','read')
            self.assertEqual(routes(),{})

    def test_bootstrap_compound_route_from_exact_write_approval(self):
        import json
        from invoked_approval import InvokedApprovals
        from worker_policy import invocation_routes
        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root)
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            profile = dict(token='fixture',send_recipients=['1@g.us'],invocation_source_events=True,
                invocation_routes={'1@g.us':dict(automation='responder',quote_required=True,editable=False)},
                signal={'watches':{'FAMILY':'2@g.us'}},
                policy=json.dumps({'grants':[dict(tool=tool,argument_scope='constrained',arguments={field:values})
                    for tool,field,values in [('send_message','recipient',['1@g.us']),
                        ('typing','chat_jid',['1@g.us']),('group_info','chat_jid',['1@g.us']),('message_context','chat_jid',['2@g.us'])]]}))
            approvals = InvokedApprovals(accounts,root,{ref:profile},{})
            endpoint = bind(AccountEndpoint(ref,{RESOLVE,STATUS,'send_message'},lambda:[],Mock()),profile,approvals,Mock())
            with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='["2@g.us"]')):
                alias = endpoint.call_tool(RESOLVE,{'name':'Family'})['structuredContent']['alias']
            endpoint.call_tool('request_chat_permissions',{'alias':alias,'operations':['write']})
            self.assertEqual(grants.invocation_write_bindings(accounts,ref,profile),{})
            with closing(accounts.connect()) as db:
                key, = db.execute('SELECT id FROM shared_chat_permissions').fetchone()
            grants.decide(accounts,key,'approve')
            approvals.write_bindings[ref] = grants.invocation_write_bindings(accounts,ref,profile)
            configured = approvals.profile(ref)
            metadata = next(g for g in json.loads(configured['policy'])['grants'] if g['tool']=='group_info')
            self.assertEqual(metadata['arguments']['chat_jid'], ['1@g.us','2@g.us'])
            self.assertEqual(invocation_routes(configured)['2@g.us'],profile['invocation_routes']['1@g.us'])
            self.assertEqual(profile['send_recipients'],['1@g.us'])
            grants.decide(accounts,key,'revoke')
            self.assertEqual(grants.invocation_write_bindings(accounts,ref,profile),{})

    def test_all_chats_is_directional_and_revocable(self):
        from cloud_catalog import CloudCatalog
        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root)
            a,b = accounts.add('A','a'),accounts.add('B','b')
            grants.initialize(accounts)
            def permissions(op,args):
                choice = accounts.permission_targets(a)[0][-1]
                return {'structuredContent':{'requesting_account':a,'accounts':[{
                    'account_ref':b,'granted':choice!='none','role':choice.split('_')[0],
                    'chat_scope':'all' if choice.endswith('_all') else 'approved'}]}}
            worker = SimpleNamespace(token='fixture',process=SimpleNamespace(poll=lambda:None))
            profile = dict(token='fixture',send_recipients=[],policy='{"grants":[]}')
            endpoint = bind(AccountEndpoint(b,{RESOLVE,STATUS,'list_messages','send_message'},lambda:[],Mock()),
                profile,SimpleNamespace(root=root,accounts=accounts),SimpleNamespace(account_locks={b:RLock()},running={b:worker}))
            catalog = CloudCatalog([AccountEndpoint(a,{'account_permissions'},lambda:[],permissions),endpoint],accounts,[a,b])
            def paired(op,**args):
                return catalog.call_tool('person_a_on_person_b__'+op,dict(chat_jid='origin',message_id='src',
                    executor_token='x'*40,epoch=1,target_arguments=args))
            accounts.set_permission(a,b,'a','b','read_all')
            with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='["1@g.us"]')):
                alias = paired(RESOLVE,name='Example')['structuredContent']['alias']
            self.assertFalse(paired(STATUS,alias=alias)['isError'])
            self.assertTrue(endpoint.call_tool(STATUS,{'alias':alias})['isError'])
            with self.assertRaises(ValueError):
                paired('send_approved_chat_text',alias=alias,text='example')
            accounts.set_permission(a,b,'a','b','write_all')
            with patch('codex_sends.WorkerTextClient.request',return_value={'receipt':'fixture'}) as send:
                self.assertEqual(paired('send_approved_chat_text',alias=alias,text='example'),{'receipt':'fixture'})
                send.assert_called_once()
            accounts.set_permission(a,b,'a','b','write')
            self.assertTrue(paired(STATUS,alias=alias)['isError'])
            accounts.set_permission(a,b,'a','b','none')
            with self.assertRaises(ValueError):
                paired(STATUS,alias=alias)

    def test_standing_inline_media_contract(self):
        from codex_sends import WorkerTextClient
        client = WorkerTextClient('person-a', 'fixture')
        media = dict(recipient='120363000123@g.us',kind='document',mime_type='application/pdf',
                     file_name='fixture.pdf',caption='🤖 שלום',data='JVBERg==')
        def headers(**changes):
            return client._call_headers(dict(name='send_media',arguments=dict(media,**changes)))
        self.assertEqual(headers(),{})
        client.standing_text_key = bytes(range(32)).hex()
        with patch('codex_sends.time.time',return_value=1700000000), patch('codex_sends.secrets.token_hex',return_value='a'*32):
            # The native test consumes exactly this same cross-language fixture.
            proof = headers()['X-HA-Standing-Media']
            self.assertEqual(proof, '1700000000.' + 'a'*32 + '.0a184d8f9dd3d364b27d6e132e72040c271bac84771edbc7f0818b30ba34a802')
            for key in media:
                self.assertNotEqual(headers(**{key:media[key]+'x'})['X-HA-Standing-Media'],proof)
            for change in [dict(stage='begin'),dict(source_url='https://example.invalid'),dict(path='a'),dict(data=''),dict(caption='a\0b')]:
                with self.assertRaises(ValueError):
                    headers(**change)

    def test_typed_action_proofs(self):
        import hashlib
        import hmac
        from codex_sends import WorkerTextClient
        client = WorkerTextClient('person-a', 'fixture')
        key = bytes(range(32))
        client.standing_text_key = key.hex()
        jid = '120363000123@g.us'
        for op,target,args,expected in [
            ('react','chat_jid',dict(message_id='m',emoji='👍'),['m','👍']),
            ('typing','chat_jid',dict(on=False),['false']),
            ('get_profile_picture','jid',dict(preview=True),['true']),
            ('send_poll','recipient',dict(question='מי',options=['א','ב']),['מי','false','א','ב']),
            ('delete_message','chat_jid',dict(message_id='m'),['m']),
            ('edit_message','chat_jid',dict(message_id='m',text='new'),['m','new']),
        ]:
            with self.subTest(op=op):
                proof=client._call_headers(dict(name=op,arguments={target:jid,**args}))['X-HA-Standing-Action']
                stamp,nonce,mac = proof.split('.')
                data='\0'.join([op,'person-a',stamp,nonce,jid,*expected]).encode()
                self.assertEqual(mac,hmac.new(key,data,hashlib.sha256).hexdigest())

    def test_standing_text_worker_handoff(self):
        from codex_sends import WorkerTextClient
        key = bytes(range(32)).hex()
        client = WorkerTextClient('person-a', 'fixture')
        client.standing_text_key = key
        payload = dict(recipient='123456789@s.whatsapp.net', text='שלום', reply_to='quote')
        with patch('codex_sends.time.time', return_value=1700000000), patch('codex_sends.secrets.token_hex', return_value='a'*32):
            header = client._call_headers(dict(name='send_message', arguments=payload))
            self.assertEqual(header['X-HA-Standing-Text'].split('.')[-1],
                             'c4e046d5be32166c733618e87b25b895524cc1431759673714b121d906e7c394')
            self.assertFalse(client._call_headers(dict(name='forward_message', arguments=payload)))
            self.assertFalse(WorkerTextClient('person-a','fixture')._call_headers(dict(name='send_message', arguments=payload)))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root)
            grants.initialize(accounts)
            for index in range(4):
                generation = f'gen{index}'
                ref = accounts.add(f'Example {index}', generation)
                native = AccountEndpoint(ref, {RESOLVE, STATUS, 'send_message','send_media','list_messages'}, lambda:[], Mock())
                worker = SimpleNamespace(token='fixture', process=SimpleNamespace(poll=lambda:None), standing_text_key=key)
                workers = SimpleNamespace(account_locks={ref:RLock()},running={ref:worker})
                profile = dict(token='fixture', send_recipients=[], policy='{"grants":[]}')
                call = bind(native,profile,SimpleNamespace(root=root,accounts=accounts),workers).call_tool
                with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='["1@g.us"]')):
                    alias = call(RESOLVE,dict(name='Group'))['structuredContent']['alias']
                request = dict(alias=alias,operations=['write'])
                if index % 2:
                    call('request_chat_permissions',request)
                    with closing(accounts.connect()) as db:
                        row = db.execute("SELECT id FROM shared_chat_permissions WHERE account=? AND operation='write'",(ref,)).fetchone()
                    grants.decide(accounts,row[0],'approve')
                else:
                    grants.set_account_role(accounts,ref,generation,'write')
                self.assertEqual(call('request_chat_permissions',request)['structuredContent'],
                                 dict(alias=alias, operations={'write':'approved'}))
                fields = dict(text='🤖 test', reply_to='quote')
                with patch.object(WorkerTextClient,'request',autospec=True) as send:
                    call('send_approved_chat_text',dict(alias=alias,**fields))
                    call('write_approved_chat',dict(alias=alias,operation='send_message',arguments=fields))
                    call('send_message',dict(recipient='1@g.us',**fields))
                    self.assertEqual(send.call_count,3)
                    for client,method,params in (c.args for c in send.call_args_list):
                        self.assertEqual((client.ref,client.standing_text_key,method),(ref,key,'tools/call'))
                        self.assertEqual(params,dict(name='send_message',arguments=dict(recipient='1@g.us',**fields)))
                    media = dict(kind='document',file_name='sample.pdf',mime_type='application/pdf',
                                 caption='🤖 Example',data='QUJD'*(210528//3))
                    request = dict(alias=alias,operation='send_media',arguments=media)
                    call('write_approved_chat',request)
                    call('send_media',dict(media,recipient='1@g.us'))
                    self.assertEqual(send.call_count,5)
                    for client,method,params in (c.args for c in send.call_args_list[-2:]):
                        self.assertEqual((client.ref,client.standing_text_key,method),(ref,key,'tools/call'))
                        self.assertEqual(params,dict(name='send_media',arguments=dict(media,recipient='1@g.us')))
                        self.assertIn('X-HA-Standing-Media',client._call_headers(params))
                    with patch('named_chat_writes.legacy_permissions.blocked',return_value=True):
                        with self.assertRaises(ValueError):
                            call('write_approved_chat',request)
                    if index % 2:
                        grants.decide(accounts,row[0],'revoke')
                    else:
                        grants.set_account_role(accounts,ref,generation,'read')
                    with self.assertRaises(ValueError):
                        call('send_approved_chat_text',dict(alias=alias,**fields))
                    with self.assertRaises(ValueError):
                        call('write_approved_chat',request)
                    self.assertEqual(send.call_count,5)

    def test_shared_grant_lifecycle(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root)
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            native = AccountEndpoint(ref,{RESOLVE,STATUS,'send_message','send_media','list_messages'},lambda:[],Mock())
            worker = SimpleNamespace(token='fixture',process=SimpleNamespace(poll=lambda:None))
            workers = SimpleNamespace(account_locks={ref:RLock()},running={ref:worker})
            profile = {'token':'fixture','send_recipients':['1@g.us'],'policy':'{"grants":[]}'}
            endpoint = bind(native,profile,SimpleNamespace(root=root,accounts=accounts),workers)
            def call(tool,**args):
                return endpoint.call_tool(tool,args)
            with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='["1@g.us"]')):
                alias = call(RESOLVE,name='Group')['structuredContent']['alias']
            self.assertEqual(call(RESOLVE,name='1@g.us',chat_type='group')['structuredContent']['error_code'],'NOT_FOUND')
            def request():
                return grants.request(accounts,(ref,'generation',alias),'Group',['read','send_text'])
            profile['send_recipients'] = []
            pending = call('request_chat_permissions',alias=alias,operations=['send_text'])['structuredContent']
            self.assertEqual(pending['error_code'],'INVALID_ARGUMENT')
            with self.assertRaises(ValueError):
                call('send_approved_chat_text',alias=alias,text='example')
            profile['send_recipients'] = ['1@g.us']
            self.assertEqual(request(),{'read':'pending','send_text':'pending'})
            with closing(accounts.connect()) as db:
                keys = dict(db.execute('SELECT operation,id FROM shared_chat_permissions'))
            grants.decide(accounts,keys['read'],'approve')
            self.assertEqual(call(RESOLVE,name='1@g.us',chat_type='group')['structuredContent'],dict(alias=alias))
            for jid,kind in [('1@g.us','contact'), ('2@g.us','group')]:
                self.assertEqual(call(RESOLVE,name=jid,chat_type=kind)['structuredContent']['error_code'],'NOT_FOUND')
            grants.decide(accounts,keys['send_text'],'decline')
            self.assertEqual(request(),{'read':'approved','send_text':'pending'})
            self.assertEqual(call(STATUS,alias=alias)['structuredContent']['access'],'standing')
            with patch('codex_sends.WorkerTextClient.request',return_value={'receipt':'fixture'}) as send:
                with self.assertRaises(ValueError):
                    call('send_approved_chat_text',alias=alias,text='example')
                with closing(accounts.connect()) as db:
                    keys['send_text'] = db.execute("SELECT id FROM shared_chat_permissions WHERE operation='send_text'").fetchone()[0]
                grants.decide(accounts,keys['send_text'],'approve')
                self.assertEqual(call('send_approved_chat_text',alias=alias,text='example'),{'receipt':'fixture'})
                grants.decide(accounts,keys['send_text'],'revoke')
                with self.assertRaises(ValueError):
                    call('send_approved_chat_text',alias=alias,text='example')
                send.assert_called_once()
                def react(**extra):
                    return call('write_approved_chat',alias=alias,operation='react',
                                arguments=dict(message_id='fixture',emoji='👍',**extra))
                with self.assertRaises(ValueError):
                    react()
                call('request_chat_permissions',alias=alias,operations=['write'])
                with closing(accounts.connect()) as db:
                    write_id = db.execute("SELECT id FROM shared_chat_permissions WHERE operation='write'").fetchone()[0]
                grants.decide(accounts,write_id,'approve')
                picture = 'get_approved_chat_profile_picture'
                self.assertIn(picture, endpoint.allowed_tools)
                call(picture,alias=alias,preview=True)
                self.assertEqual(send.call_args.args[1],{'name':'get_profile_picture','arguments':{'jid':'1@g.us','preview':True}})
                attachment = 'get_approved_chat_media'
                self.assertIn(attachment, endpoint.allowed_tools)
                with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='true')), patch('codex_sends.WorkerTextClient.request', return_value={'content':[{'type':'audio','data':'YQ==','mimeType':'audio/ogg'}]}) as fetch:
                    received = call(attachment,alias=alias,message_id='fixture')
                    self.assertEqual(received['content'][0]['type'],'audio')
                    fetch.assert_called_once_with('tools/call',{'name':'get_media','arguments':{'chat_jid':'1@g.us','message_id':'fixture'}})
                    with self.assertRaises(ValueError):
                        call(attachment,alias=alias,message_id='fixture',chat_jid='2@g.us')
                from scoped_client import InlineMediaTooLarge, MAX_RESPONSE_BYTES
                with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='"document"')), patch('codex_sends.WorkerTextClient.request',side_effect=InlineMediaTooLarge):
                    large = call(attachment,alias=alias,message_id='fixture')
                    detail = large['structuredContent']
                    self.assertEqual(json.loads(large['content'][0]['text']),detail)
                    self.assertEqual(detail['error_code'],'MEDIA_INLINE_TOO_LARGE')
                    self.assertEqual(detail['limit_bytes'],MAX_RESPONSE_BYTES)
                    self.assertEqual(detail['limit_scope'],'inline_worker_response')
                    self.assertEqual(detail['max_file_bytes'],2_000_000_000)
                    self.assertEqual(detail['max_page_bytes'],5*1024*1024)
                    self.assertFalse(detail['automatic_retry'])
                    for text in ('file_output=original', 'transfer_key','byte_offset=0','byte_limit=5242880',
                                 'next_byte_offset','exactly alias, message_id, byte_offset and byte_limit'):
                        self.assertIn(text,detail['next_step'])
                image = dict(kind='image',data='/9j/',mime_type='image/jpeg')
                call('write_approved_chat',alias=alias,operation='send_media',arguments=image)
                self.assertEqual(send.call_args.args[1]['arguments'],dict(image,recipient='1@g.us'))
                with self.assertRaises(ValueError):
                    call('write_approved_chat',alias=alias,operation='send_media',arguments=dict(image,path='/tmp/image'))
                react()
                self.assertNotIn('react_approved_chat', endpoint.allowed_tools)
                self.assertEqual(send.call_args.args[1]['arguments']['chat_jid'],'1@g.us')
                with self.assertRaises(ValueError):
                    react(chat_jid='other@g.us')
                grants.decide(accounts,write_id,'revoke')
                with self.assertRaises(ValueError):
                    react()
            grants.decide(accounts,keys['read'],'revoke')
            self.assertEqual(call(STATUS,alias=alias)['structuredContent']['error_code'],'READ_NOT_GRANTED')
            self.assertEqual(call(picture,alias=alias)['structuredContent']['error_code'],'READ_NOT_GRANTED')
            self.assertEqual(call(attachment,alias=alias,message_id='fixture')['structuredContent']['error_code'],'READ_NOT_GRANTED')

if __name__=='__main__':
    unittest.main()
