from dataclasses import replace
import unittest
from unittest.mock import patch

import test_cloud_rollout_consent as fixtures
from cloud_resume_consent import ResumeApproval,ResumeConsent
from cloud_resume_intent import ResumeIntents
from cloud_rollout_journal import RolloutError


class ResumeIntentTests(unittest.TestCase):
    setUp=fixtures.ConsentTests.setUp
    open=fixtures.ConsentTests.open

    def prepare(self,verified=True):
        if verified:
            self.consent.record(self.approval,actor_id='admin')
            executor=fixtures.ConsentTests.executor(self)
            for _ in range(9):executor.advance()
            self.assertTrue(all(row['state']=='verified' for row in self.journal.status()['components']))
        approval=ResumeApproval('resume_a',self.journal.fingerprint,'person-a','a'*64,'b'*64,'cycle','c'*64,900,1500,True)
        consent=ResumeConsent(self.journal,clock=lambda:self.now[0])
        return approval,consent,ResumeIntents(self.journal,consent)

    def test_claim_requires_distinct_consent_and_complete_installation(self):
        approval,consent,intents=self.prepare(False)
        with self.assertRaises(RolloutError):intents.claim(approval)
        consent.record(approval,actor_id='admin')
        with self.assertRaises(RolloutError):intents.claim(approval)
        self.assertIsNone(intents.status(approval)['request_id'])

    def test_exact_retry_and_process_loss_never_grant_another_delivery(self):
        approval,consent,intents=self.prepare();consent.record(approval,actor_id='admin')
        first=intents.claim(approval);self.assertTrue(first['fresh_claim'])
        second=intents.claim(approval);self.assertFalse(second['fresh_claim'])
        self.assertEqual(first['request_id'],second['request_id'])
        self.journal.close();self.open()
        consent=ResumeConsent(self.journal,clock=lambda:self.now[0]);intents=ResumeIntents(self.journal,consent)
        self.assertEqual(intents.status(approval)['phase'],'unknown')
        self.assertFalse(intents.claim(approval)['fresh_claim'])
        changed=replace(approval,approval_id='new',runtime_id='d'*64)
        consent.record(changed,actor_id='admin')
        with self.assertRaises(RolloutError):intents.claim(changed)

    def test_bound_outcome_and_status_never_redispatch_or_regress(self):
        approval,consent,intents=self.prepare();consent.record(approval,actor_id='admin')
        claimed=intents.claim(approval)
        with self.assertRaises(RolloutError):intents.record_outcome(approval,'foreign','reserved')
        with self.assertRaises(RolloutError):intents.status(replace(approval,evidence_digest='f'*64))
        report=intents.record_outcome(approval,claimed['request_id'],'reserved')
        self.assertFalse(report['execution_started']);self.assertFalse(report['fresh_claim'])
        self.assertEqual(report,intents.record_outcome(approval,claimed['request_id'],'reserved'))
        with self.assertRaises(RolloutError):intents.record_outcome(approval,claimed['request_id'],'unknown')
        self.now[0]=1500
        self.assertFalse(intents.claim(approval)['fresh_claim'])

    def test_revocation_during_commit_retains_unknown_intent(self):
        approval,consent,intents=self.prepare();consent.record(approval,actor_id='admin')
        with patch.object(consent,'is_active',side_effect=[True,False]):
            with self.assertRaises(RolloutError):intents.claim(approval)
        self.assertEqual(intents.status(approval)['phase'],'unknown')
        self.assertFalse(intents.claim(approval)['fresh_claim'])
