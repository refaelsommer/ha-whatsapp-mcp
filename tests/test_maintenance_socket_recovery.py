import errno
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient


class SocketRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='recover-',dir='/tmp');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.path=self.root/'controller.sock'
        self.gate=MaintenanceGate(self.root/'gate','person-a',initialize=True);self.addCleanup(self.gate.close)
        self.participants={'publisher':{'token':'p'*32,'kinds':['invocation']}}

    def stale(self):
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);sock.bind(str(self.path))
        self.path.chmod(0o600);sock.close()

    def test_explicit_recovery_rebinds_refused_socket_but_admission_stays_closed(self):
        self.stale();original=self.path.lstat().st_ino
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants)
        self.assertEqual(self.path.lstat().st_ino,original)
        server=MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        server.start();self.addCleanup(server.close)
        with self.assertRaises(MaintenanceError):MaintenanceClient(self.path,'p'*32).admit('new','invocation')
        self.assertEqual(self.gate.status()['phase'],'held')

    def test_open_gate_cannot_request_recovery_even_without_a_socket(self):
        self.gate.release_after_review('initial_setup','a'*64)
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertFalse(self.path.exists())
        self.stale();inode=self.path.lstat().st_ino
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertEqual(self.path.lstat().st_ino,inode)

    def test_live_listener_is_never_replaced(self):
        server=MaintenanceSocket(self.path,self.gate,self.participants);server.start();self.addCleanup(server.close)
        inode=self.path.lstat().st_ino
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertEqual(self.path.lstat().st_ino,inode)
        self.gate.release_after_review('initial_setup','a'*64)
        client=MaintenanceClient(self.path,'p'*32);client.admit('original','invocation');client.finish('original')

    def test_regular_symlink_and_public_socket_are_preserved(self):
        self.path.write_text('preserve')
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertEqual(self.path.read_text(),'preserve');self.path.unlink()
        target=self.root/'target';target.write_text('preserve');self.path.symlink_to(target)
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertTrue(self.path.is_symlink());self.path.unlink()
        self.stale();self.path.chmod(0o666)
        with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertTrue(self.path.exists())

    def test_uncertain_probe_or_replaced_path_is_not_deleted(self):
        self.stale();probe=Mock();probe.connect.side_effect=TimeoutError('fixture timeout')
        with patch('cloud_maintenance_rpc.socket.socket',return_value=probe):
            with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertTrue(self.path.is_socket())
        def replace_path(_):
            self.path.unlink();self.path.write_text('replacement')
            raise ConnectionRefusedError(errno.ECONNREFUSED,'fixture refused')
        probe.connect.side_effect=replace_path
        with patch('cloud_maintenance_rpc.socket.socket',return_value=probe):
            with self.assertRaises(MaintenanceError):MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True)
        self.assertEqual(self.path.read_text(),'replacement')

    def test_unknown_records_survive_socket_recovery(self):
        self.gate.release_after_review('initial_setup','a'*64)
        self.gate.admit('uncertain','invocation');self.gate.finish('uncertain',unknown=True)
        self.gate.drain('review');before=self.gate.status();self.stale()
        server=MaintenanceSocket(self.path,self.gate,self.participants,recover_stale=True);self.addCleanup(server.close)
        self.assertEqual(self.gate.status(),before)
        with self.assertRaises(MaintenanceError):self.gate.hold('review')


if __name__=='__main__':unittest.main()
