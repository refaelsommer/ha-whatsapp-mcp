import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_operator_health_config import initialize_operator_health,load_operator_health
import test_cloud_observation_transport as observation_fixture


@unittest.skipUnless(os.geteuid()==0,'Native root fixture required')
class HealthConfigTests(unittest.TestCase):
    setUpClass=classmethod(observation_fixture.ObservationTLSTests.setUpClass.__func__)
    tearDownClass=classmethod(observation_fixture.ObservationTLSTests.tearDownClass.__func__)

    def setUp(self):
        self.storage=tempfile.TemporaryDirectory();self.addCleanup(self.storage.cleanup)
        self.root=Path(self.storage.name);self.root.chmod(0o700);self.directory=self.root/'health'
        self.accounts={role:dict(url='https://127.0.0.1:'+str(8443+i)+'/internal/operator-health',
            ca_pem=self.cert.read_text(),token=letter*32)
            for i,(role,letter) in enumerate((('person-a','a'),('person-b','b')))}
        self.urls={role:item['url'] for role,item in self.accounts.items()}

    def test_private_offline_load_and_no_overwrite(self):
        with patch('cloud_observation_transport.socket.create_connection',side_effect=AssertionError('must stay offline')):
            initialize_operator_health(self.directory,self.accounts)
            clients=load_operator_health(self.directory,self.urls)
        self.assertEqual(set(clients),set(self.urls))
        self.assertEqual(self.directory.stat().st_mode&0o777,0o700)
        target=self.directory/'health.json';before=target.read_bytes()
        self.assertEqual(target.stat().st_mode&0o777,0o600)
        with self.assertRaises(ValueError):initialize_operator_health(self.directory,self.accounts)
        self.assertEqual(target.read_bytes(),before)
        self.assertNotIn('a'*32,repr(clients))

    def test_wrong_mapping_duplicate_credentials_and_partial_state(self):
        for key in ('token','url'):
            bad=copy.deepcopy(self.accounts);bad['person-b'][key]=bad['person-a'][key]
            with self.assertRaises(ValueError):initialize_operator_health(self.directory,bad)
            self.assertFalse(self.directory.exists())
        self.directory.mkdir(mode=0o700)
        with self.assertRaises(ValueError):load_operator_health(self.directory,self.urls)
        with self.assertRaises(ValueError):initialize_operator_health(self.directory,self.accounts)
        self.directory.rmdir()
        initialize_operator_health(self.directory,self.accounts)
        swapped={'person-a':self.urls['person-b'],'person-b':self.urls['person-a']}
        with self.assertRaises(ValueError):load_operator_health(self.directory,swapped)

    def test_unsafe_files_are_rejected(self):
        initialize_operator_health(self.directory,self.accounts)
        target=self.directory/'health.json'
        target.chmod(0o644)
        with self.assertRaises(ValueError):load_operator_health(self.directory,self.urls)
        target.chmod(0o600)
        alias=self.directory/'copy';os.link(target,alias)
        with self.assertRaises(ValueError):load_operator_health(self.directory,self.urls)
        alias.unlink();target.rename(alias);target.symlink_to(alias)
        with self.assertRaises(ValueError):load_operator_health(self.directory,self.urls)
