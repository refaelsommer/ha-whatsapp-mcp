import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_prepare_setup as cli
from cloud_artifact_check import CATALOG, COMPONENTS


class SetupPreparationTests(unittest.TestCase):
    def setUp(self):
        bundles=json.loads(CATALOG.read_text())['bundles']
        self.old,self.target=bundles[0],bundles[-1]
        self.request=dict(supervisor_token='private-fixture-token-'+'x'*32,
            bindings={role:dict(slug='fixture_'+role.replace('-','_'),repository='fixture_repo') for role in COMPONENTS},
            target_bundle=self.target['id'])
        self.calls=[];self.responses={}
        for role,binding in self.request['bindings'].items():
            data=dict(binding,installed=True,available=True,state='started',auto_update=False,
                version=self.old['components'][role]['version'],
                version_latest=self.target['components'][role]['version'],options={'secret':'PRIVATE_OPTION'})
            self.responses['/store/addons/'+binding['slug']]=data
            self.responses['/addons/'+binding['slug']+'/info']=data

    def transport(self,method,path,body):
        self.calls.append((method,path,body))
        return json.dumps(dict(result='ok',data=self.responses[path])).encode()

    def invoke(self,raw=None):
        output=io.StringIO()
        with patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(raw if raw is not None else json.dumps(self.request).encode()))),patch.object(sys,'stdout',output),patch.object(cli,'SupervisorInventoryTransport',return_value=self.transport):
            code=cli.main()
        return code,output.getvalue()

    def test_complete_prepare_uses_only_six_reads_and_redacts(self):
        code,raw=self.invoke();report=json.loads(raw)
        self.assertEqual(code,0)
        self.assertEqual(report['rollout']['result'],'plan_prepared')
        self.assertEqual(len(self.calls),6)
        self.assertTrue(all(method=='GET' and body is None for method,_,body in self.calls))
        self.assertFalse(report['execution_authorized'])
        for value in ('PRIVATE_OPTION','private-fixture-token','fixture_repo'):
            self.assertNotIn(value,raw)

    def test_wrong_store_offer_has_no_executable_steps(self):
        self.responses['/store/addons/fixture_person_b']['version_latest']='99.0.0'
        code,raw=self.invoke();report=json.loads(raw)
        self.assertEqual(code,2);self.assertEqual(report['rollout']['steps'],[])
        self.assertFalse(report['execution_authorized'])

    def test_invalid_input_and_unknown_target_do_not_request(self):
        for raw in (b'PRIVATE_SECRET',b'x'*16385,b'{"bindings":{},"bindings":{}}'):
            code,output=self.invoke(raw);self.assertEqual(code,2)
            self.assertNotIn('PRIVATE',output);self.assertEqual(self.calls,[])
        self.request['target_bundle']='unknown'
        self.assertEqual(self.invoke()[0],2);self.assertEqual(self.calls,[])

    def test_unavailable_read_is_generic_and_does_not_retry(self):
        del self.responses['/addons/fixture_person_a/info']
        code,raw=self.invoke()
        self.assertEqual(code,2);self.assertEqual(len(self.calls),2)
        self.assertNotIn('fixture_person_a',raw)
        self.assertFalse(json.loads(raw)['execution_authorized'])
