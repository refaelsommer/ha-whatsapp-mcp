import importlib.util
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from invocation_queue import InvocationQueue
from invocation_dispatch import InvocationDispatcher
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient


class InvocationPublisherTests(unittest.TestCase):
    def module(self,account):
        spec=importlib.util.spec_from_file_location('publisher_'+account,ROOT/('whatsapp_mcp_refael' if account=='person-a' else 'whatsapp_mcp_ortal')/'slack_signal.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

    def fixture(self,account):
        temp=tempfile.TemporaryDirectory(prefix='publisher-',dir='/tmp');self.addCleanup(temp.cleanup);root=Path(temp.name)
        queue=InvocationQueue(root/'queue',account,initialize=True);self.addCleanup(queue.close)
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        server=MaintenanceSocket(root/'ipc',gate,{'publisher':{'token':'i'*32,'kinds':['invocation']}})
        server.start();self.addCleanup(server.close)
        client=MaintenanceClient(root/'ipc','i'*32)
        return root,queue,gate,client

    def test_both_real_loops_drain_persisted_invocations_without_new_datagram(self):
        for account,label in (('person-a','PERSON_A'),('person-b','PERSON_B')):
            with self.subTest(account=account):
                module=self.module(account);root,queue,gate,client=self.fixture(account)
                queue.accept('1@s.whatsapp.net')
                a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
                stop=threading.Event();delivered=threading.Event();sent=[]
                def publish(_,text,*args):
                    sent.append(text)
                    if text.startswith('DOT-WA-INVOKE'):delivered.set()
                def factory(registry,selected,publish):
                    self.assertEqual(selected,label)
                    return InvocationDispatcher(queue,account,label,registry.register,publish,client)
                with patch.object(module,'post_signal',side_effect=publish):
                    thread=threading.Thread(target=module.run,args=('', '', '', stop, 'xoxb-fixture','C123','',a),
                        kwargs=dict(account_label=label,registry_path=root/'watches.json',invocation_factory=factory))
                    thread.start()
                    try:self.assertTrue(delivered.wait(3))
                    finally:stop.set();thread.join(3);b.close()
                self.assertFalse(thread.is_alive());self.assertEqual(queue.counts(),{'delivered':1})
                self.assertEqual(sent[0],'DOT-HA-TEST');self.assertTrue(sent[1].startswith('DOT-WA-INVOKE '+label+' AUTO_'))
                self.assertNotIn('@',sent[1]);self.assertEqual(gate.status()['completed'],2)

    def test_closed_gate_defers_startup_activity_and_invocation(self):
        module=self.module('person-a');root,queue,gate,client=self.fixture('person-a')
        gate.drain('upgrade');a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
        stop=threading.Event();sent=[]
        def factory(registry,label,publish):return InvocationDispatcher(queue,'person-a',label,registry.register,publish,client)
        with patch.object(module,'post_signal',side_effect=lambda _,text,*args:sent.append(text)):
            thread=threading.Thread(target=module.run,args=('', '', '', stop, 'xoxb-fixture','C123','{"SELF":"2@s.whatsapp.net"}',a),
                kwargs=dict(account_label='PERSON_A',registry_path=root/'watches.json',invocation_factory=factory))
            thread.start()
            try:
                b.send(b'2@s.whatsapp.net');b.send(b'INVOKE:1@s.whatsapp.net')
                deadline=time.monotonic()+2
                while queue.counts().get('pending')!=1 and time.monotonic()<deadline:time.sleep(.01)
                self.assertEqual(queue.counts(),{'pending':1});self.assertFalse(sent)
                self.assertFalse((root/'watches.json').exists())
            finally:stop.set();thread.join(3);b.close()
        self.assertFalse(thread.is_alive());self.assertEqual(gate.status()['active'],0)

    def test_requested_factory_failure_never_uses_legacy_fallback(self):
        module=self.module('person-b');root,queue,gate,client=self.fixture('person-b')
        a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM);self.addCleanup(b.close)
        with patch.object(module,'post_signal') as publish:
            module.run('', '', '',threading.Event(),'xoxb-fixture','C123','',a,
                account_label='PERSON_B',registry_path=root/'watches.json',
                invocation_factory=lambda *_: (_ for _ in ()).throw(ValueError('fixture failure')))
            publish.assert_not_called();self.assertEqual(a.fileno(),-1)
