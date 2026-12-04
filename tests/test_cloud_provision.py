import subprocess
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).parents[1]
sys.path.insert(0, str(REPO / 'candidates/cloud-scope'))
sys.path.insert(0, str(REPO / 'scripts'))
from cloud_provision import configure_cloud, cloud_nginx_location
from prepare_cloud_account_candidate import prepare


class CloudProvisionTests(unittest.TestCase):
    def options(self, account='a'):
        return dict(cloud_endpoint_enabled=True, cloud_endpoint_token=account * 32,
                    cloud_endpoint_policy=json.dumps({'account': 'person-' + account}))

    def configure(self, options, directory, account='a', env=None):
        return configure_cloud(options, directory, 'person-' + account,
                               'legacy' * 8, os.getuid(), os.getgid(), env if env is not None else {})

    def test_disabled_does_not_write_or_inherit_activation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {'HA_DOT_CLOUD_ENABLED': 'true', 'HA_DOT_CLOUD_ACCOUNT': 'person-other'}
            self.assertFalse(self.configure({}, root, env=env))
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(env, {'HA_DOT_CLOUD_ENABLED': 'false', 'HA_DOT_CLOUD_ACCOUNT': 'person-a', 'HA_DOT_AUTHORIZATION_STATUS': 'false',
                                   'HA_DOT_CLOUD_GROUP_ADMIN': 'false', 'HA_DOT_CLOUD_INVITE_LINKS': 'false', 'HA_DOT_CLOUD_STATUS': 'false'})

    def test_optional_capabilities_require_boolean_and_clear_inherited_values(self):
        for account in ('a', 'b'):
            for value in (True, False, 'true', 1, None):
                with tempfile.TemporaryDirectory() as tmp:
                    opts = self.options(account)
                    env = {}
                    for flag in ('group_admin', 'invite_links', 'status'):
                        opts['cloud_'+flag+'_enabled'] = value
                        env['HA_DOT_CLOUD_'+flag.upper()] = 'true'
                    self.assertTrue(self.configure(opts, Path(tmp), account, env))
                    for flag in ('GROUP_ADMIN', 'INVITE_LINKS', 'STATUS'):
                        self.assertEqual(env['HA_DOT_CLOUD_'+flag], 'true' if value is True else 'false')
                    self.assertFalse(self.configure({}, Path(tmp), account, env))
                    for flag in ('GROUP_ADMIN', 'INVITE_LINKS', 'STATUS'):
                        self.assertEqual(env['HA_DOT_CLOUD_'+flag], 'false')

    def test_status_option_requires_explicit_boolean_and_valid_cloud(self):
        for account in ('a', 'b'):
            for value in (None, False, True, 'true', 1):
                with tempfile.TemporaryDirectory() as tmp:
                    env = {'HA_DOT_AUTHORIZATION_STATUS': 'true'}
                    opts = dict(self.options(account), cloud_authorization_status_enabled=value)
                    self.assertTrue(self.configure(opts, Path(tmp), account, env))
                    self.assertEqual(env['HA_DOT_AUTHORIZATION_STATUS'], 'true' if value is True else 'false')
                    self.assertFalse(self.configure({}, Path(tmp), account, env))
                    self.assertEqual(env['HA_DOT_AUTHORIZATION_STATUS'], 'false')

    def test_both_accounts_write_private_files_and_exact_route(self):
        for account in ('a', 'b'):
            with tempfile.TemporaryDirectory() as tmp:
                root, env = Path(tmp), {}
                opts = self.options(account)
                self.assertTrue(self.configure(opts, root, account, env))
                self.assertEqual(env['HA_DOT_CLOUD_ENABLED'], 'true')
                self.assertEqual((root / 'cloud/token').read_text(), account * 32)
                self.assertEqual((root / 'cloud/policy.json').read_text(), opts['cloud_endpoint_policy'])
                self.assertEqual((root / 'cloud').stat().st_mode & 0o777, 0o700)
                for file in (root / 'cloud').iterdir():
                    self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                    self.assertFalse(file.name.startswith('.provision-'))
                self.assertEqual(cloud_nginx_location(False), '')
                self.assertIn('location = /cloud/mcp', cloud_nginx_location(True))
                self.assertNotIn('media-download', cloud_nginx_location(True))

    def test_invalid_or_cross_account_config_is_generic_and_disabled(self):
        bad_options = [self.options('b'), dict(self.options(), cloud_endpoint_token='legacy' * 8),
                       dict(self.options(), cloud_endpoint_policy='{"account":"person-a","account":"person-b"}'),
                       dict(self.options(), cloud_endpoint_policy='PRIVATE_INVALID_JSON')]
        for options in bad_options:
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as log:
                env = {}
                self.assertFalse(self.configure(options, Path(tmp), env=env))
                self.assertEqual(env['HA_DOT_CLOUD_ENABLED'], 'false')
                self.assertNotIn('PRIVATE_INVALID_JSON', log.getvalue())
                self.assertFalse((Path(tmp) / 'cloud').exists())

    def test_symlink_and_partial_write_fail_without_activation(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            outside = root / 'outside'
            outside.mkdir()
            (root / 'cloud').symlink_to(outside, target_is_directory=True)
            self.assertFalse(self.configure(self.options(), root))
            self.assertEqual(list(outside.iterdir()), [])
            (root / 'cloud').unlink()
            with patch('cloud_provision.os.replace', side_effect=OSError('private failure')):
                env = {}
                self.assertFalse(self.configure(self.options(), root, env=env))
                self.assertEqual(env['HA_DOT_CLOUD_ENABLED'], 'false')
                self.assertEqual(list((root / 'cloud').iterdir()), [])

    def test_isolated_build_contexts_include_same_code_and_account_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            contexts = []
            for account in ('a', 'b'):
                output = Path(tmp) / account
                prepare(REPO, output, account, 'a' * 40)
                contexts.append(output)
                entrypoint = (output / 'run.py').read_text()
                self.assertIn("'person-" + account + "'", entrypoint)
                compile(entrypoint, 'candidate-run.py', 'exec')
                dockerfile = (output / 'Dockerfile').read_text()
                self.assertIn('mcpserver.CloudBuildRevision=${CLOUD_BUILD_REVISION}', dockerfile)
                self.assertIn('patch -p1 < /tmp/cloud-main.patch', dockerfile)
                self.assertIn('COPY media-download-cleanup.patch /tmp/media-download-cleanup.patch', dockerfile)
                self.assertLess(dockerfile.index('patch -p1 < /tmp/media-download-cleanup.patch'),
                                dockerfile.index('patch -p1 < /tmp/cloud-main.patch'))
                self.assertEqual((output / 'media-download-cleanup.patch').read_bytes(),
                                 (REPO / 'candidates/media-download-cleanup.patch').read_bytes())
                self.assertNotIn('_test.go', ' '.join(p.name for p in (output / 'cloud_scope').iterdir()))
                self.assertIn('cloud_endpoint_enabled: false', (output / 'config.yaml').read_text())
                self.assertIn('cloud_download_enabled: false', (output / 'config.yaml').read_text())
                self.assertIn('cloud_download_config: str?', (output / 'config.yaml').read_text())
                self.assertIn('cloud_ready = configure_download', entrypoint)
                self.assertTrue((output / 'cloud_media' / 'media_download_provision.py').is_file())
                for name in ('cloud_maintenance_gate.py','cloud_maintenance_client.py','cloud_maintenance_config.py',
                             'cloud_maintenance_rpc.py','cloud_maintenance_controller.py','cloud_maintenance_provision.py'):
                    self.assertEqual((output/'cloud_media'/name).read_bytes(), (REPO/'scripts'/name).read_bytes())
                subprocess.run([sys.executable, '-I', '-c',
                    "import sys; sys.path.insert(0, sys.argv[1]); import managed_runtime, media_daemon, maintenance_daemon, maintenance_supervisor, cloud_maintenance_config, cloud_maintenance_provision, invocation_daemon, invocation_supervisor, invocation_registry, invocation_queue, invocation_dispatch, invocation_lifecycle",
                    str(output/'cloud_media')], check=True, timeout=10, capture_output=True)
                with self.assertRaises(ValueError):
                    prepare(REPO, output, account, 'a' * 40)
            self.assertEqual((contexts[0] / 'cloud_provision.py').read_bytes(),
                             (contexts[1] / 'cloud_provision.py').read_bytes())


if __name__ == '__main__':
    unittest.main()
