import copy
import hashlib
import hmac
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_recovery import AccountRecoverySource,AccountRecoveryError
from cloud_recovery_inventory import recovery_inventory
from cloud_protected_inventory import FEATURES


class AccountRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.features=dict.fromkeys(FEATURES,False)
        self.now=1000
        self.before=dict(phase='held',active=0,supervision_active=0,unknown=0,completed=0,cycle_fingerprint='e'*64)
        self.manifest={'data/fixture':dict(size=1,sha256='a'*64)}
    def provider(self,role='person-a',**kwargs):
        features={} if role=='gateway' else self.features
        profile=recovery_inventory(role,features,'a'*64)['profile_digest']
        return AccountRecoverySource('/private/account',role,features,'a'*64,profile,b'k'*32,'t'*32,
            clock=lambda:self.now,monotonic=lambda:self.now,**kwargs)
    def test_fixed_profiles_and_fresh_owned_worker_for_all_roles(self):
        for role in ('person-a','person-b','gateway'):
            with patch('cloud_account_recovery.MaintenanceStatusClient') as client, \
                 patch('cloud_account_recovery.collect_recovery_in_worker',return_value={'required_files':self.manifest,'regular_file_coverage_verified':True,'required_directories':{'data':dict(uid=0,gid=0,mode=0o700)}}) as worker:
                provider=self.provider(role);client.assert_not_called();worker.assert_not_called()
                client.return_value.status.return_value=copy.deepcopy(self.before)
                value=provider();again=provider()
                self.assertEqual(worker.call_count,2);self.assertEqual(client.return_value.status.call_count,4)
                args=worker.call_args
                self.assertEqual(args.args[1],role)
                self.assertEqual(args.args[2],provider._catalog['inventory'])
                self.assertEqual(args.args[3],dict(path='/private/account/cloud-maintenance/observation/status.sock',token='t'*32,owner_uid=65532))
                self.assertEqual(args.args[4],'e'*64)
                self.assertEqual(args.kwargs['socket_inventory'],provider._catalog['socket_inventory'])
                self.assertEqual(value,again)
                self.assertEqual(value['inventory_digest'],provider._catalog['inventory_digest'])
                expected=hmac.new(b'k'*32,b'wa-account-maintenance-cycle-v1\0'+json.dumps([role,'e'*64],separators=(',',':')).encode(),hashlib.sha256).hexdigest()
                self.assertEqual(value['maintenance_cycle_digest'],expected)
                self.assertFalse(value['inventory_complete']);self.assertFalse(value['execution_authorized'])
                self.assertNotIn('t'*32,json.dumps(value))
    def test_missing_or_downgraded_source_coverage_cannot_be_promoted(self):
        with patch('cloud_account_recovery.MaintenanceStatusClient') as client, patch('cloud_account_recovery.collect_recovery_in_worker') as worker:
            client.return_value.status.return_value=copy.deepcopy(self.before)
            for value in (None,False,1):
                worker.return_value={'required_files':self.manifest}
                if value is not None:worker.return_value['regular_file_coverage_verified']=value
                with self.assertRaises(AccountRecoveryError):self.provider()()

    def test_active_work_denies_before_worker(self):
        with patch('cloud_account_recovery.MaintenanceStatusClient') as client,patch('cloud_account_recovery.collect_recovery_in_worker') as worker:
            for key,value in (('phase','open'),('active',1),('supervision_active',1),('unknown',1)):
                state=dict(self.before);state[key]=value;client.return_value.status.return_value=state
                with self.assertRaises(AccountRecoveryError):self.provider()()
            worker.assert_not_called()
    def test_cycle_or_counter_drift_after_worker_denies(self):
        for key,value in (('cycle_fingerprint','f'*64),('completed',1)):
            with patch('cloud_account_recovery.MaintenanceStatusClient') as client,patch('cloud_account_recovery.collect_recovery_in_worker',return_value={'required_files':self.manifest,'regular_file_coverage_verified':True,'required_directories':{'data':dict(uid=0,gid=0,mode=0o700)}}):
                after=dict(self.before);after[key]=value;client.return_value.status.side_effect=[self.before,after]
                with self.subTest(key=key),self.assertRaises(AccountRecoveryError):self.provider()()
    def test_total_deadline_includes_worker_and_status(self):
        with patch('cloud_account_recovery.MaintenanceStatusClient') as client,patch('cloud_account_recovery.collect_recovery_in_worker') as worker:
            client.return_value.status.return_value=self.before
            def expired(*args,**kwargs):self.now+=121;return {'required_files':self.manifest,'regular_file_coverage_verified':True,'required_directories':{'data':dict(uid=0,gid=0,mode=0o700)}}
            worker.side_effect=expired
            with self.assertRaises(AccountRecoveryError):self.provider()()
    def test_stop_rejects_before_status_and_discards_cancelled_worker_result(self):
        stop=threading.Event();stop.set()
        with patch('cloud_account_recovery.MaintenanceStatusClient') as client,patch('cloud_account_recovery.collect_recovery_in_worker') as worker:
            with self.assertRaises(AccountRecoveryError):self.provider()(stop=stop)
            client.assert_not_called();worker.assert_not_called()
            stop.clear();client.return_value.status.return_value=self.before
            def cancel(*args,**kwargs):
                self.assertIs(kwargs['stop'],stop);stop.set();return {'required_files':self.manifest,'regular_file_coverage_verified':True,'required_directories':{'data':dict(uid=0,gid=0,mode=0o700)}}
            worker.side_effect=cancel
            with self.assertRaises(AccountRecoveryError):self.provider()(stop=stop)
            self.assertEqual(client.return_value.status.call_count,1)

    def test_wrong_profile_cannot_construct(self):
        with self.assertRaises(AccountRecoveryError):
            AccountRecoverySource('/private/account','person-a',self.features,'a'*64,'f'*64,b'k'*32,'t'*32)


if __name__=='__main__':unittest.main()
