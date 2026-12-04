from dataclasses import asdict
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_admission import MediaAdmissionPolicy
from media_admission_config import parse_media_admission_config
from media_config import parse_media_config
from media_ledger import TransferError


class AdmissionConfigTests(unittest.TestCase):
    def fixture(self, account='person-a'):
        return dict(version=2, policy=asdict(MediaAdmissionPolicy(account, 'approved',
                    ('31600000001@s.whatsapp.net',), 1000, 2000, 1000, 2, 300, '🤖')),
                    quota=2000, reserve=64*1024*1024)

    def test_separate_version_and_account_binding(self):
        for account in ('person-a', 'person-b'):
            value = self.fixture(account)
            raw = json.dumps(value).encode()
            result = parse_media_admission_config(raw, account)
            self.assertEqual(result.policy.account, account)
            self.assertEqual(result.quota, 2000)
            with self.assertRaises(TransferError): parse_media_admission_config(raw, 'person-c')
            with self.assertRaises(TransferError): parse_media_config(raw, account)

    def test_ambiguous_missing_and_unsafe_config_rejected(self):
        for change in (lambda v:v.update(version=1), lambda v:v.update(version=True),
                       lambda v:v.update(extra=0), lambda v:v.update(quota=999),
                       lambda v:v.update(reserve=0), lambda v:v['policy'].pop('caption_prefix'),
                       lambda v:v['policy'].update(caption_prefix=None), lambda v:v['policy'].update(max_active_jobs=True),
                       lambda v:v['policy'].update(recipients=[]), lambda v:v['policy'].update(recipients=['invalid'])):
            value = self.fixture(); change(value)
            with self.assertRaises(TransferError): parse_media_admission_config(json.dumps(value).encode(), 'person-a')
        raw = json.dumps(self.fixture()).replace('"version": 2', '"version": 2, "version": 2')
        with self.assertRaises(TransferError): parse_media_admission_config(raw.encode(), 'person-a')
        with self.assertRaises(TransferError): parse_media_admission_config(b' '*16385, 'person-a')
        for encoding in ('utf-16', 'utf-8-sig'):
            with self.assertRaises(TransferError):
                parse_media_admission_config(json.dumps(self.fixture()).encode(encoding), 'person-a')


if __name__ == '__main__': unittest.main()
