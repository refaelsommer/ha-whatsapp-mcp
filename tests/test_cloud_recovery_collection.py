from recovery_directory_fixture import directories as fixture_directories
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import ROLES
from cloud_account_recovery import AccountRecoverySource
from cloud_recovery_inventory import recovery_inventory
from cloud_recovery_jobs import RecoveryJobs
from cloud_recovery_rpc import RecoveryRPC
from cloud_recovery_transport import RecoveryClient
from cloud_recovery_collection import RecoveryCollection, RecoveryCollectionError
from cloud_protected_inventory import FEATURES


class RecoveryCollectionTests(unittest.TestCase):
    def setUp(self):
        self.clients = {}; self.owners = {}; self.calls = []
        for role in ROLES:
            features = {} if role == 'gateway' else dict.fromkeys(FEATURES, False)
            profile = recovery_inventory(role, features, 'a'*64)['profile_digest']
            source = AccountRecoverySource('/private', role, features, 'a'*64, profile, b'k'*32, 's'*32)
            owner = RecoveryJobs(source); self.addCleanup(owner.close); self.owners[role] = owner
            rpc = RecoveryRPC(owner, 'r'*32, other_tokens=[])
            self.clients[role] = RecoveryClient(role, features, 'a'*64, profile, 'r'*32, rpc.call)
        self.cycles = dict.fromkeys(ROLES, 'c'*64)
        self.collector = RecoveryCollection(self.clients, lambda: dict(self.cycles))
        def fixture(source, **kwargs):
            self.calls.append(source._account)
            return dict(account=source._account, profile_digest=source._catalog['profile_digest'],
            inventory_digest=source._catalog['inventory_digest'],required_directories=fixture_directories(source._catalog),
                maintenance_cycle_digest='c'*64, observed_at=int(time.time()),
                required_files={'data/'+p: ({'absent': True} if v['optional'] else dict(size=100, sha256='e'*64))
                                for p,v in source._catalog['inventory'].items()},
                stable_across_reads=True, regular_file_coverage_verified=True, inventory_complete=False, recovery_verified=False, execution_authorized=False)
        self.patcher = patch.object(AccountRecoverySource, '__call__', fixture)
        self.patcher.start(); self.addCleanup(self.patcher.stop)

    def assert_released(self):
        for owner in self.owners.values():
            for record in owner._jobs.values():
                self.assertEqual(record['state'], 'released'); self.assertIsNone(record['result'])

    def test_fresh_before_after_collection_and_sqlite_binding(self):
        first = self.collector(); second = self.collector()
        self.assertEqual(first, second)
        self.assertEqual(len(self.calls), 6)
        for role in ('person-a', 'person-b'):
            self.assertIs(first[role]['data/store/whatsapp.db']['sqlite'], True)
            self.assertEqual(first[role]['data/store/whatsapp.db']['uid'],65532)
            self.assertEqual(first[role]['data/store/whatsapp.db']['gid'],65532)
            self.assertEqual(first[role]['data/options.json']['uid'],0)
            self.assertEqual(first[role]['data/options.json']['gid'],0)
        self.assert_released()
        self.assertTrue(all(len(owner._jobs) == 2 for owner in self.owners.values()))

    def test_reviewed_device_bindings_are_frozen_and_attached_after_source_collection(self):
        identities={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
        collector=RecoveryCollection(self.clients,lambda:dict(self.cycles),expected_device_jids=identities)
        identities['person-a']='changed-after-review'
        result=collector()
        self.assertEqual(result['person-a']['data/store/whatsapp.db']['device_jid'],'31600000001:7@s.whatsapp.net')
        self.assertEqual(result['person-b']['data/store/whatsapp.db']['device_jid'],identities['person-b'])
        self.assertFalse(any('device_jid' in item for item in result['gateway'].values()))
        self.assert_released()

    def test_ambiguous_or_invalid_device_roster_is_rejected_before_any_job(self):
        for identities in ({},{'person-a':'one'},dict.fromkeys(('person-a','person-b'),'same'),
                           {'person-a':'one','person-b':'two','gateway':'third'},
                           {'person-a':'one','person-b':'bad\nvalue'}):
            with self.subTest(identities=identities),self.assertRaises(RecoveryCollectionError):
                RecoveryCollection(self.clients,lambda:dict(self.cycles),expected_device_jids=identities)
        self.assertFalse(self.calls)
        self.assertTrue(all(not owner._jobs for owner in self.owners.values()))

    def test_cycle_drift_discards_results_and_releases(self):
        count = []
        def cycles():
            count.append(True)
            return dict.fromkeys(ROLES, ('c' if len(count) == 1 else 'd')*64)
        self.collector._cycles = cycles
        with self.assertRaises(RecoveryCollectionError): self.collector()
        self.assert_released()

    def test_cancel_before_begin_and_mid_poll_cleanup(self):
        stop = threading.Event(); stop.set()
        with self.assertRaises(RecoveryCollectionError): self.collector(stop=stop)
        self.assertFalse(self.calls)
        stop.clear()
        original = self.clients['person-a'].status
        def status(job): stop.set(); return original(job)
        with patch.object(self.clients['person-a'], 'status', status):
            with self.assertRaises(RecoveryCollectionError): self.collector(stop=stop)
        self.assert_released()

    def test_release_failure_still_releases_other_accounts(self):
        with patch.object(self.clients['person-a'], 'release', side_effect=ValueError()):
            with self.assertRaises(RecoveryCollectionError): self.collector()
        for role in ('person-b', 'gateway'):
            self.assertTrue(all(v['state'] == 'released' for v in self.owners[role]._jobs.values()))

    def test_partial_begin_failure_releases_known_jobs(self):
        with patch.object(self.clients['person-b'], 'begin', side_effect=ValueError()):
            with self.assertRaises(RecoveryCollectionError): self.collector()
        self.assert_released()
        self.assertFalse(self.owners['gateway']._jobs)

    def test_old_result_or_present_wal_rejected_with_cleanup(self):
        client = self.clients['person-a']; original = client.result
        for mode in ('old', 'wal'):
            def result(job, cycle):
                value = original(job, cycle)
                if mode == 'old': value['manifest']['observed_at'] = int(time.time())-10
                else: value['manifest']['required_files']['data/store/whatsapp.db-wal'] = dict(size=100, sha256='f'*64)
                return value
            with patch.object(client, 'result', result):
                with self.assertRaises(RecoveryCollectionError): self.collector()
            self.assert_released()

    def test_concurrent_collection_rejected(self):
        self.collector._lock.acquire()
        try:
            with self.assertRaises(RecoveryCollectionError): self.collector()
        finally: self.collector._lock.release()
        self.assertFalse(self.calls)


if __name__ == '__main__': unittest.main()
