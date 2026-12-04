import importlib.util
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket
from invocation_queue import InvocationQueue,InvocationQueueError
from invocation_lifecycle import InvocationPublisherOwner
from invocation_dispatch import InvocationDispatchError


class InvocationLifecycleTests(unittest.TestCase):
    def fixture(self,account='person-a',label='PERSON_A'):
        temp=tempfile.TemporaryDirectory(prefix='invoke-owner-',dir='/tmp');self.addCleanup(temp.cleanup);root=Path(temp.name)
        queue=InvocationQueue(root/'queue',account,initialize=True);queue.close()
        gate=MaintenanceGate(root/'gate',account,initialize=True);self.addCleanup(gate.close)
        gate.release_after_review('initial_setup','a'*64)
        participant=root/'participant';participant.mkdir(mode=0o700)
        config=participant/'participants.json'
        config.write_text(json.dumps(dict(version=1,account=account,participants={'invocation':'i'*32})));config.chmod(0o600)
        server=MaintenanceSocket(participant/'controller.sock',gate,{'publisher':{'token':'i'*32,'kinds':['invocation']}})
        server.start();self.addCleanup(server.close)
        owner=InvocationPublisherOwner(root/'queue',participant,account,label);self.addCleanup(lambda:owner.close(2))
        spec=importlib.util.spec_from_file_location('lifecycle_'+account,ROOT/('whatsapp_mcp_refael' if account=='person-a' else 'whatsapp_mcp_ortal')/'slack_signal.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return owner,root,gate,module

    def test_both_loops_use_owned_state_then_close_without_reset(self):
        for account,label in (('person-a','PERSON_A'),('person-b','PERSON_B')):
            with self.subTest(account=account):
                owner,root,gate,module=self.fixture(account,label)
                owner.queue.accept('1@s.whatsapp.net')
                delivered=threading.Event();a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM)
                def publish(_,text,*args):
                    if text.startswith('DOT-WA-INVOKE'):delivered.set()
                with patch.object(module,'post_signal',side_effect=publish):
                    thread=threading.Thread(target=module.run,args=('', '', '',owner.stop,'xoxb-fixture','C123','',a),
                        kwargs=dict(account_label=label,registry_path=root/'watches.json',invocation_factory=owner))
                    thread.start()
                    try:self.assertTrue(delivered.wait(3));self.assertTrue(owner.close(2))
                    finally:owner.stop.set();thread.join(3);b.close()
                self.assertFalse(thread.is_alive());self.assertTrue(owner.close(0))
                reopened=InvocationQueue(root/'queue',account)
                try:self.assertEqual(reopened.counts(),{'delivered':1})
                finally:reopened.close()
                with self.assertRaises(InvocationDispatchError):owner.accept(b'INVOKE:2@s.whatsapp.net')

    def test_undrained_publish_retains_journal_lock_and_ticket(self):
        owner,root,gate,module=self.fixture()
        registry=module.WatchRegistry({},root/'watches.json');entered,release=threading.Event(),threading.Event()
        def publish(text):
            entered.set()
            if not release.wait(3):raise RuntimeError('fixture timeout')
        owner(registry,'PERSON_A',publish);owner.accept(b'INVOKE:1@s.whatsapp.net')
        errors=[]
        def dispatch():
            try:owner.dispatch_once()
            except Exception as exc:errors.append(type(exc).__name__)
        thread=threading.Thread(target=dispatch);thread.start()
        try:
            self.assertTrue(entered.wait(2));self.assertFalse(owner.close(.01))
            self.assertTrue(owner.stop.is_set());self.assertEqual(gate.status()['active'],1)
            with self.assertRaises(InvocationQueueError):InvocationQueue(root/'queue','person-a')
        finally:release.set();thread.join(3)
        self.assertFalse(errors);self.assertFalse(thread.is_alive());self.assertTrue(owner.close(1))
        reopened=InvocationQueue(root/'queue','person-a')
        try:self.assertEqual(reopened.counts(),{'delivered':1})
        finally:reopened.close()
        self.assertEqual(gate.status()['completed'],1)

    def test_missing_queue_is_not_initialized_and_bad_config_precedes_open(self):
        owner,root,gate,module=self.fixture();owner.close()
        with self.assertRaises(InvocationQueueError):
            InvocationPublisherOwner(root/'missing',root/'participant','person-a','PERSON_A')
        self.assertFalse((root/'missing').exists())
        with self.assertRaises(MaintenanceError):
            InvocationPublisherOwner(root/'queue',root/'participant','person-b','PERSON_B')

    def test_bind_once_and_validate_drain_deadlines(self):
        owner,root,gate,module=self.fixture()
        registry=module.WatchRegistry({},root/'watches.json')
        with self.assertRaises(InvocationDispatchError):owner(registry,'PERSON_B',lambda _:None)
        owner(registry,'PERSON_A',lambda _:None)
        with self.assertRaises(InvocationDispatchError):owner(registry,'PERSON_A',lambda _:None)
        for timeout in (True,-1,61,float('nan')):
            with self.assertRaises(InvocationDispatchError):owner.close(timeout)
        self.assertTrue(owner.close(0))

    def test_close_does_not_clear_unknown_delivery(self):
        owner,root,gate,module=self.fixture()
        registry=module.WatchRegistry({},root/'watches.json')
        def lost(_):raise RuntimeError('synthetic lost acknowledgement')
        owner(registry,'PERSON_A',lost);owner.accept(b'INVOKE:1@s.whatsapp.net')
        with self.assertRaises(InvocationDispatchError):owner.dispatch_once()
        self.assertTrue(owner.close(1));self.assertEqual(gate.status()['unknown'],1)
        reopened=InvocationQueue(root/'queue','person-a')
        try:
            self.assertEqual(reopened.counts(),{'unknown':1});self.assertIsNone(reopened.claim())
        finally:reopened.close()
