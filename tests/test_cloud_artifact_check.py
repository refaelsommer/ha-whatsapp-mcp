import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).parents[1]
SCRIPT=ROOT/'scripts/cloud_artifact_check.py'
spec=importlib.util.spec_from_file_location('cloud_artifact_check',SCRIPT)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
CATALOG=json.loads(module.CATALOG.read_text())


def snapshot(bundle=0,platform='arm64'):
    return dict(platform=platform,components={name:dict(version=a['version'],revision=a['revision'],manifest_digest=a['platforms'][platform])
        for name,a in CATALOG['bundles'][bundle]['components'].items()})


class ArtifactCheckTests(unittest.TestCase):
    def test_recorded_bundles_match_both_platforms_without_runtime_claims(self):
        for index,bundle in enumerate(CATALOG['bundles']):
            document=(ROOT/'docs'/bundle['evidence_document']).read_text()
            for artifact in bundle['components'].values():
                for value in (artifact['revision'],artifact['index_digest'],*artifact['platforms'].values(),*artifact['config_digests'].values()):
                    self.assertIn(value,document)
            for platform in ('arm64','amd64'):
                report=module.review(snapshot(index,platform))
                self.assertEqual(report['result'],'matches_reviewed_bundle')
                self.assertEqual(report['bundle'],bundle['id'])
                for field in ('installed_image_verified','runtime_compatibility_verified','authorization_verified','rollout_approved'):
                    self.assertFalse(report[field])

    def test_partial_upgrade_is_not_a_compatibility_pass(self):
        for platform in ('arm64','amd64'):
            for old in range(len(CATALOG['bundles'])):
                for new in range(len(CATALOG['bundles'])):
                    if old == new: continue
                    for component in ('person-a','person-b','gateway'):
                        value=snapshot(old,platform)
                        value['components'][component]=snapshot(new,platform)['components'][component]
                        report=module.review(value)
                        self.assertEqual(report['result'],'mixed_reviewed_bundles')
                        self.assertIsNone(report['bundle'])
                        self.assertTrue(all(row['result']=='recognized' for row in report['checks']))

    def test_swapped_accounts_wrong_platform_tags_and_source_are_unrecognized(self):
        original=snapshot(1)
        for field,value in [('version','0.1.999'),('revision','PRIVATE-SECRET'),
                            ('manifest_digest',CATALOG['bundles'][1]['components']['person-a']['index_digest']),
                            ('manifest_digest',snapshot(1,'amd64')['components']['person-a']['manifest_digest']),
                            ('manifest_digest',original['components']['person-b']['manifest_digest'])]:
            changed=copy.deepcopy(original);changed['components']['person-a'][field]=value
            report=module.review(changed)
            self.assertEqual(report['result'],'unrecognized_artifacts')
            self.assertNotIn('PRIVATE',json.dumps(report))
        changed=copy.deepcopy(original);changed['components']['person-a'],changed['components']['person-b']=changed['components']['person-b'],changed['components']['person-a']
        self.assertEqual(module.review(changed)['result'],'unrecognized_artifacts')

    def test_invalid_cli_never_echoes_input_or_traceback(self):
        for data in ('{"PRIVATE":','{"platform":"arm64","platform":"amd64"}', '['*2000, 'PRIVATE'*10000):
            result=subprocess.run([sys.executable,str(SCRIPT)],input=data,text=True,capture_output=True)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stderr,'')
            self.assertNotIn('PRIVATE',result.stdout)
            self.assertEqual(json.loads(result.stdout)['result'],'invalid_snapshot_or_catalog')

    def test_cli_reports_match_and_uses_nonzero_for_partial_upgrade(self):
        for partial in (False,True):
            value=snapshot()
            if partial:value['components']['gateway']=snapshot(1)['components']['gateway']
            result=subprocess.run([sys.executable,str(SCRIPT)],input=json.dumps(value),text=True,capture_output=True)
            self.assertEqual(result.returncode,2 if partial else 0)
            self.assertEqual(result.stderr,'')


if __name__=='__main__':unittest.main()
