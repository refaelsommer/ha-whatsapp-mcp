from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_controller import MediaGrant
from media_config import load_media_config, parse_media_config
from media_ledger import TransferError


class MediaConfigTests(unittest.TestCase):
    def fixture(self,account='person-a'):
        grant=MediaGrant(account,'fixture','31600000001@s.whatsapp.net','fixture.pdf','application/pdf',
                         '🤖 שלום',7,hashlib.sha256(b'fixture').hexdigest(),1000,1300)
        return dict(version=1,grant=asdict(grant),quota=1000,reserve=64*1024*1024)

    def test_both_accounts_and_exact_fingerprint(self):
        for account in ('person-a','person-b'):
            config=self.fixture(account)
            parsed=parse_media_config(json.dumps(config).encode(),account)
            self.assertEqual(parsed.grant.fingerprint(),MediaGrant(**config['grant']).fingerprint())
            with self.assertRaises(TransferError):parse_media_config(json.dumps(config).encode(),'other')

    def test_private_file_symlink_mode_and_duplicate_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);root.chmod(0o700);path=root/'media.json'
            path.write_text(json.dumps(self.fixture()));path.chmod(0o600)
            self.assertEqual(load_media_config(root,'person-a').grant.size,7)
            path.chmod(0o644)
            with self.assertRaises(TransferError):load_media_config(root,'person-a')
            path.rename(root/'actual');path.symlink_to(root/'actual')
            with self.assertRaises(TransferError):load_media_config(root,'person-a')
        raw=json.dumps(self.fixture()).replace('"version": 1','"version": 1, "version": 1')
        with self.assertRaises(TransferError):parse_media_config(raw.encode(),'person-a')

    def test_missing_null_unknown_and_unsafe_capacity(self):
        for mutate in (lambda c:c.update(extra=True),lambda c:c.update(version=True),
                       lambda c:c.update(quota=1),lambda c:c.update(reserve=0),
                       lambda c:c['grant'].update(caption=None),lambda c:c['grant'].pop('caption')):
            config=self.fixture();mutate(config)
            with self.assertRaises(TransferError):parse_media_config(json.dumps(config).encode(),'person-a')
