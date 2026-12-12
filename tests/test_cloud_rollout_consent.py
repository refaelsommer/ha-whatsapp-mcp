from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal, RolloutError
from cloud_rollout_executor import MaintenanceApproval, RolloutExecutor
from cloud_rollout_consent import RolloutConsent
from test_cloud_rollout_executor import FakeHA


class ConsentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        bundles=json.loads(CATALOG.read_text())['bundles']
        self.snapshot=dict(target_bundle=bundles[-1]['id'],components={role:dict(
            installed_version=bundles[0]['components'][role]['version'],
            store_version=bundles[-1]['components'][role]['version'],available=True) for role in COMPONENTS})
        self.bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.now=[1000];self.open();self.addCleanup(lambda:self.journal.close())
        self.approval=MaintenanceApproval('fixture_consent',self.journal.fingerprint,'fixture_recovery',900,1500,True)

    def open(self):
        self.journal=RolloutJournal(Path(self.temp.name)/'journal',self.snapshot,self.bindings,'arm64')
        self.consent=RolloutConsent(self.journal,clock=lambda:self.now[0])
        self.adapter=FakeHA(self.journal,self.now)

    def executor(self):
        return RolloutExecutor(self.journal,self.approval,self.adapter,clock=lambda:self.now[0],consent=self.consent)

    def record(self):return self.consent.record(self.approval,actor_id='authenticated_admin')

    def test_absent_consent_denies_before_any_adapter_call(self):
        self.assertEqual(self.executor().advance()['result'],'maintenance_approval_inactive')
        self.assertEqual(self.adapter.calls,[])
        self.assertFalse(self.record()['execution_started'])
        self.assertEqual(self.executor().advance()['result'],'operation_submitted')

    def test_exact_retry_and_restart_preserve_record(self):
        self.assertEqual(self.record(),self.record())
        self.journal.close();self.open()
        self.assertTrue(self.consent.is_active(self.approval))
        self.assertEqual(self.record(),dict(approval_id='fixture_consent',recorded=True,execution_started=False))
        self.assertEqual(self.journal.db.execute('SELECT count(*) FROM maintenance_consents').fetchone()[0],1)

    def test_revocation_persists_and_cannot_be_reactivated(self):
        self.record();first=self.consent.revoke(self.approval.approval_id,actor_id='authenticated_admin')
        self.assertEqual(first,self.consent.revoke(self.approval.approval_id,actor_id='authenticated_admin'))
        self.journal.close();self.open()
        self.assertFalse(self.consent.is_active(self.approval))
        with self.assertRaises(RolloutError):self.record()
        self.assertEqual(self.executor().advance()['result'],'maintenance_approval_inactive')
        self.assertEqual(self.adapter.calls,[])

    def test_retry_before_recorded_time_does_not_report_consent(self):
        self.record()
        self.now[0] -= 1
        with self.assertRaises(RolloutError):
            self.record()
        self.assertFalse(self.consent.is_active(self.approval))
        recorded, = self.journal.db.execute('SELECT recorded_at FROM maintenance_consents').fetchone()
        self.assertEqual(recorded, 1000)

    def test_changed_actor_scope_and_expiry_do_not_reuse_record(self):
        self.record()
        with self.assertRaises(RolloutError):self.consent.record(self.approval,actor_id='other_admin')
        changed=replace(self.approval,recovery_reference='other_recovery')
        self.assertFalse(self.consent.is_active(changed))
        with self.assertRaises(RolloutError):self.consent.record(changed,actor_id='authenticated_admin')
        self.now[0]=1500
        self.assertFalse(self.consent.is_active(self.approval))
        with self.assertRaises(RolloutError):self.record()

    def test_revocation_after_claim_prevents_dispatch_and_preserves_uncertainty(self):
        self.record();claim=self.journal.claim
        def revoke_after_claim(role,observation):
            result=claim(role,observation)
            self.consent.revoke(self.approval.approval_id,actor_id='authenticated_admin')
            return result
        self.journal.claim=revoke_after_claim
        self.assertEqual(self.executor().advance()['result'],'maintenance_approval_inactive')
        self.assertFalse(any(c[0]=='submit' for c in self.adapter.calls))
        self.assertEqual(self.journal.status()['components'][0]['state'],'unknown')

    def test_bad_clock_and_closed_storage_fail_closed(self):
        self.record();self.now[0]=999
        self.assertFalse(self.consent.is_active(self.approval))
        self.now[0]=float('nan')
        self.assertFalse(self.consent.is_active(self.approval))
        self.journal.close()
        self.assertFalse(self.consent.is_active(self.approval))
