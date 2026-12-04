import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_image_observation import observe_image, ImageObservationError
from cloud_artifact_check import CATALOG, COMPONENTS


class ImageObservationTests(unittest.TestCase):
    def fixture(self,role='person-a',arch='arm64',bundle=-1):
        artifact=json.loads(CATALOG.read_text())['bundles'][bundle]['components'][role]
        container=dict(Id='a'*64,Name='/fixture_'+role,Image=artifact['config_digests'][arch],
            Config={'Env':['PRIVATE_TOKEN=fixture-secret']},Mounts=[{'Source':'/private/fixture'}],
            State=dict(Status='running',Running=True,Paused=False,Dead=False,Restarting=False))
        image=dict(Id=container['Image'],Architecture=arch,Os='linux',Config=dict(Labels={
            'org.opencontainers.image.version':artifact['version'],
            'org.opencontainers.image.revision':artifact['revision']}))
        args=dict(component=role,platform=arch,container_id=container['Id'],container_name=container['Name'])
        return container,image,args

    def call(self,c,i,args):return observe_image(json.dumps(c).encode(),json.dumps(i).encode(),**args)

    def test_all_components_and_platforms_match_without_live_or_health_claim(self):
        for bundle in range(len(json.loads(CATALOG.read_text())['bundles'])):
            for role in COMPONENTS:
                for arch in ('arm64','amd64'):
                    with self.subTest(bundle=bundle,role=role,arch=arch):
                        c,i,args=self.fixture(role,arch,bundle);result=self.call(c,i,args)
                        self.assertEqual(result['result'],'matches_reviewed_image')
                        self.assertTrue(result['container_running'])
                        self.assertEqual(result['docker_health'],'not_reported')
                        for key in ('source_authenticated','runtime_health_verified','configuration_preservation_verified'):
                            self.assertFalse(result[key])
                        self.assertNotIn('PRIVATE',json.dumps(result));self.assertNotIn('fixture',json.dumps(result))

    def test_container_and_image_binding_cannot_be_swapped(self):
        c,i,args=self.fixture()
        for field,value in [('Id','b'*64),('Name','/foreign'),('Image','sha256:'+'b'*64)]:
            changed=copy.deepcopy(c);changed[field]=value
            with self.assertRaises(ImageObservationError):self.call(changed,i,args)
        foreign=self.fixture('person-b')[1]
        with self.assertRaises(ImageObservationError):self.call(c,foreign,args)

    def test_labels_or_manifest_digest_do_not_replace_image_configuration(self):
        c,i,args=self.fixture();a=json.loads(CATALOG.read_text())['bundles'][-1]['components']['person-a']
        for value in ('sha256:'+'f'*64,a['index_digest'],a['platforms']['arm64']):
            cc=copy.deepcopy(c);ii=copy.deepcopy(i);cc['Image']=value;ii['Id']=value
            with self.assertRaises(ImageObservationError):self.call(cc,ii,args)
        for key in ('org.opencontainers.image.version','org.opencontainers.image.revision'):
            ii=copy.deepcopy(i);ii['Config']['Labels'][key]='forged'
            with self.assertRaises(ImageObservationError):self.call(c,ii,args)

    def test_wrong_platform_and_manifest_substitution_fail_closed(self):
        c,i,args=self.fixture()
        for key,value in [('Architecture','amd64'),('Os','windows')]:
            ii=copy.deepcopy(i);ii[key]=value
            with self.assertRaises(ImageObservationError):self.call(c,ii,args)
        old=json.loads(CATALOG.read_text())['bundles'][0]['components']['person-a']
        c['Image']=old['platforms']['arm64'];i['Id']=c['Image']
        with self.assertRaises(ImageObservationError):self.call(c,i,args)

    def test_container_health_remains_separate_and_inactive_states_visible(self):
        c,i,args=self.fixture()
        for health in ('healthy','starting','unhealthy'):
            c['State']['Health']={'Status':health,'Log':[{'Output':'PRIVATE_SECRET'}]}
            result=self.call(c,i,args)
            self.assertEqual(result['docker_health'],health)
            self.assertFalse(result['runtime_health_verified'])
            self.assertNotIn('PRIVATE',json.dumps(result))
        c['State']['Paused']=True;c['State']['Status']='paused'
        self.assertFalse(self.call(c,i,args)['container_running'])

    def test_malformed_or_oversized_inspection_is_redacted(self):
        c,i,args=self.fixture()
        for raw in (b'PRIVATE_SECRET',b'{"Id":1,"Id":2}',b'['*2000,b'x'*(1024*1024+1),b'{"field":NaN}'):
            with self.assertRaises(ImageObservationError) as caught:observe_image(raw,json.dumps(i).encode(),**args)
            self.assertEqual(str(caught.exception),'Installed image observation unavailable or mismatched')
        c['State']['Running']=1
        with self.assertRaises(ImageObservationError):self.call(c,i,args)

    def test_missing_configuration_records_are_not_inferred_from_labels(self):
        c,i,args=self.fixture()
        catalog=json.loads(CATALOG.read_text())
        for bundle in catalog['bundles']:
            for artifact in bundle['components'].values(): artifact.pop('config_digests',None)
        with patch('cloud_image_observation.CATALOG') as source:
            source.read_text.return_value=json.dumps(catalog)
            with self.assertRaises(ImageObservationError):self.call(c,i,args)
