from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_installation_inspection import RemoteInstallationInspection


class RemoteInspectionTests(unittest.TestCase):
    def test_copies_trusted_bindings_and_collects_fresh_without_startup_requests(self):
        request,docker=Mock(),Mock();bindings={'person-a':{'slug':'fixture'}};images={'person-a':{'image_id':'reviewed'}}
        expected={'person-a':'bundle'};profiles={'person-a':'a'*64};preserve=Mock()
        with patch('cloud_installation_inspection.open_preservation_collector',return_value=preserve) as load,patch('cloud_installation_inspection.collect_rollout_review') as collect:
            provider=RemoteInstallationInspection('/private',request,docker,bindings,images,
                platform='arm64',expected_profiles=profiles,expected_bundles=expected,target_bundle='target')
            request.assert_not_called();collect.assert_not_called()
            bindings['person-a']['slug']='changed';images['person-a']['image_id']='changed';expected['person-a']='changed'
            provider();provider()
            self.assertEqual(collect.call_count,2)
            args=collect.call_args
            self.assertEqual(args.args[2]['person-a']['slug'],'fixture')
            self.assertEqual(args.args[3]['person-a']['image_id'],'reviewed')
            self.assertEqual(args.kwargs['expected_bundles']['person-a'],'bundle')
            self.assertIs(args.kwargs['preservation'],preserve)

    def test_saved_inspection_providers_compose_offline_and_keep_read_only_request(self):
        request,docker,preserve=Mock(),Mock(),Mock()
        clients={role:Mock() for role in ('person-a','person-b')}
        bindings={'fixture':'trusted'}
        with patch('cloud_installation_inspection.load_operator_inventory',return_value=request) as supervisor, \
             patch('cloud_installation_inspection.load_operator_docker',return_value=docker), \
             patch('cloud_installation_inspection.load_operator_health',return_value=clients), \
             patch('cloud_installation_inspection.open_preservation_collector',return_value=preserve) as preservation, \
             patch('cloud_installation_inspection.collect_rollout_review') as collect:
            provider=RemoteInstallationInspection('/observation',None,None,bindings,{},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target',
                supervisor_directory='/supervisor',docker_directory='/docker',docker_reviewed={},
                health_directory='/health',health_urls={})
            supervisor.assert_called_once_with('/supervisor',bindings)
            self.assertIs(preservation.call_args.args[1],request)
            for client in clients.values():self.assertEqual(client.mock_calls,[])
            request.assert_not_called();self.assertEqual(docker.mock_calls,[]);collect.assert_not_called()
            provider()
            self.assertIs(collect.call_args.args[0],request)
            self.assertIs(collect.call_args.args[1],docker)
            with self.assertRaises(ValueError):
                RemoteInstallationInspection('/observation',Mock(),docker,bindings,{},
                    platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target',
                    supervisor_directory='/supervisor')
            self.assertEqual(supervisor.call_count,1)

    def test_private_docker_configuration_loads_without_requests(self):
        docker=Mock();review={'fixture':'reviewed'}
        with patch('cloud_installation_inspection.load_operator_docker',return_value=docker) as load, \
             patch('cloud_installation_inspection.open_preservation_collector'), \
             patch('cloud_installation_inspection.collect_rollout_review') as collect:
            provider=RemoteInstallationInspection('/private',Mock(),None,{}, {},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target',
                docker_directory='/docker',docker_reviewed=review)
            load.assert_called_once_with('/docker',review)
            self.assertEqual(docker.mock_calls,[])
            provider()
            self.assertIs(collect.call_args.args[1],docker)
            load.reset_mock()
            for extra in (dict(docker_directory='/docker'),dict(docker_reviewed=review),
                          dict(docker_directory='/docker',docker_reviewed=review)):
                with self.assertRaises(ValueError):
                    RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},platform='arm64',
                        expected_profiles={},expected_bundles={},target_bundle='target',**extra)
            load.assert_not_called()

    def test_explicit_health_configuration_loads_offline_and_rejects_conflicts(self):
        clients={role:Mock() for role in ('person-a','person-b')}
        urls={role:'reviewed-'+role for role in clients}
        with patch('cloud_installation_inspection.load_operator_health',return_value=clients) as load, \
             patch('cloud_installation_inspection.open_preservation_collector'), \
             patch('cloud_installation_inspection.collect_rollout_review') as collect:
            provider=RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target',
                health_directory='/health',health_urls=urls)
            load.assert_called_once_with('/health',urls)
            for client in clients.values():client.connection_status.assert_not_called()
            provider()
            self.assertEqual(collect.call_args.kwargs['account_health'],
                {role:client.connection_status for role,client in clients.items()})
            load.reset_mock()
            for extra in (dict(health_directory='/health'),dict(health_urls=urls),
                          dict(health_directory='/health',health_urls=urls,account_health={})):
                with self.assertRaises(ValueError):
                    RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},platform='arm64',
                        expected_profiles={},expected_bundles={},target_bundle='target',**extra)
            load.assert_not_called()

    def test_maintenance_observations_bracket_review_and_deny_cycle_drift(self):
        from cloud_artifact_check import COMPONENTS
        from cloud_rollout_review import RolloutReviewError
        cycles=dict.fromkeys(COMPONENTS,'e'*64)
        preserve=Mock();events=[]
        evidence=dict(components={'fixture':'stable'},live_barrier_verified=False,execution_authorized=False)
        def held(*args):events.append('held');return evidence.copy()
        preserve.observe_held.side_effect=held
        def collect(*args,**kwargs):events.append('review');return {'execution_authorized':False}
        with patch('cloud_installation_inspection.open_preservation_collector',return_value=preserve), \
             patch('cloud_installation_inspection.collect_rollout_review',side_effect=collect):
            provider=RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target',
                maintenance_cycles=cycles,supervised_roles=('person-a',))
            self.assertEqual(events,[])
            result=provider()
            self.assertEqual(events,['held','review','held'])
            self.assertFalse(result['held_account_observations']['live_barrier_verified'])
            cycles['person-a']='f'*64
            self.assertEqual(preserve.observe_held.call_args.args[0]['person-a'],'e'*64)
            preserve.observe_held.side_effect=[evidence,dict(components={'fixture':'changed'})]
            with self.assertRaises(RolloutReviewError):provider()

    def test_missing_bindings_do_not_fall_back_or_collect(self):
        with patch('cloud_installation_inspection.open_preservation_collector',side_effect=ValueError('unavailable')),patch('cloud_installation_inspection.collect_rollout_review') as collect:
            with self.assertRaises(ValueError):RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target')
            collect.assert_not_called()


