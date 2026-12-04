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
