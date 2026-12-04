from pathlib import Path
import json
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from media_daemon import run, main
from cloud_maintenance_gate import MaintenanceError


class DaemonMaintenanceTests(unittest.TestCase):
    def test_roles_reach_service_and_archive_without_activation_flag(self):
        for account in ('person-a','person-b'):
            for archive in (False,True):
                with self.subTest(account=account,archive=archive),tempfile.TemporaryDirectory() as directory:
                    root=Path(directory)
                    roles={'upload':'u'*32,'provider':'p'*32}
                    if archive:roles['reconciliation']='r'*32
                    config=root/'participants.json'
                    config.write_text(json.dumps(dict(version=1,account=account,participants=roles)));config.chmod(0o600)
                    stop=threading.Event()
                    configuration=SimpleNamespace(scope=object(),quota=100,reserve=0,protocol='v1')
                    with patch('media_daemon.load_configured_media',return_value=configuration), \
                         patch('media_daemon.LocalWhatsAppProvider'), \
                         patch('media_daemon.MediaService') as service, \
                         patch('media_reconciliation_worker.ArchiveReconciliationAttempts') as worker:
                        service.return_value.close.return_value=True
                        result=run('/synthetic-media',account,stop,ready=stop.set,
                                   archive_enabled=archive,maintenance_directory=root)
                        self.assertEqual(result,0)
                        participants=service.call_args.kwargs['maintenance']
                        self.assertEqual(set(participants),{'upload','provider'})
                        self.assertIsNot(participants['upload'],participants['provider'])
                        if archive:self.assertTrue(callable(worker.call_args.kwargs['maintenance'].admit))
                        else:worker.assert_not_called()
                        service.return_value.close.assert_called_once_with(timeout=30)

    def test_requested_missing_configuration_stops_before_service_or_provider(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch('media_daemon.load_configured_media') as config, \
             patch('media_daemon.LocalWhatsAppProvider') as provider, \
             patch('media_daemon.MediaService') as service:
            with self.assertRaises(MaintenanceError):
                run('/synthetic-media','person-a',threading.Event(),maintenance_directory=directory)
            config.assert_not_called();provider.assert_not_called();service.assert_not_called()

    def test_default_does_not_load_participant_file(self):
        stop=threading.Event()
        configuration=SimpleNamespace(scope=object(),quota=100,reserve=0,protocol='v1')
        with patch('cloud_maintenance_config.load_participants') as load, \
             patch('media_daemon.load_configured_media',return_value=configuration), \
             patch('media_daemon.LocalWhatsAppProvider'),patch('media_daemon.MediaService') as service:
            service.return_value.close.return_value=True
            self.assertEqual(run('/synthetic-media','person-a',stop,ready=stop.set),0)
            load.assert_not_called();self.assertIsNone(service.call_args.kwargs['maintenance'])

    def test_cli_explicitly_selects_fixed_participant_directory(self):
        for account in ('person-a','person-b'):
            for enabled in (False,True):
                argv=['media_daemon.py','--account',account]+(['--maintenance'] if enabled else [])
                with patch.object(sys,'argv',argv),patch('media_daemon.signal.signal'),patch('media_daemon.run',return_value=0) as execute:
                    self.assertEqual(main(),0)
                    self.assertEqual(execute.call_args.args[1],account)
                    self.assertEqual(execute.call_args.kwargs['maintenance_directory'],
                        '/data/cloud-maintenance/media' if enabled else None)

    def test_cli_requested_missing_config_never_reaches_provider_or_service(self):
        with patch.object(sys,'argv',['media_daemon.py','--account','person-a','--maintenance']), \
             patch('media_daemon.signal.signal'), \
             patch('cloud_maintenance_config.load_participants',side_effect=MaintenanceError('synthetic missing config')) as load, \
             patch('media_daemon.LocalWhatsAppProvider') as provider,patch('media_daemon.MediaService') as service:
            self.assertEqual(main(),1)
            load.assert_called_once_with('/data/cloud-maintenance/media','person-a',('upload','provider'))
            provider.assert_not_called();service.assert_not_called()
