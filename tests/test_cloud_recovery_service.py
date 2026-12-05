import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parents[1]/'scripts'))
from cloud_observation_provision import initialize_observation
from cloud_recovery_service import initialize_recovery, open_recovery, initialize_recovery_activation, load_recovery_activation
from cloud_recovery_rpc import RecoveryRPCError
from cloud_protected_inventory import source_inventory


class RecoveryServiceBoundaryTests(unittest.TestCase):
    def test_nonroot_denied_without_files(self):
        with tempfile.TemporaryDirectory() as path, patch('os.geteuid', return_value=65532):
            with self.assertRaises(RecoveryRPCError):
                initialize_recovery(path, 'gateway', bind_host='127.0.0.1', bind_port=9446,
                                    certificate=b'x', private_key=b'x', other_tokens=[])
            with self.assertRaises(RecoveryRPCError): open_recovery(path, 'gateway', 'a'*64, {}, other_tokens=[])
            self.assertFalse(list(Path(path).iterdir()))

    def test_missing_activation_is_disabled(self):
        with tempfile.TemporaryDirectory() as path:
            self.assertIsNone(load_recovery_activation(path,'person-a'))

    def test_recovery_material_in_protected_inventory(self):
        paths = {v['path'] for v in source_inventory('gateway', {}).values()}
        self.assertTrue({'cloud-recovery/'+n for n in ('service.json','tls-cert.pem','tls-key.pem')} <= paths)


@unittest.skipUnless(os.geteuid()==0 and os.environ.get('WA_TEST_TLS_DIRECTORY'), 'Native root TLS fixture required')
class RecoveryServiceNativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.root.chmod(0o755)
        fixture = Path(os.environ['WA_TEST_TLS_DIRECTORY'])
        self.tls = dict(certificate=(fixture/'cert.pem').read_bytes(), private_key=(fixture/'key.pem').read_bytes())
        initialize_observation(self.root, 'gateway', bind_host='127.0.0.1', bind_port=9443, **self.tls)
        directory = self.root/'cloud-maintenance/observation'; directory.mkdir(parents=True, mode=0o700)
        path = directory/'credentials.json'
        path.write_text(json.dumps(dict(version=1, account='gateway', client_uid=0, token='s'*32)))
        path.chmod(0o600); os.chown(path,65532,65532); os.chown(directory,65532,65532)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port = sock.getsockname()[1]
        self.args = dict(bind_host='127.0.0.1', bind_port=port, other_tokens=['t'*32], **self.tls)

    def test_provision_start_close_and_no_implicit_collection(self):
        with patch('socket.socket', side_effect=AssertionError('No networking during provisioning')):
            initialize_recovery(self.root,'gateway',**self.args)
        service = open_recovery(self.root,'gateway','a'*64,{},other_tokens=['t'*32]); self.addCleanup(service.close)
        service.check(); self.assertFalse(service._server.rpc._owner._jobs)
        service.close(); service.close()
        self.assertTrue(service._server.rpc._owner._closed)

    def test_explicit_activation_is_private_persistent_and_exclusive(self):
        initialize_recovery(self.root,'gateway',**self.args)
        self.assertIsNone(load_recovery_activation(self.root,'gateway'))
        initialize_recovery_activation(self.root,'gateway',other_tokens=['t'*32])
        self.assertEqual(load_recovery_activation(self.root,'gateway'),('t'*32,))
        path=self.root/'cloud-recovery/activation.json';before=path.read_bytes()
        with self.assertRaises(RecoveryRPCError):initialize_recovery_activation(self.root,'gateway',other_tokens=['z'*32])
        self.assertEqual(path.read_bytes(),before)
        path.chmod(0o644)
        with self.assertRaises(RecoveryRPCError):load_recovery_activation(self.root,'gateway')

    def test_partial_existing_and_reused_token_rejected(self):
        initialize_recovery(self.root,'gateway',**self.args)
        directory = self.root/'cloud-recovery'
        before = {p.name:p.read_bytes() for p in directory.iterdir()}
        with self.assertRaises(RecoveryRPCError): initialize_recovery(self.root,'gateway',**self.args)
        self.assertEqual(before,{p.name:p.read_bytes() for p in directory.iterdir()})
        path = directory/'service.json'; value = json.loads(path.read_bytes()); value['token']='s'*32
        path.write_text(json.dumps(value))
        with self.assertRaises(RecoveryRPCError): open_recovery(self.root,'gateway','a'*64,{},other_tokens=[])
        path.unlink()
        with self.assertRaises(RecoveryRPCError): open_recovery(self.root,'gateway','a'*64,{},other_tokens=[])


if __name__ == '__main__': unittest.main()
