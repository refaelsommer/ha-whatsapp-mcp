import copy
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_recovery_worker import collect_recovery_in_worker,RecoveryWorkerError
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_status import MaintenanceStatusRPC,MaintenanceStatusSocket,MaintenanceStatusClient


class RecoveryWorkerProtocolTests(unittest.TestCase):
    def setUp(self):
        self.inventory={'state':dict(owner=0,optional=False),'state-wal':dict(owner=0,optional=True)}
        self.binding=dict(path='/private/status.sock',token='private-fixture-'+'x'*32,owner_uid=0)
        self.report=dict(account='person-a',required_files={'data/state':dict(size=1,sha256='a'*64),
            'data/state-wal':{'absent':True}},stable_across_reads=True,regular_file_coverage_verified=False,required_directories=None,inventory_complete=False,
            recovery_verified=False,execution_authorized=False)
    def invoke(self,**kwargs):
        return collect_recovery_in_worker('/private/data','person-a',self.inventory,self.binding,'e'*64,root_owner=0,**kwargs)
    def test_private_request_stays_in_bounded_pipe_and_response_bound_to_inventory(self):
        with patch('cloud_recovery_worker.sys.platform','linux'),patch('cloud_recovery_worker._exchange',return_value=json.dumps(self.report).encode()) as exchange:
            self.assertEqual(self.invoke(),self.report)
            args=exchange.call_args.args
            self.assertNotIn(self.binding['token'],str(args[0]))
            request=json.loads(args[1])['request']
            self.assertEqual(request['status_binding'],self.binding)
            self.assertEqual(request['inventory'],self.inventory)
    def test_missing_foreign_or_escalated_evidence_is_rejected(self):
        for mode in ('account','grant','missing','extra','absence','coverage','directories','oversized'):
            value=copy.deepcopy(self.report)
            if mode=='account':value['account']='person-b'
            elif mode=='grant':value['execution_authorized']=True
            elif mode=='directories':value['required_directories']={'data':dict(uid=0,gid=0,mode=0o700)}
            elif mode=='coverage':value['regular_file_coverage_verified']=True
            elif mode=='missing':del value['required_files']['data/state']
            elif mode=='extra':value['required_files']['data/foreign']={'absent':True}
            elif mode=='absence':value['required_files']['data/state']={'absent':True}
            else:value['required_files']['data/state']['size']=5_000_000_000
            with patch('cloud_recovery_worker.sys.platform','linux'),patch('cloud_recovery_worker._exchange',return_value=json.dumps(value).encode()):
                with self.subTest(mode=mode),self.assertRaises(RecoveryWorkerError):self.invoke()
    def test_invalid_limits_do_not_spawn(self):
        with patch('cloud_recovery_worker.sys.platform','linux'),patch('cloud_recovery_worker._exchange') as exchange:
            for opts in ({'wall_seconds':float('nan')},{'cpu_seconds':True},{'memory_bytes':1},{'max_bytes':False}):
                with self.assertRaises(RecoveryWorkerError):self.invoke(**opts)
            exchange.assert_not_called()


@unittest.skipUnless(sys.platform=='linux' and hasattr(socket,'SO_PEERCRED'),'Linux private socket and resource limits')
class RecoveryWorkerNativeTests(unittest.TestCase):
    def test_actual_worker_private_owner_and_no_disk_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();data=root/'data';data.mkdir(mode=0o700)
            state=data/'state';state.write_bytes(b'private fixture');state.chmod(0o600)
            gate=MaintenanceGate(root/'gate','person-a',initialize=True)
            server=MaintenanceStatusSocket(root/'status.sock',MaintenanceStatusRPC(gate,'t'*32),client_uid=os.getuid())
            try:
                server.start()
                client=MaintenanceStatusClient(root/'status.sock','person-a','t'*32,owner_uid=os.getuid())
                cycle=client.status()['cycle_fingerprint']
                inventory={'state':dict(owner=os.getuid(),optional=False),'state-wal':dict(owner=os.getuid(),optional=True)}
                binding=dict(path=str(root/'status.sock'),token='t'*32,owner_uid=os.getuid())
                before=set(data.iterdir())
                result=collect_recovery_in_worker(data,'person-a',inventory,binding,cycle,root_owner=os.getuid(),wall_seconds=10,socket_inventory={})
                self.assertEqual(result['required_files']['data/state'],dict(size=15,sha256=hashlib.sha256(b'private fixture').hexdigest()))
                self.assertEqual(result['required_files']['data/state-wal'],{'absent':True})
                self.assertEqual(set(data.iterdir()),before)
                self.assertFalse(result['recovery_verified'])
                self.assertTrue(result['regular_file_coverage_verified'])
                self.assertEqual(result['required_directories'],{'data':dict(uid=os.getuid(),gid=os.getgid(),mode=0o700)})
                extra=data/'unreviewed';extra.write_bytes(b'not approved');extra.chmod(0o600)
                with self.assertRaises(RecoveryWorkerError):
                    collect_recovery_in_worker(data,'person-a',inventory,binding,cycle,root_owner=os.getuid(),wall_seconds=10,socket_inventory={})
                self.assertEqual(extra.read_bytes(),b'not approved');extra.unlink()
                gate.begin_supervision('runtime_fixture')
                with self.assertRaises(RecoveryWorkerError):
                    collect_recovery_in_worker(data,'person-a',inventory,binding,cycle,root_owner=os.getuid(),wall_seconds=10,socket_inventory={})
            finally:server.close();gate.close()


if __name__=='__main__':unittest.main()
