from recovery_directory_fixture import directories as fixture_directories
import threading
import time
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_recovery import AccountRecoverySource
from cloud_recovery_inventory import recovery_inventory
from cloud_protected_inventory import FEATURES
from cloud_recovery_jobs import RecoveryJobs,RecoveryJobsError


class RecoveryJobsTests(unittest.TestCase):
    def owner(self,role='person-a',**kwargs):
        features=dict.fromkeys(FEATURES,False)
        profile=recovery_inventory(role,features,'a'*64)['profile_digest']
        source=AccountRecoverySource('/private',role,features,'a'*64,profile,b'k'*32,'t'*32)
        owner=RecoveryJobs(source,**kwargs);self.addCleanup(owner.close)
        return owner
    def value(self,source):
        return dict(account=source._account,profile_digest=source._catalog['profile_digest'],
            inventory_digest=source._catalog['inventory_digest'],required_directories=fixture_directories(source._catalog),
            maintenance_cycle_digest='e'*64,observed_at=int(time.time()),
            required_files={'data/'+path:({'absent':True} if item['optional'] else dict(size=1,sha256='a'*64))
                            for path,item in source._catalog['inventory'].items()},
            stable_across_reads=True, regular_file_coverage_verified=True,inventory_complete=False,recovery_verified=False,execution_authorized=False)
    def finish(self,owner):
        owner._active.join(1);self.assertFalse(owner._active.is_alive())
    def test_retry_one_collection_copy_result_and_release_idempotence(self):
        owner=self.owner();started=threading.Event();proceed=threading.Event();calls=[]
        self.addCleanup(proceed.set)
        def collect(source,*,stop):
            calls.append(True);started.set();proceed.wait(2);return self.value(source)
        with patch.object(AccountRecoverySource,'__call__',collect):
            first=owner.begin('a'*32,'e'*64);self.assertTrue(started.wait(1))
            self.assertEqual(owner.begin('a'*32,'e'*64)['job_id'],first['job_id'])
            with self.assertRaises(RecoveryJobsError):owner.begin('a'*32,'f'*64)
            with self.assertRaises(RecoveryJobsError):owner.begin('b'*32,'e'*64)
            with self.assertRaises(RecoveryJobsError):owner.result(first['job_id'])
            proceed.set();self.finish(owner)
            self.assertEqual(calls,[True]);self.assertEqual(owner.status(first['job_id'])['state'],'ready')
            value=owner.result(first['job_id']);value['required_files'].clear()
            self.assertTrue(owner.result(first['job_id'])['required_files'])
            self.assertEqual(owner.release(first['job_id']),owner.release(first['job_id']))
            self.assertEqual(owner.begin('a'*32,'e'*64)['state'],'released')
            with self.assertRaises(RecoveryJobsError):owner.result(first['job_id'])
    def test_cycle_mismatch_failure_returns_no_manifest(self):
        owner=self.owner()
        def collect(source,*,stop):
            value=self.value(source);value['maintenance_cycle_digest']='f'*64;return value
        with patch.object(AccountRecoverySource,'__call__',collect):
            job=owner.begin('a'*32,'e'*64);self.finish(owner)
            self.assertEqual(owner.status(job['job_id'])['state'],'failed')
            with self.assertRaises(RecoveryJobsError):owner.result(job['job_id'])
    def test_stale_and_out_of_inventory_results_are_not_published(self):
        for mode in ('stale','path','required_absence','old_contract','inventory_digest','coverage','directories','directory_parent'):
            owner=self.owner()
            def collect(source,*,stop):
                value=self.value(source)
                if mode=='stale':value['observed_at']=0
                elif mode=='directory_parent':value['required_directories']={'data':dict(uid=0,gid=0,mode=0o700)}
                elif mode=='directories':value['required_directories']={}
                elif mode=='coverage':value['regular_file_coverage_verified']=False
                elif mode=='old_contract':value.pop('inventory_digest')
                elif mode=='inventory_digest':value['inventory_digest']='0'*64
                elif mode=='path':value['required_files']['data/foreign']={'absent':True}
                else:value['required_files']['data/options.json']={'absent':True}
                return value
            with patch.object(AccountRecoverySource,'__call__',collect):
                job=owner.begin('a'*32,'e'*64);self.finish(owner)
                self.assertEqual(owner.status(job['job_id'])['state'],'failed')
                with self.assertRaises(RecoveryJobsError):owner.result(job['job_id'])

    def test_expiry_cancels_running_job_without_polling(self):
        owner=self.owner(ttl=.05);started=threading.Event();stopped=threading.Event()
        def collect(source,*,stop):
            started.set();stop.wait(2);stopped.set();return self.value(source)
        with patch.object(AccountRecoverySource,'__call__',collect):
            job=owner.begin('a'*32,'e'*64);self.assertTrue(started.wait(1));self.assertTrue(stopped.wait(1))
            self.finish(owner)
            self.assertEqual(owner._jobs,{})
            with self.assertRaises(RecoveryJobsError):owner.status(job['job_id'])
    def test_ready_result_expires_without_client_calls(self):
        owner=self.owner(ttl=.1)
        with patch.object(AccountRecoverySource,'__call__',lambda source,**kwargs:self.value(source)):
            job=owner.begin('a'*32,'e'*64);self.finish(owner)
            timer=owner._timers[0];timer.join(1);self.assertFalse(timer.is_alive())
            self.assertEqual(owner._jobs,{})
            with self.assertRaises(RecoveryJobsError):owner.result(job['job_id'])
    def test_capacity_does_not_evict_retry_tombstones(self):
        owner=self.owner(capacity=1)
        with patch.object(AccountRecoverySource,'__call__',lambda source,**kwargs:self.value(source)):
            job=owner.begin('a'*32,'e'*64);self.finish(owner);owner.release(job['job_id'])
            with self.assertRaises(RecoveryJobsError):owner.begin('b'*32,'e'*64)
            self.assertEqual(owner.begin('a'*32,'e'*64)['job_id'],job['job_id'])
    def test_shutdown_retains_ownership_until_uncooperative_source_exits(self):
        owner=self.owner();started=threading.Event();proceed=threading.Event();self.addCleanup(proceed.set)
        def collect(source,*,stop):started.set();proceed.wait(2);return self.value(source)
        with patch.object(AccountRecoverySource,'__call__',collect):
            owner.begin('a'*32,'e'*64);self.assertTrue(started.wait(1))
            with self.assertRaises(RecoveryJobsError):owner.close(timeout=.01)
            self.assertTrue(owner._active.is_alive())
            with self.assertRaises(RecoveryJobsError):owner.begin('b'*32,'e'*64)
            proceed.set();owner.close();owner.close()
            self.assertEqual(owner._jobs,{})
    def test_foreign_owner_job_is_denied(self):
        a=self.owner();b=self.owner('person-b')
        with patch.object(AccountRecoverySource,'__call__',lambda source,**kwargs:self.value(source)):
            job=a.begin('a'*32,'e'*64);self.finish(a)
            for operation in (b.status,b.result,b.release):
                with self.assertRaises(RecoveryJobsError):operation(job['job_id'])


if __name__=='__main__':unittest.main()
