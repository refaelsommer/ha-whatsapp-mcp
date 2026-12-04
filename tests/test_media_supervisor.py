import subprocess
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_supervisor import MediaChild, finish_media_children


class MediaSupervisorTests(unittest.TestCase):
    def test_archive_cli_requires_explicit_boolean_and_no_config_in_environment(self):
        with patch('media_supervisor.subprocess.Popen') as spawn,patch('media_supervisor.threading.Thread.start'):
            for enabled in (False, True, 'true'):
                MediaChild(object(),'person-a',65532,65532,archive_enabled=enabled)
                args,kwargs=spawn.call_args
                self.assertEqual('--archive-reconcile' in args[0], enabled is True)
                self.assertEqual(set(kwargs['env']),{'PATH','PYTHONUNBUFFERED'})

    def test_maintenance_is_explicit_boolean_and_only_passes_fixed_flag(self):
        with patch('media_supervisor.subprocess.Popen') as spawn,patch('media_supervisor.threading.Thread.start'):
            for account in ('person-a','person-b'):
                for enabled in (False,True,'true'):
                    MediaChild(object(),account,65532,65532,maintenance_enabled=enabled)
                    args,kwargs=spawn.call_args
                    self.assertEqual('--maintenance' in args[0], enabled is True)
                    self.assertEqual(set(kwargs['env']),{'PATH','PYTHONUNBUFFERED'})

    def test_disabled_spawns_nothing_and_enabled_child_gets_no_credentials(self):
        with patch('media_supervisor.subprocess.Popen') as spawn,patch('media_supervisor.threading.Thread.start'):
            MediaChild(None,'person-a',65532,65532).stop();spawn.assert_not_called()
            process=Mock();process.poll.return_value=None;spawn.return_value=process
            with patch.dict('os.environ',{'WHATSAPP_MCP_TOKEN':'fixture-secret','HOME':'/private'}):
                child=MediaChild(object(),'person-b',65532,65532)
            args,kwargs=spawn.call_args
            self.assertEqual(args[0][-1],'person-b')
            self.assertEqual(set(kwargs['env']),{'PATH','PYTHONUNBUFFERED'})
            child.stop();process.terminate.assert_called_once();process.kill.assert_not_called()

    def test_shutdown_drains_media_before_backend_and_releases_lock_last(self):
        order=[];child=Mock();backend=Mock();owner=Mock()
        child.stop.side_effect=lambda:order.append('media')
        backend.poll.return_value=None
        backend.terminate.side_effect=lambda:order.append('backend')
        backend.wait.side_effect=lambda **kwargs:order.append('wait')
        owner.close.side_effect=lambda:order.append('owner')
        finish_media_children(child,backend,owner)
        self.assertEqual(order,['media','backend','wait','owner'])

    def test_stuck_daemon_is_terminated_without_automatic_restart(self):
        with patch('media_supervisor.subprocess.Popen') as spawn,patch('media_supervisor.threading.Thread.start'):
            process=Mock();process.poll.return_value=None
            process.wait.side_effect=[subprocess.TimeoutExpired('fixture',35),0]
            spawn.return_value=process
            child=MediaChild(object(),'person-a',65532,65532);child.stop()
            process.kill.assert_called_once();self.assertEqual(spawn.call_count,1)

    def test_clean_status_is_sticky_and_missing_required_child_is_not_clean(self):
        for code in (0,1,-9):
            process=Mock();process.poll.return_value=code;process.returncode=code
            with patch('media_supervisor.subprocess.Popen',return_value=process),patch('media_supervisor.threading.Thread.start'):
                child=MediaChild(object(),'person-a',65532,65532)
            self.assertEqual(child.stop(),code==0);self.assertEqual(child.stop(),code==0)
            process.terminate.assert_not_called()
        with patch('media_supervisor.subprocess.Popen',side_effect=OSError('fixture')):
            self.assertFalse(MediaChild(object(),'person-b',65532,65532).stop())
        self.assertTrue(MediaChild(None,'person-a',65532,65532).stop())

    def test_strict_cleanup_rejects_nonzero_and_forced_exit_but_still_stops_backend(self):
        for failure in ('media','backend','forced'):
            child=Mock();child.stop.return_value=failure!='media'
            backend=Mock();backend.poll.return_value=None;backend.returncode=1 if failure=='backend' else 0
            backend.wait.side_effect=[subprocess.TimeoutExpired('fixture',10),0] if failure=='forced' else None
            owner=Mock()
            with self.assertRaises(RuntimeError):finish_media_children(child,backend,owner,require_clean=True)
            backend.terminate.assert_called_once();owner.close.assert_not_called()
            if failure=='forced':backend.kill.assert_called_once()
        child.stop.return_value=False;backend.poll.return_value=0;backend.returncode=0
        finish_media_children(child,backend,owner)
        owner.close.assert_called_once()

    def test_real_child_clean_signal_and_forced_kill_outcomes(self):
        spawn=subprocess.Popen
        for forced in (False,True):
            fixture=("import signal,time,sys\n"
                +("signal.signal(signal.SIGTERM,signal.SIG_IGN)\n" if forced else
                  "signal.signal(signal.SIGTERM,lambda *args:sys.exit(0))\n")
                +"print('ready',flush=True)\ntime.sleep(10)")
            def launch(command,**kwargs):return spawn([sys.executable,'-c',fixture],stdout=subprocess.PIPE,**kwargs)
            with patch('media_supervisor.subprocess.Popen',side_effect=launch),patch('media_supervisor.threading.Thread.start'):
                child=MediaChild(object(),'person-a',65532,65532)
            process=child.process
            try:
                self.assertEqual(process.stdout.readline(),b'ready\n')
                wait=process.wait
                with patch.object(process,'wait',side_effect=lambda timeout:wait(timeout=.05 if timeout==35 else timeout)):
                    self.assertEqual(child.stop(),not forced)
                self.assertEqual(child.stop(),not forced)
                self.assertEqual(process.returncode,-9 if forced else 0)
            finally:
                if process.poll() is None:process.kill()
                process.wait(timeout=5);process.stdout.close()

    def test_liveness_rejects_missing_exited_and_stopping_required_worker(self):
        disabled=MediaChild(None,'person-a',65532,65532);disabled.check();disabled.stop();disabled.check()
        with patch('media_supervisor.subprocess.Popen',side_effect=OSError('fixture')):
            missing=MediaChild(object(),'person-a',65532,65532,maintenance_enabled=True)
        with self.assertRaises(RuntimeError):missing.check()
        process=Mock();process.poll.return_value=None
        with patch('media_supervisor.subprocess.Popen',return_value=process),patch('media_supervisor.threading.Thread.start'):
            child=MediaChild(object(),'person-b',65532,65532,maintenance_enabled=True)
        child.check()
        for code in (0,1,-9):
            process.poll.return_value=code
            with self.assertRaises(RuntimeError):child.check()
        process.poll.return_value=None;child.stopping.set()
        with self.assertRaises(RuntimeError):child.check()
