import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

SCRIPTS=Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0,str(SCRIPTS))
from cloud_backup_acquisition import acquire_backup_review, private_backup_stage, reconcile_backup_staging, BackupAcquisitionError


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.root.chmod(0o700)
        self.payload=b'synthetic-encrypted-placeholder';self.digest=hashlib.sha256(self.payload).hexdigest()
        self.bound={r:dict(slug=r,version='fixture') for r in ('person-a','person-b','gateway')}
        self.metadata=dict(protected=True,size_bytes=len(self.payload),metadata_digest='a'*64,observed_at=1)
        self.calls=[]
    def run_review(self, *, fail=None,required=None,source=None,stop=None,require_data_coverage=False,snapshot=None,directories=None):
        outer=self
        class Download:
            def __init__(self,*args,**kwargs):outer.calls.append(('download_init',args,kwargs))
            def download_to(self,sink,**kwargs):
                sink.write(outer.payload)
                if fail=='cancel_download':kwargs['stop'].set()
                if fail=='download':raise OSError('private secret')
                return dict(archive_sha256=outer.digest,archive_bytes=len(outer.payload))
        def verify(path,slug,bound,digest,**kwargs):
            outer.calls.append(('verify',slug,bound,digest))
            self.assertEqual(path.read_bytes(),self.payload)
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            if stop is not None:self.assertIs(kwargs['stop'],stop)
            if fail=='worker':raise ValueError('private password')
            self.assertEqual(kwargs['required_files'],required)
            self.assertIs(kwargs['require_data_coverage'],require_data_coverage)
            self.assertEqual(kwargs.get('required_directories'),directories)
            return dict(archive_sha256=self.digest,archive_bytes=len(self.payload),components={},authenticated_encryption_verified=True,
                required_content_verified=required is not None and fail!='content_evidence',
                data_file_coverage_verified=False if fail=='coverage_evidence' else require_data_coverage,
                directory_metadata_verified=directories is not None and fail!='directory_evidence')
        snapshots=[dict(self.metadata),dict(self.metadata)]
        if fail=='drift':snapshots[1]['metadata_digest']='b'*64
        if fail=='unprotected':snapshots[0]['protected']=False
        with patch('cloud_backup_acquisition.SupervisorBackupReviewTransport'),patch('cloud_backup_acquisition.collect_backup_review',side_effect=snapshots),patch('cloud_backup_acquisition.SupervisorBackupDownloadTransport',Download),patch('cloud_backup_acquisition.verify_backup_in_worker',verify):
            return acquire_backup_review('x'*32,'fixture',self.bound,directory=self.root,location=None,created_after=1,created_before=2,password='synthetic-password',required_files=None if source or snapshot else required,source_manifest=source,source_snapshot=snapshot,stop=stop,require_data_coverage=require_data_coverage)
    def assert_clean(self):
        self.assertEqual([p.name for p in self.root.iterdir()],['.backup-review.lock'])
    def test_cancelled_download_cleans_copy_and_skips_verification(self):
        stop=threading.Event()
        with self.assertRaises(BackupAcquisitionError):self.run_review(fail='cancel_download',stop=stop)
        self.assert_clean();self.assertFalse(any(call[0]=='verify' for call in self.calls))

    def test_cancellation_binding_reaches_verification(self):
        self.run_review(stop=threading.Event());self.assert_clean()

    def test_composes_hash_binding_and_removes_success_copy(self):
        result=self.run_review();self.assert_clean()
        self.assertTrue(result['temporary_copy_removed']);self.assertFalse(result['recovery_verified'])
        self.assertNotIn('password',json.dumps(result));self.assertNotIn(str(self.root),json.dumps(result))
        self.assertEqual(self.calls[1],('verify','fixture',self.bound,self.digest))
    def test_required_content_manifest_reaches_worker_and_missing_evidence_cleans_up(self):
        required={r:{'data/state':dict(size=1,sha256='a'*64)} for r in self.bound}
        result=self.run_review(required=required);self.assert_clean()
        self.assertTrue(result['required_content_verified']);self.assertFalse(result['recovery_verified'])
        with self.assertRaises(BackupAcquisitionError):self.run_review(required=required,fail='content_evidence')
        self.assert_clean()

    def test_data_coverage_is_forwarded_and_unproven_results_are_rejected_after_cleanup(self):
        required={r:{'data/state':dict(size=1,sha256='a'*64)} for r in self.bound}
        result=self.run_review(required=required,require_data_coverage=True)
        self.assertIs(result['data_file_coverage_verified'],True);self.assert_clean()
        with self.assertRaises(BackupAcquisitionError):
            self.run_review(required=required,require_data_coverage=True,fail='coverage_evidence')
        self.assert_clean()
        self.calls.clear()
        with self.assertRaises(BackupAcquisitionError):self.run_review(require_data_coverage=True)
        self.assertEqual(self.calls,[])

    def test_source_directory_snapshot_is_frozen_forwarded_and_rechecked_before_cleanup(self):
        import copy
        files={r:{'data/state':dict(size=1,sha256='a'*64)} for r in self.bound}
        dirs={r:{'data':dict(uid=0,gid=0,mode=0o700),'data/empty':dict(uid=65532,gid=65532,mode=0o700)} for r in self.bound}
        snapshot=dict(required_files=files,required_directories=dirs);calls=[]
        def source():calls.append(True);return copy.deepcopy(snapshot)
        value=self.run_review(required=files,snapshot=source,directories=dirs,require_data_coverage=True)
        self.assertEqual(calls,[True,True]);self.assertTrue(value['directory_metadata_verified']);self.assert_clean()
        for key in ('uid','gid','mode','missing'):
            calls.clear()
            def drift():
                calls.append(True);value=copy.deepcopy(snapshot)
                if len(calls)==2:
                    if key=='missing':del value['required_directories']['person-b']['data/empty']
                    else:value['required_directories']['person-b']['data/empty'][key]=0o755 if key=='mode' else 0
                return value
            with self.assertRaises(BackupAcquisitionError):
                self.run_review(required=files,snapshot=drift,directories=dirs,require_data_coverage=True)
            self.assertEqual(calls,[True,True]);self.assert_clean()
        with self.assertRaises(BackupAcquisitionError):
            self.run_review(required=files,snapshot=source,directories=dirs,require_data_coverage=True,fail='directory_evidence')
        self.assert_clean()
        self.calls.clear();calls.clear()
        with self.assertRaises(BackupAcquisitionError):self.run_review(required=files,snapshot=source,directories=dirs)
        self.assertEqual(self.calls,[]);self.assertEqual(calls,[])

    def test_fresh_source_manifest_brackets_acquisition_and_detects_drift(self):
        import copy
        required={r:{'data/state':dict(size=1,sha256='a'*64),'data/state-wal':{'absent':True}} for r in self.bound}
        calls=[]
        def source():calls.append(True);return copy.deepcopy(required)
        result=self.run_review(required=required,source=source)
        self.assertEqual(calls,[True,True]);self.assertTrue(result['source_content_stable'])
        self.assertFalse(result['source_authenticated']);self.assertFalse(result['recovery_verified'])
        self.assert_clean()
        for change in ('hash','absence','unavailable'):
            calls.clear()
            def drift():
                calls.append(True);value=copy.deepcopy(required)
                if len(calls)==2:
                    if change=='hash':value['person-b']['data/state']['sha256']='b'*64
                    elif change=='absence':value['person-b']['data/state-wal']=dict(size=1,sha256='b'*64)
                    else:raise ValueError('PRIVATE source failure')
                return value
            with self.subTest(change=change),self.assertRaises(BackupAcquisitionError):
                self.run_review(required=required,source=drift)
            self.assert_clean()

    def test_conflicting_source_manifest_inputs_deny_before_io(self):
        with patch('cloud_backup_acquisition.SupervisorBackupReviewTransport') as transport:
            with self.assertRaises(BackupAcquisitionError):
                acquire_backup_review('x'*32,'fixture',self.bound,directory=self.root,location=None,
                    created_after=1,created_before=2,password='fixture',required_files={},source_manifest=lambda:{})
            transport.assert_not_called()
            self.assertEqual(list(self.root.iterdir()),[])

    def test_removes_partial_worker_and_metadata_failures(self):
        for failure in ('download','worker','drift','unprotected'):
            with self.subTest(failure=failure),self.assertRaises(BackupAcquisitionError) as error:self.run_review(fail=failure)
            self.assertEqual(str(error.exception),'Bound backup acquisition unavailable or inconsistent');self.assert_clean()
    def test_cleanup_failure_cannot_return_success(self):
        original=os.unlink
        def refuse_stage(path,**kwargs):
            if str(path).endswith('.tar'):
                raise OSError('private cleanup detail')
            return original(path,**kwargs)
        with patch('cloud_backup_acquisition.os.unlink',side_effect=refuse_stage):
            with self.assertRaises(BackupAcquisitionError) as error:self.run_review()
        self.assertEqual(str(error.exception),'Bound backup acquisition unavailable or inconsistent')
        self.assertEqual(len([p for p in self.root.iterdir() if p.suffix=='.tar']),1)
        with private_backup_stage(self.root):pass
        self.assert_clean()

    def test_startup_reconciles_without_creating_archive_or_using_network(self):
        stale=self.root/('.backup-review-'+'a'*32+'.tar')
        stale.write_bytes(b'synthetic abandoned');stale.chmod(0o600)
        with patch('cloud_backup_acquisition.SupervisorBackupReviewTransport',side_effect=AssertionError('network')),patch('cloud_backup_acquisition.uuid.uuid4',side_effect=AssertionError('new archive')):
            report=reconcile_backup_staging(self.root)
            self.assertEqual(report['removed_copies'],1)
            self.assertEqual(reconcile_backup_staging(self.root)['removed_copies'],0)
        self.assert_clean()
        with private_backup_stage(self.root):
            with self.assertRaises(BackupAcquisitionError):reconcile_backup_staging(self.root)

    def test_active_stage_cannot_be_reaped(self):
        with private_backup_stage(self.root) as (path,sink):
            sink.write(b'active');sink.flush()
            with self.assertRaises(BlockingIOError):
                with private_backup_stage(self.root):pass
            self.assertEqual(path.read_bytes(),b'active')
        self.assert_clean()
    def test_crashed_stage_reaped_on_next_entry(self):
        code='import sys,os;sys.path.insert(0,sys.argv[1]);from cloud_backup_acquisition import private_backup_stage\nwith private_backup_stage(sys.argv[2]) as (path,sink):\n sink.write(b"synthetic abandoned bytes");sink.flush();os._exit(7)'
        child=subprocess.run([sys.executable,'-B','-c',code,str(SCRIPTS),str(self.root)],capture_output=True)
        self.assertEqual(child.returncode,7)
        stale=[p for p in self.root.iterdir() if p.suffix=='.tar'];self.assertEqual(len(stale),1)
        with private_backup_stage(self.root) as (path,sink):
            self.assertFalse(stale[0].exists());self.assertTrue(path.exists())
        self.assert_clean()
    def test_unsafe_directory_and_foreign_entries_are_preserved(self):
        foreign=self.root/'unrelated';foreign.write_bytes(b'keep')
        with self.assertRaises(ValueError):
            with private_backup_stage(self.root):pass
        self.assertEqual(foreign.read_bytes(),b'keep');foreign.unlink()
        link=self.root/('.backup-review-'+'a'*32+'.tar');link.symlink_to('/nonexistent')
        with self.assertRaises(ValueError):
            with private_backup_stage(self.root):pass
        self.assertTrue(link.is_symlink());link.unlink()
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            with private_backup_stage(self.root):pass


if __name__=='__main__':unittest.main()
