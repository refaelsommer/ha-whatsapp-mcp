from dataclasses import replace
import unittest

import test_cloud_rollout_consent as fixtures
from cloud_resume_consent import ResumeApproval, ResumeConsent
from cloud_rollout_journal import RolloutError


class ResumeConsentTests(unittest.TestCase):
    setUp=fixtures.ConsentTests.setUp
    open=fixtures.ConsentTests.open

    def store(self):return ResumeConsent(self.journal,clock=lambda:self.now[0])

    def proposal(self,account='person-a'):
        return ResumeApproval('resume_'+account,self.journal.fingerprint,account,'a'*64,'b'*64,
            'held_cycle','c'*64,900,1500,True)

    def test_separate_consent_cannot_be_inherited_from_maintenance(self):
        self.consent.record(self.approval,actor_id='admin')
        store=self.store();proposal=self.proposal()
        self.assertFalse(store.is_active(proposal));self.assertFalse(store.is_active(self.approval))
        with self.assertRaises(RolloutError):store.record(self.approval,actor_id='admin')
        with self.assertRaises(RolloutError):self.consent.record(proposal,actor_id='admin')
        self.assertFalse(store.record(proposal,actor_id='admin')['execution_started'])
        self.assertTrue(store.is_active(proposal));self.assertFalse(self.consent.is_active(proposal))
        self.assertEqual(self.adapter.calls,[])

    def test_partial_revocation_and_out_of_window_records_deny_both_operations(self):
        for store, approval, table in (
                (self.consent, self.approval, 'maintenance_consents'),
                (self.store(), self.proposal(), 'resume_consents')):
            store.record(approval, actor_id='admin')
            for recorded, revoked_by in ((self.now[0], 'admin'), (approval.starts - 1, None)):
                with self.subTest(table=table, recorded=recorded, revoked_by=revoked_by):
                    with self.journal.db:
                        self.journal.db.execute(
                            f'UPDATE {table} SET recorded_at=?, revoked_by=? WHERE approval_id=?',
                            (recorded, revoked_by, approval.approval_id))
                    self.assertFalse(store.is_active(approval))
                    with self.assertRaises(RolloutError):
                        store.record(approval, actor_id='admin')

    def test_exact_account_runtime_cycle_evidence_and_window_survive_restart(self):
        for account in ('person-a','person-b','gateway'):
            store=self.store();proposal=self.proposal(account)
            self.assertEqual(store.record(proposal,actor_id='admin'),store.record(proposal,actor_id='admin'))
            for change in (dict(account='gateway' if account!='gateway' else 'person-a'),dict(runtime_id='d'*64),
                    dict(profile_digest='e'*64),dict(maintenance_id='other'),dict(evidence_digest='f'*64),dict(expires=1501)):
                changed=replace(proposal,**change)
                self.assertFalse(store.is_active(changed))
                with self.assertRaises(RolloutError):store.record(changed,actor_id='admin')
            with self.assertRaises(RolloutError):store.record(proposal,actor_id='other')
            self.journal.close();self.open();self.assertTrue(self.store().is_active(proposal))
        self.assertEqual(self.journal.db.execute('SELECT count(*) FROM resume_consents').fetchone()[0],3)

    def test_revocation_expiry_and_clock_regression_never_renew(self):
        store=self.store();proposal=self.proposal();store.record(proposal,actor_id='admin')
        self.now[0]=999
        self.assertFalse(store.is_active(proposal))
        with self.assertRaises(RolloutError):store.record(proposal,actor_id='admin')
        self.now[0]=1500
        self.assertFalse(store.is_active(proposal))
        with self.assertRaises(RolloutError):store.record(proposal,actor_id='admin')
        self.now[0]=1100;store.revoke(proposal.approval_id,actor_id='admin')
        self.journal.close();self.open();store=self.store()
        self.assertFalse(store.is_active(proposal))
        with self.assertRaises(RolloutError):store.record(proposal,actor_id='admin')

    def test_invalid_or_foreign_proposals_rejected(self):
        proposal=self.proposal()
        for change in (dict(account='person-c'),dict(runtime_id='bad'),dict(starts=True),dict(expires=5001),dict(enabled=1)):
            with self.assertRaises(ValueError):replace(proposal,**change)
        store=self.store()
        for change in (dict(plan_fingerprint='f'*64),dict(enabled=False)):
            with self.assertRaises(RolloutError):store.record(replace(proposal,**change),actor_id='admin')
        self.assertEqual(self.journal.db.execute('SELECT count(*) FROM resume_consents').fetchone()[0],0)

    def test_subsecond_regression_and_invalid_clocks_deny(self):
        store=self.store();proposal=self.proposal();self.now[0]=1000.5
        store.record(proposal,actor_id='admin')
        for now in (1000.4,float('nan'),float('inf'),True,-1):
            self.now[0]=now
            self.assertFalse(store.is_active(proposal))
            with self.assertRaises(RolloutError):store.record(proposal,actor_id='admin')
        self.journal.close();self.assertFalse(store.is_active(proposal))
