import json
import os
from pathlib import Path
import sys
import subprocess
import sqlite3
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal, RolloutError

BUNDLES = json.loads(CATALOG.read_text())['bundles']


class RolloutJournalTests(unittest.TestCase):
    def test_explicit_maintenance_readiness_does_not_claim_live_health(self):
        role=COMPONENTS[0]
        base=dict(self.bindings[role],artifact=self.journal.expected[role]['after'],
            store_version=self.journal.expected[role]['after']['version'],available=True)
        held=dict(base,readiness_mode='maintenance_held',maintenance_ready=True)
        self.journal._observation(role,held,after=True)
        self.assertNotIn('healthy',held)
        for changed in (dict(held,maintenance_ready=False),dict(held,maintenance_ready=1),
                        dict(held,readiness_mode='live'),dict(held,healthy=True),
                        dict(base,maintenance_ready=True),dict(base,healthy=False)):
            with self.assertRaises(RolloutError):self.journal._observation(role,changed,after=True)
        for key,value in (('configuration_digest','f'*64),('slug','foreign'),('artifact',{})):
            with self.assertRaises(RolloutError):self.journal._observation(role,dict(held,**{key:value}),after=True)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'journal'
        self.snapshot = dict(target_bundle=BUNDLES[-1]['id'], components={
            role:dict(installed_version=BUNDLES[0]['components'][role]['version'],
                      store_version=BUNDLES[-1]['components'][role]['version'], available=True)
            for role in COMPONENTS})
        self.bindings = {role:dict(slug='fixture_'+role.replace('-', '_'), configuration_digest=str(i)*64)
                         for i, role in enumerate(COMPONENTS)}
        self.journal = self.open()
        self.addCleanup(lambda: self.journal.close())

    def open(self):
        return RolloutJournal(self.path, self.snapshot, self.bindings, 'arm64')

    def test_incomplete_or_inconsistent_saved_steps_cannot_reinitialize(self):
        self.journal.close()
        path=self.path/'rollout.sqlite3';original=path.read_bytes()
        mutations=("DELETE FROM steps", "DELETE FROM steps WHERE role='person-b'", 'DROP TABLE steps',
                   'DROP TABLE binding','DELETE FROM binding; DELETE FROM steps',
                   "UPDATE steps SET state='unexpected' WHERE role='person-a'",
                   "UPDATE steps SET state='waiting' WHERE role='person-a'",
                   "UPDATE steps SET job='unexpected' WHERE role='person-a'")
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                path.write_bytes(original)
                db=sqlite3.connect(path)
                try:db.executescript(mutation);db.commit()
                finally:db.close()
                changed=path.read_bytes()
                with self.assertRaises(RolloutError):self.open()
                self.assertEqual(path.read_bytes(),changed)
        path.write_bytes(original)
        opened=self.open();opened.close()  # Failure did not retain the owner lock.

    def test_truncated_existing_journal_is_not_initialized_as_new(self):
        self.journal.close();path=self.path/'rollout.sqlite3'
        path.write_bytes(b'')
        with self.assertRaises(RolloutError):self.open()
        self.assertEqual(path.read_bytes(),b'')

    def test_existing_owner_record_does_not_recreate_missing_database(self):
        self.journal.close();path=self.path/'rollout.sqlite3';path.unlink()
        with self.assertRaises(RolloutError):self.open()
        self.assertFalse(path.exists())

    def test_existing_storage_must_be_private_without_chmod(self):
        self.journal.close()
        for path,mode in ((self.path,0o755),(self.path/'owner.lock',0o644),(self.path/'rollout.sqlite3',0o644)):
            original=path.stat().st_mode & 0o777
            path.chmod(mode)
            with self.subTest(path=path.name),self.assertRaises(RolloutError):
                opened=self.open();opened.close()
            self.assertEqual(path.stat().st_mode & 0o777,mode)
            path.chmod(original)

    def test_hardlinked_journal_files_are_rejected_unchanged(self):
        self.journal.close()
        for name in ('owner.lock','rollout.sqlite3','rollout.sqlite3-journal'):
            path=self.path/name
            existed=path.exists()
            if not existed:path.write_bytes(b'synthetic sidecar');path.chmod(0o600)
            alias=Path(self.temp.name)/'external'
            os.link(path,alias);before=alias.read_bytes()
            with self.subTest(name=name),self.assertRaises(RolloutError):
                opened=self.open();opened.close()
            self.assertEqual(alias.read_bytes(),before)
            alias.unlink()
            if not existed:path.unlink()

    def test_sqlite_recovery_sidecar_links_and_nonregular_files_rejected(self):
        self.journal.close()
        target=Path(self.temp.name)/'external';target.write_bytes(b'keep')
        for name in ('rollout.sqlite3-journal','rollout.sqlite3-wal','rollout.sqlite3-shm'):
            path=self.path/name;path.symlink_to(target)
            with self.subTest(name=name),self.assertRaises(RolloutError):
                opened=self.open();opened.close()
            self.assertTrue(path.is_symlink());self.assertEqual(target.read_bytes(),b'keep');path.unlink()
        fifo=self.path/'rollout.sqlite3-journal';os.mkfifo(fifo,0o600)
        with self.assertRaises(RolloutError):self.open()
        fifo.unlink()

    def observe(self, role, after=False):
        bundle = BUNDLES[-1] if after else BUNDLES[0]
        artifact = bundle['components'][role]
        return dict(self.bindings[role], artifact=dict(version=artifact['version'], revision=artifact['revision'],
                    manifest_digest=artifact['platforms']['arm64']), healthy=True,
                    store_version=BUNDLES[-1]['components'][role]['version'], available=True)

    def finish(self, role):
        self.journal.claim(role, self.observe(role))
        self.journal.record_job(role, 'job_'+role)
        self.journal.record_result(role, 'job_'+role, 'succeeded')
        self.journal.verify(role, self.observe(role, True))

    def test_ordered_operations_and_observation_completion_are_not_cloud_acceptance(self):
        for role in COMPONENTS:
            self.finish(role)
            self.journal.record_job(role, 'job_'+role)
            self.journal.record_result(role, 'job_'+role, 'succeeded')
            with self.assertRaises(RolloutError): self.journal.claim(role, self.observe(role))
        status = self.journal.status()
        self.assertTrue(status['installation_observations_complete'])
        self.assertFalse(status['execution_authorized'])
        self.assertFalse(status['cloud_acceptance_verified'])
        self.assertNotIn('configuration_digest', json.dumps(status))

    def test_crash_after_submission_never_allows_resubmission(self):
        submitted = []
        self.journal.claim('person-a', self.observe('person-a'))
        submitted.append('person-a')  # Simulated Supervisor call; receipt is lost.
        self.journal.close()
        self.journal = self.open()
        self.assertEqual(self.journal.status()['components'][0]['state'], 'unknown')
        with self.assertRaises(RolloutError): self.journal.claim('person-a', self.observe('person-a'))
        with self.assertRaises(RolloutError): self.journal.claim('person-b', self.observe('person-b'))
        with self.assertRaises(RolloutError): self.journal.verify('person-a', self.observe('person-a', True))
        self.assertEqual(submitted, ['person-a'])

    def test_known_job_survives_restart_and_only_exact_receipt_completes_it(self):
        self.journal.claim('person-a', self.observe('person-a'))
        self.journal.record_job('person-a', 'operation_a')
        self.journal.close(); self.journal = self.open()
        self.assertEqual(self.journal.status()['components'][0]['job'], 'operation_a')
        with self.assertRaises(RolloutError): self.journal.record_result('person-a', 'operation_b', 'succeeded')
        self.journal.record_result('person-a', 'operation_a', 'running')
        self.journal.record_result('person-a', 'operation_a', 'succeeded')
        for change in ({'healthy':False}, {'slug':'wrong'}, {'configuration_digest':'f'*64},
                       {'artifact':self.observe('person-b', True)['artifact']}):
            with self.assertRaises(RolloutError): self.journal.verify('person-a', dict(self.observe('person-a', True), **change))
        self.journal.verify('person-a', self.observe('person-a', True))
        self.journal.claim('person-b', self.observe('person-b'))
        with self.assertRaises(RolloutError): self.journal.record_job('person-b', 'operation_a')

    def test_abrupt_process_exit_retains_claim_and_releases_owner_lock(self):
        self.journal.close()
        script = '''import json,os,sys
sys.path.insert(0,sys.argv[1])
from cloud_rollout_journal import RolloutJournal
value=json.load(sys.stdin)
journal=RolloutJournal(sys.argv[2],value['snapshot'],value['bindings'],'arm64')
journal.claim('person-a',value['observation'])
os._exit(23)
'''
        result = subprocess.run([sys.executable, '-c', script,
            str(Path(__file__).parents[1]/'scripts'), str(self.path)],
            input=json.dumps(dict(snapshot=self.snapshot,bindings=self.bindings,
                                  observation=self.observe('person-a'))),
            text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,23,result.stderr)
        self.journal = self.open()
        self.assertEqual(self.journal.status()['components'][0]['state'],'unknown')
        with self.assertRaises(RolloutError): self.journal.claim('person-a',self.observe('person-a'))

    def test_changed_store_or_baseline_and_out_of_order_calls_do_not_claim(self):
        with self.assertRaises(RolloutError): self.journal.claim('person-b', self.observe('person-b'))
        for change in ({'store_version':'other'}, {'available':False}, {'artifact':None}, {'slug':'wrong'},
                       {'configuration_digest':'f'*64}, {'healthy':'true'}):
            with self.assertRaises(RolloutError): self.journal.claim('person-a', dict(self.observe('person-a'), **change))
            self.assertEqual(self.journal.status()['components'][0]['state'], 'pending')
        self.journal.claim('person-a', self.observe('person-a'))
        self.journal.record_job('person-a', 'job_a')
        self.journal.record_result('person-a', 'job_a', 'failed')
        self.journal.record_result('person-a', 'job_a', 'failed')
        with self.assertRaises(RolloutError): self.journal.claim('person-a', self.observe('person-a'))
        with self.assertRaises(RolloutError): self.journal.record_result('person-a', 'job_a', 'succeeded')
        with self.assertRaises(RolloutError): self.journal.claim('person-b', self.observe('person-b'))

    def test_existing_component_is_verified_without_an_operation(self):
        self.journal.close()
        self.path = Path(self.temp.name) / 'already'
        self.snapshot['components']['person-a']['installed_version'] = BUNDLES[-1]['components']['person-a']['version']
        self.journal = self.open()
        with self.assertRaises(RolloutError): self.journal.claim('person-a', self.observe('person-a', True))
        self.journal.verify('person-a', self.observe('person-a', True))
        self.assertIsNone(self.journal.status()['components'][0]['job'])
        self.journal.claim('person-b', self.observe('person-b'))

    def test_lock_and_immutable_plan_binding(self):
        with self.assertRaises(RolloutError): self.open()
        self.journal.close()
        self.bindings['person-a']['configuration_digest'] = 'f'*64
        with self.assertRaises(RolloutError): self.open()
        self.bindings['person-a']['configuration_digest'] = '0'*64
        self.journal = self.open()
        self.journal.claim('person-a', self.observe('person-a'))
        self.journal.record_unknown('person-a')
        self.journal.record_unknown('person-a')
        with self.assertRaises(RolloutError): self.journal.record_job('person-a', 'late_unverified_receipt')
        self.assertEqual(self.journal.status()['components'][0]['state'], 'unknown')

    def test_fresh_install_has_no_baseline_artifact(self):
        self.journal.close()
        self.path = Path(self.temp.name) / 'fresh'
        self.snapshot['components']['person-a']['installed_version'] = None
        self.journal = self.open()
        observation = self.observe('person-a')
        observation['artifact'] = None
        self.assertEqual(self.journal.claim('person-a', observation)['action'], 'install')
