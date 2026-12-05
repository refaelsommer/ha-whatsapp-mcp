import copy
from pathlib import Path
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_backup_operation import ApprovedBackupOperation
from cloud_approved_recovery import ApprovedRecoveryCollection
import test_cloud_rollout_admin as admin_fixture


class BackupOperationTests(unittest.TestCase):
    def setUp(self):
        self.fixture=admin_fixture.AdminControllerTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f=self.fixture
        # This fake source is never invoked; acquisition is replaced below.
        self.source=object.__new__(ApprovedRecoveryCollection)
        self.source._dispatches={r:SimpleNamespace(consent=f.consent,approval=f.approval)
                                  for r in f.bindings}
        self.arguments=dict(token='private-token',backup_slug=f.approval.recovery_reference,
            bindings={r:dict(slug=value['slug'],version=f.snapshot['components'][r]['installed_version'])
                      for r,value in f.bindings.items()},directory='/private',location=None,
            created_after=1,created_before=2,password='private-password')
        self.operation=ApprovedBackupOperation(self.source,f.consent,f.approval,**self.arguments)
        self.addCleanup(self.operation.close)
        self.result=dict(result='backup_copy_read_verified',temporary_copy_removed=True,
            execution_authorized=False,recovery_verified=False,archive_sha256='a'*64)

    def approve(self):self.fixture.call('approve')

    def test_owner_consent_required_and_retries_do_not_repeat_acquisition(self):
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        def acquire(**kwargs):
            entered.set();self.assertTrue(release.wait(3));return self.result
        with patch('cloud_backup_operation.acquire_approved_backup_review',side_effect=acquire) as call:
            with self.assertRaises(ValueError):self.operation.start()
            call.assert_not_called();self.approve()
            self.assertEqual(self.operation.start()['state'],'running')
            self.assertTrue(entered.wait(3))
            self.assertEqual(self.operation.start()['state'],'running')
            self.fixture.controller._backup_operation=self.operation
            for action in ('advance','reconcile','standby'):
                self.assertEqual(self.fixture.call(action)['result'],'backup_review_in_progress')
            self.assertEqual(self.fixture.adapter.calls,[])
            release.set();self.assertTrue(self.operation._finished.wait(3))
            self.assertEqual(self.operation.start()['state'],'verified_copy')
            self.assertEqual(call.call_count,1)
        self.assertNotIn('private',str(self.operation.status()))
        record=self.operation.private_record();record['archive_sha256']='changed'
        self.assertEqual(self.operation.private_record()['archive_sha256'],'a'*64)
        self.assertIsNone(self.operation._arguments)

    def test_revocation_or_expiry_cancels_and_discards_result(self):
        for mode in ('revoke','expiry'):
            with self.subTest(mode=mode):
                # Each subcase needs separate consent and lifecycle state.
                fixture=BackupOperationTests();fixture.setUp()
                try:
                    fixture.approve();entered=threading.Event()
                    def acquire(**kwargs):
                        entered.set();self.assertTrue(kwargs['stop'].wait(3));return fixture.result
                    with patch('cloud_backup_operation.acquire_approved_backup_review',side_effect=acquire):
                        fixture.operation.start();self.assertTrue(entered.wait(3))
                        if mode=='revoke':fixture.fixture.call('revoke')
                        else:fixture.fixture.now[0]=1500
                        self.assertTrue(fixture.operation._finished.wait(3))
                    self.assertEqual(fixture.operation.status()['state'],'cancelled')
                    with self.assertRaises(ValueError):fixture.operation.private_record()
                finally:fixture.doCleanups()

    def test_close_waits_for_actual_cleanup_before_return(self):
        self.approve();entered=threading.Event();cleanup=threading.Event();closed=threading.Event()
        self.addCleanup(cleanup.set)
        def acquire(**kwargs):
            entered.set();self.assertTrue(kwargs['stop'].wait(3))
            self.assertTrue(cleanup.wait(3));return self.result
        with patch('cloud_backup_operation.acquire_approved_backup_review',side_effect=acquire):
            self.operation.start();self.assertTrue(entered.wait(3))
            closer=threading.Thread(target=lambda:(self.operation.close(),closed.set()))
            closer.start()
            self.assertFalse(closed.wait(.1))
            cleanup.set();self.assertTrue(closed.wait(3));closer.join()
        self.assertEqual(self.operation.status()['state'],'cancelled')
        with self.assertRaises(ValueError):self.operation.start()
        self.assertFalse(self.operation._worker.is_alive())
        self.assertFalse(self.operation._monitor.is_alive())

    def test_failure_is_redacted_and_not_retried(self):
        self.approve()
        with patch('cloud_backup_operation.acquire_approved_backup_review',side_effect=ValueError('private-password')) as call:
            self.operation.start();self.assertTrue(self.operation._finished.wait(3))
            self.assertEqual(self.operation.start()['state'],'failed')
            self.assertEqual(call.call_count,1)
        self.assertNotIn('private',str(self.operation.status()))
        with self.assertRaises(ValueError):self.operation.private_record()

    def test_abrupt_worker_exit_finishes_without_private_thread_exception(self):
        self.approve()
        with patch('cloud_backup_operation.acquire_approved_backup_review',side_effect=SystemExit('private-password')), \
                patch('threading.excepthook') as hook:
            self.operation.start();self.assertTrue(self.operation._finished.wait(3))
            self.operation.close()
            hook.assert_not_called()
        self.assertEqual(self.operation.status()['state'],'failed')
        self.assertIsNone(self.operation._arguments)
        self.assertFalse(self.operation._monitor.is_alive())

    def test_worker_start_failure_finishes_and_drops_operation_credentials(self):
        self.approve()
        with patch('threading.Thread.start',side_effect=RuntimeError('private-token')), \
                patch('cloud_backup_operation.acquire_approved_backup_review') as acquire:
            with self.assertRaisesRegex(ValueError,'^Backup review could not start$'):self.operation.start()
            acquire.assert_not_called()
        self.assertTrue(self.operation._finished.is_set())
        self.assertEqual(self.operation.status()['state'],'failed')
        self.assertIsNone(self.operation._arguments)
        self.operation.close()

    def test_monitor_start_failure_cancels_owned_worker_before_acquisition(self):
        self.approve();original=threading.Thread.start;checking=threading.Event()
        original_active=self.fixture.consent.is_active
        def active(approval):
            if threading.current_thread().name=='wa-backup-review':checking.set()
            return original_active(approval)
        def start(thread):
            if thread.name=='wa-backup-consent':
                self.assertTrue(checking.wait(3))
                raise RuntimeError('private-token')
            return original(thread)
        # Keep the actual consent lock held so the worker cannot begin I/O
        # before its monitor startup failure has signalled cancellation.
        with patch('threading.Thread.start',new=start), \
                patch.object(self.fixture.consent,'is_active',side_effect=active), \
                patch('cloud_backup_operation.acquire_approved_backup_review') as acquire:
            with self.fixture.journal.lock:
                with self.assertRaisesRegex(ValueError,'^Backup review could not start$'):self.operation.start()
            self.assertTrue(self.operation._finished.wait(3))
            self.operation.close()
        acquire.assert_not_called()
        self.assertTrue(self.operation._finished.is_set())
        self.assertFalse(self.operation._worker.is_alive())
        self.assertIsNone(self.operation._arguments)

    def complete_review(self):
        self.approve()
        with patch('cloud_backup_operation.acquire_approved_backup_review',return_value=self.result):
            self.operation.start();self.assertTrue(self.operation._finished.wait(3))

    def test_recheck_uses_original_selection_and_no_retained_password(self):
        with self.assertRaises(ValueError):self.operation.recheck('private-token')
        self.complete_review()
        self.arguments['bindings']['person-a']['version']='changed'
        report=dict(result='backup_metadata_and_hold_match',archive_content_reverified=False,
                    recovery_verified=False,execution_authorized=False)
        with patch('cloud_backup_operation.recheck_approved_backup_review',return_value=report) as recheck:
            self.assertEqual(self.operation.recheck('new-private-token'),report)
            args=recheck.call_args
            self.assertEqual(args.args,('new-private-token',))
            self.assertEqual(args.kwargs['backup_slug'],self.fixture.approval.recovery_reference)
            self.assertNotEqual(args.kwargs['bindings']['person-a']['version'],'changed')
            self.assertNotIn('password',args.kwargs)
            self.assertIs(args.kwargs['source'],self.source)
        self.assertIsNone(self.operation._arguments)
        self.fixture.call('revoke')
        with patch('cloud_backup_operation.recheck_approved_backup_review') as recheck:
            with self.assertRaises(ValueError):self.operation.recheck('private-token')
            recheck.assert_not_called()

    def test_close_drains_recheck_and_suppresses_its_late_result(self):
        self.complete_review()
        entered=threading.Event();release=threading.Event();closed=threading.Event();errors=[]
        self.addCleanup(release.set)
        def recheck(*args,**kwargs):
            entered.set();self.assertTrue(release.wait(3));return {'private':'never return'}
        def run():
            try:self.operation.recheck('private-token')
            except ValueError as error:errors.append(str(error))
        with patch('cloud_backup_operation.recheck_approved_backup_review',side_effect=recheck) as call:
            worker=threading.Thread(target=run);worker.start();self.assertTrue(entered.wait(3))
            with self.assertRaises(ValueError):self.operation.recheck('second-token')
            self.assertEqual(call.call_count,1)
            closer=threading.Thread(target=lambda:(self.operation.close(),closed.set()));closer.start()
            self.assertFalse(closed.wait(.1));release.set()
            worker.join(3);closer.join(3)
            self.assertFalse(worker.is_alive());self.assertTrue(closed.is_set())
        self.assertEqual(errors,['Backup continuity unavailable or changed'])
        self.assertIsNone(self.operation._record)

    def test_metadata_recheck_keeps_selection_and_consent_without_original_source(self):
        self.complete_review()
        report=dict(result='backup_metadata_match',held_source_continuity_verified=False,
                    recovery_verified=False,execution_authorized=False)
        with patch('cloud_backup_operation.recheck_backup_metadata',return_value=report) as check, \
             patch('cloud_backup_operation.recheck_approved_backup_review') as original:
            self.assertEqual(self.operation.recheck_metadata('new-token'),report)
            self.assertEqual(check.call_args.kwargs['backup_slug'],self.fixture.approval.recovery_reference)
            self.assertNotIn('source',check.call_args.kwargs)
            self.assertNotIn('password',check.call_args.kwargs)
            original.assert_not_called()
            self.fixture.call('revoke');check.reset_mock()
            with self.assertRaises(ValueError):self.operation.recheck_metadata('new-token')
            check.assert_not_called()

    def test_reviewed_backup_identity_and_versions_cannot_be_substituted(self):
        for field in ('backup_slug','bindings'):
            args=copy.deepcopy(self.arguments)
            if field=='backup_slug':args[field]='unreviewed'
            else:args[field]['person-a']['version']='unreviewed'
            with self.assertRaises(ValueError):
                ApprovedBackupOperation(self.source,self.fixture.consent,self.fixture.approval,**args)

    def test_controller_starts_bound_job_and_status_exposes_no_record(self):
        self.fixture.controller._backup_operation=self.operation
        with self.assertRaises(ValueError):self.fixture.call('backup_review')
        self.approve()
        with patch('cloud_backup_operation.acquire_approved_backup_review',return_value=self.result):
            self.assertEqual(self.fixture.call('backup_review')['result'],'backup_review_running')
            self.assertTrue(self.operation._finished.wait(3))
        self.assertEqual(self.fixture.controller.backup_status(actor_id='server_admin')['state'],'verified_copy')
        with self.assertRaises(ValueError):
            self.fixture.call('backup_review',dict(self.fixture.request,password='injected'))
