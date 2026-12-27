"""Exercise SELF enrollment without a WhatsApp session or network."""
from contextlib import closing
from pathlib import Path
import sys
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from owner_pairing import OwnerPairing, DEFAULT_NAMES
from signal_lists import SignalLists
from workers import Workers


class PairingTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.accounts = Accounts(root/'registry')
        self.source = self.accounts.add('Owner','gen')
        self.target = 'person-b'
        self.chat = '100000001@s.whatsapp.net'
        self.phone = '100000002@s.whatsapp.net'
        profile = dict(invocation_routes={self.phone:dict(automation='owner-phone-person-b')},
                       send_recipients=[self.phone],signal=dict(invocation_names='old',watches={}))
        profiles = {self.target:profile}
        self.lists = SignalLists(self.accounts,profiles)
        self.live = Workers(self.accounts,root/'workers',profiles=profiles)
        services = SimpleNamespace(accounts=self.accounts,workers=self.live,profiles=profiles,
                                   worker_sessions=Mock(),signal_lists=self.lists)
        config = dict(source=self.source,target=self.target,display_name='Second',phone_digits='100000002')
        routes = [dict(ref=r,tools=['invocation_start','invocation_finish','send_media']) for r in (self.source,self.target)]
        self.p = OwnerPairing(services,config,routes,AutomationLibrary(self.accounts,profiles))
        self.addCleanup(self.p.close)
        self.p.stage._start = Mock(side_effect=self.start)
        self.p.reader = Mock()
        self.p.reader.pairing_qr.return_value = SimpleNamespace(status=200,body=b'\x89PNG\r\n\x1a\nfixture')
        self.p.reader.health.return_value = 'Awaiting QR scan'
        self.endpoint = Mock(ref=self.source)
        self.endpoint.call_tool.return_value = dict(structuredContent=dict(chat_jid=self.chat,from_me=True,id='sent'))
        self.authorize = Mock()
        self.identity = patch('owner_pairing.paired_identity',side_effect=self.identity_for).start()
        self.addCleanup(patch.stopall)

    def identity_for(self,storage,ref):
        return self.chat if ref == self.source else self.phone

    def start(self,ref):
        self.p.staged.mkdir()
        return Mock()

    def request(self,op,chat=None):
        return self.p.run(self.endpoint,'gen',chat or self.chat,'action',op,self.authorize)

    def automatic(self, *, legacy=False, enrolled=False):
        import json
        from owner_phone_policy import SELF_TOOLS
        self.p.close()
        self.accounts.reserved_pairing_slot = None  # replacing the fixed-mode fixture
        services = self.p.services
        grants = [dict(tool=tool,argument_scope='constrained',arguments={field:[self.chat]},
                       starts_at="2020-01-01T00:00:00Z",expires_at="2099-01-01T00:00:00Z")
                  for tool,field in SELF_TOOLS.items()]
        if enrolled:
            grants.append(dict(tool='send_media',argument_scope='constrained',
                               starts_at="2020-01-01T00:00:00Z",expires_at="2099-01-01T00:00:00Z",
                               arguments=dict(recipient=[self.chat],kind=['image'],path=[''],source_url=[''])))
        source = dict(policy=json.dumps(dict(account=self.source,grants=grants,version=1,backend_revision='a'*40,catalog_sha256='b'*64)),
                      token='a'*48,signal=dict(label='FIRST',invocation_names='First',watches={}))
        services.profiles.clear()
        services.profiles[self.source] = source
        self.lists = services.signal_lists = SignalLists(self.accounts,services.profiles)
        config = dict(source=self.source)
        if enrolled:
            config['include_enrolled'] = True
        if legacy:
            config['dashboard_url'] = 'https://ha.example/whatsapp_mcp/ingress'
        self.p = OwnerPairing(services,config,self.p.routes[:1],AutomationLibrary(self.accounts,[self.source]))
        self.addCleanup(self.p.close)
        self.p.stage._start = Mock(side_effect=self.start)
        self.p.reader = Mock()
        self.p.reader.pairing_qr.return_value = SimpleNamespace(status=200,body=b'\x89PNG\r\n\x1a\nfixture')
        self.p.reader.health.return_value = 'Logged in'
        patch('owner_pairing.paired_label',return_value='New phone').start()

    def publisher(self):
        self.live.publishers[self.target] = SimpleNamespace(
            stop=SimpleNamespace(is_set=lambda:False),thread=SimpleNamespace(is_alive=lambda:True))

    def empty_catalog(self):
        from invoked_approval import InvokedApprovals
        self.live.approvals = InvokedApprovals(self.accounts,self.live.storage.parent,self.live.profiles,{})
        self.live.approvals.pairing = self.p
        from cloud_catalog import CloudCatalog
        catalog = CloudCatalog([],self.accounts)
        catalog.library = self.p.library
        catalog.invocation_providers = {}
        catalog.paired_phones = self.p.managed
        catalog.paired_enrollment = self.p.include_enrolled
        catalog.trigger_edits = True
        return catalog

    def activate(self):
        from owner_phone_policy import PUBLIC
        catalog = self.empty_catalog()
        lifecycle = Mock()
        with patch('scoped_endpoint.configured_catalog',side_effect=OSError('transient')):
            self.p.reconcile(catalog,lifecycle)
        self.assertFalse(self.p.activated)
        self.assertEqual(catalog.endpoints,{})
        lifecycle.monitor.assert_not_called()
        self.p.retry_activation_at = 0
        self.p.reconcile(catalog,lifecycle)
        self.p.reconcile(catalog,lifecycle)
        self.assertTrue(self.p.activated)
        self.assertEqual(catalog.endpoints[self.target].allowed_tools,PUBLIC)
        self.assertEqual(catalog.local_generations[self.target],self.accounts.generation(self.target))
        self.assertIn(self.target,self.live.source_handlers)
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        lifecycle.monitor.assert_called_once()
        self.publisher()
        return catalog

    def test_dashboard_link_uses_own_settings_and_survives_restart(self):
        from account_detail import AccountDetail
        from owner_phone_policy import PUBLIC
        self.automatic(enrolled=True)
        (self.live.storage/self.source).mkdir()
        catalog, lifecycle = self.empty_catalog(), Mock()
        ref = self.accounts.add('Dashboard phone', 'dashboard')
        (self.live.storage/ref).mkdir()
        self.p.sessions.health.return_value = 'Awaiting QR scan'
        self.p.reconcile(catalog,lifecycle)
        self.assertNotIn(ref,self.p.managed)
        self.assertNotIn(ref,catalog.endpoints)
        self.p.next_dashboard_check = 0
        self.p.sessions.health.return_value = 'Logged in'
        self.p.reconcile(catalog,lifecycle)
        self.p.next_dashboard_check = 0
        self.p.reconcile(catalog,lifecycle)
        lifecycle.monitor.assert_called_once()
        self.assertEqual(catalog.endpoints[ref].allowed_tools,PUBLIC)
        self.assertEqual(catalog.local_generations[ref],'dashboard')
        self.assertEqual(self.p.managed,{ref:self.phone})
        profile = self.live.profiles[ref]
        self.assertEqual(profile['send_recipients'],[self.phone])
        self.assertNotIn(self.chat,profile['policy'])
        self.assertNotEqual(profile['token'],self.live.profiles[self.source]['token'])
        self.assertTrue(profile['invocation_reactions'])
        self.assertEqual(set(self.lists.saved_values(ref,'dashboard','names')),set(DEFAULT_NAMES))
        for kind,value in [('names','עוזרת'),('reactions','⭐')]:
            model = AccountDetail.load(self.accounts,self.p.sessions,self.lists,ref,kind)
            self.assertEqual(model.selected,kind)
            self.lists.edit(ref,'dashboard',kind,value,True)
            self.assertNotIn(value,self.lists.saved_values(self.source,'gen',kind))
        self.automatic(enrolled=True)
        self.assertEqual(self.p.managed,{ref:self.phone})
        self.assertEqual(self.live.profiles[ref]['token'],profile['token'])
        self.assertIn('עוזרת',self.lists.saved_values(ref,'dashboard','names'))
        self.assertIn('⭐',self.lists.saved_values(ref,'dashboard','reactions'))
        self.endpoint.call_tool.assert_not_called()

    def test_existing_dashboard_link_is_enrolled_without_rescanning(self):
        self.accounts.reserved_pairing_slot = None
        ref = self.accounts.add('Existing', 'existing')
        (self.live.storage/self.source).mkdir()
        (self.live.storage/ref).mkdir()
        self.p.sessions.health.return_value = 'Logged in'
        self.automatic(enrolled=True)
        self.p.reconcile(self.empty_catalog(),Mock())
        self.assertEqual(self.p.managed,{ref:self.phone})
        self.assertEqual(self.accounts.dashboard_identity(ref),('Existing','existing'))
        self.endpoint.call_tool.assert_not_called()

    def test_dashboard_duplicate_phone_cannot_acquire_another_route(self):
        self.automatic(enrolled=True)
        (self.live.storage/self.source).mkdir()
        ref = self.accounts.add('Duplicate', 'duplicate')
        (self.live.storage/ref).mkdir()
        self.identity.side_effect = lambda storage,slot: self.chat
        self.p.sessions.health.return_value = 'Logged in'
        lifecycle = Mock()
        self.p.reconcile(self.empty_catalog(),lifecycle)
        self.assertNotIn(ref,self.p.managed)
        self.assertNotIn(ref,self.lists.base)
        self.assertNotIn(ref,self.live.profiles)
        lifecycle.monitor.assert_not_called()

    def test_dashboard_link_requires_enrollment_and_stable_identity(self):
        self.automatic()
        (self.live.storage/self.source).mkdir()
        ref = self.accounts.add('Dashboard phone','dashboard')
        (self.live.storage/ref).mkdir()
        self.p.sessions.health.return_value = 'Logged in'
        with patch.object(self.live,'stop_for_policy_reload') as stop:
            self.p.reconcile(self.empty_catalog(),Mock())
            stop.assert_not_called()
            self.assertNotIn(ref,self.p.managed)
            self.automatic(enrolled=True)
            stop.side_effect = lambda slot: setattr(self,'phone','100000003@s.whatsapp.net')
            self.p.reconcile(self.empty_catalog(),Mock())
            stop.assert_called_once_with(ref)
        self.assertNotIn(ref,self.live.bound_routes)
        self.assertNotIn(ref,self.live.profiles)
        with closing(self.accounts.connect()) as db:
            self.assertIsNone(db.execute('SELECT 1 FROM owner_auto_phones WHERE target=?',(ref,)).fetchone())
            self.assertIsNone(db.execute('SELECT 1 FROM dot_automations WHERE key=?',('owner-phone-'+ref,)).fetchone())

    def test_automatic_account_discovery(self):
        from owner_pairing import schema
        automatic = schema({},automatic=True)
        fixed = schema({})
        self.assertEqual(automatic['inputSchema'],fixed['inputSchema'])
        for phrase in ('Add a WhatsApp account','הוספת חשבון','QR','explicit owner','admin link'):
            self.assertIn(phrase,automatic['description'])
        self.assertIn('preconfigured',fixed['description'])

    def test_enrolled_route_from_assignment_notice(self):
        import account_inventory
        import json
        self.automatic()
        self.request('begin')
        self.assertEqual(self.request('status')['state'],'linked')
        catalog = self.activate()
        self.live.running[self.target] = Mock()
        self.p.services.worker_sessions.health_by_account.return_value = {
            self.source:'Signed out', self.target:'Logged in'}
        account_inventory.refresh(self.p.services,catalog)
        snapshot = json.loads(catalog.call_tool('automation_list',{})['content'][0]['text'])['assignment_snapshot']
        entry, = snapshot['accounts']
        self.assertEqual(entry['account_ref'],self.target)
        self.assertEqual(entry['owner_reply_policy'],'self_or_verified_write')
        self.assertEqual(entry['invocation_names'],list(DEFAULT_NAMES))
        args = dict(account_ref=self.target,generation_stamp=entry['generation_stamp'],
                    assignment_revision=snapshot['revision'])
        result = catalog.call_tool('paired_phone__route_check',args)['structuredContent']
        self.assertEqual(result,dict(args,scope='self_only',status='registered'))
        from grok_runtime import GrokRuntime
        from responder import save
        grok = GrokRuntime(catalog)
        with patch('responder.post_webhook'):
            save(self.accounts,'grok','https://grok.com/example','fixture')
        for bot in (catalog,grok):
            with self.assertRaises(ValueError):
                bot.call_tool('paired_phone__route_check',args)
        incoming = json.loads(grok.call_tool('automation_list',{})['content'][0]['text'])['assignment_snapshot']
        self.assertEqual(incoming['accounts'],[entry])
        args['assignment_revision'] = incoming['revision']
        self.assertEqual(grok.call_tool('paired_phone__route_check',args)['structuredContent']['status'],'registered')
        from owner_requests import set_permission
        for key in ('cross_chat','schedule'):
            set_permission(self.accounts,self.target,self.accounts.generation(self.target),key,True,expected=False)
        checked = grok.call_tool('paired_phone__route_check',dict(args,include_owner_request_permissions=True))
        self.assertEqual(checked['structuredContent'],json.loads(checked['content'][0]['text']))
        self.assertEqual(checked['structuredContent']['owner_request_permissions'],dict(cross_chat=True,schedule=True,image_reply=False))
        with self.assertRaises(ValueError):
            catalog.call_tool('paired_phone__route_check',args)
        self.p.services.worker_sessions.health_by_account.return_value[self.target] = 'Signed out'
        account_inventory.refresh(self.p.services,catalog)
        with self.assertRaises(ValueError):
            grok.call_tool('paired_phone__route_check',args)

    def test_expired_grants_skip_qr(self):
        self.automatic()
        source = self.live.profiles[self.source]
        source['policy'] = source['policy'].replace('2099-', '2021-')
        with self.assertRaises(ValueError):
            self.request('begin')
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.endpoint.call_tool.assert_not_called()

    def test_dot_paired_start_without_history(self):
        self.exercise_owner_reply(self.phone)

    def test_enrolled_write_dm(self):
        self.exercise_owner_reply('100000003@s.whatsapp.net')

    def test_enrolled_write_group(self):
        self.exercise_owner_reply('100000000001@g.us')

    def test_paired_image(self):
        self.exercise_owner_reply(self.phone,special='image')

    def test_paired_image_group(self):
        self.exercise_owner_reply('100000000001@g.us',special='image')

    def test_paired_image_private(self):
        self.exercise_owner_reply('100000003@s.whatsapp.net',special='image')

    def test_paired_failed_reply(self):
        self.exercise_owner_reply(self.phone,special='failed')

    def exercise_owner_reply(self,chat,special=None):
        import chat_permissions
        chat_permissions.initialize(self.accounts)
        import sqlite3
        from datetime import datetime, timezone
        from account_inventory import stamp
        from named_archive import query
        from worker_signals import InvocationSourceSocket

        self.automatic(enrolled=bool(special))
        self.request('begin')
        self.assertEqual(self.request('status')['state'],'linked')
        catalog = self.activate()
        generation = self.accounts.generation(self.target)
        binding = dict(account_ref=self.target,generation_stamp=stamp(self.target,generation))
        if special:
            chat_permissions.set_account_role(self.accounts,self.target,generation,'write')
        if chat != self.phone:
            from scoped_endpoint import configured_catalog
            from run import replace_routes
            profile = self.live.profiles[self.target]
            def role(value):
                chat_permissions.set_account_role(self.accounts,self.target,generation,value)
            role('write')
        sock = Mock()
        receiver = InvocationSourceSocket(sock,self.accounts,self.target,generation)
        archive = sqlite3.connect(':memory:',check_same_thread=False)
        self.addCleanup(archive.close)
        archive.execute('CREATE TABLE chats(jid,name)')
        archive.execute('CREATE TABLE messages(seq,chat_jid,message_id,text,timestamp,edited_at,deleted,expires_at,from_me,sender_jid,forwarded)')
        archive.execute("ALTER TABLE messages ADD COLUMN media_type TEXT DEFAULT ''")
        archive.execute("INSERT INTO messages VALUES(-1,?,'original','',0,0,0,0,0,NULL,0,'audio')", (chat,))
        self.live.running[self.target] = SimpleNamespace(process=SimpleNamespace(poll=lambda:None),token='fixture')
        tool_names = {t['name'] for t in catalog.list_tools()}
        self.assertIn('paired_phone__transcribe_message', tool_names)
        self.assertIn('paired_phone__invocation_audio_progress',tool_names)
        self.assertNotIn('person_b__invocation_audio_progress',tool_names)
        self.assertNotIn('person_b__transcribe_message', tool_names)
        self.assertNotIn('person_b__get_media', tool_names)
        sent = []
        quote = 'original'
        def native(method, params):
            args = params['arguments']
            if params['name']=='message_context':
                self.assertEqual((args['before'],args['after']),(0,0))
                if args['message_id'] in ('original','replacement'):
                    row = dict(id=args['message_id'],chat_jid=chat,text='Original question',from_me=False,media_type='audio')
                else:
                    row = dict(id=mid,chat_jid=chat,text=text,from_me=True,reply_to=quote)
                    if kind=='reaction' and chat==self.phone:
                        row['media_type']='audio'
                return dict(structuredContent=dict(chat_jid=chat,target_index=0,messages=[row]))
            if params['name'] in ('send_message','send_media'):
                sent.append(args)
                return dict(structuredContent=dict(id='reply',chat_jid=chat,from_me=True))
            if params['name']=='check_text_send':
                return dict(structuredContent=dict(jid=chat,reply_chat_jid=chat,
                    reply_id=args['reply_to'],allow_send=True,recipient_allowed=True))
            return dict(structuredContent={})
        self.enterContext(patch('scoped_client.NativeScopedClient.request',side_effect=native))
        self.enterContext(patch('archive_client.query',side_effect=lambda root,ref,req:query(archive,req)))
        for index,kind in enumerate(('new','edit','reaction')):
            now = datetime.now(timezone.utc).replace(microsecond=0)
            mid = 'msg'+str(index)
            text = ('Botfather תמחק שם רובי ' if kind=='edit' else 'Botfather תוסיף שם רובי ') + mid
            if chat != self.phone and kind != 'reaction':
                text = ('Botfather transcribe the Hebrew recording' if kind=='edit'
                        else 'Botfather תמלל את ההקלטה באנגלית')
            if special:
                text = 'Botfather draw a turtle'
            stamp_utc = now.strftime('%Y-%m-%dT%H:%M:%SZ')
            seconds = int(now.timestamp())
            archive.execute('INSERT INTO messages VALUES(?,?,?,?,?,?,0,0,1,NULL,0,?)',
                            (index,chat,mid,text,seconds,seconds if kind=='edit' else 0,
                             'audio' if kind=='reaction' and chat==self.phone else ''))
            if kind=='edit':
                sock.recv.return_value = f'SOURCE1 new {stamp_utc} {mid} {chat}'.encode()
                receiver.recv(256)
                old = receiver.reference_for([('INVOKE:'+chat).encode()])
                self.assertTrue(old)
                receiver.delivery_result([('INVOKE:'+chat).encode()],False)
            sock.recv.return_value = f'SOURCE1 {kind} {stamp_utc} {mid} {chat}'.encode()
            receiver.recv(256)
            batch = [('INVOKE:'+chat).encode()]
            event = receiver.reference_for(batch)
            receiver.delivery_result(batch,False)
            args = dict(binding,event_ref=event,epoch=0,language='en' if kind=='new' else 'he')
            if kind=='edit':
                replaced = catalog.call_tool('paired_phone__invocation_start',dict(args,event_ref=old))
                self.assertIs(replaced['isError'],False)
                self.assertEqual(replaced['structuredContent']['state'],'superseded')
                self.assertNotIn('executor_token',replaced['structuredContent'])
            if chat != self.phone:
                if index == 0:
                    # First encounter creates an exact alias and waits for the policy reload.
                    queued = catalog.call_tool('paired_phone__invocation_start',args)['structuredContent']
                    self.assertEqual(queued['operations']['write'],'approved')
                    self.assertNotIn('source_text',queued)
                    role('read')
                    self.assertFalse(chat_permissions.invocation_write_bindings(self.accounts,self.target,profile))
                    role('write')
                    approvals = self.live.approvals
                    approvals.write_bindings[self.target] = chat_permissions.invocation_write_bindings(self.accounts,self.target,profile)
                    route = next(r for r in self.p.routes if r['ref']==self.target)
                    rebuilt = configured_catalog([route],self.live.profiles,approvals,self.p.library,self.lists,{},self.live)
                    replace_routes(catalog,rebuilt,self.target)
                role('individual')
                denied = catalog.call_tool('paired_phone__invocation_start',args)
                self.assertTrue(denied['isError'])
                self.assertNotIn('source_text',denied['structuredContent'])
                role('write')
            import owner_requests
            gen = self.accounts.generation(self.target)
            for key in owner_requests.SWITCHES:
                if key=='image_reply' and special!='image':
                    continue
                with closing(self.accounts.connect()) as db:
                    enabled = owner_requests.settings(db,self.target,gen)[key]
                if not enabled:
                    owner_requests.set_permission(self.accounts,self.target,gen,key,True,expected=False)
            start = catalog.call_tool('paired_phone__invocation_start',args)['structuredContent']
            self.assertEqual(start['owner_request_permissions'],dict(cross_chat=True,schedule=True,image_reply=special=='image'))
            self.assertEqual(start['state'],'preparing')
            self.assertEqual(start.get('trigger_kind'),kind)
            self.assertEqual(start['owner_name'], 'New phone')
            self.assertEqual(start['requester_name'], start['owner_name'])
            self.assertIn('owner_name', start['owner_name_guidance'])
            self.assertEqual(start['generation_stamp'],binding['generation_stamp'])
            self.assertEqual(start['chat_jid'],chat)
            self.assertEqual(start['owner_reply_scope'],'self' if chat==self.phone else 'approved_chat')
            if kind=='reaction':
                self.assertNotIn('source_text',start)
                self.assertEqual(start['target_message']['text'],text)
            else:
                self.assertEqual(start['source_text'],text)
                self.assertNotIn('target_message',start)
            self.assertEqual(start['reply_to']['text'],'Original question')
            self.assertFalse({'owner_context','source_group_name'} & start.keys())
            fields = {k:start[k] for k in ('epoch','chat_jid','message_id','executor_token','checkpoint_revision','checkpoint')}
            self.assertRegex(start['chat_alias'],r'^CHAT_[0-9a-f]{32}$')
            self.assertEqual(start['image_reply_allowed'],special=='image')
            if special:
                op = 'paired_phone__invocation_finish'
                payload = dict(binding,**fields,text='🤖 Example',release_lease=True)
                png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+X3/Z7wAAAABJRU5ErkJggg=='
                def finish(**options):
                    return catalog.call_tool(op,dict(payload,**options))
                self.assertTrue(finish(queued=True,failed=True)['isError'])
                self.assertTrue(finish(image_png_base64=png,failed=True)['isError'])
                self.assertTrue(finish(image_png_base64='YWJj')['isError'])
                if special=='image':
                    owner_requests.set_permission(self.accounts,self.target,gen,'image_reply',False,expected=True)
                    self.assertTrue(finish(image_png_base64=png)['isError'])
                    owner_requests.set_permission(self.accounts,self.target,gen,'image_reply',True,expected=False)
                    chat_permissions.set_account_role(self.accounts,self.target,generation,'read')
                    self.assertTrue(finish(image_png_base64=png)['isError'])
                    chat_permissions.set_account_role(self.accounts,self.target,generation,'write')
                    self.assertEqual(sent,[])
                    result = finish(image_png_base64=png)['structuredContent']
                    self.assertEqual(sent[0]['data'],png)
                    self.assertEqual(sent[0]['mime_type'],'image/png')
                    self.assertEqual(sent[0]['caption'],payload['text'])
                    self.assertIn('✅',result['reactions'])
                else:
                    self.assertTrue(finish(image_png_base64=png)['isError'])
                    owner_requests.set_permission(self.accounts,self.target,gen,'image_reply',True,expected=False)
                    self.assertTrue(finish(image_png_base64=png)['isError'])
                    result = finish(failed=True)['structuredContent']
                    self.assertEqual(sent[0]['text'],payload['text'])
                    self.assertIn('❌',result['reactions'])
                    self.assertNotIn('✅',result['reactions'])
                self.assertEqual(len(sent),1)
                self.assertEqual(sent[0]['recipient'],chat)
                self.assertEqual(result['receipt'],'reply')
                self.assertTrue(result['lease_released'])
                return

            args = dict(binding,operation='add',kind='name',value='רובי',
                        **{k:fields[k] for k in ('epoch','chat_jid','message_id','executor_token')})
            voice = 'paired_phone__transcribe_message'
            request = dict(binding,event_ref=event,language='en',
                           **{k:fields[k] for k in ('epoch','chat_jid','message_id','executor_token')})
            local_args = dict(request, stage='downloading', percent=0)
            del local_args['language']
            local_tool = 'paired_phone__invocation_audio_progress'
            with self.assertRaises(ValueError):
                catalog.call_tool(local_tool,dict(local_args,generation_stamp='0'*64))
            def transcribe(**edits):
                return catalog.call_tool(voice, dict(request,**edits))['structuredContent']
            with patch('voice_transcription.transcribe_stream',return_value=dict(language='en',transcript='fixture')) as decode:
                for invalid in (dict(message_id='original'), dict(event_ref='f'*32), dict(executor_token='x'*48),
                                dict(epoch=request['epoch']+1)):
                    self.assertEqual(transcribe(**invalid)['error_code'],'AUDIO_SOURCE_UNAVAILABLE')
                for invalid in (dict(audio_id='original'),dict(generation_stamp='0'*64),dict(chat_jid='elsewhere')):
                    with self.assertRaises(ValueError):
                        transcribe(**invalid)
                direct = chat==self.phone and kind=='reaction'
                if not direct:
                    quote = 'replacement'
                    self.assertEqual(transcribe()['error_code'],'AUDIO_SOURCE_UNAVAILABLE')
                    quote = 'original'
                if chat==self.phone:
                    chat_permissions.set_account_role(self.accounts,self.target,generation,'individual')
                    with patch('voice_progress.make_voice_progress') as denied:
                        self.assertEqual(catalog.call_tool(local_tool,local_args)['structuredContent']['error_code'],
                                         'READ_NOT_GRANTED')
                        denied.return_value.assert_not_called()
                    self.assertEqual(transcribe()['error_code'],'READ_NOT_GRANTED')
                    chat_permissions.set_account_role(self.accounts,self.target,generation,'read')
                with patch('voice_progress.make_voice_progress') as local:
                    local.return_value.return_value = dict(ok=True,state='updated')
                    self.assertEqual(catalog.call_tool(local_tool,local_args)['structuredContent'],
                                     dict(ok=True,state='updated'))
                    local.return_value.assert_called_once()
                    self.assertTrue(catalog.call_tool(local_tool,dict(local_args,event_ref='f'*32))['isError'])
                    local.return_value.assert_called_once()
                decode.assert_not_called()
                expected = mid if direct else 'original'
                self.assertEqual(transcribe(),dict(language='en',transcript='fixture',message_id=expected))
                self.assertEqual(decode.call_args.args[1:],(chat,expected,'en'))
                direct_args = {k:v for k,v in request.items() if k!='language'}
                def listen(**extra):
                    return catalog.call_tool('paired_phone__get_invocation_audio',dict(direct_args,**extra))
                with patch('voice_audio.prepare',return_value=(b'first'+b'x'*(96*1024),b'last')) as prepare, \
                     patch('voice_progress.make_voice_progress') as progress:
                    self.assertEqual(listen(event_ref='f'*32)['structuredContent']['error_code'],'AUDIO_SOURCE_UNAVAILABLE')
                    prepare.assert_not_called()
                    first = listen()
                    self.assertNotIn('audio_base64',str(first['content']))
                    self.assertNotIn('next_part',first['structuredContent'])
                    self.assertEqual(first['structuredContent']['next_byte_offset'],96*1024)
                    self.assertEqual(listen(part=1)['structuredContent']['error_code'],'AUDIO_PART_UNAVAILABLE')
                    self.assertEqual(listen(byte_offset=1)['structuredContent']['error_code'],'AUDIO_PART_UNAVAILABLE')
                    # A valid continuation is still subject to current visibility and grants.
                    archive.execute('UPDATE messages SET deleted=1 WHERE message_id=?',(expected,))
                    denied = listen(byte_offset=96*1024)
                    self.assertEqual(denied['structuredContent'],dict(error_code='AUDIO_SOURCE_UNAVAILABLE' if direct else 'ATTACHMENT_UNAVAILABLE'))
                    self.assertNotIn('audio_base64',str(denied))
                    archive.execute('UPDATE messages SET deleted=0 WHERE message_id=?',(expected,))
                    if chat == self.phone:
                        chat_permissions.set_account_role(self.accounts,self.target,generation,'individual')
                        denied = listen(byte_offset=96*1024)
                        self.assertEqual(denied['structuredContent'],dict(error_code='READ_NOT_GRANTED'))
                        self.assertNotIn('audio_base64',str(denied))
                        chat_permissions.set_account_role(self.accounts,self.target,generation,'read')
                    self.assertEqual(listen(byte_offset=96*1024)['structuredContent']['next_part'],1)
                    self.assertEqual(listen(part=0)['structuredContent']['error_code'],'AUDIO_RUN_ACTIVE')
                    self.assertEqual(listen(part=1)['structuredContent']['audio_base64'],'bGFzdA==')
                    self.assertEqual(listen(part=1)['structuredContent']['error_code'],'AUDIO_PART_UNAVAILABLE')
                    self.assertEqual([c.args[0] for c in progress.return_value.call_args_list],[50,100])
                    prepare.assert_called_once()
                    self.assertEqual(prepare.call_args.args[1:],(chat,expected))
                    decode.assert_called_once()
                def staged(action='read', part=0, **extra):
                    response = listen(progress_action=action,part=part,**extra)
                    data = response['structuredContent']
                    if data.get('state') == 'reported':
                        self.assertEqual((data['part'], data['part_sha256']), (part, extra['part_sha256']))
                        self.assertEqual(json.loads(response['content'][0]['text']), data)
                    return data

                def prepare_parts(client,jid,message_id,*,download_progress,encoded,whole_short):
                    self.assertTrue(whole_short)
                    download_progress(0,1000)
                    download_progress(530,1000)
                    download_progress(1000,1000)
                    encoded(1,2)
                    encoded(2,2)
                    return b'first', b'last'

                with patch('voice_audio.prepare',side_effect=prepare_parts) as prepare, \
                     patch('voice_progress.make_voice_progress') as progress:
                    with self.assertRaises(ValueError):
                        staged('preflight', part=1)
                    self.assertEqual(listen(progress_action='preflight', epoch=request['epoch']+1)
                                     ['structuredContent']['error_code'], 'AUDIO_SOURCE_UNAVAILABLE')
                    progress.return_value.assert_not_called()
                    progress.return_value.return_value = True
                    self.assertEqual(listen(progress_action='preflight')['structuredContent'],
                                     dict(state='preflight', notice_confirmed=True))
                    progress.return_value.assert_called_once_with(stage='preflight')
                    progress.return_value.reset_mock()
                    prepare.assert_not_called()
                    bad = dict(part_sha256='0'*64)
                    self.assertEqual(staged('recognized',**bad)['error_code'],'AUDIO_REPORT_INVALID')
                    prepare.assert_not_called()
                    first = staged()
                    expected_ui = 'en' if chat != self.phone and kind=='edit' else 'he'
                    self.assertEqual(progress.call_args.args[7],expected_ui)
                    self.assertEqual(staged()['error_code'], 'AUDIO_RUN_ACTIVE')
                    digest = dict(part_sha256=first['part_sha256'])
                    self.assertEqual(first['next_part'],1)
                    self.assertEqual(staged('verify',**bad)['error_code'],'AUDIO_REPORT_INVALID')
                    self.assertEqual(staged('verify',**digest),dict(state='authorized',part=0,**digest))
                    self.assertEqual(staged('verify',epoch=request['epoch']+1,**digest)['error_code'],'AUDIO_SOURCE_UNAVAILABLE')
                    self.assertEqual(staged(part=1)['error_code'],'AUDIO_PART_UNAVAILABLE')
                    self.assertEqual(staged('recognized',**bad)['error_code'],'AUDIO_REPORT_INVALID')
                    self.assertEqual(staged('recognized',1,**digest)['error_code'],'AUDIO_REPORT_INVALID')
                    self.assertEqual(staged('recognized',executor_token='x'*48,**digest)['error_code'],
                                     'AUDIO_SOURCE_UNAVAILABLE')
                    self.assertEqual(staged('translating',**digest)['error_code'],'AUDIO_REPORT_INVALID')
                    calls = progress.return_value.call_args_list
                    self.assertEqual([c.kwargs['stage'] for c in calls],
                                     ['start','download','download','download','prepare','split','split','recognition'])
                    self.assertEqual([c.args[0] for c in calls[1:4]],[0,53,100])
                    self.assertEqual([(c.kwargs['part'],c.kwargs['total']) for c in calls[-3:]],
                                     [(1,2),(2,2),(0,2)])
                    gap = kind=='new'
                    ack = staged('gap',failure_stage='decode',**digest) if gap else staged('recognized',**digest)
                    self.assertEqual((ack['state'],ack['progress_percent']),('reported',0 if gap else 50))
                    self.assertNotIn('audio_base64',ack)
                    self.assertEqual(staged('verify',**digest)['error_code'],'AUDIO_REPORT_INVALID')
                    self.assertEqual(staged('recognized',**digest)['error_code'],'AUDIO_REPORT_INVALID')
                    final = dict(part_sha256=staged(part=1)['part_sha256'])
                    if kind=='edit':
                        self.assertEqual(staged('stopped',1,failure_stage='decode',**final)['stage'],'stop_decode')
                        self.assertEqual(staged('recognized',1,**final)['error_code'],'AUDIO_REPORT_INVALID')
                        self.assertEqual(calls[-1].kwargs['stage'],'stop_decode')
                    else:
                        report = staged('recognized',1,**final)
                        self.assertEqual(report['progress_percent'],50 if gap else 100)
                        self.assertEqual((report['completed'],report['gaps']),(1,1) if gap else (2,0))
                        self.assertEqual(staged('translating',1,**final)['stage'],'translate')
                        self.assertEqual(staged('translating',1,**final)['error_code'],'AUDIO_REPORT_INVALID')
                    self.assertEqual(staged()['error_code'],'AUDIO_PART_UNAVAILABLE')
                    prepare.assert_called_once()
                    decode.assert_called_once()
                import voice_window
                with closing(self.accounts.connect()) as db:
                    self.assertEqual(voice_window.window(db,self.target,generation,chat,mid,request),3600)
                    self.assertEqual(voice_window.window(db,self.target,generation,chat,mid,None),1800)
                    self.assertEqual(voice_window.window(db,self.target,generation,chat,mid,
                                     dict(request,executor_token='x'*48)),1800)
                    self.assertEqual(db.execute('SELECT deadline FROM voice_windows WHERE event_ref=?',
                                                 (event,)).fetchone(),(seconds+3600,))

                def delete_before_release(*args,**kwargs):
                    archive.execute('UPDATE messages SET deleted=1 WHERE message_id=?',(expected,))
                    return dict(language='en',transcript='withhold')
                decode.side_effect = delete_before_release
                self.assertEqual(transcribe(),dict(error_code='ATTACHMENT_UNAVAILABLE'))
                archive.execute('UPDATE messages SET deleted=0 WHERE message_id=?',(expected,))
            tool = 'paired_phone__manage_invocation_trigger'
            if chat != self.phone:
                with self.assertRaisesRegex(ValueError,'Paired owner SELF required'):
                    catalog.call_tool(tool,args)
                finish = dict(binding,**fields,text='Answer',release_lease=True)
                role('read')
                self.assertEqual(transcribe()['error_code'],'AUDIO_SOURCE_UNAVAILABLE')
                self.assertTrue(catalog.call_tool('paired_phone__invocation_finish',finish)['isError'])
                self.assertEqual(len(sent),index)
                role('write')
                result = catalog.call_tool('paired_phone__invocation_finish',finish)['structuredContent']
                self.assertEqual(result['receipt'],'reply')
                self.assertEqual(sent[-1]['recipient'],chat)
                self.assertEqual(transcribe()['error_code'],'AUDIO_SOURCE_UNAVAILABLE')
                continue
            if kind=='new':
                approved = catalog.call_tool(tool,args)['structuredContent']
                self.assertEqual(approved['status'],'approved')
                self.assertIn('שמות הפעלה',approved['message'])
                self.assertIn('רובי',approved['names'])
                for saved in approved['names']:
                    self.assertIn(saved,approved['message'])
                self.assertEqual(catalog.call_tool(tool,args)['structuredContent']['reason'],'one')
                self.assertIn('רובי',self.lists.saved_values(self.target,generation,'names'))
                with self.assertRaises(ValueError):
                    catalog.call_tool(tool,dict(args,generation_stamp='0'*64))
            elif kind=='edit':
                removed = catalog.call_tool(tool,dict(args,operation='remove'))['structuredContent']
                self.assertEqual(removed['status'],'approved')
                self.assertNotIn('רובי',removed['message'])
                self.assertEqual(removed['names'],list(self.lists.saved_values(self.target,generation,'names')))
            elif kind=='reaction':
                with self.assertRaises(ValueError):
                    catalog.call_tool(tool,args)
            if kind in ('edit','reaction'):
                with self.assertRaises(ValueError):
                    catalog.call_tool('paired_phone__invocation_finish',dict(binding,**fields,text='x'*4096))
                result = catalog.call_tool('paired_phone__invocation_finish',
                    dict(binding,**fields,text='Answer' if kind=='reaction' else '🤖 Answer',release_lease=True))['structuredContent']
                self.assertEqual(result['receipt'],'reply')
                self.assertTrue(result['lease_released'])
                self.assertEqual(sent[-1]['text'],'🤖 Answer')
                self.assertEqual(len(sent),index)
                if kind=='reaction':
                    self.assertEqual(sent[-1]['reply_to'],mid)
            else:
                catalog.call_tool('paired_phone__invocation_finish',dict(binding,**fields,cancel=True,release_lease=True))

    def test_enrolled_source_is_private_and_survives_restart(self):
        import json
        from account_inventory import stamp, paired_tools
        from worker_policy import native_policy
        self.automatic(enrolled=True)
        self.request('begin')
        self.assertEqual(self.request('status')['state'],'linked')
        catalog = self.activate()
        name = 'paired_phone__pair_owner_phone'
        self.assertNotIn(name,{t['name'] for t in paired_tools()})
        self.assertIn(name,{t['name'] for t in catalog.list_tools()})
        self.assertNotIn('person_b__send_media',catalog.routes)
        self.assertNotIn('person_b__pair_owner_phone',catalog.routes)
        profile = self.live.profiles[self.target]
        media, = [g for g in json.loads(native_policy(profile))['grants'] if g['tool']=='send_media']
        self.assertEqual(media['arguments'],dict(recipient=[self.phone],kind=['image'],
                         mime_type=['image/png'],path=[''],source_url=['']))
        generation = self.accounts.generation(self.target)
        args = dict(account_ref=self.target,generation_stamp=stamp(self.target,generation),
                    chat_jid=self.phone,operation='begin',executor_token='x'*48,epoch=1,message_id='fixture')
        from worker_signals import InvocationSourceSocket
        InvocationSourceSocket(Mock(), self.accounts, self.target, generation)
        for changes in ({'generation_stamp':'a'*64},{'chat_jid':self.chat},{'recipient':self.chat},{}):
            with self.assertRaises(ValueError):
                catalog.call_tool(name,dict(args,**changes))
        endpoint = Mock(ref=self.target)
        endpoint.call_tool.return_value = dict(structuredContent=dict(chat_jid=self.phone,from_me=True,id='sent'))
        def run(op,chat=self.phone):
            return self.p.run(endpoint,generation,chat,'second',op,self.authorize,message_id='fixture')
        with self.assertRaises(ValueError):
            run('begin','101@g.us')
        endpoint.call_tool.assert_not_called()
        other = '100000003@s.whatsapp.net'
        self.identity.side_effect = lambda storage,ref: other if ref=='person-c' else self.identity_for(storage,ref)
        self.assertEqual(run('begin')['state'],'waiting')
        endpoint.call_tool.assert_called_once()
        payload = endpoint.call_tool.call_args.args[1]
        for field, allowed in media['arguments'].items():
            self.assertIn(payload[field],allowed)
        self.assertEqual(run('status')['state'],'linked')
        self.automatic(enrolled=True)
        self.assertEqual(self.p.managed,{self.target:self.phone,'person-c':other})
        self.assertIn('person-c',self.p.sources)
        self.assertEqual(self.live.profiles['person-c']['send_recipients'],[other])
        self.automatic()
        self.assertEqual(self.p.sources,{self.source})
        self.assertNotIn('send_media',self.live.profiles['person-c']['policy'])

    def test_auto(self):
        import json
        from owner_phone_policy import SELF_CATALOG_SHA256
        self.automatic()
        self.assertEqual(self.request('begin')['state'],'waiting')
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])
        self.assertNotEqual(self.accounts.add('Other','concurrent'),self.target)
        self.assertEqual(self.request('status')['state'],'linked')
        self.activate()
        profile = self.live.profiles[self.target]
        self.assertEqual(profile['send_recipients'],[self.phone])
        self.assertEqual(json.loads(profile['policy'])['catalog_sha256'],SELF_CATALOG_SHA256)
        self.assertNotIn(self.chat,profile['policy'])
        self.assertNotEqual(profile['token'],self.live.profiles[self.source]['token'])
        self.p.sessions.health.return_value = 'Logged in'
        welcome = self.request('status')
        self.assertEqual(welcome['display_name'],'New phone')
        for value in ('New phone', *DEFAULT_NAMES):
            self.assertIn(value,welcome['introduction'])
        self.assertEqual(self.request('status')['state'],'ready')
        self.automatic()
        self.assertEqual(self.p.managed,{self.target:self.phone})
        self.assertEqual(profile['token'],self.live.profiles[self.target]['token'])
        self.assertEqual(self.request('status')['state'],'ready')

    def test_registration_fenced_by_generation(self):
        self.automatic()
        self.request('begin')
        self.request('status')
        with patch.object(self.accounts,'generation',return_value='different'):
            self.p.reconcile(None,None)
        self.assertIsNone(self.p.activation)
        self.assertFalse(self.p.activated)
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.assertNotIn(self.target,self.live.source_handlers)
        self.assertNotIn(self.target,self.live.profiles)

    def test_source_generation_mismatch(self):
        self.automatic()
        with self.assertRaises(ValueError):
            self.p.run(self.endpoint,'stale',self.chat,'action','begin',self.authorize)
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.endpoint.call_tool.assert_not_called()

    def test_expiry_during_scan(self):
        self.automatic()
        self.request('begin')
        source = self.live.profiles[self.source]
        source['policy'] = source['policy'].replace('2099-', '2021-')
        with self.assertRaises(ValueError):
            self.request('status')
        self.assertFalse(self.p.staged.exists())
        self.assertIsNone(self.accounts.generation(self.target))
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.assertEqual(self.request('status')['state'],'unconfirmed')

    def test_auto_cancel_and_expiry(self):
        self.automatic()
        self.request('begin')
        self.request('cancel')
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.assertEqual(self.accounts.add('Other','other'),self.target)

    def test_final_identity_changes_at_worker_shutdown(self):
        self.automatic()
        self.request('begin')
        stop = self.p.stage._stop_account
        def switched(*args):
            stop(*args)
            self.phone = '123456789@s.whatsapp.net'
        with patch.object(self.p.stage,'_stop_account',side_effect=switched):
            self.assertEqual(self.request('status')['state'],'identity_mismatch')
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])
        self.assertIsNone(self.accounts.reserved_pairing_slot)

    def test_expired_during_database_promotion(self):
        self.automatic()
        self.request('begin')
        save = self.p.library.save
        def delayed_save(*args):
            save(*args)
            self.p.deadline = 0
        with patch.object(self.p.library,'save',side_effect=delayed_save):
            self.assertEqual(self.request('status')['state'],'expired')
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.assertNotIn(self.target,self.p.library.routes)
        self.assertFalse(self.p.destination.exists())
        self.assertFalse(self.p.staged.exists())

    def test_expired_during_qr_authorization(self):
        self.automatic()
        def delayed_check():
            if self.p.pending:
                self.p.deadline = 0
        self.authorize.side_effect = delayed_check
        self.assertEqual(self.request('begin')['state'],'expired')
        self.endpoint.call_tool.assert_not_called()
        self.assertIsNone(self.accounts.reserved_pairing_slot)

    def test_auto_expired(self):
        self.automatic()
        self.request('begin')
        self.p.deadline = 0
        self.p.expire()
        self.assertEqual(self.request('status')['state'],'expired')
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        self.assertFalse(self.p.staged.exists())

    def test_auto_invalid_identity(self):
        self.automatic()
        self.phone = 'unverified'
        self.request('begin')
        self.assertEqual(self.request('status')['state'],'identity_mismatch')
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])

    def test_auto_duplicate_phone(self):
        self.automatic()
        ref = self.accounts.add('Other','other')
        (self.live.storage/ref).mkdir()
        self.request('begin')
        self.assertEqual(self.request('status')['state'],'already_linked')
        self.assertEqual(len(self.accounts.list()),2)

    def shared_request(self, chat, op='begin', members=None, failed=False, notice_failed=False):
        self.endpoint.allowed_tools = {'send_message','group_info'}
        def send(tool,args):
            if tool == 'group_info':
                if members == 'offline':
                    raise OSError('offline')
                roster = members if members is not None else [self.chat,'456@lid']
                return dict(structuredContent=dict(group=dict(jid=chat,members=[dict(jid=j) for j in roster])))
            if tool == 'send_media':
                return {} if failed else dict(structuredContent=dict(chat_jid=self.chat,from_me=True,id='qr'))
            if tool == 'check_text_send':
                return dict(structuredContent=dict(allow_send=True,recipient_allowed=True,jid=chat,
                                                    reply_chat_jid=chat,reply_id='origin'))
            if tool != 'send_message' or args['recipient'] != chat or args['reply_to'] != 'origin':
                raise AssertionError('Unexpected send')
            return {} if notice_failed else dict(structuredContent=dict(chat_jid=chat,from_me=True,id='receipt'))
        self.endpoint.call_tool.side_effect = send
        return self.p.run(self.endpoint,'gen',chat,'shared-action',op,self.authorize,message_id='origin')

    def test_two_person_group_is_always_private_even_on_upgrade(self):
        self.automatic(legacy=True)
        self.assertEqual(self.shared_request('123-456@g.us')['state'],'waiting')
        self.assertEqual([c.args[0] for c in self.endpoint.call_tool.call_args_list],
                         ['check_text_send','send_media','send_message'])
        _, image, notice = self.endpoint.call_tool.call_args_list
        self.assertEqual(image.args[1]['recipient'],self.chat)
        self.assertEqual(notice.args[1]['recipient'],'123-456@g.us')
        self.assertNotIn('https:',notice.args[1]['text'])
        self.assertNotIn('data',notice.args[1])

    def test_dm_receives_only_notice(self):
        self.automatic(legacy=True)
        self.shared_request('555@s.whatsapp.net')
        _,image,notice = self.endpoint.call_tool.call_args_list
        self.assertEqual(image.args[1]['recipient'],self.chat)
        self.assertEqual(notice.args[1]['recipient'],'555@s.whatsapp.net')
        self.assertNotIn('https:',notice.args[1]['text'])

    def test_wrong_identity_before_delivery(self):
        self.automatic()
        with patch('owner_pairing.paired_identity',side_effect=[self.chat,self.phone]):
            self.assertEqual(self.request('begin')['state'],'identity_mismatch')
        self.endpoint.call_tool.assert_not_called()

    def test_two_sources_send_only_to_requesting_self(self):
        from copy import deepcopy
        self.automatic()
        self.p.close()
        second = self.accounts.add('Other','gen-other')
        other = '100000003@s.whatsapp.net'
        routes = [self.p.routes[0],dict(self.p.routes[0],ref=second)]
        self.live.profiles[second] = deepcopy(self.live.profiles[self.source])
        self.live.profiles[second]['token'] = 'b'*48
        services = self.p.services
        policy = dict(sources=[self.source,second])
        self.p = OwnerPairing(services,policy,routes,AutomationLibrary(self.accounts,[self.source,second]))
        self.addCleanup(self.p.close)
        self.p.stage._start = Mock(side_effect=self.start)
        self.p.reader = Mock()
        self.p.reader.pairing_qr.return_value = SimpleNamespace(status=200,body=b'\x89PNG\r\n\x1a\nfixture')
        endpoint = Mock(ref=second)
        endpoint.call_tool.return_value = dict(structuredContent=dict(chat_jid=other,from_me=True,id='ok'))
        def identity(storage,ref):
            if ref==second:
                return other
            return self.chat if ref==self.source else self.phone
        with patch('owner_pairing.paired_identity',side_effect=identity):
            result = self.p.run(endpoint,'gen-other',other,'action','begin',self.authorize,language='en')
            self.assertEqual(result['state'],'waiting')
            self.assertEqual(endpoint.call_tool.call_args.args[1]['recipient'],other)
            self.assertIn('Link your',endpoint.call_tool.call_args.args[1]['caption'])
            with self.assertRaisesRegex(ValueError,'origin changed'):
                self.request('cancel')
            self.endpoint.call_tool.assert_not_called()
            self.p.reader.health.return_value = 'Logged in'
            self.assertEqual(self.p.run(endpoint,'gen-other',other,'action','status',self.authorize)['state'],'linked')
            target,generation,prepared = self.p.activation
            self.assertEqual(prepared['send_recipients'],[self.phone])
            self.assertEqual(prepared['token'],self.p._profile(second,target,self.phone,generation)['token'])
            self.assertNotEqual(prepared['token'],self.p._profile(self.source,target,self.phone,generation)['token'])

    def test_larger_group_sends_to_self_before_notice(self):
        self.automatic()
        group = '123@g.us'
        self.assertEqual(self.shared_request(group,members=[self.chat,'123@lid','456@lid'])['state'],'waiting')
        sends = [c.args for c in self.endpoint.call_tool.call_args_list if c.args[0].startswith('send_')]
        self.assertEqual([(t,a['recipient']) for t,a in sends],[('send_media',self.chat),('send_message',group)])
        self.assertNotIn('https:',sends[-1][1]['text'])

    def test_unverified_roster_no_receipt_no_group_claim(self):
        self.automatic()
        self.assertEqual(self.shared_request('123@g.us',members='offline',failed=True)['state'],'unconfirmed')
        self.assertEqual(self.endpoint.call_tool.call_args.args[1]['recipient'],self.chat)
        self.assertFalse(any(c.args[0]=='send_message' for c in self.endpoint.call_tool.call_args_list))

    def test_notice_failure_does_not_resend_or_kill_pairing(self):
        self.automatic()
        result = self.shared_request('123@g.us',members=[],notice_failed=True)
        self.assertEqual(result['notice'],'unconfirmed')
        self.assertEqual(result['state'],'waiting')
        self.assertEqual(sum(c.args[0]=='send_media' for c in self.endpoint.call_tool.call_args_list),1)
        self.assertTrue(self.p.pending)

    def test_admin_app_link(self):
        from owner_phone_policy import dashboard_url
        url = 'https://ha.example/app/abc123_whatsapp_mcp'
        self.assertEqual(dashboard_url(url),url)
        for other in (url+'?session=abc',url+'#token',url+'/settings',
                      'https://ha.example/app/other', 'https://admin@ha.example/app/abc123_whatsapp_mcp'):
            with self.assertRaises(ValueError):
                dashboard_url(other)

    def test_link_cannot_contain_credential(self):
        for url in ['https://ha.example/api/hassio_ingress/token', 'https://ha.example/app/ingress?token=abc',
                    'https://user@ha.example/app/ingress','http://ha.example/app/ingress']:
            with self.assertRaises(ValueError):
                OwnerPairing(self.p.services,dict(source=self.source,dashboard_url=url),self.p.routes,self.p.library)

    def test_pair(self):
        self.assertEqual(self.request('begin')['state'],'waiting')
        self.assertEqual(len(self.accounts.list()),1)
        self.assertEqual(self.request('begin')['state'],'waiting')
        self.endpoint.call_tool.assert_called_once()
        self.assertEqual(self.endpoint.call_tool.call_args.args[1]['recipient'],self.chat)
        self.p.reader.health.return_value = 'Logged in'
        self.assertEqual(self.request('status')['state'],'linked')
        self.assertEqual(self.accounts.list()[-1],(self.target,'Second'))
        self.assertEqual(self.request('status')['state'],'linked')
        self.p.sessions.health.return_value = 'Logged in'
        self.live.source_handlers[self.target] = Mock()
        self.p.activated = True
        self.assertEqual(self.request('status')['state'],'linked')
        self.publisher()
        result = self.request('status')
        self.assertEqual(result['state'],'ready')
        for name in DEFAULT_NAMES:
            self.assertIn(name,result['introduction'])
            self.assertIn(name,self.lists.signal(self.target)['invocation_names'])
        self.assertNotIn(self.phone,result['introduction'])

    def test_expire(self):
        self.request('begin')
        self.p.deadline=0
        self.p.expire()
        self.assertFalse(self.p.staged.exists())
        self.assertEqual(self.request('begin')['state'],'expired')
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])
        self.assertNotEqual(self.accounts.add('Other','other'),self.target)

    def test_wrong_phone(self):
        self.request('begin')
        self.phone = '100000003@s.whatsapp.net'
        self.p.reader.health.return_value = 'Logged in'
        self.assertEqual(self.request('status')['state'],'identity_mismatch')
        self.assertIsNone(self.accounts.generation(self.target))

    def test_not_self_or_revoked(self):
        for chat in ['123@g.us','123@s.whatsapp.net']:
            with self.assertRaises(ValueError):
                self.request('begin',chat)
        self.authorize.side_effect=ValueError('revoked')
        with self.assertRaises(ValueError):
            self.request('begin')
        self.endpoint.call_tool.assert_not_called()

    def test_uncertain(self):
        self.endpoint.call_tool.return_value={}
        for _ in range(2):
            self.assertEqual(self.request('begin')['state'],'unconfirmed')
        self.endpoint.call_tool.assert_called_once()
        self.assertFalse(self.p.staged.exists())

    def test_cancel(self):
        self.request('begin')
        self.assertEqual(self.request('cancel')['state'],'cancelled')
        self.assertEqual(self.request('status')['state'],'cancelled')
        self.assertFalse(self.p.staged.exists())


if __name__ == '__main__':
    main()
