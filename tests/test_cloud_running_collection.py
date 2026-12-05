import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_container_exit import _timestamp
from cloud_running_collection import collect_running_images, bind_running_images, RunningCollectionError


class RunningImagesTests(unittest.TestCase):
    def setUp(self):
        self.catalog = json.loads(CATALOG.read_text())['bundles']
        self.expected = {}; self.bindings = {}; self.containers = {}; self.images = {}; self.calls = []
        self.mutate = lambda role, count: None
        self.now = _timestamp('2026-12-04T11:00:00Z')
        for index, role in enumerate(COMPONENTS, 1):
            bundle = self.catalog[-1] if role == 'person-a' else self.catalog[0]
            artifact = bundle['components'][role]
            self.expected[role] = bundle['id']
            item = dict(container_id=str(index)*64, container_name='/fixture_'+role,
                image_id=artifact['config_digests']['arm64'], expected_started_at='2026-12-04T10:00:00Z')
            self.bindings[role] = item
            self.containers[role] = dict(Id=item['container_id'], Name=item['container_name'], Image=item['image_id'],
                Config={'Env':['PRIVATE']}, State=dict(Status='running',Running=True,Paused=False,Dead=False,
                Restarting=False,OOMKilled=False,Pid=index,Error='',StartedAt=item['expected_started_at']))
            self.images[role] = dict(Id=item['image_id'],Architecture='arm64',Os='linux',Config=dict(Labels={
                'org.opencontainers.image.version':artifact['version'],
                'org.opencontainers.image.revision':artifact['revision']}))
        outer = self
        class Transport:
            def inspect_container(self, role):
                outer.calls.append(('container',role))
                outer.mutate(role,outer.calls.count(('container',role)))
                return json.dumps(outer.containers[role]).encode()
            def inspect_image(self, role):
                outer.calls.append(('image',role))
                return json.dumps(outer.images[role]).encode()
        self.transport = Transport()

    def collect(self, **kw):
        return collect_running_images(self.transport,self.bindings,platform='arm64',expected_bundles=self.expected,
            wall_clock=kw.pop('wall_clock',lambda:self.now),monotonic_clock=kw.pop('monotonic_clock',lambda:100),**kw)

    def test_explicit_mixed_upgrade_snapshot_without_health_or_private_data(self):
        result = self.collect()
        self.assertEqual(len(self.calls),9)
        self.assertTrue(result['stable_across_reads'])
        for role in COMPONENTS:
            self.assertEqual(result['components'][role]['bundle'],self.expected[role])
        for key in ('runtime_health_verified','source_authenticated','live_barrier_verified','execution_authorized'):
            self.assertFalse(result[key])
        for secret in ('PRIVATE','fixture_','Pid','StartedAt'):
            self.assertNotIn(secret,json.dumps(result))

    def test_restart_pid_or_state_change_invalidates_entire_result(self):
        baseline = copy.deepcopy(self.containers)
        for key,value in [('StartedAt','2026-12-04T10:01:00Z'),('Pid',999),('Running',False),('OOMKilled',True)]:
            self.calls=[];self.containers=copy.deepcopy(baseline)
            def mutate(role,count):
                if role=='person-a' and count==2:self.containers[role]['State'][key]=value
            self.mutate=mutate
            with self.subTest(key=key),self.assertRaises(RunningCollectionError):self.collect()
            self.assertEqual(len(self.calls),7)

    def test_invalid_expected_identity_rejected_before_io(self):
        for key,value in [('image_id','sha256:'+'0'*64),('expected_started_at','invalid')]:
            baseline=copy.deepcopy(self.bindings);self.bindings['gateway'][key]=value
            with self.assertRaises(RunningCollectionError):self.collect()
            self.assertEqual(self.calls,[]);self.bindings=baseline
        self.expected['gateway']='foreign'
        with self.assertRaises(RunningCollectionError):self.collect()
        self.assertEqual(self.calls,[])

    def test_deadlines_and_private_transport_error(self):
        for ticks in ([100,99],[100,30_000_000_101]):
            clock=iter(ticks)
            with self.assertRaises(RunningCollectionError):self.collect(monotonic_clock=lambda:next(clock))
        def fail(role,count):raise OSError('PRIVATE')
        self.mutate=fail
        with self.assertRaises(RunningCollectionError) as error:self.collect()
        self.assertNotIn('PRIVATE',str(error.exception))


class RunningBindingTests(unittest.TestCase):
    setUp = RunningImagesTests.setUp
    def bind(self, **kwargs):
        return bind_running_images(self.transport,
            {role:item['container_name'] for role,item in self.bindings.items()},
            platform='arm64', expected_bundles=self.expected,
            wall_clock=lambda:self.now,
            monotonic_clock=kwargs.pop('monotonic_clock',lambda:100), **kwargs)

    def test_acquires_exact_private_bindings_without_replacing_existing_state(self):
        original=copy.deepcopy(self.bindings)
        self.containers['person-a']['Id']='a'*64
        self.containers['person-a']['State']['StartedAt']='2026-12-04T10:30:00Z'
        result=self.bind()
        self.assertEqual(result['bindings']['person-a']['container_id'],'a'*64)
        self.assertEqual(self.bindings,original)
        self.assertEqual(len(self.calls),12)
        self.assertFalse(result['report']['execution_authorized'])
        self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertNotIn('fixture_',json.dumps(result['report']))

    def test_replacement_during_binding_fails_instead_of_following_it(self):
        for field,value in [('Id','a'*64),('Pid',999),('StartedAt','2026-12-04T10:30:00Z')]:
            self.setUp()
            def mutate(role,count):
                if role=='person-a' and count==2:
                    target=self.containers[role] if field=='Id' else self.containers[role]['State']
                    target[field]=value
            self.mutate=mutate
            with self.subTest(field=field),self.assertRaises(RunningCollectionError):self.bind()

    def test_foreign_names_images_and_unknown_target_fail(self):
        for field,value in [('Name','/foreign'),('Image','sha256:'+'0'*64)]:
            self.setUp();self.containers['person-a'][field]=value
            with self.assertRaises(RunningCollectionError):self.bind()
        self.setUp();self.expected['person-a']='foreign'
        with self.assertRaises(RunningCollectionError):self.bind()
        self.assertEqual(self.calls,[])

    def test_total_deadline_includes_initial_binding_reads(self):
        ticks=iter([0,1,2,3,4,5,6,30_000_000_001])
        with self.assertRaises(RunningCollectionError):self.bind(monotonic_clock=lambda:next(ticks))
