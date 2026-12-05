import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import AccountObservationError
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_status import MaintenanceStatusRPC,MaintenanceStatusSocket,MaintenanceStatusClient


class StatusProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.gate=MaintenanceGate(self.root/'gate','person-a',initialize=True);self.addCleanup(self.gate.close)
        self.rpc=MaintenanceStatusRPC(self.gate,'t'*32)
    def test_status_is_redacted_and_has_no_write_authority(self):
        body=json.dumps(dict(operation='status',nonce='a'*32)).encode()
        result=json.loads(self.rpc.call('t'*32,body))
        self.assertEqual(result['maintenance'],dict(phase='held',active=0,supervision_active=0,unknown=0,completed=0))
        self.assertFalse(result['execution_authorized']);self.assertFalse(result['live_barrier_verified'])
        self.assertNotIn('initial_setup',json.dumps(result));self.assertEqual(self.gate.status()['phase'],'held')
    def test_real_held_gate_supervision_is_visible_and_still_denies_admission(self):
        from cloud_maintenance_gate import MaintenanceError
        self.gate.begin_supervision('runtime_fixture')
        body=json.dumps(dict(operation='status',nonce='a'*32)).encode()
        result=json.loads(self.rpc.call('t'*32,body))
        self.assertEqual(result['maintenance']['phase'],'held')
        self.assertEqual(result['maintenance']['active'],1)
        self.assertEqual(result['maintenance']['supervision_active'],1)
        self.assertEqual(result['protocol'],3)
        self.assertFalse(result['live_barrier_verified'])
        with self.assertRaises(MaintenanceError):self.gate.admit('write_fixture','original_call')
        self.gate.finish('runtime_fixture')

    def test_cycle_fingerprint_changes_without_counter_changes_and_hides_identifier(self):
        body=json.dumps(dict(operation='status',nonce='a'*32)).encode()
        first=json.loads(self.rpc.call('t'*32,body))
        self.assertEqual(first['cycle_fingerprint'],json.loads(self.rpc.call('t'*32,body))['cycle_fingerprint'])
        self.gate.release_after_review('initial_setup','a'*64)
        self.gate.drain('private_new_cycle');self.gate.hold('private_new_cycle')
        second=json.loads(self.rpc.call('t'*32,body))
        self.assertEqual(first['maintenance'],second['maintenance'])
        self.assertNotEqual(first['cycle_fingerprint'],second['cycle_fingerprint'])
        self.assertNotIn('private_new_cycle',json.dumps(second))
        self.assertEqual(len(second['cycle_fingerprint']),64)

    def test_wrong_token_mutations_account_selection_and_duplicate_fields_denied(self):
        before=self.gate.status()
        for token,body in [('x'*32,b'{"operation":"status","nonce":"'+b'a'*32+b'"}'),
                           ('t'*32,b'{"operation":"release","nonce":"'+b'a'*32+b'"}'),
                           ('t'*32,b'{"operation":"status","nonce":"'+b'a'*32+b'","account":"person-b"}'),
                           ('t'*32,b'{"operation":"status","operation":"status"}')]:
            with self.assertRaises(AccountObservationError):self.rpc.call(token,body)
        self.assertEqual(before,self.gate.status())
    def test_closed_owner_denied(self):
        self.gate.close()
        with self.assertRaises(AccountObservationError):
            self.rpc.call('t'*32,json.dumps(dict(operation='status',nonce='a'*32)).encode())


@unittest.skipUnless(hasattr(socket,'SO_PEERCRED'),'Linux peer credentials required')
class StatusSocketTests(StatusProtocolTests):
    def setUp(self):
        super().setUp()
        self.control=self.root/'control';self.control.mkdir(mode=0o700)
        self.path=self.control/'status.sock'
        self.server=MaintenanceStatusSocket(self.path,self.rpc,client_uid=os.geteuid());self.server.start()
        self.addCleanup(self.server.close)
    def client(self,**kwargs):
        args=dict(path=self.path,account='person-a',token='t'*32,owner_uid=os.geteuid());args.update(kwargs)
        return MaintenanceStatusClient(**args)
    def test_actual_socket_roundtrip_close_and_no_restart(self):
        self.assertEqual(self.client().status()['phase'],'held')
        self.server.close();self.server.close();self.assertFalse(self.path.exists())
        with self.assertRaises(AccountObservationError):self.client().status()
        with self.assertRaises(AccountObservationError):self.server.start()
    def test_account_token_owner_and_mode_denials(self):
        for kwargs in ({'account':'person-b'},{'token':'x'*32},{'owner_uid':os.geteuid()+1}):
            with self.subTest(kwargs=kwargs),self.assertRaises(AccountObservationError):self.client(**kwargs).status()
        self.path.chmod(0o666)
        with self.assertRaises(AccountObservationError):self.client().status()
        self.path.chmod(0o600)
        self.assertEqual(self.client().status()['phase'],'held')
    def test_existing_socket_not_replaced_and_wrong_peer_rejected(self):
        other=MaintenanceStatusSocket(self.path,self.rpc,client_uid=os.geteuid())
        with self.assertRaises(AccountObservationError):other.start()
        other.close();self.assertTrue(self.path.exists());self.assertEqual(self.client().status()['phase'],'held')
        self.server._server.client_uid=os.geteuid()+1
        with self.assertRaises(AccountObservationError):self.client().status()


if __name__=='__main__':unittest.main()
