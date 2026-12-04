from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_controller import MediaGrant
from media_ledger import TransferError
from media_reconciliation_config import load_archive_config, parse_archive_config


class ArchiveConfigTests(unittest.TestCase):
    def value(self, account='person-a'):
        grant = MediaGrant(account, 'original', '31600000001@s.whatsapp.net', 'fixture.txt', 'text/plain', '🤖', 7, 'a'*64, 1000, 1300)
        return dict(version=1, job='media_'+'a'*32, approval='fresh_read', grant=asdict(grant), read_starts=2000, read_expires=2300)

    def test_separate_account_scope_and_strict_input(self):
        for account in ('person-a', 'person-b'):
            value = self.value(account)
            config = parse_archive_config(json.dumps(value).encode(), account)
            self.assertEqual(config.grant.account, account)
            self.assertGreater(config.read_starts, config.grant.expires)
            for change in ({'version':True}, {'job':'other'}, {'approval':None}, {'read_starts':True},
                           {'read_expires':6000}, {'read_expires':None}, {'read_starts':-1},
                           {'unknown':True}, {'grant':dict(value['grant'],account='foreign')},
                           {'grant':dict(value['grant'],caption='\ud800')}):
                with self.assertRaises(TransferError):parse_archive_config(json.dumps(dict(value,**change)).encode(),account)
            for raw in (b'{}', b'null', json.dumps(value).encode()+b'{}', json.dumps(value).encode('utf-16'),
                        json.dumps(value).replace('"version": 1','"version": 1, "version": 1').encode()):
                with self.assertRaises(TransferError):parse_archive_config(raw,account)

    def test_fixed_private_file_only_and_symlink_denial(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root);directory.chmod(0o700)
            path=directory/'archive.json'
            with self.assertRaises(TransferError):load_archive_config(directory,'person-a')

            path.write_text(json.dumps(self.value()));path.chmod(0o600)
            self.assertEqual(load_archive_config(directory,'person-a').approval,'fresh_read')
            with self.assertRaises(TransferError):load_archive_config(directory,'person-b')
            path.chmod(0o644)
            with self.assertRaises(TransferError):load_archive_config(directory,'person-a')
            path.chmod(0o600);path.rename(directory/'original.json');path.symlink_to(directory/'original.json')
            with self.assertRaises(TransferError):load_archive_config(directory,'person-a')

    def test_extended_original_does_not_extend_separate_read_window(self):
        for account in ('person-a', 'person-b'):
            value = self.value(account)
            value['grant']['expires'] = 87400
            self.assertEqual(parse_archive_config(json.dumps(value).encode(), account).grant.expires, 87400)
            value['grant']['expires'] += 1
            with self.assertRaises(TransferError): parse_archive_config(json.dumps(value).encode(), account)
            value['grant']['expires'] -= 1
            value['read_expires'] = value['read_starts'] + 3601
            with self.assertRaises(TransferError): parse_archive_config(json.dumps(value).encode(), account)


if __name__=='__main__':unittest.main()
