from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
sys.path.insert(0,str(ROOT/'whatsapp_mcp_refael'))
from invocation_queue import InvocationQueue
from invocation_dispatch import InvocationDispatcher,InvocationDispatchError
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient
from slack_signal import WatchRegistry


class InvocationDispatchTests(unittest.TestCase):
    def fixture(self,account='person-a',label='PERSON_A'):
        temp=tempfile.TemporaryDirectory(prefix='invoke-',dir='/tmp');self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        q=InvocationQueue(root/'queue',account,initialize=True);self.addCleanup(q.close)
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        listener=MaintenanceSocket(root/'ipc',gate,{'publisher':{'token':'i'*32,'kinds':['invocation']}})
        listener.start();self.addCleanup(listener.close)
        client=MaintenanceClient(root/'ipc','i'*32)
        registry=WatchRegistry({},root/'watches.json')
        sent=[]
        dispatcher=InvocationDispatcher(q,account,label,registry.register,sent.append,client)
        return dispatcher,q,gate,registry,sent,client

    def test_both_accounts_register_before_generic_trigger(self):
        for account,label in (('person-a','PERSON_A'),('person-b','PERSON_B')):
            with self.subTest(account=account):
                d,q,g,r,sent,c=self.fixture(account,label)
                chat='31600000001@s.whatsapp.net'
                self.assertTrue(d.accept(('INVOKE:'+chat).encode()))
                self.assertEqual(d.dispatch_once(),{'state':'delivered','chats':1})
                alias=r.lookup[chat];self.assertTrue(alias.startswith('AUTO_'))
                self.assertEqual(sent,['DOT-WA-INVOKE '+label+' '+alias])
                self.assertNotIn(chat,sent[0]);self.assertEqual(g.status()['completed'],1)
                before=r.path.read_bytes();d.accept(('INVOKE:'+chat).encode());d.dispatch_once()
                self.assertEqual(r.path.read_bytes(),before);self.assertEqual(len(r.automatic),1)

    def test_closed_maintenance_does_not_claim_register_or_publish(self):
        d,q,g,r,sent,c=self.fixture();d.accept(b'INVOKE:1@s.whatsapp.net');g.drain('upgrade')
        for _ in range(3):
            with self.assertRaises(InvocationDispatchError):d.dispatch_once()
        self.assertEqual(q.counts(),{'pending':1});self.assertEqual(sent,[]);self.assertFalse(r.path.exists())
        self.assertEqual(q.db.execute('SELECT COUNT(*) FROM batches').fetchone()[0],0)
        g.hold('upgrade');g.release_after_review('upgrade','b'*64)
        d.dispatch_once();self.assertEqual(len(sent),1)

    def test_lost_admission_keeps_pending_without_effect(self):
        d,q,g,r,sent,c=self.fixture();d.accept(b'INVOKE:1@s.whatsapp.net');admit=c.admit
        def lost(*args):admit(*args);raise RuntimeError('lost')
        with patch.object(c,'admit',side_effect=lost):
            with self.assertRaises(InvocationDispatchError):d.dispatch_once()
        self.assertEqual(q.counts(),{'pending':1});self.assertEqual(g.status()['active'],1)
        self.assertFalse(r.path.exists());self.assertFalse(sent)

    def test_uncertain_slack_reply_never_replays(self):
        d,q,g,r,sent,c=self.fixture();d.accept(b'INVOKE:1@s.whatsapp.net')
        def uncertain(text):sent.append(text);raise RuntimeError('lost acknowledgement')
        d.publish=uncertain
        with self.assertRaises(InvocationDispatchError):d.dispatch_once()
        d.accept(b'INVOKE:1@s.whatsapp.net')
        self.assertIsNone(d.dispatch_once());self.assertEqual(len(sent),1)
        self.assertEqual(q.counts(),{'unknown':1});self.assertEqual(g.status()['unknown'],1)

    def test_lost_finish_after_ack_never_republishes(self):
        d,q,g,r,sent,c=self.fixture();d.accept(b'INVOKE:1@s.whatsapp.net')
        with patch.object(c,'finish',side_effect=RuntimeError('lost')) as finish:
            with self.assertRaises(InvocationDispatchError):d.dispatch_once()
            self.assertIsNone(d.dispatch_once());self.assertEqual(finish.call_count,1)
        self.assertEqual(q.counts(),{'delivered':1});self.assertEqual(g.status()['active'],1);self.assertEqual(len(sent),1)

    def test_arrival_while_publishing_remains_pending(self):
        d,q,g,r,sent,c=self.fixture();d.accept(b'INVOKE:1@s.whatsapp.net')
        def during(text):sent.append(text);d.accept(b'INVOKE:1@s.whatsapp.net')
        d.publish=during;d.dispatch_once();self.assertEqual(q.counts(),{'pending':1})
        d.publish=sent.append;d.dispatch_once();self.assertEqual(len(sent),2)
        self.assertEqual(q.counts(),{'delivered':1});self.assertEqual(len(r.automatic),1)

    def test_invalid_events_and_account_binding(self):
        d,q,g,r,sent,c=self.fixture()
        for event in (b'EDIT:1@s.whatsapp.net',b'1@s.whatsapp.net',b'INVOKE:AUTO_ID',b'INVOKE:1@other',b'\xff'):
            self.assertFalse(d.accept(event))
        self.assertIsNone(d.dispatch_once());self.assertEqual(g.status()['active'],0)
        with self.assertRaises(InvocationDispatchError):InvocationDispatcher(q,'person-b','PERSON_B',r.register,sent.append,c)

    def test_registration_failure_retains_pending_without_slack(self):
        d,q,g,r,sent,c=self.fixture();d.accept(b'INVOKE:1@s.whatsapp.net')
        d.register=lambda _: (_ for _ in ()).throw(OSError('fixture disk failure'))
        with self.assertRaises(InvocationDispatchError):d.dispatch_once()
        self.assertEqual(q.counts(),{'pending':1});self.assertFalse(sent)
        self.assertEqual(g.status()['unknown'],1)

    def test_probe_signals_cannot_bypass_queue_for_invocations(self):
        d,q,g,r,sent,c=self.fixture()
        with self.assertRaises(InvocationDispatchError):d.publish_signal('DOT-WA-INVOKE PERSON_A AUTO_FIXTURE')
        self.assertFalse(sent);self.assertEqual(g.status()['active'],0)
        d.publish_signal('DOT-WA-ACTIVITY SELF')
        self.assertEqual(sent,['DOT-WA-ACTIVITY SELF']);self.assertEqual(g.status()['completed'],1)
        g.drain('maintenance')
        with self.assertRaises(InvocationDispatchError):d.publish_signal('DOT-HA-TEST')
        self.assertEqual(len(sent),1)

    def test_registry_directory_sync_failure_prevents_slack_dispatch(self):
        for account,label in (('person-a','PERSON_A'),('person-b','PERSON_B')):
            d,q,g,r,sent,c=self.fixture(account,label)
            d.accept(b'INVOKE:1@s.whatsapp.net')
            with patch.object(r,'_sync_parent',side_effect=OSError('synthetic directory sync failure')):
                with self.assertRaises(InvocationDispatchError):d.dispatch_once()
            self.assertEqual(sent,[])
            self.assertEqual(q.counts(),{'pending':1})
            self.assertEqual(g.status()['unknown'],1)
            self.assertNotIn('1@s.whatsapp.net',r.lookup)
            self.assertTrue(r.path.exists())
