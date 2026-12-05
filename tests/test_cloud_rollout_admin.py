import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG,COMPONENTS
from cloud_rollout_admin import RolloutAdminController,AdminRolloutError
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal
from test_cloud_rollout_executor import FakeHA


class AdminControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        bundles=json.loads(CATALOG.read_text())['bundles']
        self.snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
            installed_version=bundles[0]['components'][r]['version'],store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
        self.bindings={r:dict(slug='PRIVATE_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.now=[1000];self.open();self.addCleanup(lambda:self.journal.close())
        self.request=dict(plan_fingerprint=self.journal.fingerprint,approval_id='fixture_approval')

    def open(self):
        self.journal=RolloutJournal(Path(self.temp.name)/'journal',self.snapshot,self.bindings,'arm64')
        self.approval=MaintenanceApproval('fixture_approval',self.journal.fingerprint,'PRIVATE_recovery',900,1500,True)
        self.consent=RolloutConsent(self.journal,clock=lambda:self.now[0])
        self.adapter=FakeHA(self.journal,self.now)
        self.controller=RolloutAdminController(self.journal,self.approval,self.adapter,self.consent,clock=lambda:self.now[0])

    def call(self,action,request=None):
        return self.controller.dispatch(action,request or self.request,actor_id='server_admin')

    def test_review_does_not_approve_or_call_backend_and_hides_private_state(self):
        report=self.controller.review(actor_id='server_admin')
        self.assertFalse(report['consent_active']);self.assertTrue(report['fresh_execution_checks_required'])
        self.assertEqual(len(report['changes']),3)
        self.assertEqual(self.adapter.calls,[])
        self.assertNotIn('PRIVATE',json.dumps(report));self.assertNotIn('server_admin',json.dumps(report))
        self.assertEqual(self.call('advance')['result'],'maintenance_approval_inactive')
        self.assertEqual(self.adapter.calls,[])

    def test_inspection_is_fresh_redacted_and_cannot_change_consent(self):
        report=dict(result='rollout_review_collected',observed_at=1000,execution_authorized=False,
            private='PRIVATE',components={role:dict(inventory=dict(installed_version='1.0',store_version='2.0',available=True,auto_update=False,
                private='PRIVATE'),configuration_digest=binding['configuration_digest'],private='PRIVATE')
                for role,binding in self.bindings.items()})
        report['components']['person-a']['inventory']['auto_update']=True
        self.controller._inspection=lambda:report
        before=self.controller.status(actor_id='server_admin')
        result=self.controller.inspect(actor_id='server_admin')
        self.assertEqual(result['result'],'installation_inspection');self.assertEqual(len(result['components']),3)
        self.assertEqual(result['plan_fingerprint'],self.journal.fingerprint)
        self.assertEqual([r['component'] for r in result['components']],list(COMPONENTS))
        self.assertNotIn('PRIVATE',json.dumps(result));self.assertNotIn('configuration_digest',json.dumps(result))
        self.assertTrue(all(r['configuration_matches_review'] for r in result['components']))
        self.assertTrue(result['components'][0]['auto_update'])
        self.assertFalse(result['components'][1]['auto_update'])
        self.assertFalse(result['execution_authorized'])
        self.assertEqual(before,self.controller.status(actor_id='server_admin'));self.assertEqual(self.adapter.calls,[])
        for key,value in (('observed_at',999),('execution_authorized',True),('components',{})):
            old=report[key];report[key]=value
            with self.assertRaises(AdminRolloutError):self.controller.inspect(actor_id='server_admin')
            report[key]=old
        self.controller._inspection=None
        with self.assertRaises(AdminRolloutError):self.controller.inspect(actor_id='server_admin')

    def test_browser_cannot_supply_scope_identity_or_evidence(self):
        for key,value in [('actor_id','forged'),('enabled',True),('expires',999999),('healthy',True),('recovery_reference','forged')]:
            with self.subTest(key=key),self.assertRaises(AdminRolloutError):self.call('approve',dict(self.request,**{key:value}))
        for key in self.request:
            with self.assertRaises(AdminRolloutError):self.call('approve',dict(self.request,**{key:'foreign'}))
        self.assertFalse(self.consent.is_active(self.approval));self.assertEqual(self.adapter.calls,[])

    def test_approval_restart_and_advancement_use_persisted_consent(self):
        self.assertEqual(self.call('approve')['result'],'consent_recorded')
        self.assertEqual(self.adapter.calls,[])
        self.journal.close();self.open()
        self.assertTrue(self.controller.status(actor_id='server_admin')['consent_active'])
        result=self.call('advance')
        self.assertEqual(result['result'],'operation_submitted')
        self.assertNotIn('PRIVATE',json.dumps(result));self.assertNotIn('operation_person',json.dumps(result))
        self.assertEqual(self.call('advance')['result'],'operation_succeeded')
        self.assertEqual(len([c for c in self.adapter.calls if c[0]=='submit']),1)

    def test_revocation_prevents_dispatch_and_scope_cannot_be_reapproved(self):
        self.call('approve');self.call('revoke')
        self.assertEqual(self.call('advance')['result'],'maintenance_approval_inactive')
        with self.assertRaises(AdminRolloutError):self.call('approve')
        self.assertEqual(self.adapter.calls,[])

    def test_storage_error_cannot_fall_back_to_memory_approval(self):
        self.call('approve');self.journal.close()
        with self.assertRaises(AdminRolloutError):self.call('advance')
        self.assertEqual(self.adapter.calls,[])

    def test_lost_receipt_retry_reports_unknown_without_second_submission(self):
        self.call('approve');self.adapter.lost_receipt=True
        self.assertEqual(self.call('advance')['result'],'operation_outcome_unknown')
        self.assertEqual(self.call('advance')['result'],'operation_requires_review')
        self.assertEqual(len([c for c in self.adapter.calls if c[0]=='submit']),1)
        self.journal.close();self.open()
        self.assertEqual(self.call('advance')['result'],'operation_requires_review')
        self.assertEqual(self.adapter.calls,[])
