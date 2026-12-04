import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_download_provision import configure_download, validate_download_config


class DownloadProvisionTests(unittest.TestCase):
    def options(self, account):
        grant = dict(account=account, approval='fixture', chat_jid='31600000001@s.whatsapp.net',
                     message_id='fixture', max_bytes=1024, expected_sha256='',
                     starts_at='2026-12-04T12:00:00Z', expires_at='2026-12-04T12:01:00Z')
        return dict(cloud_download_enabled=True,
                    cloud_download_config=json.dumps(dict(version=1, grant=grant)))

    def test_both_accounts_private_atomic_and_no_write_permission(self):
        for account in ('person-a', 'person-b'):
            with self.subTest(account=account), tempfile.TemporaryDirectory() as root:
                env = {'HA_DOT_CLOUD_ENABLED': 'true'}
                options = self.options(account)
                original = dict(options)
                self.assertTrue(configure_download(options, root, account, True, os.getuid(), os.getgid(), env))
                path = Path(root)/'cloud-download'/'download.json'
                self.assertEqual(json.loads(path.read_text())['grant']['account'], account)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
                self.assertEqual(path.stat().st_uid, os.getuid())
                self.assertEqual(env['HA_DOT_DOWNLOAD_ENABLED'], 'true')
                self.assertEqual(options, original)
                self.assertEqual([p.name for p in path.parent.iterdir()], ['download.json'])

    def test_disabled_does_not_touch_disk_and_invalid_request_disables_cloud(self):
        with tempfile.TemporaryDirectory() as root:
            env = {'HA_DOT_DOWNLOAD_ENABLED':'true', 'HA_DOT_CLOUD_ENABLED':'true'}
            self.assertTrue(configure_download({}, root, 'person-a', True, os.getuid(), os.getgid(), env))
            self.assertEqual(env['HA_DOT_DOWNLOAD_ENABLED'], 'false')
            self.assertEqual(list(Path(root).iterdir()), [])
            for options, ready in ((self.options('person-b'), True), (self.options('person-a'), False),
                                   (dict(cloud_download_enabled=True, cloud_download_config='{}'), True)):
                self.assertFalse(configure_download(options, root, 'person-a', ready, os.getuid(), os.getgid(), env))
                self.assertEqual(env['HA_DOT_CLOUD_ENABLED'], 'false')
                self.assertEqual(env['HA_DOT_DOWNLOAD_ENABLED'], 'false')
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_contract_rejects_null_duplicate_size_and_interval(self):
        original = json.loads(self.options('person-a')['cloud_download_config'])
        for field in original['grant']:
            value = json.loads(json.dumps(original)); value['grant'][field] = None
            with self.assertRaises((ValueError, TypeError)):
                validate_download_config(json.dumps(value).encode(), 'person-a')
        for field, value in [('max_bytes', 2_000_000_000), ('max_bytes', True),
                             ('expires_at', '2026-12-04T14:00:00Z'),
                             ('expires_at', '2026-12-04 12:01:00'), ('extra', 'x')]:
            bad = json.loads(json.dumps(original)); bad['grant'][field] = value
            with self.assertRaises(ValueError): validate_download_config(json.dumps(bad).encode(), 'person-a')
        raw = json.dumps(original).replace('"version": 1', '"version": 1, "version": 1')
        with self.assertRaises(ValueError): validate_download_config(raw.encode(), 'person-a')

    def test_symlink_directory_is_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root); target=root/'elsewhere'; target.mkdir()
            (root/'cloud-download').symlink_to(target)
            self.assertFalse(configure_download(self.options('person-a'), root, 'person-a', True,
                                                os.getuid(), os.getgid(), {}))
            self.assertEqual(list(target.iterdir()), [])
