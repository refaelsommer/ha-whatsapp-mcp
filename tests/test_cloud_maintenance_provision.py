import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT/'scripts')); sys.path.insert(0, str(ROOT/'candidates'))
from cloud_maintenance_provision import initialize, open_controller
from cloud_maintenance_config import load_participants
from cloud_maintenance_gate import MaintenanceError
from invocation_queue import InvocationQueue

COMPONENTS = {'cloud': ['original', 'download'], 'legacy': ['original'],
    'media': ['upload', 'provider', 'reconciliation'], 'publisher': ['invocation'], 'http': ['download']}


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='prov-', dir='/tmp'); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def test_both_accounts_full_roster_held_and_exact_credentials_work(self):
        all_tokens = set()
        for account in ('person-a', 'person-b'):
            directory = self.root/account
            self.assertIsNone(initialize(directory, account, COMPONENTS))
            owner = open_controller(directory, account, COMPONENTS)
            self.assertEqual(owner.status()['phase'], 'held')
            clients = {}
            for component, roles in COMPONENTS.items():
                path = directory/component/'participants.json'
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                tokens = json.loads(path.read_text())['participants']
                for token in tokens.values():
                    self.assertNotIn(token, all_tokens); all_tokens.add(token)
                clients[component] = load_participants(directory/component, account, roles)
                for role, client in clients[component].items():
                    with self.assertRaises(MaintenanceError): client.admit('held', 'original_call' if role=='original' else role)
            owner.gate.release_after_review('initial_setup', 'a'*64)
            for component, roles in clients.items():
                for role, client in roles.items():
                    client.admit('same', 'original_call' if role=='original' else role)
            self.assertEqual(owner.status()['active'], 8)
            for roles in clients.values():
                for client in roles.values(): client.finish('same')
            self.assertTrue(owner.close(0))
            queue = InvocationQueue(directory/'invocations', account)
            self.assertEqual(sum(queue.counts().values()), 0); queue.close()
            reopened = open_controller(directory, account, COMPONENTS)
            self.assertEqual(reopened.status()['phase'], 'held'); reopened.close(0)

    def test_empty_roster_is_gateway_only_and_never_claims_request_coverage(self):
        for account in ('person-a','person-b'):
            with self.assertRaises(MaintenanceError):initialize(self.root/account,account,{})
            self.assertFalse((self.root/account).exists())
        directory=self.root/'gateway'
        initialize(directory,'gateway',{})
        owner=open_controller(directory,'gateway',{})
        try:
            self.assertEqual(owner.status()['components'],())
            self.assertFalse(owner.status()['coverage_verified'])
            owner.begin_supervision()
            self.assertEqual(owner.status()['active'],1)
            self.assertFalse(owner.close(0))
            owner.begin_drain();owner.confirm_workers_stopped()
            self.assertTrue(owner.close(0))
        finally:
            if not owner._closed:owner.gate.close()
        self.assertFalse(list(directory.rglob('participants.json')))
        self.assertFalse(list(directory.rglob('controller.sock')))

    def test_reinitialization_cannot_replace_tokens_or_journal(self):
        directory = self.root/'existing'; initialize(directory, 'person-a', COMPONENTS)
        original = {p.relative_to(directory): p.read_bytes() for p in directory.rglob('*') if p.is_file()}
        for account in ('person-a', 'person-b'):
            with self.assertRaises(MaintenanceError): initialize(directory, account, COMPONENTS)
        self.assertEqual(original, {p.relative_to(directory): p.read_bytes() for p in directory.rglob('*') if p.is_file()})

    def test_partial_write_is_retained_unusable_and_not_auto_repaired(self):
        directory = self.root/'partial'
        with patch('cloud_maintenance_provision._write', side_effect=OSError('synthetic failure')):
            with self.assertRaises(MaintenanceError): initialize(directory, 'person-a', COMPONENTS)
        self.assertTrue((directory/'gate'/'maintenance.sqlite3').exists())
        self.assertFalse((directory/'complete.json').exists())
        with self.assertRaises(MaintenanceError): open_controller(directory, 'person-a', COMPONENTS)
        with self.assertRaises(MaintenanceError): initialize(directory, 'person-a', COMPONENTS)
        self.assertFalse((directory/'complete.json').exists())

    def test_wrong_account_or_roster_is_denied_before_listener_creation(self):
        directory = self.root/'exact'; initialize(directory, 'person-a', COMPONENTS)
        for account, components in (('person-b', COMPONENTS), ('person-a', {'cloud':['original']})):
            with self.assertRaises(MaintenanceError): open_controller(directory, account, components)
        self.assertFalse(list(directory.rglob('controller.sock')))
        owner = open_controller(directory, 'person-a', COMPONENTS); owner.close(0)

    def test_marker_and_credentials_cannot_be_replaced_by_symlink_or_public_file(self):
        directory = self.root/'private'; initialize(directory, 'person-a', COMPONENTS)
        marker = directory/'complete.json'; original = marker.read_bytes()
        marker.chmod(0o644)
        with self.assertRaises(MaintenanceError): open_controller(directory, 'person-a', COMPONENTS)
        marker.chmod(0o600); marker.unlink()
        target = self.root/'target'; target.write_bytes(original); target.chmod(0o600); marker.symlink_to(target)
        with self.assertRaises(MaintenanceError): open_controller(directory, 'person-a', COMPONENTS)
        marker.unlink(); marker.write_bytes(original); marker.chmod(0o600)
        (directory/'cloud'/'participants.json').chmod(0o644)
        with self.assertRaises(MaintenanceError): open_controller(directory, 'person-a', COMPONENTS)
        self.assertFalse(list(directory.rglob('controller.sock')))

    def test_invalid_roles_and_public_parent_create_nothing(self):
        directory = self.root/'invalid'
        for components in ({}, {'media':['upload']}, {'cloud':['original','original']}, {'unknown':['original']}):
            with self.assertRaises(MaintenanceError): initialize(directory, 'person-a', components)
            self.assertFalse(directory.exists())
        self.root.chmod(0o755)
        with self.assertRaises(MaintenanceError): initialize(directory, 'person-a', COMPONENTS)
        self.assertFalse(directory.exists()); self.root.chmod(0o700)


if __name__ == '__main__': unittest.main()
