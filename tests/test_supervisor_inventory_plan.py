import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from supervisor_inventory import collect_rollout_plan, InventoryError


class InventoryPlanTests(unittest.TestCase):
    def setUp(self):
        bundles=json.loads(CATALOG.read_text())['bundles']
        self.before,self.target=bundles[0],bundles[-1]
        self.bindings={role:dict(slug='fixture_'+role.replace('-','_'),repository='fixture_repo') for role in COMPONENTS}
        self.now=1000
        self.calls=[]
        self.responses={}
        for role,binding in self.bindings.items():
            versions=dict(version=self.before['components'][role]['version'],version_latest=self.target['components'][role]['version'])
            self.responses['/store/addons/'+binding['slug']]=dict(binding,**versions,installed=True,available=True)
            self.responses['/addons/'+binding['slug']+'/info']=dict(binding,**versions,state='started',auto_update=False,options={'secret':'PRIVATE'})

    def request(self,method,path,payload):
        self.calls.append((method,path,payload))
        return json.dumps(dict(result='ok',data=self.responses[path])).encode()

    def collect(self,target=None):
        return collect_rollout_plan(self.request,self.bindings,target or self.target['id'],clock=lambda:self.now)

    def test_three_account_roles_flow_into_reviewed_plan_without_mutations(self):
        result=self.collect()
        self.assertEqual(result['rollout']['result'],'plan_prepared')
        self.assertEqual([step['component'] for step in result['rollout']['steps']],list(COMPONENTS))
        self.assertEqual([step['proposed_action'] for step in result['rollout']['steps']],['update']*3)
        self.assertTrue(all(method=='GET' and payload is None for method,_,payload in self.calls))
        self.assertFalse(result['execution_authorized'])
        self.assertFalse(result['rollout']['installed_images_verified'])
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_missing_account_and_existing_target_produce_install_and_verify(self):
        store=self.responses['/store/addons/fixture_person_b']
        store['installed']=False;store['version']=None
        del self.responses['/addons/fixture_person_b/info']
        for path in ('/store/addons/fixture_gateway','/addons/fixture_gateway/info'):
            self.responses[path]['version']=self.responses[path]['version_latest']
        result=self.collect()
        self.assertEqual([step['proposed_action'] for step in result['rollout']['steps']],['update','install','verify_existing'])
        self.assertEqual(len(self.calls),5)
        self.assertFalse(result['execution_authorized'])

    def test_store_mismatch_never_offers_partial_steps(self):
        for path in ('/store/addons/fixture_person_b','/addons/fixture_person_b/info'):
            self.responses[path]['version_latest']='99.0.0'
        result=self.collect()['rollout']
        self.assertEqual(result['result'],'needs_attention')
        self.assertEqual(result['steps'],[])
        self.assertIn(dict(component='person-b',reason='store_offer_does_not_match_target'),result['issues'])

    def test_unknown_target_rejected_before_network_and_errors_redacted(self):
        with self.assertRaises(InventoryError):self.collect('unreviewed')
        self.assertEqual(self.calls,[])
        self.responses['/addons/fixture_person_a/info']['repository']='PRIVATE'
        with self.assertRaises(InventoryError) as caught:self.collect()
        self.assertEqual(str(caught.exception),'Bound rollout preparation unavailable')

    def test_plan_cannot_outlive_its_inventory(self):
        # Let all six reads finish at the same fixture time, then age the
        # inventory before the combined preparation result can return.
        calls=[0]
        def clock():
            calls[0]+=1
            return 1000 if calls[0]<15 else 1031
        with self.assertRaises(InventoryError):
            collect_rollout_plan(self.request,self.bindings,self.target['id'],clock=clock)
