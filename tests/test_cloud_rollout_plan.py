import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from cloud_rollout_plan import plan, CATALOG

BUNDLES=json.loads(CATALOG.read_text())['bundles']


def fixture():
    target=BUNDLES[-1]
    return dict(target_bundle=target['id'],components={
        name:dict(installed_version=BUNDLES[0]['components'][name]['version'],
                  store_version=artifact['version'],available=True)
        for name,artifact in target['components'].items()})


class RolloutPlanTests(unittest.TestCase):
    def test_prepare_fresh_update_and_partial_resume_without_authorizing(self):
        for mode in ('fresh','update','partial'):
            value=fixture()
            if mode=='fresh':
                for component in value['components'].values():component['installed_version']=None
            if mode=='partial':
                value['components']['person-a']['installed_version']=value['components']['person-a']['store_version']
            result=plan(value)
            self.assertEqual(result['result'],'plan_prepared')
            self.assertEqual([s['component'] for s in result['steps']],['person-a','person-b','gateway'])
            self.assertEqual(result['steps'][0]['proposed_action'],{'fresh':'install','update':'update','partial':'verify_existing'}[mode])
            for key in ('execution_authorized','installed_images_verified','live_scope_authorized'):
                self.assertFalse(result[key])

    def test_wrong_latest_unavailable_unknown_and_downgrade_stop_entire_plan(self):
        for change,reason in [({'store_version':'PRIVATE'},'store_offer_does_not_match_target'),
                              ({'available':False},'store_reports_unavailable'),
                              ({'installed_version':'PRIVATE'},'unreviewed_installed_version')]:
            value=fixture();value['components']['person-b'].update(change)
            result=plan(value)
            self.assertEqual(result['steps'],[])
            self.assertIn(reason,[issue['reason'] for issue in result['issues']])
            self.assertNotIn('PRIVATE',json.dumps(result))
        value=fixture();value['target_bundle']=BUNDLES[0]['id']
        for name,component in value['components'].items():
            component['installed_version']=BUNDLES[-1]['components'][name]['version']
            component['store_version']=BUNDLES[0]['components'][name]['version']
        result=plan(value)
        self.assertEqual(result['steps'],[])
        self.assertEqual({i['reason'] for i in result['issues']},{'downgrade_requires_separate_recovery_plan'})

    def test_current_target_is_verify_only_even_if_store_has_newer_version(self):
        value=fixture()
        for component in value['components'].values():
            component['installed_version']=component['store_version']
            component['store_version']='unreviewed-newer-version'
        result=plan(value)
        self.assertTrue(all(s['proposed_action']=='verify_existing' for s in result['steps']))
        self.assertFalse(result['installed_images_verified'])

    def test_cli_malformed_and_secret_fields_fail_without_echo(self):
        invalid=fixture();invalid['components']['person-a']['token']='PRIVATE'
        for value in (json.dumps(invalid), '{"target_bundle":"PRIVATE"}', '['*2000, 'PRIVATE'*10000):
            result=subprocess.run([sys.executable,str(ROOT/'scripts/cloud_rollout_plan.py')],input=value,text=True,capture_output=True)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stderr,'')
            self.assertNotIn('PRIVATE',result.stdout)
            self.assertFalse(json.loads(result.stdout)['execution_authorized'])


if __name__=='__main__':unittest.main()
