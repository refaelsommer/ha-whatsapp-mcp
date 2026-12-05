import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_backend_health_provision import initialize_backend_health
import test_cloud_observation_transport as fixture


@unittest.skipUnless(os.geteuid()==0,'Native root fixture required')
class BackendHealthProvisionTests(unittest.TestCase):
    setUpClass=classmethod(fixture.ObservationTLSTests.setUpClass.__func__)
    tearDownClass=classmethod(fixture.ObservationTLSTests.tearDownClass.__func__)

    def setUp(self):
        self.storage=tempfile.TemporaryDirectory();self.addCleanup(self.storage.cleanup)
        self.root=Path(self.storage.name);self.root.chmod(0o700)
        self.options=dict(uid=65532,gid=65532,host='127.0.0.1',port=8443,token='s'*32,
                          forbidden_tokens=['l'*32,'c'*32],certificate=self.cert.read_bytes(),private_key=self.key.read_bytes())

    def initialize(self,account='person-a',**changes):
        return initialize_backend_health(self.root,account,**dict(self.options,**changes))

    def test_explicit_files_ownership_and_no_overwrite_both_accounts(self):
        for account in ('person-a','person-b'):
            root=self.root/account;root.mkdir(mode=0o700)
            with patch('socket.create_connection',side_effect=AssertionError('provisioning must stay offline')):
                self.assertIsNone(initialize_backend_health(root,account,**self.options))
            directory=root/'cloud-operator-health'
            self.assertEqual((directory.stat().st_uid,directory.stat().st_gid,directory.stat().st_mode&0o777),(65532,65532,0o700))
            before={name:(directory/name).read_bytes() for name in ('health.json','tls-cert.pem','tls-key.pem')}
            for name in before:
                info=(directory/name).stat();self.assertEqual((info.st_uid,info.st_gid,info.st_mode&0o777),(65532,65532,0o600))
            value=json.loads(before['health.json']);self.assertEqual(value['account'],account)
            self.assertEqual(value['address'],'127.0.0.1:8443')
            with self.assertRaises(ValueError):initialize_backend_health(root,account,**self.options)
            self.assertEqual(before,{name:(directory/name).read_bytes() for name in before})

    def test_bad_bindings_do_not_create_destination(self):
        for options in (dict(uid=0),dict(token='l'*32),dict(forbidden_tokens=[]),dict(host='8.8.8.8'),dict(port=0)):
            with self.assertRaises(ValueError):self.initialize(**options)
            self.assertFalse((self.root/'cloud-operator-health').exists())

    def test_invalid_tls_retains_partial_private_state_without_startup_file(self):
        with self.assertRaises(ValueError) as error:self.initialize(private_key=b'PRIVATE-invalid')
        self.assertNotIn('PRIVATE-invalid',str(error.exception))
        directory=self.root/'cloud-operator-health'
        self.assertFalse((directory/'health.json').exists())
        with self.assertRaises(ValueError):self.initialize()
        self.assertEqual((directory/'tls-key.pem').read_bytes(),b'PRIVATE-invalid')
