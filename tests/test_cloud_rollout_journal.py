import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal, RolloutError

BUNDLES = json.loads(CATALOG.read_text())['bundles']


class RolloutJournalTests(unittest.TestCase):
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
