import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_review import collect_rollout_review, RolloutReviewError
from cloud_preservation_collection import collect_configuration_digests


class RolloutReviewTests(unittest.TestCase):
    def setUp(self):
        self.catalog=json.loads(CATALOG.read_text())['bundles']
        self.old,self.target=self.catalog[0],self.catalog[-1]
        self.now=1796382000
        self.tick=100
        self.bindings={role:dict(slug='fixture_'+role,repository='fixture_repo') for role in COMPONENTS}
        self.images={};self.raw_images={};self.containers={};self.calls=[];self.preserve_count=0
        self.change=lambda:None
        for i,role in enumerate(COMPONENTS,1):
            a=self.old['components'][role]
            b=dict(container_id=str(i)*64,container_name='/fixture_'+role,
                image_id=a['config_digests']['arm64'],expected_started_at='2026-12-04T10:00:00Z')
            self.images[role]=b
            self.containers[role]=dict(Id=b['container_id'],Name=b['container_name'],Image=b['image_id'],
                State=dict(Status='running',Running=True,Paused=False,Dead=False,Restarting=False,
                    OOMKilled=False,Pid=i,Error='',StartedAt=b['expected_started_at']))
            self.raw_images[role]=dict(Id=b['image_id'],Architecture='arm64',Os='linux',Config=dict(Labels={
                'org.opencontainers.image.version':a['version'],'org.opencontainers.image.revision':a['revision']}))
        outer=self
        class Docker:
            def inspect_container(self,role):return json.dumps(outer.containers[role]).encode()
            def inspect_image(self,role):return json.dumps(outer.raw_images[role]).encode()
        self.docker=Docker()

    def request(self,method,path,body):
        self.calls.append((method,path,body))
        role=next(role for role,b in self.bindings.items() if b['slug'] in path)
        data=dict(self.bindings[role],installed=True,available=True,state='started',
            version=self.old['components'][role]['version'],version_latest=self.target['components'][role]['version'],
            options={'token':'PRIVATE'})
        return json.dumps(dict(result='ok',data=data)).encode()

    def preservation(self):
        self.preserve_count+=1
        self.change()
        def read(role,slug):
            return json.dumps(dict(component=role,**self.bindings[role],options={'secret':'PRIVATE'},
                system_options={'protected':True},protected_state={'file':'PRIVATE'})).encode()
        return collect_configuration_digests(read,self.bindings,b'k'*32,clock=lambda:self.now)

    def collect(self,preservation=None):
        return collect_rollout_review(self.request,self.docker,self.bindings,self.images,platform='arm64',
            expected_bundles={role:self.old['id'] for role in COMPONENTS},target_bundle=self.target['id'],
            preservation=preservation or self.preservation,clock=lambda:self.now,monotonic=lambda:self.tick)

    def test_join_real_collectors_without_authority_or_raw_configuration(self):
        result=self.collect()
        self.assertEqual(result['rollout']['result'],'plan_prepared')
        self.assertEqual(len(self.calls),12)
        self.assertEqual(self.preserve_count,2)
        self.assertEqual(result['artifact_review']['result'],'matches_reviewed_bundle')
        for key in ('source_authenticated','configuration_completeness_verified','runtime_health_verified',
                    'recovery_verified','maintenance_verified','execution_authorized'):
            self.assertFalse(result[key])
        self.assertNotIn('PRIVATE',json.dumps(result));self.assertNotIn('fixture_',json.dumps(result))

    def test_configuration_drift_between_passes_is_rejected(self):
        def preserve():
            value=self.preservation()
            if self.preserve_count==2:value['components']['person-b']['configuration_digest']='f'*64
            return value
        with self.assertRaises(RolloutReviewError):self.collect(preserve)

    def test_restart_during_preservation_is_rejected_by_final_image_read(self):
        def change():self.containers['person-a']['State']['StartedAt']='2026-12-04T10:01:00Z'
        self.change=change
        with self.assertRaises(RolloutReviewError):self.collect()

    def test_old_preservation_and_total_deadline_rejected(self):
        def old():
            value=self.preservation();value['observed_at']-=31;return value
        with self.assertRaises(RolloutReviewError):self.collect(old)
        def slow():
            value=self.preservation();self.tick+=31;return value
        with self.assertRaises(RolloutReviewError):self.collect(slow)

    def test_store_version_and_image_disagreement_rejected(self):
        original=self.request
        def mismatched(method,path,body):
            value=json.loads(original(method,path,body))
            value['data']['version']=self.target['components'][next(r for r in COMPONENTS if r in path)]['version']
            return json.dumps(value).encode()
        self.request=mismatched
        with self.assertRaises(RolloutReviewError):self.collect()

    def test_pid_change_between_complete_image_collections_is_rejected(self):
        def change():self.containers['person-a']['State']['Pid']=999
        self.change=change
        with self.assertRaises(RolloutReviewError):self.collect()

    def test_second_preservation_cannot_reuse_first_pass_timestamp(self):
        saved=[]
        def cached():
            if not saved:
                saved.append(self.preservation())
                self.now+=2
            return saved[0]
        with self.assertRaises(RolloutReviewError):self.collect(cached)
