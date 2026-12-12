"""Release metadata must survive assembly without YAML duplicate-key ambiguity."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).parents[1]
sys.path.insert(0, str(REPO / 'scripts'))
from prepare_cloud_account_candidate import ensure_config_fields, prepare
from prepare_cloud_gateway_candidate import prepare_gateway


class CloudReleaseConfigTests(unittest.TestCase):
    def test_failed_assembly_leaves_no_output_and_same_path_can_be_retried(self):
        builders = [
            ('prepare_cloud_account_candidate.ensure_config_fields', lambda dest: prepare(REPO, dest, 'a', 'a' * 40)),
            ('prepare_cloud_gateway_candidate.ensure_config_fields', lambda dest: prepare_gateway(REPO, dest)),
        ]
        for hook, build in builders:
            with self.subTest(hook=hook), tempfile.TemporaryDirectory() as root:
                parent = Path(root)
                output = parent / 'candidate'
                with patch(hook, side_effect=ValueError('changed source anchor')), self.assertRaises(ValueError):
                    build(output)
                self.assertEqual(list(parent.iterdir()), [])
                build(output)
                self.assertTrue((output / 'config.yaml').is_file())

    def test_optional_reactions_require_an_explicit_boolean(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / 'candidate'
            for value in ('false', 1, None):
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'reaction build selection'):
                    prepare(REPO, output, 'a', 'a' * 40, reactions=value)
                self.assertFalse(output.exists())

    def test_context_copies_only_named_inputs_and_preserves_concurrent_output(self):
        from candidate_context import candidate_context
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / 'source'
            source.mkdir()
            (source / 'run.py').write_text('fixture')
            (source / 'local-settings.json').write_text('fixture')
            output = Path(root) / 'candidate'
            with self.assertRaisesRegex(ValueError, 'already exist'):
                with candidate_context(source, output, ['run.py']) as stage:
                    self.assertEqual([f.name for f in stage.iterdir()], ['run.py'])
                    self.assertFalse(output.exists())
                    output.mkdir()
            self.assertTrue(output.is_dir())
            self.assertEqual(list(output.iterdir()), [])
            with self.assertRaisesRegex(ValueError, 'outside its source'):
                with candidate_context(source, source / 'nested', ['run.py']):
                    self.fail('nested source accepted')

    def test_legacy_fields_added_once_without_changing_other_sections(self):
        source = 'name: Example\noptions:\n  allow_send: false\nschema:\n  allow_send: bool\n'
        fields = '  cloud_endpoint_enabled: false\n'
        result = ensure_config_fields(source, 'options', fields)
        self.assertEqual(ensure_config_fields(result, 'options', fields), result)
        self.assertEqual(result.replace(fields, ''), source)

    def test_ambiguous_or_conflicting_fields_rejected(self):
        for source in (
            'options:\n  cloud_endpoint_enabled: true\n',
            'options:\n  cloud_endpoint_enabled: false\n  cloud_endpoint_enabled: false\n',
            'options:\noptions:\n',
        ):
            with self.assertRaises(ValueError):
                ensure_config_fields(source, 'options', '  cloud_endpoint_enabled: false\n')

    def test_opt_in_reaction_build_isolated_from_release_context(self):
        with tempfile.TemporaryDirectory() as directory:
            for account in ('a', 'b'):
                default = Path(directory) / (account + '-default')
                candidate = Path(directory) / (account + '-reactions')
                prepare(REPO, default, account, 'a' * 40)
                prepare(REPO, candidate, account, 'a' * 40, reactions=True)
                self.assertFalse((default / 'reaction_source').exists())
                self.assertFalse((default / 'reaction_provision.py').exists())
                self.assertTrue((candidate / 'reaction_provision.py').is_file())
                self.assertIn('configure_reactions(cfg, cloud_ready, env)', (candidate / 'run.py').read_text())
                candidate_config = (candidate / 'config.yaml').read_text()
                self.assertEqual(candidate_config.replace('  cloud_reaction_read_enabled: false\n', '').replace('  cloud_reaction_read_enabled: bool?\n', ''), (default / 'config.yaml').read_text())
                docker = (candidate / 'Dockerfile').read_text()
                for name in ('store', 'events', 'cloud'):
                    self.assertTrue((candidate / ('reaction-' + name + '.patch')).is_file())
                    self.assertIn('patch -p1 < /tmp/reaction-' + name + '.patch', docker)
                files = list((candidate / 'reaction_source').rglob('*.go'))
                self.assertTrue(files)
                self.assertFalse(any(p.name.endswith('_test.go') for p in files))
                self.assertEqual({p.parent.name for p in files}, {'store', 'wa', 'mcpserver'})

    def test_only_default_disabled_media_fields_added_to_accounts(self):
        with tempfile.TemporaryDirectory() as directory:
            for account, folder in [('a', 'whatsapp_mcp_refael'), ('b', 'whatsapp_mcp_ortal')]:
                output = Path(directory) / account
                prepare(REPO, output, account, 'a' * 40)
                result = (output / 'config.yaml').read_text()
                for field in ('  cloud_media_enabled: false\n', '  cloud_media_config: ""\n',
                              '  cloud_media_enabled: bool?\n', '  cloud_media_config: str?\n',
                              '  cloud_download_enabled: false\n', '  cloud_download_config: ""\n',
                              '  cloud_download_enabled: bool?\n', '  cloud_download_config: str?\n'):
                    self.assertEqual(result.count(field), 1)
                for option in ('authorization_status', 'group_admin', 'invite_links', 'status'):
                    for value in ('false', 'bool?'):
                        field = f'  cloud_{option}_enabled: {value}\n'
                        self.assertEqual(result.count(field), 1)
                        result = result.replace(field, '')
                for field in ('  cloud_archive_enabled: false\n', '  cloud_archive_config: ""\n',
                              '  cloud_archive_enabled: bool?\n', '  cloud_archive_config: str?\n'):
                    self.assertEqual(result.count(field), 1)
                    result = result.replace(field, '')
                self.assertEqual(result, (REPO / folder / 'config.yaml').read_text())
            output = Path(directory) / 'gateway'
            prepare_gateway(REPO, output)
            self.assertEqual((output / 'config.yaml').read_bytes(),
                             (REPO / 'whatsapp_mcp_gateway/config.yaml').read_bytes())


if __name__ == '__main__':
    unittest.main()
