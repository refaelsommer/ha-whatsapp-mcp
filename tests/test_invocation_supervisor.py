import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
sys.path.insert(0,str(ROOT/'whatsapp_mcp_refael'))
from invocation_supervisor import InvocationChild
from cloud_maintenance_gate import MaintenanceError
from invocation_queue import InvocationQueue
import test_invocation_daemon as fixtures


class InvocationSupervisorTests(unittest.TestCase):
    fixture=fixtures.InvocationDaemonTests.fixture
    send=fixtures.InvocationDaemonTests.send
    wait_signal=fixtures.InvocationDaemonTests.wait_signal

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='ips-',dir='/tmp');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.spawn=subprocess.Popen;self.children=[]
        def cleanup():
            for child in self.children:
                if child.poll() is None:child.kill()
                child.wait(timeout=5)
        self.addCleanup(cleanup)

    def launcher(self,root,state,account,record,fixture=None):
        script="""import json,sys
from pathlib import Path
import slack_signal
record=Path(sys.argv[1])
def fake(url,text,*args):
    with record.open('a') as f:f.write(json.dumps(text)+'\\n')
slack_signal.post_signal=fake
sys.argv=[sys.argv[0]]+sys.argv[2:]
from invocation_daemon import main
raise SystemExit(main())
"""
        def launch(command,**kwargs):
            self.assertEqual(command[:4],['su-exec','65532:65532','python3','/invocation_daemon.py'])
            self.assertEqual(set(kwargs['env']),{'PATH','PYTHONUNBUFFERED'})
            self.assertEqual(kwargs['pass_fds'],(int(command[-1]),))
            self.assertNotIn('hooks.slack.com',str(command)+str(kwargs['env']))
            folder='whatsapp_mcp_refael' if account=='person-a' else 'whatsapp_mcp_ortal'
            kwargs['env']['PYTHONPATH']=os.pathsep.join(str(ROOT/p) for p in ('scripts','candidates',folder))
            actual=([sys.executable,'-c',script,str(record),*command[4:],
                '--directory',str(state),'--registry-directory',str(root/'registry'),
                '--event-path',str(root/'events.sock')] if fixture is None else [sys.executable,'-c',fixture])
            process=self.spawn(actual,**kwargs);self.children.append(process);return process
        return launch

    def test_real_child_gets_private_input_socket_and_preserved_account_alias(self):
        for account in ('person-a','person-b'):
            root,state,event,config,controller=self.fixture(account,opened=True)
            record=root/'published'
            with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,account,record)) as spawn:
                child=InvocationChild(account,65532,65532,config,event)
                self.assertEqual(event.fileno(),-1)
                self.assertTrue(child.process.stdin.closed);self.assertTrue(child.process.stdout.closed)
                child.check();self.send(root);self.wait_signal(record)
                self.assertTrue(child.stop());self.assertTrue(child.stop())
                self.assertEqual(spawn.call_count,1)
            queue=InvocationQueue(state/'invocations',account);self.assertEqual(queue.counts(),{'delivered':1});queue.close()
            with self.assertRaises(MaintenanceError):child.check()

    def test_explicit_replacement_preserves_config_and_delivers_on_rebound_socket(self):
        for account in ('person-a','person-b'):
            root,state,event,config,controller=self.fixture(account,opened=True)
            record=root/'published'
            with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,account,record)) as spawn:
                child=InvocationChild(account,65532,65532,config,event)
                with self.assertRaises(MaintenanceError):child.replacement()
                self.assertTrue(child.stop())
                config['unexpected']='must not leak into saved configuration'
                replacement=child.replacement();replacement.check()
                self.send(root);self.wait_signal(record)
                self.assertTrue(replacement.stop())
                with self.assertRaises(MaintenanceError):child.replacement()
                self.assertEqual(spawn.call_count,2)
            queue=InvocationQueue(state/'invocations',account)
            self.assertEqual(queue.counts(),{'delivered':1});queue.close()

    def test_replacement_denies_changed_socket_and_unclean_exit_without_unlink(self):
        for account in ('person-a','person-b'):
            root,state,event,config,controller=self.fixture(account)
            with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,account,root/'published')) as spawn:
                child=InvocationChild(account,65532,65532,config,event)
                if account=='person-b':
                    child.process.kill();child.process.wait(timeout=5);self.assertFalse(child.stop())
                else:self.assertTrue(child.stop())
                path=root/'events.sock';path.unlink();path.write_text('replacement must preserve this')
                with self.assertRaises(MaintenanceError):child.replacement()
                self.assertEqual(path.read_text(),'replacement must preserve this');self.assertEqual(spawn.call_count,1)

    def test_failed_replacement_is_not_retried_and_retains_new_socket(self):
        root,state,event,config,controller=self.fixture('person-a')
        with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,'person-a',root/'published')):
            child=InvocationChild('person-a',65532,65532,config,event,startup_timeout=.5)
            self.assertTrue(child.stop())
        wrong="import time; print('unexpected',flush=True); time.sleep(10)"
        with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,'person-a',root/'unused',wrong)) as spawn:
            with self.assertRaises(MaintenanceError):child.replacement()
            self.assertTrue((root/'events.sock').is_socket())
            self.assertIsNotNone(self.children[-1].poll())
            with self.assertRaises(MaintenanceError):child.replacement()
            self.assertEqual(spawn.call_count,1)

    def test_failed_start_reaps_child_but_preserves_parent_socket_for_cleanup(self):
        root,state,event,config,controller=self.fixture('person-a')
        wrong="import time; print('maintenance_controller_ready',flush=True); time.sleep(10)"
        with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,'person-a',root/'unused',wrong)) as spawn:
            with self.assertRaises(MaintenanceError):InvocationChild('person-a',65532,65532,config,event,startup_timeout=.2)
            self.assertEqual(spawn.call_count,1)
        self.assertGreaterEqual(event.fileno(),0);self.assertIsNotNone(self.children[-1].poll())
        self.assertFalse((root/'unused').exists())

    def test_stalled_input_or_readiness_is_bounded_and_reaped(self):
        root,state,event,config,controller=self.fixture('person-a')
        config['webhook']='https://hooks.slack.com/services/T/B/'+'S'*31000
        config['watch_map']=json.dumps({'AUTO_A':'1'*30000+'@s.whatsapp.net'})
        fixture='import time; time.sleep(10)'
        start=time.monotonic()
        with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,'person-a',root/'unused',fixture)):
            with self.assertRaises(MaintenanceError):InvocationChild('person-a',65532,65532,config,event,startup_timeout=.1)
        self.assertLess(time.monotonic()-start,3)
        self.assertGreaterEqual(event.fileno(),0);self.assertIsNotNone(self.children[-1].poll())

    def test_unexpected_exit_is_detected_without_restart(self):
        root,state,event,config,controller=self.fixture('person-a')
        with patch('invocation_supervisor.subprocess.Popen',side_effect=self.launcher(root,state,'person-a',root/'published')) as spawn:
            child=InvocationChild('person-a',65532,65532,config,event)
            child.process.kill();child.process.wait(timeout=5)
            with self.assertRaises(MaintenanceError):child.check()
            self.assertFalse(child.stop());self.assertFalse(child.stop());self.assertEqual(spawn.call_count,1)

    def test_invalid_configuration_does_not_spawn_or_take_socket(self):
        root,state,event,config,controller=self.fixture('person-a')
        config['unexpected']='not permitted'
        with patch('invocation_supervisor.subprocess.Popen') as spawn:
            with self.assertRaises(MaintenanceError):InvocationChild('person-a',65532,65532,config,event)
            spawn.assert_not_called()
        self.assertGreaterEqual(event.fileno(),0)


if __name__=='__main__':unittest.main()
