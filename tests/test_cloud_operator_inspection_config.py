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

    def phase_fixture(self):
        import tempfile
        from cloud_rollout_journal import RolloutJournal
        from test_cloud_rollout_executor import FakeHA
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        journal=RolloutJournal(root/'journal',self.snapshot,self.bindings,'arm64');self.addCleanup(journal.close)
        target=next(b for b in json.loads(CATALOG.read_text())['bundles'] if b['id']==self.snapshot['target_bundle'])
        config=copy.deepcopy(self.config)
        for role in COMPONENTS:
            config['expected_bundles'][role]=target['id'];config['expected_profiles'][role]='b'*64
            config['docker_reviewed']['bindings'][role]['image_id']=target['components'][role]['config_digests']['arm64']
        return journal,FakeHA(journal,[1000]),config

    def test_mixed_phase_selects_exact_before_and_after_images_without_requests(self):
        from cloud_operator_inspection_config import open_rollout_phase_inspection
        journal,backend,target=self.phase_fixture()
        with patch('cloud_operator_docker_config.load_operator_docker') as saved, \
                patch('cloud_operator_docker_config._transport',return_value=self.docker) as transport:
            selected=[]
            for role in COMPONENTS:
                initial=open_rollout_phase_inspection(self.config,target,journal)
                self.assertEqual(initial._expected,{r:target['expected_bundles'][r] if r in selected else self.old['id'] for r in COMPONENTS})
                slug=self.bindings[role]['slug'];journal.claim(role,backend.observe(slug)['observation'])
                journal.record_job(role,'job_'+role);journal.record_result(role,'job_'+role,'succeeded')
                selected.append(role)
                provider=open_rollout_phase_inspection(self.config,target,journal)
                self.assertEqual(provider._expected,{r:target['expected_bundles'][r] if r in selected else self.old['id'] for r in COMPONENTS})
                expected={r:(target if r in selected else self.config)['docker_reviewed']['bindings'][r] for r in COMPONENTS}
                self.assertEqual(transport.call_args.args[0]['bindings'],expected)
                self.assertEqual(self.preserve.call_args.args[-1],{r:('b' if r in selected else 'a')*64 for r in COMPONENTS})
                backend.current[role]=journal.expected[role]['after']
                journal.verify(role,backend.observe(slug)['observation'])
            saved.assert_called_with('/private/docker',self.config['docker_reviewed'])
        self.request.assert_not_called();self.docker.assert_not_called();self.preservation.assert_not_called()

    def test_phase_uncertainty_never_loads_or_guesses_an_image(self):
        from cloud_operator_inspection_config import open_rollout_phase_inspection
        for state in ('claimed','waiting','unknown','failed'):
            journal,backend,target=self.phase_fixture();role=COMPONENTS[0]
            journal.claim(role,backend.observe(self.bindings[role]['slug'])['observation'])
            if state=='unknown':journal.record_unknown(role)
            if state in ('waiting','failed'):journal.record_job(role,'job_fixture')
            if state=='failed':journal.record_result(role,'job_fixture','failed')
            with self.subTest(state=state),patch('cloud_operator_docker_config.load_operator_docker') as loader:
                with self.assertRaises(ValueError):open_rollout_phase_inspection(self.config,target,journal)
                loader.assert_not_called()

    def test_phase_provider_freezes_descriptors_and_reconstructs_each_read(self):
        from cloud_operator_inspection_config import RolloutPhaseInspection
        journal,_,target=self.phase_fixture();before=copy.deepcopy(self.config);after=copy.deepcopy(target)
        provider=RolloutPhaseInspection(self.config,target,journal)
        self.config['expected_profiles']['person-a']='changed';target['expected_profiles']['person-b']='changed'
        reader=Mock(return_value={'synthetic':'read'})
        with patch('cloud_operator_inspection_config.open_rollout_phase_inspection',return_value=reader) as factory:
            self.assertEqual(provider(),{'synthetic':'read'});provider()
            self.assertEqual(factory.call_count,2)
            factory.assert_called_with(before,after,journal)
            self.assertEqual(reader.call_count,2)

    def test_explicit_unknown_target_probe_is_current_role_only_and_never_records_success(self):
        from cloud_operator_inspection_config import open_rollout_phase_inspection
        journal,backend,target=self.phase_fixture();role=COMPONENTS[0]
        journal.claim(role,backend.observe(self.bindings[role]['slug'])['observation']);journal.record_unknown(role)
        saved=journal.status()
        with patch('cloud_operator_docker_config.load_operator_docker') as loader, \
                patch('cloud_operator_docker_config._transport',return_value=self.docker) as transport:
            with self.assertRaises(ValueError):open_rollout_phase_inspection(self.config,target,journal)
            loader.assert_not_called()
            for selected in (COMPONENTS[1],COMPONENTS[2],'foreign',True):
                with self.assertRaises(ValueError):open_rollout_phase_inspection(self.config,target,journal,reconcile_role=selected)
            loader.assert_not_called()
            provider=open_rollout_phase_inspection(self.config,target,journal,reconcile_role=role)
            self.assertEqual(provider._expected,{r:target['expected_bundles'][r] if r==role else self.old['id'] for r in COMPONENTS})
            self.assertEqual(transport.call_args.args[0]['bindings'][role],target['docker_reviewed']['bindings'][role])
        self.assertEqual(journal.status(),saved)
        self.request.assert_not_called();self.docker.assert_not_called()

    def test_target_probe_does_not_treat_pending_or_live_jobs_as_unknown(self):
        from cloud_operator_inspection_config import open_rollout_phase_inspection
        journal,backend,target=self.phase_fixture();role=COMPONENTS[0]
        with patch('cloud_operator_docker_config.load_operator_docker') as loader:
            for state in ('pending','claimed','waiting','failed'):
                if state=='claimed':journal.claim(role,backend.observe(self.bindings[role]['slug'])['observation'])
                if state=='waiting':journal.record_job(role,'fixture_job')
                if state=='failed':journal.record_result(role,'fixture_job','failed')
                with self.subTest(state=state),self.assertRaises(ValueError):
                    open_rollout_phase_inspection(self.config,target,journal,reconcile_role=role)
            loader.assert_not_called()

    def test_phase_cannot_change_endpoints_names_or_select_unreviewed_target(self):
        from cloud_operator_inspection_config import open_rollout_phase_inspection
        journal,_,target=self.phase_fixture()
        for mutate in (lambda c:c.update(observation_directory='/other'),
                       lambda c:c['docker_reviewed'].update(socket_path='/other.sock'),
                       lambda c:c['docker_reviewed']['bindings']['person-a'].update(container_name='/other'),
                       lambda c:c['expected_bundles'].update({'person-a':self.old['id']})):
            changed=copy.deepcopy(target);mutate(changed)
            with patch('cloud_operator_docker_config.load_operator_docker') as loader:
                with self.assertRaises(ValueError):open_rollout_phase_inspection(self.config,changed,journal)
                loader.assert_not_called()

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
