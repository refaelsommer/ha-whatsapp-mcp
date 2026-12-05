import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_approved_recovery import ApprovedRecoveryCollection
from cloud_recovery_collection import RecoveryCollectionError
from cloud_account_observation import AccountObservationClient, ROLES
from cloud_remote_preservation import RemotePreservationCollector
from cloud_standby_dispatch import StandbyDispatch
import test_cloud_recovery_collection as fixtures


class ApprovedRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.RecoveryCollectionTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.dispatches={};observations={}
        for role,client in self.fixture.clients.items():
            # Unit bindings only; real approval RPC behavior is tested separately
            # in test_cloud_approved_hold_observation.py.
            sender=object.__new__(StandbyDispatch);sender.account=role;sender.profile=client.profile
            self.dispatches[role]=sender
            observations[role]=AccountObservationClient(role,client.profile,'o'*32,lambda *a:None)
        bindings={role:dict(slug='fixture_'+role,repository='fixture') for role in ROLES}
        self.preservation=RemotePreservationCollector(lambda *a:None,bindings,observations,b'k'*32)
        self.collector=ApprovedRecoveryCollection(self.fixture.clients,self.preservation,self.dispatches)
        self.evidence=dict(components={role:dict(maintenance_cycle_digest='c'*64,profile_digest=client.profile)
                                      for role,client in self.fixture.clients.items()},
                           parent_holds={role:dict(runtime_id='a'*64,approval_id='fixture') for role in ROLES})

    def test_brackets_sources_with_approved_evidence(self):
        with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence) as observe:
            result=self.collector()
        self.assertEqual(set(result),set(ROLES));self.assertEqual(observe.call_count,2)
        self.fixture.assert_released()

    def test_revocation_or_runtime_change_discards_and_releases(self):
        for mode in ('revoked','runtime','inventory'):
            after=copy.deepcopy(self.evidence)
            if mode=='runtime':after['parent_holds']['person-a']['runtime_id']='b'*64
            if mode=='inventory':after['components']['person-a']['protected_state_digest']='b'*64
            with patch.object(self.preservation,'observe_approved_holds',side_effect=[self.evidence,ValueError() if mode=='revoked' else after]):
                with self.assertRaises(RecoveryCollectionError):self.collector()
            self.fixture.assert_released()

    def test_session_rejects_hold_replacement_between_matching_file_collections(self):
        changed=copy.deepcopy(self.evidence)
        changed['parent_holds']['person-a']['runtime_id']='b'*64
        with patch.object(self.preservation,'observe_approved_holds',side_effect=[self.evidence,self.evidence,changed]):
            with self.assertRaises(RecoveryCollectionError):
                with self.collector.session() as collect:
                    self.assertEqual(set(collect()),set(ROLES))
                    collect()
        self.fixture.assert_released()
        self.assertEqual(len(self.fixture.calls),3)
        with self.assertRaises(RecoveryCollectionError):collect()

    def test_backup_adapter_keeps_one_session_across_both_sources(self):
        from cloud_backup_acquisition import acquire_approved_backup_review
        seen=[]
        def acquire(*args,**kwargs):
            self.assertIs(kwargs['require_data_coverage'],True)
            collect=kwargs['source_snapshot'];seen.append(collect)
            self.assertEqual(collect(),collect())
            return dict(recovery_verified=False,source_content_stable=True,required_content_verified=True,data_file_coverage_verified=True,directory_metadata_verified=True)
        with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence) as observe, \
             patch('cloud_backup_acquisition.acquire_backup_review',side_effect=acquire):
            value=acquire_approved_backup_review('token','fixture',{},source=self.collector,
                directory='/private',location='local',created_after=1,created_before=2,password='fixture')
        self.assertFalse(value['recovery_verified']);self.assertTrue(value['source_regular_file_coverage_verified'])
        self.assertEqual(observe.call_count,6)
        self.assertRegex(value['approved_source_binding_digest'],r'^[a-f0-9]{64}$')
        self.assertEqual(value['approved_maintenance_components'],self.evidence['components'])
        self.assertEqual(len(self.fixture.calls),6);self.fixture.assert_released()
        with self.assertRaises(RecoveryCollectionError):seen[0]()

    def test_backup_session_carries_frozen_private_device_bindings_across_both_observations(self):
        from cloud_backup_acquisition import acquire_approved_backup_review
        devices={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
        collector=ApprovedRecoveryCollection(self.fixture.clients,self.preservation,self.dispatches,
                                             expected_device_jids=devices)
        devices['person-a']='mutated'
        def acquire(*args,**kwargs):
            self.assertIs(kwargs['require_data_coverage'],True)
            first_snapshot=kwargs['source_snapshot']();second_snapshot=kwargs['source_snapshot']()
            self.assertEqual(first_snapshot,second_snapshot)
            self.assertTrue(first_snapshot['required_directories'])
            first=first_snapshot['required_files'];second=second_snapshot['required_files']
            self.assertEqual(first,second)
            self.assertEqual(first['person-a']['data/store/whatsapp.db']['device_jid'],'31600000001:7@s.whatsapp.net')
            self.assertEqual(first['person-b']['data/store/whatsapp.db']['device_jid'],devices['person-b'])
            return dict(recovery_verified=False,source_content_stable=True,required_content_verified=True,data_file_coverage_verified=True,directory_metadata_verified=True)
        with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence), \
             patch('cloud_backup_acquisition.acquire_backup_review',side_effect=acquire):
            value=acquire_approved_backup_review('token','fixture',{},source=collector,
                directory='/private',location='local',created_after=1,created_before=2,password='fixture',require_data_coverage=True)
        self.assertFalse(value['recovery_verified']);self.fixture.assert_released()
        self.assertEqual(len(self.fixture.calls),6)

    def test_approved_backup_cannot_opt_out_of_archive_coverage(self):
        from cloud_backup_acquisition import acquire_approved_backup_review,BackupAcquisitionError
        with patch.object(self.collector,'session') as session, patch('cloud_backup_acquisition.acquire_backup_review') as acquire:
            for value in (False,None,1,'true'):
                with self.assertRaises(BackupAcquisitionError):
                    acquire_approved_backup_review('token','fixture',{},source=self.collector,
                        directory='/private',location='local',created_after=1,created_before=2,
                        password='fixture',require_data_coverage=value)
            session.assert_not_called();acquire.assert_not_called()

    def test_approved_backup_rejects_missing_or_downgraded_archive_evidence(self):
        from cloud_backup_acquisition import acquire_approved_backup_review,BackupAcquisitionError
        for key in ('source_content_stable','required_content_verified','data_file_coverage_verified','directory_metadata_verified'):
            for value in (None,False,1):
                report=dict(source_content_stable=True,required_content_verified=True,data_file_coverage_verified=True,directory_metadata_verified=True)
                if value is None:report.pop(key)
                else:report[key]=value
                with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence), \
                     patch('cloud_backup_acquisition.acquire_backup_review',return_value=report):
                    with self.assertRaises(BackupAcquisitionError):
                        acquire_approved_backup_review('token','fixture',{},source=self.collector,
                            directory='/private',location='local',created_after=1,created_before=2,password='fixture')
        self.assertFalse(self.fixture.calls)

    def test_binding_is_private_stable_and_changes_with_hold_or_layout(self):
        with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence):
            first=self.collector.binding_digest()
            self.assertEqual(first,self.collector.binding_digest())
            self.assertRegex(first,r'^[a-f0-9]{64}$')
            self.evidence['parent_holds']['person-a']['runtime_id']='b'*64
            self.assertNotEqual(first,self.collector.binding_digest())
            self.evidence['parent_holds']['person-a']['runtime_id']='a'*64
            self.fixture.clients['person-a']._inventory_digest='d'*64
            self.assertNotEqual(first,self.collector.binding_digest())
            with self.collector.session():
                with self.assertRaises(RecoveryCollectionError):self.collector.binding_digest()
        self.assertFalse(self.fixture.calls)

    def test_private_binding_record_is_detached_and_omits_parent_and_device_ids(self):
        with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence):
            value=self.collector.binding_record()
            self.assertEqual(value['binding_digest'],self.collector.binding_digest())
            self.assertEqual(set(value),{'binding_digest','components'})
            self.assertEqual(value['components'],self.evidence['components'])
            value['components']['person-a']['maintenance_cycle_digest']='f'*64
            self.assertNotEqual(value['components'],self.evidence['components'])
            self.assertNotIn('runtime_id',str(value));self.assertNotIn('expected_device_jids',str(value))
            with self.collector.session():
                with self.assertRaises(RecoveryCollectionError):self.collector.binding_record()
        self.assertFalse(self.fixture.calls)

    def test_binding_failure_and_post_acquisition_drift_never_return_backup_evidence(self):
        from cloud_backup_acquisition import acquire_approved_backup_review,BackupAcquisitionError
        report=dict(source_content_stable=True,required_content_verified=True,
                    data_file_coverage_verified=True,directory_metadata_verified=True)
        with patch.object(self.preservation,'observe_approved_holds',return_value=self.evidence), \
             patch('cloud_backup_acquisition.acquire_backup_review',return_value=report):
            with patch.object(self.collector,'binding_record',side_effect=[
                    dict(binding_digest='a'*64,components={}),dict(binding_digest='b'*64,components={})]):
                with self.assertRaises(BackupAcquisitionError):
                    acquire_approved_backup_review('token','fixture',{},source=self.collector,
                        directory='/private',location='local',created_after=1,created_before=2,password='fixture')
            with patch.object(self.collector,'binding_record',side_effect=RecoveryCollectionError('private')):
                with self.assertRaises(BackupAcquisitionError):
                    acquire_approved_backup_review('token','fixture',{},source=self.collector,
                        directory='/private',location='local',created_after=1,created_before=2,password='fixture')

    def test_fresh_recheck_brackets_metadata_and_never_promotes_archive_integrity(self):
        from cloud_backup_acquisition import recheck_approved_backup_review,BackupAcquisitionError
        record=dict(result='backup_copy_read_verified',metadata_digest='a'*64,archive_sha256='b'*64,
            archive_bytes=512,approved_source_binding_digest='c'*64,
            **{key:True for key in ('authenticated_encryption_verified','temporary_copy_removed',
                'required_content_verified','source_content_stable','data_file_coverage_verified',
                'directory_metadata_verified','source_regular_file_coverage_verified')},
            **{key:False for key in ('source_authenticated','recovery_verified','execution_authorized','plaintext_written')})
        metadata=dict(protected=True,stable_across_reads=True,metadata_digest='a'*64,size_bytes=512)
        def run():
            return recheck_approved_backup_review('token','fixture',{},source=self.collector,record=record,
                location='local',created_after=1,created_before=2,clock=lambda:100,monotonic=lambda:10)
        with patch.object(self.collector,'binding_digest',return_value='c'*64) as binding, \
             patch('cloud_backup_acquisition.SupervisorBackupReviewTransport') as transport, \
             patch('cloud_backup_acquisition.collect_backup_review',return_value=metadata) as review:
            result=run()
            self.assertEqual(binding.call_count,2);self.assertEqual(review.call_count,1)
            self.assertEqual(result['observed_at'],100)
            self.assertIs(result['archive_content_reverified'],False)
            self.assertIs(result['recovery_verified'],False);self.assertIs(result['execution_authorized'],False)
            self.assertEqual(result['historical_archive_sha256'],'b'*64)
            for key,value in (('size_bytes',513),('metadata_digest','d'*64),('protected',False)):
                changed=dict(metadata);changed[key]=value;review.return_value=changed
                with self.assertRaises(BackupAcquisitionError):run()
            review.return_value=metadata
            binding.side_effect=['c'*64,'d'*64]
            with self.assertRaises(BackupAcquisitionError):run()
            binding.side_effect=None
            record['source_regular_file_coverage_verified']=False
            transport.reset_mock();review.reset_mock()
            with self.assertRaises(BackupAcquisitionError):run()
            transport.assert_not_called();review.assert_not_called()
            record['source_regular_file_coverage_verified']=True
            for delta in (-1,31):
                elapsed=[10]
                def delayed(*args,**kwargs):elapsed[0]+=delta;return metadata
                review.side_effect=delayed
                with self.assertRaises(BackupAcquisitionError):
                    recheck_approved_backup_review('token','fixture',{},source=self.collector,record=record,
                        location='local',created_after=1,created_before=2,clock=lambda:100,
                        monotonic=lambda:elapsed[0])
        self.assertFalse(self.fixture.calls)

    def test_missing_approval_prevents_any_job(self):
        with patch.object(self.preservation,'observe_approved_holds',side_effect=ValueError()):
            with self.assertRaises(RecoveryCollectionError):self.collector()
        self.assertFalse(self.fixture.calls)

    def test_metadata_only_recheck_does_not_require_replaced_parent_or_claim_custody(self):
        from cloud_backup_acquisition import recheck_backup_metadata,BackupAcquisitionError
        record=dict(result='backup_copy_read_verified',metadata_digest='a'*64,archive_sha256='b'*64,
            archive_bytes=512,approved_source_binding_digest='c'*64,
            **{key:True for key in ('authenticated_encryption_verified','temporary_copy_removed',
                'required_content_verified','source_content_stable','data_file_coverage_verified',
                'directory_metadata_verified','source_regular_file_coverage_verified')},
            **{key:False for key in ('source_authenticated','recovery_verified','execution_authorized','plaintext_written')})
        metadata=dict(protected=True,stable_across_reads=True,metadata_digest='a'*64,size_bytes=512)
        def run():
            return recheck_backup_metadata('token','fixture',{},record=record,location='local',
                created_after=1,created_before=2,clock=lambda:100,monotonic=lambda:10)
        with patch.object(self.collector,'binding_digest',side_effect=AssertionError('old parent')) as parent, \
             patch('cloud_backup_acquisition.SupervisorBackupReviewTransport'), \
             patch('cloud_backup_acquisition.collect_backup_review',return_value=metadata) as review:
            result=run()
            self.assertEqual(result['result'],'backup_metadata_match')
            for key in ('held_source_continuity_verified','archive_content_reverified',
                        'source_authenticated','recovery_verified','execution_authorized'):
                self.assertIs(result[key],False)
            parent.assert_not_called()
            for key,value in (('size_bytes',513),('metadata_digest','d'*64),('protected',False),
                              ('stable_across_reads',False)):
                review.return_value=dict(metadata,**{key:value})
                with self.assertRaises(BackupAcquisitionError):run()
            review.reset_mock();record['source_regular_file_coverage_verified']=False
            with self.assertRaises(BackupAcquisitionError):run()
            review.assert_not_called()

    def test_profile_mismatch_rejected_before_calls(self):
        self.dispatches['person-a'].profile='f'*64
        with self.assertRaises(RecoveryCollectionError):
            ApprovedRecoveryCollection(self.fixture.clients,self.preservation,self.dispatches)
        self.assertFalse(self.fixture.calls)


if __name__=='__main__':unittest.main()
