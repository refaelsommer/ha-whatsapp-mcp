"""Exercise SELF enrollment without a WhatsApp session or network."""
from pathlib import Path
import sys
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

    def automatic(self):
        import json
        from owner_phone_policy import SELF_TOOLS
        self.p.close()
        self.accounts.reserved_pairing_slot = None  # replacing the fixed-mode fixture
        services = self.p.services
        grants = [dict(tool=tool,argument_scope='constrained',arguments={field:[self.chat]},
                       starts_at="2020-01-01T00:00:00Z",expires_at="2099-01-01T00:00:00Z")
                  for tool,field in SELF_TOOLS.items()]
        source = dict(policy=json.dumps(dict(account=self.source,grants=grants,version=1,backend_revision='a'*40,catalog_sha256='b'*64)),
                      token='a'*48,signal=dict(label='FIRST',invocation_names='First',watches={}))
        services.profiles.clear()
        services.profiles[self.source] = source
        self.lists = services.signal_lists = SignalLists(self.accounts,services.profiles)
        self.p = OwnerPairing(services,dict(source=self.source),self.p.routes[:1],AutomationLibrary(self.accounts,[self.source]))
        self.addCleanup(self.p.close)
        self.p.stage._start = Mock(side_effect=self.start)
        self.p.reader = Mock()
        self.p.reader.pairing_qr.return_value = SimpleNamespace(status=200,body=b'\x89PNG\r\n\x1a\nfixture')
        self.p.reader.health.return_value = 'Logged in'
        patch('owner_pairing.paired_label',return_value='New phone').start()

    def publisher(self):
        self.live.publishers[self.target] = SimpleNamespace(
            stop=SimpleNamespace(is_set=lambda:False),thread=SimpleNamespace(is_alive=lambda:True))

    def activate(self, invitations=None):
        from invoked_approval import InvokedApprovals
        from owner_phone_policy import PUBLIC
        self.live.approvals = InvokedApprovals(self.accounts,self.live.storage.parent,self.live.profiles,{})
        self.live.approvals.pairing = self.p
        self.live.approvals.invitations = invitations
        from cloud_catalog import CloudCatalog
        catalog = CloudCatalog([],self.accounts)
        catalog.library = self.p.library
        catalog.invocation_providers = {}
        catalog.paired_phones = self.p.managed
        catalog.invitations = invitations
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
        expected = PUBLIC | ({'prepare_account_invitation'} if invitations else set())
        self.assertEqual(catalog.endpoints[self.target].allowed_tools,expected)
        self.assertEqual(catalog.local_generations[self.target],self.accounts.generation(self.target))
        self.assertIn(self.target,self.live.source_handlers)
        self.assertIsNone(self.accounts.reserved_pairing_slot)
        lifecycle.monitor.assert_called_once()
        self.publisher()
        return catalog

    def test_automatic_account_discovery(self):
        from owner_pairing import schema
        automatic = schema({},automatic=True)
        fixed = schema({})
        self.assertEqual(automatic['inputSchema'],fixed['inputSchema'])
        for phrase in ('Add a WhatsApp account','הוספת חשבון','QR','explicit owner','admin link'):
            self.assertIn(phrase,automatic['description'])
        self.assertIn('preconfigured',fixed['description'])

    def test_paired_invitation_does_not_grant_sends(self):
        from invitations import Invitations
        from account_inventory import stamp
        self.automatic()
        self.request('begin')
        self.assertEqual(self.request('status')['state'],'linked')
        catalog = self.activate(Invitations(self.accounts,'https://join.example'))
        operation = 'paired_phone__prepare_account_invitation'
        schema, = [t for t in catalog.list_tools() if t['name']==operation]
        self.assertTrue({'account_ref','generation_stamp','recipient_label'} <=
                        set(schema['inputSchema']['required']))
        args = dict(account_ref=self.target,generation_stamp='0'*64)
        with self.assertRaisesRegex(ValueError,'directory'):
            catalog.call_tool(operation,args)
        args['generation_stamp'] = stamp(self.target,self.accounts.generation(self.target))
        with self.assertRaises(ValueError):
            catalog.call_tool(operation,args)
        self.assertFalse(catalog.invitations.recent())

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

    def shared_request(self, chat, op='begin', members=None, failed=False, notice_failed=False, language='he'):
        self.p.dashboard_url = 'https://ha.example/whatsapp_mcp/ingress'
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
        return self.p.run(self.endpoint,'gen',chat,'shared-action',op,self.authorize,message_id='origin',language=language)

    def test_admin_language_does_not_restart(self):
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from dashboard import Handler
        self.automatic()
        self.shared_request('123-456@g.us',language='en')
        self.assertIn('Home Assistant',self.endpoint.call_tool.call_args.args[1]['text'])
        server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
        server.workers = SimpleNamespace(approvals=SimpleNamespace(pairing=self.p))
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        key = self.p.admin_preview()
        for url,language in [('/','en'),('/?preview=he','he'),('/?preview=en','en')]:
            client = HTTPConnection(*server.server_address,timeout=4)
            self.addCleanup(client.close)
            client.request('GET',url,headers={'Cookie':'wa_dashboard_lang=he'})
            result = client.getresponse()
            self.assertEqual(result.status,200)
            self.assertIsNone(result.getheader('Set-Cookie'))
            page = result.read().decode()
            self.assertIn(f'<html lang="{language}"',page)
            self.assertIn('owner-pair-preview?ref='+key,page)
        self.p.stage._start.assert_called_once()

    def test_origin_group(self):
        self.automatic()
        group = '123-456@g.us'
        self.assertEqual(self.shared_request(group)['state'],'waiting')
        self.assertEqual(self.endpoint.call_tool.call_count,3)
        sent = self.endpoint.call_tool.call_args.args[1]
        self.assertEqual(set(sent),{'text','recipient','reply_to'})
        self.assertTrue(sent['text'].endswith(self.p.dashboard_url))
        preview = self.p.admin_preview()
        self.assertTrue(preview)
        self.assertNotIn(preview,sent['text'])
        self.assertIsNone(self.p.admin_preview('wrong'))
        self.assertTrue(self.p.admin_preview(preview).startswith(b'\x89PNG'))
        self.assertEqual(self.shared_request(group,'status')['state'],'linked')
        self.assertIsNone(self.p.admin_preview(preview))
        self.activate()
        self.p.sessions.health.return_value = 'Logged in'
        ready = self.shared_request(group,'status')
        self.assertEqual(ready['state'],'ready')
        self.assertNotIn('New phone',str(ready))
        self.assertNotIn('0002',str(ready))

    def test_preview_reads_current_qr_without_resending(self):
        self.automatic()
        self.shared_request('123@s.whatsapp.net')
        sent = self.endpoint.call_tool.call_count
        key = self.p.admin_preview()
        self.assertIsNone(self.p.admin_preview('stale'))
        self.p.reader.pairing_qr.assert_called_once_with(self.p.target)
        current = b'\x89PNG\r\n\x1a\nrotated'
        self.p.reader.pairing_qr.return_value = SimpleNamespace(status=200,body=current)
        self.assertEqual(self.p.admin_preview(key),current)
        for result in (SimpleNamespace(status=503,body='offline'),SimpleNamespace(status=200,body=b'bad')):
            self.p.reader.pairing_qr.return_value = result
            self.assertIsNone(self.p.admin_preview(key))
        self.p.reader.pairing_qr.return_value = SimpleNamespace(status=200,body=current)
        self.authorize.side_effect = [None,ValueError('revoked during read')]
        self.assertIsNone(self.p.admin_preview(key))
        self.authorize.side_effect = None
        def late(ref):
            self.p.deadline = 0
            return SimpleNamespace(status=200,body=current)
        self.p.reader.pairing_qr.side_effect = late
        self.assertIsNone(self.p.admin_preview(key))
        self.assertEqual(self.endpoint.call_tool.call_count,sent)
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])

    def test_private_origin_revocation_and_expiry(self):
        self.automatic()
        self.assertEqual(self.shared_request('123@s.whatsapp.net')['state'],'waiting')
        key = self.p.admin_preview()
        self.authorize.side_effect = ValueError('revoked')
        self.assertIsNone(self.p.admin_preview(key))
        self.authorize.side_effect = None
        self.p.deadline = 0
        self.assertIsNone(self.p.admin_preview(key))
        self.p.expire()
        self.assertEqual(self.accounts.list(),[(self.source,'Owner')])

    def test_larger_group_sends_to_self_before_notice(self):
        self.automatic()
        group = '123@g.us'
        self.assertEqual(self.shared_request(group,members=[self.chat,'123@lid','456@lid'])['state'],'waiting')
        sends = [c.args for c in self.endpoint.call_tool.call_args_list if c.args[0].startswith('send_')]
        self.assertEqual([(t,a['recipient']) for t,a in sends],[('send_media',self.chat),('send_message',group)])
        self.assertNotIn('https:',sends[-1][1]['text'])
        self.assertIsNone(self.p.admin_preview())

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
