import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from maintenance_supervisor import MaintenanceChild
from maintenance_daemon import component_roles
from cloud_maintenance_provision import initialize
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_config import load_participants


class MaintenanceSupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mcs-',dir='/tmp');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.spawn=subprocess.Popen
        self.processes=[]
        def cleanup():
            for process in self.processes:
                if process.poll() is None:process.kill()
                process.wait(timeout=5)
        self.addCleanup(cleanup)

    def launcher(self,directory,fixture=None):
        def spawn(command,**kwargs):
            self.assertEqual(command[:4],['su-exec','65532:65532','python3','/maintenance_daemon.py'])
            self.assertEqual(set(kwargs['env']),{'PATH','PYTHONUNBUFFERED'})
            self.assertNotIn('TOKEN',str(kwargs['env']))
            kwargs['env']['PYTHONPATH']=str(ROOT/'scripts')
            actual=([sys.executable,str(ROOT/'candidates/maintenance_daemon.py'),*command[4:],
                '--directory',str(directory)] if fixture is None else [sys.executable,'-c',fixture])
            process=self.spawn(actual,**kwargs);self.processes.append(process);return process
        return spawn

    def test_actual_readiness_and_orderly_stop_preserve_held_gate_for_both(self):
        for account in ('person-a','person-b'):
            directory=self.root/account
            initialize(directory,account,component_roles(cloud=True))
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
                child=MaintenanceChild(account,65532,65532,cloud=True)
            child.check()
            client=load_participants(directory/'legacy',account,('original',))['original']
            with self.assertRaises(MaintenanceError):client.admit('held','original_call')
            self.assertTrue(child.stop());self.assertTrue(child.stop())
            with self.assertRaises(MaintenanceError):child.check()
            gate=MaintenanceGate(directory/'gate',account)
            self.assertEqual(gate.status()['phase'],'held');gate.close()

    def test_missing_state_fails_start_and_reaps_child_without_fallback(self):
        directory=self.root/'missing'
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)) as spawn:
            with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',65532,65532)
        self.assertEqual(spawn.call_count,1);self.assertIsNotNone(self.processes[-1].poll())
        self.assertFalse(directory.exists())

    def test_partial_wrong_and_absent_readiness_have_bounded_failure_and_reap(self):
        fixtures=["import time; print('maintenance_',end='',flush=True); time.sleep(10)",
                  "import time; print('unexpected',flush=True); time.sleep(10)",
                  "import time; time.sleep(10)"]
        for fixture in fixtures:
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(self.root,fixture)) as spawn:
                with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',65532,65532,startup_timeout=.1)
            self.assertEqual(spawn.call_count,1);self.assertIsNotNone(self.processes[-1].poll())

    def test_unexpected_exit_is_detected_and_never_restarted(self):
        directory=self.root/'state';initialize(directory,'person-a',component_roles())
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)) as spawn:
            child=MaintenanceChild('person-a',65532,65532)
            child.process.kill();child.process.wait(timeout=5)
            with self.assertRaises(MaintenanceError):child.check()
            self.assertFalse(child.stop());self.assertFalse(child.stop())
            self.assertEqual(spawn.call_count,1)

    def test_forced_exit_is_not_clean_and_unfinished_ticket_becomes_unknown(self):
        directory=self.root/'active';initialize(directory,'person-a',component_roles())
        gate=MaintenanceGate(directory/'gate','person-a');gate.release_after_review('initial_setup','a'*64);gate.close()
        with patch('maintenance_supervisor.subprocess.Popen',side_effect=self.launcher(directory)):
            child=MaintenanceChild('person-a',65532,65532)
        client=load_participants(directory/'legacy','person-a',('original',))['original']
        client.admit('active','original_call')
        self.assertFalse(child.stop(timeout=.05));self.assertFalse(child.stop())
        gate=MaintenanceGate(directory/'gate','person-a')
        self.assertEqual(gate.status()['unknown'],1)
        self.assertEqual(gate.status()['phase'],'draining');gate.close()

    def test_invalid_configuration_does_not_spawn(self):
        with patch('maintenance_supervisor.subprocess.Popen') as spawn:
            for kwargs in ({'download':True},{'archive':True},{'cloud':'true'},{'startup_timeout':0}):
                with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',65532,65532,**kwargs)
            with self.assertRaises(MaintenanceError):MaintenanceChild('person-a',True,65532)
            spawn.assert_not_called()


if __name__=='__main__':unittest.main()
