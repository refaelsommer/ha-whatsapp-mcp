import json
from pathlib import Path
import subprocess
import sys
import unittest

from test_cloud_readiness import fixture

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / 'scripts/cloud_setup_report.py'
CATALOG = json.loads((ROOT/'docs/reviewed-artifact-bundles.json').read_text())


def snapshot():
    bundle = CATALOG['bundles'][0]
    return dict(configuration=fixture(), artifacts=dict(platform='arm64', components={
        name: dict(version=artifact['version'], revision=artifact['revision'],
                   manifest_digest=artifact['platforms']['arm64'])
        for name, artifact in bundle['components'].items()}))


def run(value, as_json=False):
    return subprocess.run([sys.executable, str(SCRIPT)] + (['--json'] if as_json else []),
                          input=value, text=True, capture_output=True)


class SetupReportTests(unittest.TestCase):
    def test_one_report_combines_checks_without_disclosing_snapshot(self):
        for as_json in (False, True):
            result = run(json.dumps(snapshot()), as_json)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stderr, '')
            for secret in ('PRIVATE', 'private-host', 'tunnel_'+'a'*32, 'tunnel_'+'b'*32):
                self.assertNotIn(secret, result.stdout)
            if as_json:
                report = json.loads(result.stdout)
                self.assertEqual(report['result'], 'snapshot_checks_pass')
                self.assertFalse(report['live_access_verified'])
                self.assertFalse(report['rollout_approved'])
            else:
                for label in ('Person A:', 'Person B:', 'Gateway:'):
                    self.assertIn(label, result.stdout)

    def test_html_report_is_standalone_and_omits_private_snapshot_values(self):
        result=subprocess.run([sys.executable,str(SCRIPT),'--html'],input=json.dumps(snapshot()),text=True,capture_output=True)
        self.assertEqual(result.returncode,0)
        self.assertEqual(result.stderr,'')
        self.assertTrue(result.stdout.startswith('<!doctype html>'))
        for text in ('Person A','Person B','Cloud gateway','Live access is not verified','Content-Security-Policy'):
            self.assertIn(text,result.stdout)
        for forbidden in ('PRIVATE','private-host','<script','<form','tunnel_'+'a'*32):
            self.assertNotIn(forbidden,result.stdout)
        value=snapshot();del value['configuration']['accounts']['person-b']
        result=subprocess.run([sys.executable,str(SCRIPT),'--html'],input=json.dumps(value),text=True,capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertIn('Setup needs review',result.stdout)

    def test_partial_upgrade_or_configuration_failure_never_reports_pass(self):
        for failure in ('configuration', 'artifacts'):
            value = snapshot()
            if failure == 'configuration':
                del value['configuration']['accounts']['person-b']
            else:
                artifact = CATALOG['bundles'][1]['components']['person-a']
                value['artifacts']['components']['person-a'] = dict(
                    version=artifact['version'], revision=artifact['revision'],
                    manifest_digest=artifact['platforms']['arm64'])
            result = run(json.dumps(value), True)
            self.assertEqual(result.returncode, 2)
            report = json.loads(result.stdout)
            self.assertEqual(report['result'], 'needs_attention')
            self.assertFalse(report['rollout_approved'])
            if failure == 'artifacts':
                self.assertEqual(report['artifacts']['result'], 'mixed_reviewed_bundles')

    def test_malformed_or_oversized_input_never_echoes_content(self):
        for value in ('{"configuration":{},"configuration":"PRIVATE"}',
                      'PRIVATE'*310000, '['*2000, json.dumps({'artifacts':'PRIVATE'})):
            for as_json in (False, True):
                result = run(value, as_json)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stderr, '')
                self.assertNotIn('PRIVATE', result.stdout)
                if as_json:
                    self.assertEqual(json.loads(result.stdout)['result'], 'invalid_snapshot_or_catalog')


if __name__ == '__main__':
    unittest.main()
