"""Release metadata must survive assembly without YAML duplicate-key ambiguity."""
from pathlib import Path
import sys
import tempfile
import unittest

REPO = Path(__file__).parents[1]
sys.path.insert(0, str(REPO / 'scripts'))
from prepare_cloud_account_candidate import ensure_config_fields, prepare
from prepare_cloud_gateway_candidate import prepare_gateway


class CloudReleaseConfigTests(unittest.TestCase):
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
                    result = result.replace(field, '')
                self.assertEqual(result, (REPO / folder / 'config.yaml').read_text())
            output = Path(directory) / 'gateway'
            prepare_gateway(REPO, output)
            self.assertEqual((output / 'config.yaml').read_bytes(),
                             (REPO / 'whatsapp_mcp_gateway/config.yaml').read_bytes())


if __name__ == '__main__':
    unittest.main()
