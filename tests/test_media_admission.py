from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_admission import MediaAdmissionPolicy
from media_ledger import TransferError


class MediaAdmissionTests(unittest.TestCase):
    def policy(self, account='person-a'):
        return MediaAdmissionPolicy(account, 'approved', ('31600000001@s.whatsapp.net',),
                                    1000, 5000, 10000, 2, 300, '🤖')

    def declaration(self):
        return dict(request_key='request', recipient='31600000001@s.whatsapp.net',
                    filename='fixture.pdf', mime_type='application/pdf', caption='🤖 fixture',
                    size=35, sha256='a'*64)

    def test_both_accounts_bind_identity_and_retry_deadline(self):
        grants = []
        for account in ('person-a', 'person-b'):
            policy = self.policy(account)
            first = policy.admit(self.declaration(), accepted_at=1100, now=1100)
            retry = policy.admit(self.declaration(), accepted_at=1100, now=1200)
            self.assertEqual(first, retry)
            self.assertEqual(first.account, account)
            self.assertEqual(first.expires, 1400)
            grants.append(first)
            with self.assertRaises(TransferError):
                policy.admit(self.declaration(), accepted_at=1100, now=1400)
        self.assertNotEqual(grants[0].approval, grants[1].approval)

    def test_exact_scope_and_no_caller_identity_or_path_overrides(self):
        for changes in ({'account':'person-b'}, {'accepted_at':1200}, {'path':'/private/file'},
                        {'source_url':'https://example.com/file'}, {'recipient':'31600000002@s.whatsapp.net'},
                        {'size':10001}, {'size':True}, {'caption':'wrong prefix'},
                        {'filename':'../file'}, {'sha256':'invalid'}):
            with self.subTest(changes=changes), self.assertRaises(TransferError):
                self.policy().admit(dict(self.declaration(), **changes), accepted_at=1100, now=1100)

    def test_policy_changes_bind_new_fingerprint_and_cap_at_policy_expiry(self):
        policy = self.policy()
        original = policy.admit(self.declaration(), accepted_at=1100, now=1100)
        changed = replace(policy, max_file_bytes=20000).admit(self.declaration(), accepted_at=1100, now=1100)
        self.assertNotEqual(original.approval, changed.approval)
        final = policy.admit(self.declaration(), accepted_at=4900, now=4900)
        self.assertEqual(final.expires, 5000)

    def test_invalid_or_mutable_policy_and_clock_inputs_rejected(self):
        for changes in ({'recipients':[]}, {'recipients':('bad',)}, {'max_active_jobs':True},
                        {'job_seconds':3601}, {'expires':1000}):
            with self.assertRaises(TransferError): replace(self.policy(), **changes)
        for accepted, now in ((999,1100), (1200,1100), (1100,5000), (True,1100)):
            with self.assertRaises(TransferError): self.policy().admit(self.declaration(), accepted_at=accepted, now=now)
