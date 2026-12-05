import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock, call

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_review_installation as cli
from cloud_artifact_check import COMPONENTS


class ReviewCommandTests(unittest.TestCase):
    def invoke(self,raw):
        output=io.StringIO()
        with patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(raw))),patch.object(sys,'stdout',output):
            code=cli.main()
        return code,output.getvalue()

    def test_private_configuration_wires_existing_collectors_without_exposing_it(self):
        with tempfile.TemporaryDirectory() as root:
            config=dict(supervisor_token='PRIVATE',bindings={r:dict(slug='fixture_'+r,repository='repo') for r in COMPONENTS},
                roots={},features={},key_directory=str(Path(root).resolve()),traversable_directories=False,
                docker=dict(socket_path='/private/engine.sock',owner_uid=0,api_version='v1.47',timeout=2,
                    bindings={r:dict(container_id='a'*64,image_id='sha256:'+'b'*64) for r in COMPONENTS}),
                platform='arm64',expected_bundles={r:'reviewed' for r in COMPONENTS},target_bundle='target')
            with patch.object(cli,'load_key',return_value=b'k'*32),patch.object(cli,'SupervisorInventoryTransport') as supervisor,patch.object(cli,'DockerInspectionTransport') as docker,patch.object(cli,'collect_preservation') as preserve,patch.object(cli,'collect_rollout_review') as review:
                def collect(request,inspection,bindings,image_bindings,**kw):
                    self.assertIs(request,supervisor.return_value);self.assertIs(inspection,docker.return_value)
                    self.assertEqual(bindings,config['bindings'])
                    self.assertEqual(image_bindings,config['docker']['bindings'])
                    kw['preservation']()
                    return dict(rollout={'result':'plan_prepared'},execution_authorized=False)
                review.side_effect=collect
                code,raw=self.invoke(json.dumps(config).encode())
                self.assertEqual(code,0);self.assertNotIn('PRIVATE',raw)
                preserve.assert_called_once_with(supervisor.return_value,config['bindings'],{}, {},b'k'*32,traversable_directories=False)
                self.assertIsNone(review.call_args.kwargs['account_health'])
                config['account_health']={r:dict(url='https://127.0.0.1:9443/internal/operator-health',token='PRIVATE_'+r,ca_pem='PRIVATE_CA')
                    for r in ('person-a','person-b')}
                a,b=Mock(),Mock()
                with patch.object(cli,'parse_health_bindings',return_value=({}, {'person-a':a,'person-b':b})) as health:
                    code,raw=self.invoke(json.dumps(config).encode())
                    self.assertEqual(code,0);self.assertNotIn('PRIVATE',raw)
                    self.assertEqual(json.loads(health.call_args.args[0]),
                        dict(version=1,accounts=config['account_health']))
                    self.assertEqual(review.call_args.kwargs['account_health'],{
                        'person-a':a.connection_status,'person-b':b.connection_status})
                config['account_health']['person-b']['token']=config['account_health']['person-a']['token']
                with patch.object(cli,'parse_health_bindings') as health:
                    code,raw=self.invoke(json.dumps(config).encode())
                    self.assertEqual(code,2);health.assert_not_called()


    def test_legacy_mcp_health_route_rejected_before_remote_requests(self):
        config=dict(supervisor_token='PRIVATE',bindings={},docker={},platform='arm64',
            expected_bundles={},target_bundle='target',
            observation_clients=dict(directory='/private',expected_profiles={}),
            account_health={role:dict(url='https://127.0.0.1:9443/mcp',
                token=role+'x'*32,ca_pem='PRIVATE_CA') for role in ('person-a','person-b')})
        with patch.object(cli,'SupervisorInventoryTransport') as supervisor, \
             patch.object(cli,'collect_rollout_review') as review:
            code,raw=self.invoke(json.dumps(config).encode())
            self.assertEqual(code,2);self.assertNotIn('PRIVATE',raw)
            supervisor.assert_not_called();review.assert_not_called()

    def test_remote_bindings_feed_review_without_local_files_or_fallback(self):
        config=dict(supervisor_token='PRIVATE',bindings={r:dict(slug='fixture_'+r,repository='repo') for r in COMPONENTS},
            observation_clients=dict(directory='/private/operator-observation',expected_profiles={r:'a'*64 for r in COMPONENTS}),
            docker=dict(socket_path='/private/engine.sock',owner_uid=0,api_version='v1.47',timeout=2,
                bindings={r:dict(container_id='a'*64,image_id='sha256:'+'b'*64) for r in COMPONENTS}),
            platform='arm64',expected_bundles={r:'reviewed' for r in COMPONENTS},target_bundle='target')
        with patch.object(cli,'load_key') as key,patch.object(cli,'collect_preservation') as local, \
             patch.object(cli,'SupervisorInventoryTransport') as supervisor,patch.object(cli,'DockerInspectionTransport'), \
             patch.object(cli,'open_preservation_collector') as factory,patch.object(cli,'collect_rollout_review') as review:
            collector=Mock();factory.return_value=collector
            def collect(*args,**kwargs):
                self.assertIs(kwargs['preservation'],collector)
                kwargs['preservation']();kwargs['preservation']()
                return dict(rollout={'result':'plan_prepared'},execution_authorized=False)
            review.side_effect=collect
            code,raw=self.invoke(json.dumps(config).encode())
            self.assertEqual(code,0);self.assertFalse(json.loads(raw)['execution_authorized'])
            self.assertNotIn('PRIVATE',raw);self.assertNotIn('/private/',raw)
            factory.assert_called_once_with(config['observation_clients']['directory'],supervisor.return_value,
                config['bindings'],config['observation_clients']['expected_profiles'])
            self.assertEqual(collector.call_count,2);key.assert_not_called();local.assert_not_called()
            factory.side_effect=ValueError('PRIVATE endpoint binding unavailable')
            review.reset_mock();code,raw=self.invoke(json.dumps(config).encode())
            self.assertEqual(code,2);self.assertNotIn('PRIVATE',raw)
            review.assert_not_called();key.assert_not_called();local.assert_not_called()

    def test_mixed_and_malformed_preservation_modes_fail_before_transport(self):
        common=dict(supervisor_token='PRIVATE',bindings={},docker={},platform='arm64',expected_bundles={},target_bundle='target')
        for value in (dict(common,observation_clients=None),dict(common,observation_clients={}),
                      dict(common,observation_clients={'directory':'/private','expected_profiles':{}},roots={}),
                      dict(common,observation_clients={'directory':'/private','expected_profiles':{},'token':'PRIVATE'})):
            with patch.object(cli,'SupervisorInventoryTransport') as supervisor,patch.object(cli,'open_preservation_collector') as factory:
                code,raw=self.invoke(json.dumps(value).encode())
                self.assertEqual(code,2);supervisor.assert_not_called();factory.assert_not_called()
                self.assertNotIn('PRIVATE',raw)

    def test_bad_private_input_is_generic_before_transports(self):
        for raw in (b'PRIVATE',b'x'*32769,b'{"docker":{},"docker":{}}'):
            with patch.object(cli,'SupervisorInventoryTransport') as transport:
                code,result=self.invoke(raw)
                self.assertEqual(code,2);transport.assert_not_called()
                self.assertNotIn('PRIVATE',result)