class FreshInspectionTests(unittest.TestCase):
    def setUp(self):
        from test_cloud_rollout_review import RolloutReviewTests
        self.fixture=RolloutReviewTests()
        self.fixture.setUp()
        self.names={role:item['container_name'] for role,item in self.fixture.images.items()}

    def provider(self, **kwargs):
        f=self.fixture
        with patch('cloud_installation_inspection.open_preservation_collector',return_value=f.preservation):
            return RemoteInstallationInspection('/private',f.request,f.docker,f.bindings,None,
                platform='arm64',expected_profiles={},expected_bundles={role:f.old['id'] for role in f.bindings},
                target_bundle=f.target['id'],container_names=self.names,
                clock=lambda:f.now,monotonic=lambda:f.tick,**kwargs)

    def test_real_collectors_reacquire_without_caching_or_authority(self):
        provider=self.provider();f=self.fixture
        self.assertEqual(f.calls,[])
        first=provider()
        f.containers['person-a']['Id']='a'*64
        f.containers['person-a']['State']['StartedAt']='2026-12-04T10:30:00Z'
        second=provider()
        self.assertEqual(first['components']['person-a']['artifact'],second['components']['person-a']['artifact'])
        self.assertIsNone(provider._images)
        for key in ('source_authenticated','runtime_health_verified','recovery_verified','execution_authorized'):
            self.assertFalse(second[key])
        self.assertNotIn('fixture_',str(second))
        self.assertNotIn('PRIVATE',str(second))

    def test_explicit_held_mode_collects_images_and_state_without_calling_stopped_backend(self):
        from cloud_rollout_review import RolloutReviewError
        f=self.fixture;cycles={role:'e'*64 for role in f.bindings}
        evidence=dict(components={role:dict(maintenance_cycle_digest='e'*64) for role in f.bindings},
                      live_barrier_verified=False,execution_authorized=False)
        preserve=Mock(side_effect=f.preservation);preserve.observe_held.return_value=evidence
        probes={role:Mock(side_effect=ConnectionError('backend deliberately stopped')) for role in ('person-a','person-b')}
        with patch('cloud_installation_inspection.open_preservation_collector',return_value=preserve):
            provider=RemoteInstallationInspection('/private',f.request,f.docker,f.bindings,None,
                platform='arm64',expected_profiles={},expected_bundles={role:f.old['id'] for role in f.bindings},
                target_bundle=f.target['id'],container_names=self.names,clock=lambda:f.now,monotonic=lambda:f.tick,
                account_health=probes,maintenance_cycles=cycles,maintenance_only=True)
        report=provider()
        self.assertEqual(report['inspection_mode'],'maintenance_held')
        self.assertFalse(report['account_connection_health_observed'])
        self.assertNotIn('account_connection_health',report)
        for key in ('runtime_health_verified','recovery_verified','execution_authorized'):self.assertFalse(report[key])
        self.assertEqual(preserve.observe_held.call_count,2)
        for probe in probes.values():probe.assert_not_called()
        with self.assertRaises(RolloutReviewError):self.provider(account_health=probes)()
        self.assertEqual(probes['person-a'].call_count,1)
        preserve.observe_held.side_effect=[evidence,dict(components={'changed':True})]
        with self.assertRaises(RolloutReviewError):provider()

    def test_maintenance_only_cannot_silently_disable_health_without_hold_bindings(self):
        with patch('cloud_installation_inspection.open_preservation_collector') as load:
            with self.assertRaises(ValueError):
                RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},platform='arm64',
                    expected_profiles={},expected_bundles={},target_bundle='target',maintenance_only=True)
            load.assert_not_called()

    def test_conflicting_binding_sources_rejected_before_private_loading(self):
        with patch('cloud_installation_inspection.open_preservation_collector') as load:
            with self.assertRaises(ValueError):
                RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},platform='arm64',
                    expected_profiles={},expected_bundles={},target_bundle='target',container_names=self.names)
            load.assert_not_called()

    def test_restart_during_review_is_not_rebound(self):
        from cloud_rollout_review import RolloutReviewError
        provider=self.provider();f=self.fixture
        def change():f.containers['person-a']['Id']='a'*64
        f.change=change
        with self.assertRaises(RolloutReviewError):provider()

    def test_total_budget_spans_binding_and_review(self):
        from cloud_rollout_review import RolloutReviewError
        provider=self.provider();f=self.fixture
        original=f.docker.inspect_container
        reads=[0]
        def inspect(role):
            reads[0]+=1
            # Acquisition takes 20 seconds; review itself needs another 20.
            if reads[0] in (1,10):f.tick+=20
            return original(role)
        f.docker.inspect_container=inspect
        with self.assertRaises(RolloutReviewError):provider()

    def test_review_failure_does_not_cache_partial_bindings(self):
        from cloud_rollout_review import RolloutReviewError
        provider=self.provider();f=self.fixture
        original=f.containers['gateway']['Image']
        f.containers['gateway']['Image']='sha256:'+'0'*64
        with self.assertRaises(RolloutReviewError):provider()
        self.assertIsNone(provider._images)
        f.containers['gateway']['Image']=original
        self.assertEqual(provider()['result'],'rollout_review_collected')


if __name__=='__main__':unittest.main()
