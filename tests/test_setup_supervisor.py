import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from setup_supervisor import SetupChild
from cloud_maintenance_gate import MaintenanceError


class SetupSupervisorTests(unittest.TestCase):
    def test_real_child_private_input_minimal_environment_and_clean_stop(self):
        real=subprocess.Popen;seen=[]
        def launch(command,**kw):
            seen.append((command,kw));return real(command,**kw)
        with patch.dict(os.environ,{'SUPERVISOR_TOKEN':'PRIVATE_ADMIN','CONTROL_PLANE_API_KEY':'PRIVATE_TUNNEL'}),patch('setup_supervisor.subprocess.Popen',side_effect=launch):
            child=SetupChild(b'<p>review</p>'+b' '*100000,host='127.0.0.1',port=0)
        try:
            child.check()
            self.assertEqual(set(seen[0][1]['env']),{'PATH','PYTHONUNBUFFERED'})
            self.assertNotIn('PRIVATE',str(seen))
            self.assertNotIn('<p>review</p>',str(seen[0][0]))
            self.assertTrue(child.process.stdin.closed);self.assertTrue(child.process.stdout.closed)
            self.assertTrue(child.stop(timeout=5));self.assertTrue(child.stop(timeout=0))
        finally:child.stop(timeout=2)

    def test_occupied_port_reaps_failed_child(self):
        real=subprocess.Popen;processes=[]
        def launch(*args,**kw):
            process=real(*args,**kw);processes.append(process);return process
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen()
            with patch('setup_supervisor.subprocess.Popen',side_effect=launch):
                with self.assertRaises(MaintenanceError):SetupChild(b'<p>review</p>',host='127.0.0.1',port=listener.getsockname()[1])
        self.assertIsNotNone(processes[0].poll())
        self.assertTrue(processes[0].stdin.closed);self.assertTrue(processes[0].stdout.closed)

    def test_invalid_input_never_launches(self):
        with patch('setup_supervisor.subprocess.Popen') as launch:
            for page in (b'',b'\xff',b'x'*262145):
                with self.assertRaises(MaintenanceError):SetupChild(page)
            with self.assertRaises(MaintenanceError):SetupChild(b'x',port=True)
            launch.assert_not_called()

    def test_privileged_profile_fails_closed_before_launch(self):
        with patch('setup_supervisor.subprocess.Popen') as launch:
            with self.assertRaises(MaintenanceError):SetupChild(b'x',drop_privileges=1)
            with patch('setup_supervisor.sys.platform','linux'),patch('setup_supervisor.os.geteuid',return_value=501):
                with self.assertRaises(MaintenanceError):SetupChild(b'x',drop_privileges=True)
            launch.assert_not_called()

    def test_privileged_profile_sets_identity_without_inherited_groups(self):
        class StopFixture(Exception):pass
        with patch('setup_supervisor.sys.platform','linux'),patch('setup_supervisor.os.geteuid',return_value=0),\
             patch('setup_supervisor.subprocess.Popen',side_effect=StopFixture()) as launch:
            with self.assertRaises(MaintenanceError):SetupChild(b'x',drop_privileges=True)
        kw=launch.call_args.kwargs
        self.assertEqual((kw['user'],kw['group'],kw['extra_groups'],kw['umask']),(65531,65531,(),0o077))
        self.assertTrue(kw['close_fds']);self.assertEqual(kw['cwd'],'/')
