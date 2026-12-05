import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import COMPONENTS
from supervisor_inventory import collect_inventory, InventoryError


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.bindings={role:dict(slug='fixture_'+role.replace('-','_'),repository='fixture_repo') for role in COMPONENTS}
        self.now=[1000]
        self.calls=[]
        self.responses={}
        for role,binding in self.bindings.items():
            self.responses['/store/addons/'+binding['slug']]=dict(binding,installed=True,available=True,version='0.1.30',version_latest='0.1.33')
            self.responses['/addons/'+binding['slug']+'/info']=dict(binding,version='0.1.30',version_latest='0.1.33',state='started',auto_update=False,options={'token':'PRIVATE_SECRET'},hostname='PRIVATE_HOST')

    def request(self,method,path,payload):
        self.calls.append((method,path,payload))
        return json.dumps(dict(result='ok',data=self.responses[path])).encode()

    def collect(self,request=None):
        return collect_inventory(request or self.request,self.bindings,clock=lambda:self.now[0])

    def test_exact_identity_and_private_fields_are_not_returned(self):
        result=self.collect()
        self.assertEqual(len(self.calls),6)
        self.assertTrue(all(method=='GET' and body is None for method,_,body in self.calls))
        self.assertEqual(result['components']['person-a'],dict(installed=True,installed_version='0.1.30',store_version='0.1.33',available=True,state='started',auto_update=False))
        self.assertNotIn('PRIVATE',json.dumps(result))
        for key in ('source_authenticated','immutable_images_verified','configuration_preservation_verified','runtime_health_verified','execution_authorized'):
            self.assertIs(result[key],False)

    def test_uninstalled_store_never_uses_info_defaults(self):
        path='/store/addons/fixture_person_b'
        self.responses[path]['installed']=False
        self.responses[path]['version']=None
        del self.responses['/addons/fixture_person_b/info']
        result=self.collect()['components']['person-b']
        self.assertEqual(result['state'],'not_installed')
        self.assertIsNone(result['installed_version'])
        self.assertIsNone(result['auto_update'])
        self.assertFalse(any(path=='/addons/fixture_person_b/info' for _,path,_ in self.calls))

    def test_mismatched_identity_or_racing_versions_fail_without_fallback(self):
        for path in ('/store/addons/fixture_person_a','/addons/fixture_person_a/info'):
            for field in ('slug','repository','version_latest'):
                original=copy.deepcopy(self.responses)
                self.responses[path][field]='foreign'
                with self.subTest(path=path,field=field),self.assertRaises(InventoryError):self.collect()
                self.responses=original
        self.responses['/addons/fixture_person_a/info']['version']='changed'
        with self.assertRaises(InventoryError):self.collect()

    def test_missing_redacted_malformed_or_error_is_not_uninstalled(self):
        for raw in (b'{"result":"error","message":"PRIVATE_SECRET"}', b'{"result":"ok","data":{}}',
                    b'{"result":"ok","result":"ok","data":{}}',b'\xff',b'x'*1048577):
            with self.subTest(raw=raw[:40]),self.assertRaises(InventoryError) as caught:
                self.collect(lambda *_:raw)
            self.assertEqual(str(caught.exception),'Bound app inventory unavailable or inconsistent')
        def fail(*_):raise OSError('PRIVATE_SECRET')
        with self.assertRaises(InventoryError) as caught:self.collect(fail)
        self.assertNotIn('PRIVATE',str(caught.exception))

    def test_scope_and_type_errors_do_not_fabricate_inventory(self):
        baseline=copy.deepcopy(self.bindings)
        for mutation in ('missing','duplicate','path'):
            self.bindings=copy.deepcopy(baseline)
            if mutation=='missing':del self.bindings['gateway']
            if mutation=='duplicate':self.bindings['gateway']=self.bindings['person-a']
            if mutation=='path':self.bindings['gateway']['slug']='../private'
            with self.assertRaises(InventoryError):self.collect()
        self.assertFalse(self.calls)
        self.bindings=baseline
        for field,value in [('installed',1),('available','true'),('version_latest','PRIVATE\nSECRET')]:
            old=copy.deepcopy(self.responses)
            self.responses['/store/addons/fixture_person_a'][field]=value
            with self.assertRaises(InventoryError):self.collect()
            self.responses=old

    def test_total_collection_freshness_and_nonfinite_clock(self):
        def slow(*args):
            raw=self.request(*args);self.now[0]+=6;return raw
        with self.assertRaises(InventoryError):self.collect(slow)
        self.assertEqual(len(self.calls),6)
        for value in (float('nan'),float('inf'),-1,True):
            self.now[0]=value
            before=len(self.calls)
            with self.assertRaises(InventoryError):self.collect()
            self.assertEqual(len(self.calls),before)


    def test_automatic_update_state_is_explicit_and_strict(self):
        info=self.responses['/addons/fixture_person_a/info']
        info['auto_update']=True
        self.assertIs(self.collect()['components']['person-a']['auto_update'],True)
        for value in (None,0,'false'):
            info['auto_update']=value
            with self.assertRaises(InventoryError):self.collect()
        del info['auto_update']
        with self.assertRaises(InventoryError):self.collect()
