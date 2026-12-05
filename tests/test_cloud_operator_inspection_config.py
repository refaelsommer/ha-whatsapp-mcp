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

    def test_backup_held_comparison_binds_journal_stable_material_and_late_consent(self):
        from types import SimpleNamespace
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_operator_inspection_config import RolloutPhaseInspection
        journal,_,target=self.phase_fixture();provider=RolloutPhaseInspection(self.config,target,journal)
        baseline={r:dict(profile_digest='a'*64,maintenance_cycle_digest='e'*64,
            protected_state_digest='d'*64,inventory_digest='c'*64,
            maintenance=dict(phase='held',active=0,supervision_active=0,unknown=0)) for r in COMPONENTS}
        # Only the private-operation boundary is mocked; no provider call can
        # create approval or access actual sources in this comparison test.
        backup=object.__new__(ApprovedBackupOperation);backup.consent=SimpleNamespace(journal=journal)
        backup.private_record=Mock(side_effect=lambda:dict(approved_maintenance_components=copy.deepcopy(baseline)))
        report=dict(inspection_mode='maintenance_held',account_connection_health_observed=False,
            held_account_observations=dict(components=copy.deepcopy(baseline)),execution_authorized=False)
        with patch.object(provider,'inspect_held',return_value=report) as inspect:
            result=provider.inspect_backup_held(backup,supervised_roles=('person-a',))
            self.assertTrue(result['backup_maintenance_baseline_matched']);self.assertFalse(result['execution_authorized'])
            inspect.assert_called_once_with(dict.fromkeys(COMPONENTS,'e'*64),supervised_roles=('person-a',),reconcile_role=None)
            self.assertEqual(backup.private_record.call_count,2)
            for key in ('maintenance_cycle_digest','protected_state_digest','inventory_digest'):
                changed=copy.deepcopy(report);changed['held_account_observations']['components']['person-b'][key]='f'*64
                inspect.return_value=changed
                with self.assertRaises(ValueError):provider.inspect_backup_held(backup)
            for authority in (True,None,0):
                inspect.return_value=dict(report,execution_authorized=authority)
                with self.assertRaises(ValueError):provider.inspect_backup_held(backup)
            inspect.return_value=report
            backup.private_record.side_effect=[dict(approved_maintenance_components=baseline),ValueError('revoked')]
            with self.assertRaisesRegex(ValueError,'^Backup-bound held inspection unavailable or changed$'):
                provider.inspect_backup_held(backup)
            backup.consent.journal=object();inspect.reset_mock()
            with self.assertRaises(ValueError):provider.inspect_backup_held(backup)
            inspect.assert_not_called()

    def test_backup_continuity_brackets_inspection_and_rejects_drift_and_expiry(self):
        from types import SimpleNamespace
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_operator_inspection_config import RolloutPhaseInspection
        journal,_,target=self.phase_fixture();provider=RolloutPhaseInspection(self.config,target,journal)
        backup=object.__new__(ApprovedBackupOperation)
        now=[100]
        backup.consent=SimpleNamespace(journal=journal,clock=lambda:now[0])
        record=dict(metadata_digest='a'*64,archive_sha256='b'*64,approved_source_binding_digest='c'*64)
        backup.private_record=Mock(side_effect=lambda:copy.deepcopy(record))
        metadata=dict(result='backup_metadata_match',observed_at=100,metadata_digest='a'*64,
            historical_archive_sha256='b'*64,approved_source_binding_digest='c'*64,
            **dict.fromkeys(('held_source_continuity_verified','archive_content_reverified',
                            'source_authenticated','recovery_verified','execution_authorized'),False))
        events=[]
        backup.recheck_metadata=Mock(side_effect=lambda token:(events.append('metadata'),copy.deepcopy(metadata))[1])
        report=dict(observed_at=100,backup_maintenance_baseline_matched=True,execution_authorized=False,
            components={r:dict(configuration_digest=journal.spec['bindings'][r]['configuration_digest']) for r in COMPONENTS})
        def inspect(*args,**kwargs):events.append('held');return dict(report)
        with patch.object(provider,'inspect_backup_held',side_effect=inspect) as held:
            result=provider.inspect_backup_continuity(backup,'private-token')
            self.assertEqual(events,['metadata','held','metadata'])
            self.assertTrue(result['backup_metadata_continuity_verified'])
            self.assertTrue(result['reviewed_configuration_preserved'])
            self.assertFalse(result['execution_authorized'])
            for change in ({'metadata_digest':'d'*64},{'execution_authorized':True},{'observed_at':99}):
                backup.recheck_metadata.side_effect=[dict(metadata),dict(metadata,**change)]
                with self.assertRaises(ValueError):provider.inspect_backup_continuity(backup,'private-token')
            backup.recheck_metadata.side_effect=lambda token:dict(metadata)
            for role in COMPONENTS:
                changed=copy.deepcopy(report);changed['components'][role]['configuration_digest']='f'*64
                held.side_effect=lambda *args,**kwargs:changed
                with self.assertRaises(ValueError):provider.inspect_backup_continuity(backup,'private-token')
            for delta in (-1,31):
                now[0]=100
                def delayed(*args,**kwargs):now[0]+=delta;return dict(report)
                held.side_effect=delayed
                with self.assertRaises(ValueError):provider.inspect_backup_continuity(backup,'private-token')
            now[0]=100;held.side_effect=inspect
            with patch('time.monotonic',side_effect=[10,41]):
                with self.assertRaises(ValueError):provider.inspect_backup_continuity(backup,'private-token')
            backup.private_record.side_effect=[copy.deepcopy(record),ValueError('revoked secret')]
            with self.assertRaisesRegex(ValueError,'^Backup and held-state continuity unavailable or changed$'):
                provider.inspect_backup_continuity(backup,'private-token')
            backup.consent.journal=object();held.reset_mock()
            with self.assertRaises(ValueError):provider.inspect_backup_continuity(backup,'private-token')
            held.assert_not_called()

    def test_replacement_parent_requires_exact_backup_client_phase_and_late_consent(self):
        from types import SimpleNamespace
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_standby_transport import StandbyClient
        from cloud_operator_inspection_config import RolloutPhaseInspection
        for state in ('pending','claimed','waiting','verify','unknown'):
            journal,backend,target=self.phase_fixture();role=COMPONENTS[0]
            provider=RolloutPhaseInspection(self.config,target,journal)
            client=StandbyClient(role,'a'*64,'c'*32,Mock());client._runtime='d'*64
            backup=object.__new__(ApprovedBackupOperation)
            backup.consent=SimpleNamespace(journal=journal);backup.approval=object()
            sender=SimpleNamespace(journal=journal,consent=backup.consent,approval=backup.approval,
                _request=client.request,runtime='d'*64)
            backup.source=SimpleNamespace(_dispatches={role:sender})
            backup.private_record=Mock(return_value={'private':'baseline'})
            if state!='pending':journal.claim(role,backend.observe(self.bindings[role]['slug'])['observation'])
            if state in ('waiting','verify'):
                journal.record_job(role,'job_test')
                if state=='verify':journal.record_result(role,'job_test','succeeded')
            if state=='unknown':journal.record_unknown(role)
            saved=journal.status()
            with patch.object(client,'inspect_replacement',return_value='bound-client') as inspect:
                if state=='verify':
                    self.assertEqual(provider.inspect_replacement_parent(backup,client),'bound-client')
                    inspect.assert_called_once_with(previous_runtime='d'*64,target_profile='b'*64)
                    backup.private_record.side_effect=[{'private':'baseline'},ValueError('expired secret')]
                    with self.assertRaisesRegex(ValueError,'^Approved replacement parent inspection unavailable or changed$'):
                        provider.inspect_replacement_parent(backup,client)
                else:
                    with self.assertRaises(ValueError):provider.inspect_replacement_parent(backup,client)
                    inspect.assert_not_called()
                if state=='unknown':
                    self.assertEqual(provider.inspect_replacement_parent(backup,client,reconcile_role=role),'bound-client')
                    inspect.reset_mock();sender._request=Mock()
                    with self.assertRaises(ValueError):provider.inspect_replacement_parent(backup,client,reconcile_role=role)
                    inspect.assert_not_called()
            self.assertEqual(journal.status(),saved)

    def test_replacement_preparation_composes_evidence_callback_and_durable_dispatch_without_send(self):
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_standby_callbacks import StandbyCallbacks
        from cloud_standby_transport import StandbyClient
        from cloud_rollout_consent import RolloutConsent
        from cloud_rollout_executor import MaintenanceApproval
        from cloud_operator_inspection_config import RolloutPhaseInspection
        journal,_,target=self.phase_fixture();provider=RolloutPhaseInspection(self.config,target,journal)
        backup=object.__new__(ApprovedBackupOperation)
        backup.approval=MaintenanceApproval('fixture',journal.fingerprint,'recovery',900,1500,True)
        backup.consent=RolloutConsent(journal,clock=lambda:1000)
        backup.private_record=Mock(return_value={'private':'baseline'})
        callbacks=object.__new__(StandbyCallbacks);callbacks._approval=backup.approval
        callbacks._directory=Path(next(row[2] for row in journal.db.execute('PRAGMA database_list') if row[1]=='main')).parent
        callbacks.replace_parent=Mock()
        transport=Mock()
        client=StandbyClient('person-a','a'*64,'c'*32,transport);client._runtime='d'*64
        replacement=StandbyClient('person-a','b'*64,'c'*32,transport);replacement._runtime='e'*64
        evidence=dict(backup_metadata_continuity_verified=True,backup_maintenance_baseline_matched=True,
            reviewed_configuration_preserved=True,execution_authorized=False)
        with patch.object(provider,'inspect_backup_continuity',return_value=evidence) as inspect, \
             patch.object(provider,'inspect_replacement_parent',return_value=replacement):
            dispatcher=provider.prepare_replacement_standby(backup,client,callbacks,'private-token')
            inspect.assert_called_once_with(backup,'private-token',supervised_roles=('person-a',))
            callbacks.replace_parent.assert_called_once_with(replacement,previous_runtime='d'*64)
            self.assertIs(dispatcher.journal,journal);self.assertIs(dispatcher.consent,backup.consent)
            self.assertEqual(dispatcher.runtime,'e'*64)
            self.assertIsNone(dispatcher._row());transport.assert_not_called()
            callbacks.replace_parent.reset_mock()
            backup.private_record.side_effect=ValueError('expired')
            with self.assertRaises(ValueError):provider.prepare_replacement_standby(backup,client,callbacks,'private-token')
            callbacks.replace_parent.assert_not_called()
            backup.private_record.side_effect=None
            inspect.return_value=dict(evidence,execution_authorized=True)
            with self.assertRaises(ValueError):provider.prepare_replacement_standby(backup,client,callbacks,'private-token')
            callbacks.replace_parent.assert_not_called()

    def test_approved_maintenance_brackets_current_holds_and_rejects_changed_custody(self):
        from types import SimpleNamespace
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_standby_dispatch import StandbyDispatch
        from cloud_operator_inspection_config import RolloutPhaseInspection
        journal,_,target=self.phase_fixture();provider=RolloutPhaseInspection(self.config,target,journal)
        backup=object.__new__(ApprovedBackupOperation)
        backup.consent=SimpleNamespace(journal=journal,clock=lambda:1000);backup.approval=object()
        backup.private_record=Mock(return_value={'private':'verified'})
        senders={}
        for role in COMPONENTS:
            sender=object.__new__(StandbyDispatch)
            sender.journal=journal;sender.consent=backup.consent;sender.approval=backup.approval
            sender.account=role;sender.profile='a'*64;sender.runtime='d'*64
            sender.observe_approved_hold=Mock(return_value=dict(runtime_id=sender.runtime,phase='held'))
            senders[role]=sender
        backup.source=SimpleNamespace(_dispatches=dict(senders))
        report=dict(reviewed_configuration_preserved=True,backup_metadata_continuity_verified=True,
            backup_maintenance_baseline_matched=True,execution_authorized=False,
            held_account_observations=dict(components={r:dict(profile_digest='a'*64) for r in COMPONENTS}))
        with patch.object(provider,'inspect_backup_continuity',return_value=report):
            result=provider.inspect_approved_maintenance(backup,'private-token',senders)
            self.assertTrue(result['approved_maintenance_custody_verified'])
            self.assertFalse(result['execution_authorized'])
            for sender in senders.values():self.assertEqual(sender.observe_approved_hold.call_count,2)
            senders['person-b'].observe_approved_hold.side_effect=[dict(runtime_id='d'*64,phase='held'),dict(runtime_id='e'*64,phase='held')]
            with self.assertRaises(ValueError):provider.inspect_approved_maintenance(backup,'private-token',senders)
            senders['person-b'].observe_approved_hold.side_effect=None
            for sender in senders.values():sender.observe_approved_hold.reset_mock()
            senders['gateway'].approval=object()
            with self.assertRaises(ValueError):provider.inspect_approved_maintenance(backup,'private-token',senders)
            for sender in senders.values():sender.observe_approved_hold.assert_not_called()

    def test_executor_evidence_requires_complete_fresh_custody_without_live_health_claim(self):
        from types import SimpleNamespace
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_operator_inspection_config import RolloutPhaseInspection,ApprovedMaintenanceExecutorEvidence
        journal,_,target=self.phase_fixture();inspection=RolloutPhaseInspection(self.config,target,journal)
        backup=object.__new__(ApprovedBackupOperation)
        backup.consent=SimpleNamespace(journal=journal,clock=lambda:1000)
        backup.approval=SimpleNamespace(recovery_reference='fixture-recovery')
        backup.private_record=Mock(return_value={'private':'verified'})
        provider=ApprovedMaintenanceExecutorEvidence(inspection,backup,'private-token',dict.fromkeys(COMPONENTS,object()))
        flags=('approved_maintenance_custody_verified','reviewed_configuration_preserved',
            'backup_metadata_continuity_verified','backup_maintenance_baseline_matched')
        report=dict(observed_at=1000,inspection_mode='maintenance_held',account_connection_health_observed=False,
            execution_authorized=False,**dict.fromkeys(flags,True),components={r:dict(
                artifact=journal.expected[r]['before'],configuration_digest=journal.spec['bindings'][r]['configuration_digest'],
                inventory=dict(installed=True,state='started',installed_version=journal.expected[r]['before']['version'],
                    auto_update=False,available=True,store_version=journal.expected[r]['after']['version'])) for r in COMPONENTS})
        slug=journal.spec['bindings'][COMPONENTS[0]]['slug']
        with patch.object(inspection,'inspect_approved_maintenance',return_value=report) as collect:
            self.assertEqual(provider.preflight(slug,'fixture-recovery'),dict(observed_at=1000,
                recovery_reference='fixture-recovery',recovery_verified=True,jobs_quiescent=True))
            observation=provider.observe(slug)['observation']
            self.assertNotIn('healthy',observation)
            self.assertEqual(observation['readiness_mode'],'maintenance_held')
            journal._observation(COMPONENTS[0],observation,after=False)
            for flag in flags:
                collect.return_value=dict(report,**{flag:False})
                with self.assertRaises(ValueError):provider.preflight(slug,'fixture-recovery')
            changed=copy.deepcopy(report);changed['components']['person-b']['inventory']['auto_update']=True
            collect.return_value=changed
            with self.assertRaises(ValueError):provider.preflight(slug,'fixture-recovery')
            collect.return_value=dict(report,observed_at=999)
            with self.assertRaises(ValueError):provider.observe(slug)
            collect.return_value=report;collect.reset_mock()
            for bad_slug,reference in (('foreign','fixture-recovery'),(slug,'other')):
                with self.assertRaises(ValueError):provider.preflight(bad_slug,reference)
            collect.assert_not_called()
            backup.private_record.side_effect=ValueError('revoked secret')
            with self.assertRaisesRegex(ValueError,'^Approved maintenance preflight unavailable$'):
                provider.preflight(slug,'fixture-recovery')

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
