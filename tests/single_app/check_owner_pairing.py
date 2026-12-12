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
