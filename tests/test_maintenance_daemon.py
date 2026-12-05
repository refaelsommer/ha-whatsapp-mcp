import os
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT/'scripts')); sys.path.insert(0, str(ROOT/'candidates'))
from maintenance_daemon import component_roles, READY
from cloud_maintenance_provision import initialize
from cloud_maintenance_config import load_participants
from cloud_maintenance_gate import MaintenanceGate, MaintenanceError


class MaintenanceDaemonTests(unittest.TestCase):
    def test_reviewed_restart_pipe_requires_opt_in_stage_and_exact_fields(self):
        from maintenance_daemon import parent_commands
        for enabled,held,payload in (
            (False,True,b'cycle\n'),
            (True,False,b'cycle\n'),
            (False,True,b'restart initial_setup '+b'a'*64+b'\n'),
            (True,False,b'restart initial_setup '+b'a'*64+b'\n'),
            (True,True,b'restart initial_setup bad\n'),
            (True,True,b'restart initial_setup '+b'a'*64+b'\ndrain\n'),
            (True,True,b'restart '+b'x'*129+b' '+b'a'*64+b'\n')):
            read_fd,write_fd=os.pipe()
            try:
                reader=parent_commands(read_fd,reviewed_restart=enabled)
                if held:
                    for raw in (b'drain\n',b'workers_stopped\n',b'hold\n'):
                        os.write(write_fd,raw);self.assertIsNotNone(reader())
                os.write(write_fd,payload)
                with self.assertRaises(MaintenanceError):reader()
            finally:os.close(read_fd);os.close(write_fd)

    def test_signal_flags_do_not_enter_event_locks_and_unbounded_wait_stops(self):
        script='''import os,signal,sys,threading
from unittest.mock import patch
sys.path[:0]=[sys.argv[1],sys.argv[2]]
from maintenance_daemon import _SignalFlag
flag=_SignalFlag();event=threading.Event()
signal.signal(signal.SIGTERM,lambda *_:flag.set())
with patch.object(threading.Event,'set',side_effect=AssertionError('signal handler took Event path')):
    with event._cond:os.kill(os.getpid(),signal.SIGTERM)
    assert flag.wait(0) and flag.is_set()
    flag.clear();assert not flag.wait(.001)
    signal.signal(signal.SIGALRM,lambda *_:flag.set())
    signal.setitimer(signal.ITIMER_REAL,.01)
    assert flag.wait()
print('signal flag clean exit')
'''
        result=subprocess.run([sys.executable,'-c',script,str(ROOT/'scripts'),str(ROOT/'candidates')],
                              capture_output=True,text=True,timeout=3)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,'signal flag clean exit\n')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mcd-', dir='/tmp'); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.roles = component_roles(cloud=True, download=True, media=True, archive=True, publisher=True)

    def provision(self, account, opened=False):
        directory = self.root/account; initialize(directory, account, self.roles)
        if opened:
            gate = MaintenanceGate(directory/'gate', account)
            gate.release_after_review('initial_setup', 'a'*64); gate.close()
        return directory

    def spawn(self, directory, account, timeout=2, extra=()):
        process = subprocess.Popen([sys.executable, str(ROOT/'candidates/maintenance_daemon.py'),
            '--account', account, '--directory', str(directory), '--cloud', '--download',
            '--media', '--archive', '--publisher', '--drain-timeout', str(timeout), *extra],
            env={'PATH':os.environ.get('PATH','/usr/bin:/bin'), 'PYTHONPATH':str(ROOT/'scripts')},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        def cleanup():
            if process.poll() is None: process.kill()
            process.communicate(timeout=5)
        self.addCleanup(cleanup)
        return process

    def ready(self, process):
        self.assertTrue(select.select([process.stdout], [], [], 5)[0], 'readiness timed out')
        self.assertEqual(process.stdout.readline().decode().strip(), READY)
        self.assertIsNone(process.poll())

    @unittest.skipUnless(hasattr(socket,'SO_PEERCRED'),'Linux peer credentials required')
    def test_opt_in_status_before_ready_and_closed_before_owner_exit(self):
        from cloud_maintenance_status_config import initialize_status,load_status
        from cloud_maintenance_status import MaintenanceStatusClient
        for account in ('person-a','person-b'):
            directory=self.provision(account)
            status=self.root/(account+'-status');initialize_status(status,account,client_uid=os.geteuid())
            binding=load_status(status,account,owner_uid=os.geteuid())
            process=self.spawn(directory,account,extra=('--status-directory',str(status)));self.ready(process)
            client=MaintenanceStatusClient(status/'status.sock',account,binding['token'],owner_uid=os.geteuid())
            self.assertEqual(client.status()['phase'],'held')
            process.send_signal(signal.SIGTERM);out,err=process.communicate(timeout=5)
            self.assertEqual((process.returncode,out,err),(0,b'',b''))
            self.assertFalse((status/'status.sock').exists())
            self.assertEqual(load_status(status,account,owner_uid=os.geteuid()),binding)

    def test_tracked_runtime_requires_explicit_inherited_pipe_before_readiness(self):
        for index,flags in enumerate((('--track-runtime',),('--parent-control',),
                                      ('--track-runtime','--parent-control'))):
            directory=self.provision('binding'+str(index))
            # spawn() uses DEVNULL: even matching flags must reject that input.
            process=self.spawn(directory,'binding'+str(index),extra=flags)
            out,err=process.communicate(timeout=5)
            self.assertNotEqual(process.returncode,0)
            self.assertNotIn(READY.encode(),out)
            gate=MaintenanceGate(directory/'gate','binding'+str(index))
            try:
                self.assertEqual(gate.status()['unknown'],0)
                self.assertEqual(gate.status()['active'],0)
            finally:gate.close()

    def test_missing_status_provisioning_never_reports_ready_or_creates_credentials(self):
        directory=self.provision('person-a');status=self.root/'unprovisioned'
        process=self.spawn(directory,'person-a',extra=('--status-directory',str(status)))
        out,err=process.communicate(timeout=5)
        self.assertNotEqual(process.returncode,0);self.assertNotIn(READY.encode(),out)
        self.assertFalse(status.exists())
        self.assertFalse(list(directory.rglob('controller.sock')))
        gate=MaintenanceGate(directory/'gate','person-a');self.assertEqual(gate.status()['phase'],'held');gate.close()

    def test_held_readiness_does_not_release_and_clean_restart_both_accounts(self):
        for account in ('person-a','person-b'):
            directory = self.provision(account)
            for _ in range(2):
                process = self.spawn(directory, account); self.ready(process)
                client = load_participants(directory/'legacy', account, ('original',))['original']
                with self.assertRaises(MaintenanceError): client.admit('held', 'original_call')
                process.send_signal(signal.SIGTERM)
                out, err = process.communicate(timeout=5)
                self.assertEqual((process.returncode,out,err), (0,b'',b''))
                self.assertFalse(list(directory.rglob('controller.sock')))
            gate = MaintenanceGate(directory/'gate',account)
            self.assertEqual(gate.status()['phase'],'held'); gate.close()

    def test_signal_keeps_finish_ipc_alive_until_workers_finish(self):
        for account in ('person-a','person-b'):
            directory = self.provision(account, opened=True)
            process = self.spawn(directory,account); self.ready(process)
            client = load_participants(directory/'legacy',account,('original',))['original']
            client.admit('work','original_call'); process.send_signal(signal.SIGTERM)
            # Let the child process handle its signal; ticket keeps it alive.
            time.sleep(.1); self.assertIsNone(process.poll())
            with self.assertRaises(MaintenanceError): client.admit('later','original_call')
            client.finish('work')
            out, err = process.communicate(timeout=5)
            self.assertEqual((process.returncode,out,err),(0,b'',b''))
            gate = MaintenanceGate(directory/'gate',account)
            self.assertEqual((gate.status()['phase'],gate.status()['active'],gate.status()['completed']),('held',0,1))
            gate.close()

    def test_timeout_persists_uncertainty_and_never_restarts_or_releases(self):
        directory=self.provision('person-a',opened=True)
        process=self.spawn(directory,'person-a',timeout=.05);self.ready(process)
        client=load_participants(directory/'legacy','person-a',('original',))['original']
        client.admit('unfinished','original_call');process.send_signal(signal.SIGTERM)
        out,err=process.communicate(timeout=5)
        self.assertEqual(process.returncode,1);self.assertEqual(out,b'')
        self.assertIn(b'unresolved work',err)
        gate=MaintenanceGate(directory/'gate','person-a')
        self.assertEqual((gate.status()['phase'],gate.status()['unknown']),('draining',1))
        with self.assertRaises(MaintenanceError):gate.admit('retry','original_call')
        gate.close()
        # A stale socket is not silently removed or reused by automatic restart.
        retry=self.spawn(directory,'person-a');out,err=retry.communicate(timeout=5)
        self.assertEqual(retry.returncode,1);self.assertNotIn(READY.encode(),out)

    def test_explicit_recovery_restores_ipc_without_clearing_unknown_work(self):
        for account in ('person-a','person-b'):
            directory=self.provision(account,opened=True)
            process=self.spawn(directory,account,timeout=.05);self.ready(process)
            client=load_participants(directory/'legacy',account,('original',))['original']
            client.admit('unfinished','original_call');process.send_signal(signal.SIGTERM)
            process.communicate(timeout=5);self.assertEqual(process.returncode,1)
            recovery=self.spawn(directory,account,timeout=.05,extra=('--recover-stale',));self.ready(recovery)
            with self.assertRaises(MaintenanceError):client.admit('new','original_call')
            recovery.send_signal(signal.SIGTERM);recovery.communicate(timeout=5)
            self.assertEqual(recovery.returncode,1)
            gate=MaintenanceGate(directory/'gate',account)
            self.assertEqual((gate.status()['phase'],gate.status()['unknown']),('draining',1))
            gate.close()

    def test_missing_or_wrong_account_never_announces_ready_or_initializes(self):
        directory=self.provision('person-a')
        for path,account in ((directory,'person-b'),(self.root/'missing','person-a')):
            process=self.spawn(path,account);out,err=process.communicate(timeout=5)
            self.assertEqual(process.returncode,1);self.assertNotIn(READY.encode(),out)
            self.assertNotIn(str(path).encode(),err)
        self.assertFalse((self.root/'missing').exists())
        self.assertFalse(list(directory.rglob('controller.sock')))

    def test_profile_dependencies_fail_before_opening_state(self):
        for kwargs in ({'download':True},{'archive':True},{'media':'true'}):
            with self.assertRaises(MaintenanceError):component_roles(**kwargs)
        directory=self.provision('person-a')
        process=self.spawn(directory,'person-a',timeout=-1);out,err=process.communicate(timeout=5)
        self.assertEqual(process.returncode,1);self.assertNotIn(READY.encode(),out)
        self.assertFalse(list(directory.rglob('controller.sock')))


if __name__=='__main__':unittest.main()
