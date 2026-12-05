import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_operator_inspection_config import open_operator_inspection
from cloud_installation_inspection import RemoteInstallationInspection


class OperatorInspectionConfigTests(unittest.TestCase):
    def setUp(self):
        bundles=json.loads(CATALOG.read_text())['bundles'];self.old=bundles[0];target=bundles[-1]
        self.snapshot=dict(target_bundle=target['id'],components={r:dict(
            installed_version=self.old['components'][r]['version'],store_version=target['components'][r]['version'],available=True) for r in COMPONENTS})
        self.bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.config=dict(observation_directory='/private/observation',supervisor_directory='/private/supervisor',
            docker_directory='/private/docker',health_directory='/private/health',
            repositories=dict.fromkeys(COMPONENTS,'fixture'),expected_profiles=dict.fromkeys(COMPONENTS,'a'*64),
            expected_bundles=dict.fromkeys(COMPONENTS,self.old['id']),health_urls=dict.fromkeys(COMPONENTS[:2],'fixture'),
            docker_reviewed=dict(version=1,mode='name',socket_path='/private/docker.sock',owner_uid=0,api_version='v1.45',bindings={r:dict(container_name='/fixture_'+r,
                image_id=self.old['components'][r]['config_digests']['arm64']) for r in COMPONENTS}))
        # Construction uses real composition, with isolated private-loader boundaries.
        self.request=Mock();self.docker=Mock();self.preservation=Mock()
        self.clients={r:Mock() for r in COMPONENTS[:2]}
        self.supervisor=self.enterContext(patch('cloud_installation_inspection.load_operator_inventory',return_value=self.request))
        self.enterContext(patch('cloud_installation_inspection.load_operator_docker',return_value=self.docker))
        self.enterContext(patch('cloud_installation_inspection.load_operator_health',return_value=self.clients))
        self.preserve=self.enterContext(patch('cloud_installation_inspection.open_preservation_collector',return_value=self.preservation))

    def open(self,config=None,**changes):
        args=dict(snapshot=self.snapshot,bindings=self.bindings,platform='arm64');args.update(changes)
        return open_operator_inspection(self.config if config is None else config,**args)

    def test_reconstructs_real_inspection_bound_to_plan_without_calls(self):
        provider=self.open()
        self.assertIs(type(provider),RemoteInstallationInspection)
        hosts={r:dict(slug=self.bindings[r]['slug'],repository='fixture') for r in COMPONENTS}
        self.supervisor.assert_called_once_with('/private/supervisor',hosts)
        self.assertEqual(provider._bindings,hosts)
        self.assertEqual(provider._target,self.snapshot['target_bundle'])
        self.assertIs(provider._request,self.request)
        for value in (self.request,self.docker,self.preservation,*self.clients.values()):self.assertEqual(value.mock_calls,[])
        self.config['repositories']['person-a']='changed';self.bindings['person-a']['slug']='changed'
        self.assertEqual(provider._bindings,hosts)

    def test_wrong_bundle_architecture_and_account_image_rejected_before_load(self):
        for mutate in (lambda c:c['expected_bundles'].update({'person-a':'unknown'}),
                       lambda c:c['docker_reviewed']['bindings']['person-a'].update(image_id=self.old['components']['person-b']['config_digests']['arm64']),
                       lambda c:c['docker_reviewed']['bindings']['person-a'].update(image_id=self.old['components']['person-a']['config_digests']['amd64']),
                       lambda c:c['docker_reviewed'].update(mode='id')):
            changed=copy.deepcopy(self.config);mutate(changed)
            with self.assertRaises(ValueError):self.open(changed)
        self.supervisor.assert_not_called()

    def test_missing_unknown_and_non_private_configuration_denied(self):
        for key in self.config:
            changed=copy.deepcopy(self.config);del changed[key]
            with self.subTest(key=key),self.assertRaises(ValueError):self.open(changed)
        for changed in (dict(self.config,approval=True),dict(self.config,observation_directory='relative'),
                        dict(self.config,repositories={}),dict(self.config,expected_profiles=dict.fromkeys(COMPONENTS,'bad'))):
            with self.assertRaises(ValueError):self.open(changed)
        self.supervisor.assert_not_called()

    def test_invalid_saved_plan_is_not_substituted(self):
        for changes in (dict(platform='other'),dict(bindings={}),dict(snapshot={})):
            with self.assertRaises(ValueError):self.open(**changes)
        self.supervisor.assert_not_called()

    def test_loader_failure_is_sanitized_without_read_or_fallback(self):
        self.supervisor.side_effect=ValueError('private-details')
        with self.assertRaisesRegex(ValueError,'^Private operator inspection reconstruction unavailable$'):self.open()
        self.request.assert_not_called();self.preserve.assert_not_called()

    def private_fixture(self):
        import os
        import tempfile
        import cloud_operator_inspection_config as module
        from cloud_observation_service import _private_directory, _private_file
        root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve();root.chmod(0o700)
        self.enterContext(patch.object(module,'_private_directory',side_effect=lambda p:_private_directory(p,owner=os.geteuid())))
        self.enterContext(patch.object(module,'_private_file',side_effect=lambda p:_private_file(p,owner=os.geteuid())))
        return module,root/'inspection',dict(snapshot=self.snapshot,bindings=self.bindings,platform='arm64')

    def test_private_descriptor_roundtrip_has_no_provider_calls_or_authority(self):
        import hashlib
        module,directory,args=self.private_fixture()
        digest=module.initialize_inspection_configuration(directory,self.config,**args)
        path=directory/'inspection.json';before=path.read_bytes()
        self.assertEqual(digest,hashlib.sha256(before).hexdigest())
        self.assertEqual(directory.stat().st_mode&0o777,0o700)
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        restored=module.load_inspection_configuration(directory,digest,**args)
        self.assertEqual(restored,self.config)
        self.assertEqual(set(json.loads(before)),{'version','plan_fingerprint','configuration'})
        self.assertEqual(path.read_bytes(),before)
        self.supervisor.assert_not_called();self.preserve.assert_not_called()
        with self.assertRaises(ValueError):module.initialize_inspection_configuration(directory,self.config,**args)
        self.assertEqual(path.read_bytes(),before)

    def test_saved_descriptor_pin_and_plan_mismatch_are_rejected(self):
        import hashlib
        module,directory,args=self.private_fixture()
        digest=module.initialize_inspection_configuration(directory,self.config,**args)
        path=directory/'inspection.json';original=path.read_bytes()
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,'0'*64,**args)
        changed=copy.deepcopy(self.bindings);changed['person-a']['configuration_digest']='f'*64
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,digest,**dict(args,bindings=changed))
        value=json.loads(original);value['configuration']['repositories']['person-a']='changed'
        raw=json.dumps(value).encode();path.write_bytes(raw)
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,digest,**args)
        value['plan_fingerprint']='0'*64;raw=json.dumps(value).encode();path.write_bytes(raw)
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,hashlib.sha256(raw).hexdigest(),**args)
        self.assertEqual(path.read_bytes(),raw);self.supervisor.assert_not_called()

    def test_saved_descriptor_privacy_drift_and_partial_provision_are_preserved(self):
        import os
        module,directory,args=self.private_fixture()
        directory.mkdir(mode=0o700)
        with self.assertRaises(ValueError):module.initialize_inspection_configuration(directory,self.config,**args)
        self.assertEqual(list(directory.iterdir()),[]);directory.rmdir()
        digest=module.initialize_inspection_configuration(directory,self.config,**args)
        path=directory/'inspection.json';raw=path.read_bytes()
        path.chmod(0o644)
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,digest,**args)
        self.assertEqual(path.stat().st_mode&0o777,0o644)
        path.chmod(0o600)
        original=module._review
        def drift(*args):
            result=original(*args);path.write_bytes(raw+b' ');return result
        with patch.object(module,'_review',side_effect=drift):
            with self.assertRaises(ValueError):module.load_inspection_configuration(directory,digest,**args)
        path.write_bytes(raw);saved=path.with_name('saved.json');path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,digest,**args)
        path.unlink();os.link(saved,path)
        with self.assertRaises(ValueError):module.load_inspection_configuration(directory,digest,**args)
        self.supervisor.assert_not_called()
