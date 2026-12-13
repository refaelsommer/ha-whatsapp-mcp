"""Local acceptance for invitation language, state and consent boundaries."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from invitations import Invitations, request_language
from invitation_views import panel, InvitationServer
from translation import translate


class InvitationsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Test','generation')
        self.library = AutomationLibrary(self.accounts,[self.ref])
        self.service = Invitations(self.accounts,'https://join.example')
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO automation_runtime(key,epoch,expires) VALUES('task',1,unixepoch()+300)")
            for lang in ('he','en'):
                db.execute("""INSERT INTO invocation_delivery(action,automation,epoch,state,language)
                    VALUES(?,'task',1,'preparing',?)""",(lang,lang))

    def prepare(self,lang='he'):
        return self.service.prepare(self.ref,'generation',lang,'<label>',lambda:None)

    def invite(self,lang='he'):
        result = self.prepare(lang)
        self.assertEqual(result['language'],lang)
        link = result['text'].splitlines()[-1]
        self.assertEqual(result['text'], translate('invite.message',lang,url=link,minutes=15))
        return link.split('#')[1]

    def test_languages_and_no_registration(self):
        for lang in ('he','en'):
            code = self.invite(lang)
            self.assertEqual(self.prepare(lang),dict(state='already_prepared'))
            self.assertEqual(self.service.respond(code,'read')['language'],lang)
            self.assertEqual(self.service.respond(code,'accept')['state'],'accepted')
            self.assertEqual(self.service.respond(code,'decline')['state'],'accepted')
            html = panel(self.service,'fixture',lambda key,**args:translate(key,lang,**args))
            self.assertNotIn(code,html)
            self.assertIn('&lt;label&gt;',html)
        self.assertEqual(self.accounts.list(),[(self.ref,'Test')])

    def test_decline_revocation_and_expiry(self):
        code = self.invite()
        self.assertEqual(self.service.respond(code,'decline')['state'],'declined')
        self.assertEqual(self.service.respond(code,'accept')['state'],'declined')
        code = self.invite('en')
        self.assertTrue(self.service.revoke(self.service.recent()[0][0]))
        self.assertEqual(self.service.respond(code,'accept')['state'],'unavailable')
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE invitations SET expires=unixepoch()-1")
        self.assertEqual(self.service.respond('f'*64,'read')['state'],'unavailable')
        self.assertEqual(self.service.respond(code,'accept')['state'],'unavailable')

    def test_stale_source(self):
        code = self.invite()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE accounts SET request_key='new-generation'")
        self.assertEqual(self.service.respond(code,'accept')['state'],'unavailable')
        with self.assertRaises(ValueError):
            self.invite('en')

    def test_other_owner(self):
        ref = self.accounts.add('Other','second')
        result = self.service.prepare(ref,'second','en','Example',lambda:None)
        code = result['text'].split('#')[-1]
        self.assertEqual(self.service.recent()[0][1],'Other')
        self.accounts.begin_delete(self.ref,'generation')
        self.assertEqual(self.service.respond(code,'read')['state'],'pending')
        self.accounts.begin_delete(ref,'second')
        self.assertEqual(self.service.respond(code,'accept')['state'],'unavailable')

    def test_language(self):
        names = ['Botfather','העוזר האישי שלי']
        self.assertEqual(request_language('Botfather שלח הזמנה ל־WhatsApp MCP',names,'en'),'he')
        self.assertEqual(request_language('העוזר האישי שלי, invite my son',names,'he'),'en')
        self.assertEqual(request_language('שלח הזמנה',names,'en'),'he')
        self.assertEqual(request_language('Invite my brother',names,'he'),'en')
        self.assertEqual(request_language('QR 📨',names,'he'),'he')

    def test_expired_invitation(self):
        code = self.invite()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE invitations SET expires=unixepoch()-1")
        self.assertEqual(self.service.respond(code,'accept')['state'],'unavailable')

    def test_expired_lease(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE automation_runtime SET expires=0")
        with self.assertRaises(ValueError):
            self.invite()

    def check_owner_flow(self, *, paired, kind, text, expected, author=True):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from account_inventory import stamp
        from chat_permissions import initialize
        from cloud_catalog import AccountEndpoint, CloudCatalog
        from scoped_invocation import bind
        from worker_signals import InvocationSourceSocket

        ref = self.accounts.add('Paired','linked') if paired else self.ref
        generation = self.accounts.generation(ref)
        key = 'owner-phone-'+ref if paired else 'example'
        library = AutomationLibrary(self.accounts,[self.ref,ref] if paired else [ref])
        library.call('automation_save',dict(key=key,revision=0,definition=dict(
            schema_version=1,name='Test',instructions='Reply once',accounts=[ref],
            triggers=[],dependencies=[],routes=[],extensions={},intended_enabled=True)))
        initialize(self.accounts)
        chat = '15550000001@s.whatsapp.net'
        calls = []
        def dispatch(name,args):
            if name=='message_context':
                data = dict(chat_jid=chat,target_index=0,messages=[
                    dict(id='source',chat_jid=chat,from_me=author,text=text)])
            elif name=='check_text_send':
                data = dict(jid=chat,reply_chat_jid=chat,reply_id='source',allow_send=True,recipient_allowed=True)
            elif name=='send_message':
                calls.append(args)
                data = dict(chat_jid=chat,id='sent',from_me=True)
            else:
                self.assertEqual(name,'typing')
                data = {}
            return dict(structuredContent=data)
        allowed = {'invocation_start','invocation_finish','typing','send_message','message_context'}
        profile = dict(cloud_write_preflight=True,invocation_source_events=True,send_recipients=[chat],
            signal=dict(invocation_names='Botfather,העוזר האישי שלי'),
            invocation_routes={chat:dict(automation=key,editable=False,quote_required=True)})
        approvals = SimpleNamespace(root=Path(self.accounts.database).parent,accounts=self.accounts,
                                    invitations=self.service)
        endpoint = bind(AccountEndpoint(ref,allowed,lambda:[],dispatch),profile,approvals,library)
        catalog = CloudCatalog([endpoint],self.accounts,[ref])
        catalog.invitations = self.service
        prefix,route = 'person_a__',{}
        if paired:
            with closing(self.accounts.connect()) as db, db:
                db.execute('CREATE TABLE owner_auto_phones(target TEXT, generation TEXT)')
                db.execute('INSERT INTO owner_auto_phones VALUES(?,?)',(ref,generation))
            catalog.paired_phones = {ref:chat}
            prefix = 'paired_phone__'
            route = dict(account_ref=ref,generation_stamp=stamp(ref,generation))
        def call(name, **args):
            return catalog.call_tool(prefix+name,dict(route,**args))['structuredContent']
        sock = Mock()
        now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 {kind} {now} source {chat}'.encode()
        receiver = InvocationSourceSocket(sock,self.accounts,ref,generation)
        receiver.recv(256)
        event = receiver.reference_for([('INVOKE:'+chat).encode()])
        with patch('scoped_invocation.archive_client.query',return_value={'verified':True}):
            start = call('invocation_start',event_ref=event,epoch=0,language='he' if expected=='en' else 'en')
            fence = {k:start[k] for k in ('chat_jid','message_id','executor_token','epoch')}
            if not author:
                with self.assertRaises(ValueError):
                    call('prepare_account_invitation',recipient_label='Friend',**fence)
                self.assertEqual(self.service.recent(),[])
                return
            invitation = call('prepare_account_invitation',recipient_label='Friend',**fence)
            self.assertEqual(invitation['language'],expected)
            finish = call('invocation_finish',text=invitation['text'],checkpoint_revision=0,checkpoint={},
                          release_lease=True,**fence)
            self.assertEqual(finish['receipt'],'sent')
            self.assertTrue(finish['lease_released'])
            self.assertEqual(calls,[dict(recipient=chat,reply_to='source',text=invitation['text'])])
            with self.assertRaises(ValueError):
                call('prepare_account_invitation',recipient_label='Friend',**fence)
            code = calls[0]['text'].split('#')[-1]
            self.assertEqual(self.service.respond(code,'read')['language'],expected)
            self.assertEqual(self.service.respond(code,'accept')['state'],'accepted')

    def test_reaction_to_owner_request(self):
        self.check_owner_flow(paired=False,kind='reaction',text='שלח הזמנה לאחי',expected='he')

    def test_nonowner_target(self):
        self.check_owner_flow(paired=False,kind='reaction',text='invite my brother',expected='en',author=False)

    def test_paired_owner_invocation(self):
        self.check_owner_flow(paired=True,kind='new',text='העוזר האישי שלי invite my son',expected='en')

    def test_paired_owner_reaction(self):
        self.check_owner_flow(paired=True,kind='reaction',text='תכין לי הזמנה',expected='he')

    def test_listener(self):
        server = InvitationServer(('127.0.0.1',0),self.service)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        code = self.invite()
        with closing(HTTPConnection(*server.server_address,timeout=3)) as con:
            for path in ('/mcp','/settings','/owner-pair-preview','/invite?token=other'):
                con.request('GET',path)
                self.assertEqual(con.getresponse().status,404)
            con.request('GET','/invite')
            res = con.getresponse()
            self.assertEqual(res.status,200)
            self.assertEqual(res.getheader('Cache-Control'),'no-store')
            self.assertNotIn(code,res.read().decode())
            for origin,status in [('https://other.example',400),(self.service.origin,200)]:
                con.request('POST','/invite',json.dumps(dict(code=code,decision='read')),
                            {'Origin':origin,'Content-Type':'application/json'})
                res = con.getresponse()
                self.assertEqual(res.status,status)
                data = res.read()
                if status==200:
                    self.assertEqual(json.loads(data)['state'],'pending')


if __name__=='__main__':
    unittest.main()
