import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_backend_health_provision import initialize_backend_health
from cloud_backend_health_startup import backend_health_ready
from cloud_protected_inventory import FEATURES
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
            features=dict.fromkeys(FEATURES,False);features['managed']=True
            self.assertTrue(backend_health_ready(root,account,'a'*64,features,uid=65532,gid=65532,legacy_token='l'*32))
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

    def test_parent_startup_rejects_missing_binding_and_credential_reuse(self):
        features=dict.fromkeys(FEATURES,False);features['managed']=True
        def ready(artifact='a'*64,legacy='l'*32):
            return backend_health_ready(self.root,'person-a',artifact,features,uid=65532,gid=65532,legacy_token=legacy)
        self.assertFalse(ready())
        self.initialize()
        self.assertTrue(ready())
        with self.assertRaises(ValueError):ready(artifact=None)
        with self.assertRaises(ValueError):ready(legacy='s'*32)
        features['managed']=False
        with self.assertRaises(ValueError):ready()
        features['managed']=True;features['cloud']=True
        with self.assertRaises(ValueError):ready()
        directory=self.root/'cloud';directory.mkdir(mode=0o700)
        token=directory/'token';token.write_text('s'*32);token.chmod(0o600);os.chown(token,65532,65532)
        with self.assertRaises(ValueError):ready()
        token.write_text('c'*32)
        self.assertTrue(ready())
