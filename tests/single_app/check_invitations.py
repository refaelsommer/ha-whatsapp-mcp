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
