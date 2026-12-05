import copy
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal
from cloud_rollout_executor import MaintenanceApproval, RolloutExecutor

BUNDLES = json.loads(CATALOG.read_text())['bundles']


class FakeHA:
    """Stateful fixture: a timed-out mutation can still have changed the app."""
    def __init__(self, journal, now):
        self.journal, self.now = journal, now
        self.current = {role:copy.deepcopy(value['before']) for role,value in journal.expected.items()}
        self.calls, self.jobs = [], {}
        self.quiet, self.backup, self.lost_receipt, self.poll_failure = True, True, False, False
        self.job_state, self.foreign_job, self.observe_delay = 'succeeded', False, 0
        self.store_changed, self.config_changed = False, False

    def preflight(self, slug, recovery_reference):
        self.calls.append(('preflight',slug))
        return dict(observed_at=self.now[0],recovery_reference=recovery_reference,
                    recovery_verified=self.backup,jobs_quiescent=self.quiet)

    def observe(self, slug):
        role = next(role for role,binding in self.journal.spec['bindings'].items() if binding['slug']==slug)
        binding = self.journal.spec['bindings'][role]
        self.calls.append(('observe',slug))
        self.now[0] += self.observe_delay
        observation = dict(binding,artifact=copy.deepcopy(self.current[role]),healthy=True,
                           store_version='wrong' if self.store_changed else self.journal.expected[role]['after']['version'],available=True)
        if self.config_changed: observation['configuration_digest']='f'*64
        return dict(observed_at=self.now[0],observation=observation)

    def submit(self, slug, action):
        self.calls.append(('submit',slug,action))
        role = next(role for role,binding in self.journal.spec['bindings'].items() if binding['slug']==slug)
        job = 'operation_'+role
        self.jobs[job]=role
        self.current[role]=copy.deepcopy(self.journal.expected[role]['after'])
        if self.lost_receipt: raise TimeoutError('PRIVATE_BACKEND_BODY')
        return dict(job_id=job)

    def poll(self, job):
        self.calls.append(('poll',job))
        if self.poll_failure: raise TimeoutError('PRIVATE_BACKEND_BODY')
        return dict(job_id='foreign' if self.foreign_job else job,state=self.job_state)


class RolloutExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'rollout'
        self.snapshot = dict(target_bundle=BUNDLES[-1]['id'],components={role:dict(
            installed_version=BUNDLES[0]['components'][role]['version'],
            store_version=BUNDLES[-1]['components'][role]['version'],available=True) for role in COMPONENTS})
        self.bindings = {role:dict(slug='fixture_'+role.replace('-','_'),configuration_digest=str(i)*64) for i,role in enumerate(COMPONENTS)}
        self.journal = self.open()
        self.addCleanup(lambda:self.journal.close())
        self.now = [1000]
        self.approval = MaintenanceApproval('fixture_approval',self.journal.fingerprint,'fixture_recovery',900,1500,True)
        self.adapter = FakeHA(self.journal,self.now)
        self.executor = self.make()

    def open(self):
        return RolloutJournal(self.path,self.snapshot,self.bindings,'arm64')

    def make(self,approval=None):
        return RolloutExecutor(self.journal,approval or self.approval,self.adapter,clock=lambda:self.now[0])

    def submissions(self):
        return [v for v in self.adapter.calls if v[0]=='submit']

    def test_complete_three_components_one_step_at_a_time(self):
        for role in COMPONENTS:
            self.assertEqual(self.executor.advance()['result'],'operation_submitted')
            self.assertEqual(self.executor.advance()['result'],'operation_succeeded')
            self.assertEqual(self.executor.advance()['result'],'component_verified')
        result = self.executor.advance()
        self.assertEqual(result['result'],'installation_observations_complete')
        self.assertFalse(result['journal']['cloud_acceptance_verified'])
        self.assertEqual([v[1] for v in self.submissions()],[self.bindings[role]['slug'] for role in COMPONENTS])
        self.executor.advance()
        self.assertEqual(len(self.submissions()),3)

    def test_explicit_held_readiness_preserves_preflight_gate_and_is_not_cloud_acceptance(self):
        original=self.adapter.observe
        def held(slug):
            report=original(slug);observation=report['observation']
            observation.pop('healthy')
            observation.update(readiness_mode='maintenance_held',maintenance_ready=True)
            return report
        self.adapter.observe=held
        self.adapter.quiet=False
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertFalse(self.submissions())
        self.adapter.quiet=True
        for role in COMPONENTS:
            self.assertEqual(self.executor.advance()['result'],'operation_submitted')
            self.assertEqual(self.executor.advance()['result'],'operation_succeeded')
            self.assertEqual(self.executor.advance()['result'],'component_verified')
        result=self.executor.advance()
        self.assertEqual(result['result'],'installation_observations_complete')
        self.assertFalse(result['journal']['cloud_acceptance_verified'])
        self.assertFalse(result['journal']['execution_authorized'])
        self.assertEqual(len(self.submissions()),3)

    def test_lost_receipt_survives_restart_without_resend_or_secret_output(self):
        self.adapter.lost_receipt=True
        result = self.executor.advance()
        self.assertEqual(result['result'],'operation_outcome_unknown')
        self.assertNotIn('PRIVATE_BACKEND_BODY',json.dumps(result))
        self.journal.close();self.journal=self.open();self.executor=self.make()
        self.assertEqual(self.executor.advance()['result'],'operation_requires_review')
        self.assertEqual(len(self.submissions()),1)
        self.assertEqual(self.adapter.current['person-a'],self.journal.expected['person-a']['after'])

    def test_poll_timeout_and_foreign_receipt_preserve_known_job(self):
        self.executor.advance()
        self.adapter.poll_failure=True
        self.assertEqual(self.executor.advance()['result'],'operation_status_unavailable')
        self.adapter.poll_failure=False;self.adapter.foreign_job=True
        self.assertEqual(self.executor.advance()['result'],'operation_status_unavailable')
        self.journal.close();self.journal=self.open();self.executor=self.make()
        self.adapter.foreign_job=False
        self.assertEqual(self.executor.advance()['result'],'operation_succeeded')
        self.assertEqual(len(self.submissions()),1)
        self.assertEqual([v[1] for v in self.adapter.calls if v[0]=='poll'],['operation_person-a']*3)

    def test_inactive_wrong_or_disabled_approval_performs_no_adapter_calls(self):
        with self.assertRaises(ValueError): self.make(replace(self.approval,plan_fingerprint='f'*64))
        for approval in (replace(self.approval,enabled=False),replace(self.approval,starts=1100),replace(self.approval,expires=1000)):
            self.assertEqual(self.make(approval).advance()['result'],'maintenance_approval_inactive')
        self.assertFalse(self.adapter.calls)
        with self.assertRaises(ValueError): replace(self.approval,expires=4501)
        with self.assertRaises(ValueError): replace(self.approval,enabled=1)

    def test_expiry_during_observation_prevents_submission(self):
        self.adapter.observe_delay=501
        self.assertEqual(self.executor.advance()['result'],'maintenance_approval_inactive')
        self.assertFalse(self.submissions())
        self.assertEqual(self.journal.status()['components'][0]['state'],'pending')

    def test_slow_inspection_cannot_reuse_stale_quiescence_check(self):
        self.adapter.observe_delay=31
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertFalse(self.submissions())
        self.assertEqual(self.journal.status()['components'][0]['state'],'pending')

    def test_expiry_during_durable_claim_still_prevents_submission(self):
        original = self.journal.claim
        def slow_claim(role, observation):
            result = original(role,observation)
            self.now[0]=1500
            return result
        self.journal.claim=slow_claim
        self.assertEqual(self.executor.advance()['result'],'maintenance_approval_inactive')
        self.assertFalse(self.submissions())
        self.assertEqual(self.journal.status()['components'][0]['state'],'unknown')
        renewed=self.make(replace(self.approval,starts=1500,expires=1800))
        self.assertEqual(renewed.advance()['result'],'operation_requires_review')
        self.assertFalse(self.submissions())

    def test_unverified_preconditions_and_changed_store_prevent_submission(self):
        for attribute, value in (('quiet',False),('backup',False),('store_changed',True),('config_changed',True)):
            setattr(self.adapter,attribute,value)
            self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
            setattr(self.adapter,attribute,not value)
        self.assertFalse(self.submissions())
        self.assertEqual(self.journal.status()['components'][0]['state'],'pending')

    def test_failed_operation_never_advances_to_other_account(self):
        self.executor.advance()
        self.adapter.job_state='failed'
        self.assertEqual(self.executor.advance()['result'],'operation_failed')
        self.assertEqual(self.executor.advance()['result'],'operation_requires_review')
        self.assertEqual(len(self.submissions()),1)

    def test_completed_job_requires_configuration_preservation(self):
        self.executor.advance();self.executor.advance()
        self.adapter.config_changed=True
        self.assertEqual(self.executor.advance()['result'],'component_verification_unavailable')
        self.assertEqual(len(self.submissions()),1)
        self.adapter.config_changed=False
        self.assertEqual(self.executor.advance()['result'],'component_verified')

    def test_explicit_reconciliation_after_lost_receipt_never_resends(self):
        self.adapter.lost_receipt=True
        self.executor.advance()
        self.assertEqual(self.executor.advance()['result'],'operation_requires_review')
        result=self.executor.reconcile_current()
        self.assertEqual(result['result'],'target_observation_reconciled')
        self.assertEqual(result['journal']['components'][0]['state'],'verify')
        self.assertIsNone(result['journal']['components'][0]['job'])
        self.assertFalse(result['journal']['cloud_acceptance_verified'])
        evidence=result['journal']['reconciliations']
        self.assertEqual(len(evidence),1)
        self.assertEqual(evidence[0]['approval_id'],'fixture_approval')
        self.assertEqual(len(evidence[0]['evidence_digest']),64)
        self.assertEqual(self.executor.reconcile_current()['result'],'reconciliation_not_applicable')
        self.journal.close();self.journal=self.open();self.executor=self.make()
        self.assertEqual(self.journal.status()['reconciliations'],evidence)
        self.adapter.config_changed=True
        self.assertEqual(self.executor.advance()['result'],'component_verification_unavailable')
        self.assertEqual(len(self.submissions()),1)
        self.adapter.config_changed=False
        self.assertEqual(self.executor.advance()['result'],'component_verified')
        self.adapter.lost_receipt=False
        self.assertEqual(self.executor.advance()['result'],'operation_submitted')
        self.assertEqual([v[1] for v in self.submissions()],['fixture_person_a','fixture_person_b'])

    def test_reconciliation_rejects_baseline_and_configuration_drift(self):
        self.adapter.lost_receipt=True;self.executor.advance()
        target=copy.deepcopy(self.adapter.current['person-a'])
        self.adapter.current['person-a']=self.journal.expected['person-a']['before']
        self.assertEqual(self.executor.reconcile_current()['result'],'reconciliation_evidence_unavailable')
        self.adapter.current['person-a']=target;self.adapter.config_changed=True
        self.assertEqual(self.executor.reconcile_current()['result'],'reconciliation_evidence_unavailable')
        self.assertEqual(self.journal.status()['components'][0]['state'],'unknown')
        self.assertEqual(self.journal.status()['reconciliations'],[])
        self.assertEqual(len(self.submissions()),1)

    def test_reconciliation_requires_active_fresh_quiescence_and_backup(self):
        self.adapter.lost_receipt=True;self.executor.advance()
        for attr in ['quiet','backup']:
            setattr(self.adapter,attr,False)
            self.assertEqual(self.executor.reconcile_current()['result'],'maintenance_preconditions_unverified')
            setattr(self.adapter,attr,True)
        self.adapter.observe_delay=31
        self.assertEqual(self.executor.reconcile_current()['result'],'maintenance_preconditions_unverified')
        self.adapter.observe_delay=501
        self.assertEqual(self.executor.reconcile_current()['result'],'maintenance_approval_inactive')
        count=len(self.adapter.calls)
        self.assertEqual(self.executor.reconcile_current()['result'],'maintenance_approval_inactive')
        self.assertEqual(len(self.adapter.calls),count)
        self.assertEqual(self.journal.status()['components'][0]['state'],'unknown')
        self.assertEqual(len(self.submissions()),1)

    def test_reconciliation_never_bypasses_known_failure_or_pending_work(self):
        self.assertEqual(self.executor.reconcile_current()['result'],'reconciliation_not_applicable')
        self.assertFalse(self.adapter.calls)
        self.executor.advance();self.adapter.job_state='failed';self.executor.advance()
        count=len(self.adapter.calls)
        self.assertEqual(self.executor.reconcile_current()['result'],'reconciliation_not_applicable')
        self.assertEqual(len(self.adapter.calls),count)
        self.assertEqual(self.journal.status()['reconciliations'],[])

    def test_previous_component_image_drift_blocks_next_submission(self):
        for _ in range(3): self.executor.advance()
        target=copy.deepcopy(self.adapter.current['person-a'])
        self.adapter.current['person-a']=self.journal.expected['person-a']['before']
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertEqual(len(self.submissions()),1)
        self.assertEqual(self.journal.status()['components'][1]['state'],'pending')
        self.adapter.current['person-a']=target
        self.assertEqual(self.executor.advance()['result'],'operation_submitted')
        self.assertEqual(len(self.submissions()),2)

    def test_previous_component_config_and_health_drift_blocks_next_verification(self):
        for _ in range(5): self.executor.advance()
        original=self.adapter.observe
        for field, value in [('configuration_digest','f'*64),('healthy',False)]:
            def changed(slug):
                result=original(slug)
                if slug=='fixture_person_a': result['observation'][field]=value
                return result
            self.adapter.observe=changed
            self.assertEqual(self.executor.advance()['result'],'component_verification_unavailable')
            self.assertEqual(self.journal.status()['components'][1]['state'],'verify')
        self.adapter.observe=original
        self.assertEqual(self.executor.advance()['result'],'component_verified')
        self.assertEqual(len(self.submissions()),2)

    def test_previous_component_checks_cannot_age_preflight_before_submit(self):
        for _ in range(3): self.executor.advance()
        self.adapter.observe_delay=16  # A and B observations take 32 seconds.
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertEqual(len(self.submissions()),1)
        self.assertEqual(self.journal.status()['components'][1]['state'],'pending')

    def test_previous_component_drift_also_blocks_unknown_reconciliation(self):
        for _ in range(3): self.executor.advance()
        self.adapter.lost_receipt=True;self.executor.advance()
        self.adapter.current['person-a']=self.journal.expected['person-a']['before']
        self.assertEqual(self.executor.reconcile_current()['result'],'reconciliation_evidence_unavailable')
        self.assertEqual(self.journal.status()['components'][1]['state'],'unknown')
        self.assertEqual(self.journal.status()['reconciliations'],[])
        self.assertEqual(len(self.submissions()),2)

    def test_verification_chain_must_remain_fresh(self):
        for _ in range(5): self.executor.advance()
        self.adapter.observe_delay=16
        self.assertEqual(self.executor.advance()['result'],'component_verification_unavailable')
        self.assertEqual(self.journal.status()['components'][1]['state'],'verify')
        self.assertEqual(len(self.submissions()),2)


    def test_completed_operation_cannot_verify_without_recovery_and_quiescence(self):
        self.executor.advance();self.executor.advance()
        for attribute in ('quiet','backup'):
            setattr(self.adapter,attribute,False)
            before=len(self.adapter.calls)
            self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
            self.assertEqual(self.adapter.calls[before:],[('preflight','fixture_person_a')])
            self.assertEqual(self.journal.status()['components'][0]['state'],'verify')
            setattr(self.adapter,attribute,True)
        self.assertEqual(self.executor.advance()['result'],'component_verified')
        self.assertEqual(len(self.submissions()),1)

    def test_verify_existing_also_requires_maintenance_conditions(self):
        self.journal.close()
        self.path=Path(self.temp.name)/'already-target'
        for item in self.snapshot['components'].values():
            item['installed_version']=item['store_version']
        self.journal=self.open()
        self.approval=replace(self.approval,plan_fingerprint=self.journal.fingerprint)
        self.adapter=FakeHA(self.journal,self.now);self.executor=self.make()
        self.adapter.quiet=False
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertEqual(self.journal.status()['components'][0]['state'],'pending')
        self.adapter.quiet=True
        self.assertEqual(self.executor.advance()['result'],'component_verified')
        self.assertFalse(self.submissions())

    def test_completion_rechecks_all_artifacts_and_configuration(self):
        for _ in range(9): self.executor.advance()
        self.adapter.current['person-b']=self.journal.expected['person-b']['before']
        self.assertEqual(self.executor.advance()['result'],'component_verification_unavailable')
        self.adapter.current['person-b']=self.journal.expected['person-b']['after']
        self.adapter.config_changed=True
        self.assertEqual(self.executor.advance()['result'],'component_verification_unavailable')
        self.adapter.config_changed=False
        before=len(self.adapter.calls)
        self.assertEqual(self.executor.advance()['result'],'installation_observations_complete')
        self.assertEqual(self.adapter.calls[before:],[(action,self.bindings[role]['slug'])
            for role in COMPONENTS for action in ('preflight','observe')])
        self.assertEqual(len(self.submissions()),3)

    def test_completion_requires_current_maintenance_and_bounded_chain(self):
        for _ in range(9): self.executor.advance()
        for attribute in ('quiet','backup'):
            setattr(self.adapter,attribute,False)
            self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
            setattr(self.adapter,attribute,True)
        self.adapter.observe_delay=11
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.adapter.observe_delay=0
        self.assertEqual(self.executor.advance()['result'],'installation_observations_complete')
        self.now[0]=self.approval.expires
        before=len(self.adapter.calls)
        self.assertEqual(self.executor.advance()['result'],'maintenance_approval_inactive')
        self.assertEqual(len(self.adapter.calls),before)
        self.assertEqual(len(self.submissions()),3)

    def test_completion_expiring_during_observation_is_not_reported_successful(self):
        for _ in range(9): self.executor.advance()
        self.adapter.observe_delay=501
        self.assertEqual(self.executor.advance()['result'],'maintenance_approval_inactive')
        self.assertEqual(len(self.submissions()),3)
        self.assertFalse(self.journal.status()['cloud_acceptance_verified'])


    def test_verification_rechecks_preflight_age_after_observation(self):
        self.executor.advance();self.executor.advance()
        original=self.adapter.preflight
        def slow_preflight(slug, recovery_reference):
            result=original(slug,recovery_reference)
            self.now[0]+=28
            return result
        self.adapter.preflight=slow_preflight
        self.adapter.observe_delay=3
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertEqual(self.journal.status()['components'][0]['state'],'verify')
        self.assertEqual(len(self.submissions()),1)
