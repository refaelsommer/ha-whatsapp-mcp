import json
import os
from pathlib import Path
import shutil
import sys
import subprocess
import ssl
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_observation_provision import initialize_observation,_verify_tls
from cloud_account_observation import AccountObservationError


class ObservationProvisionBoundaryTests(unittest.TestCase):
    def test_in_memory_tls_checks_exact_ip_without_network(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);fixture=os.environ.get('WA_TEST_TLS_DIRECTORY')
            if fixture:
                for name in ('cert','key'):shutil.copyfile(Path(fixture)/(name+'.pem'),root/('tls-'+name+'.pem'))
            else:
                subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                    '-keyout',str(root/'tls-key.pem'),'-out',str(root/'tls-cert.pem'),'-subj','/CN=fixture',
                    '-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            certificate=(root/'tls-cert.pem').read_bytes()
            _verify_tls(root,certificate,'127.0.0.1')
            with self.assertRaises(ssl.SSLCertVerificationError):_verify_tls(root,certificate,'127.0.0.2')

    def test_nonroot_never_creates_directory(self):
        with tempfile.TemporaryDirectory() as temp,patch('cloud_observation_provision.os.geteuid',return_value=65532):
            with self.assertRaises(AccountObservationError):
                initialize_observation(temp,'gateway',bind_host='127.0.0.1',bind_port=9443,certificate=b'private',private_key=b'private')
            self.assertEqual(list(Path(temp).iterdir()),[])


@unittest.skipUnless(os.geteuid()==0 and os.environ.get('WA_TEST_TLS_DIRECTORY'),'Native root TLS fixture required')
class ObservationProvisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.root.chmod(0o755)
        tls=Path(os.environ['WA_TEST_TLS_DIRECTORY'])
        self.args=dict(bind_host='127.0.0.1',bind_port=9443,certificate=(tls/'cert.pem').read_bytes(),private_key=(tls/'key.pem').read_bytes())

    def test_all_roles_private_complete_distinct_and_no_returned_credentials(self):
        tokens=set();keys=set()
        for role in ('person-a','person-b','gateway'):
            root=self.root/role;root.mkdir(mode=0o755)
            self.assertIsNone(initialize_observation(root,role,**self.args))
            directory=root/'cloud-observation'
            self.assertEqual(directory.stat().st_mode&0o777,0o700)
            self.assertEqual(set(p.name for p in directory.iterdir()),{'tls-cert.pem','tls-key.pem','preservation.key','service.json'})
            for path in directory.iterdir():
                self.assertEqual(path.stat().st_mode&0o777,0o600);self.assertEqual(path.stat().st_uid,0)
            value=json.loads((directory/'service.json').read_bytes());self.assertEqual(value['account'],role)
            self.assertEqual(len(value['token']),64);tokens.add(value['token'])
            key=(directory/'preservation.key').read_bytes();self.assertEqual(len(key),32);keys.add(key)
        self.assertEqual(len(tokens),3);self.assertEqual(len(keys),3)

    def test_existing_complete_or_partial_state_is_not_replaced(self):
        initialize_observation(self.root,'gateway',**self.args)
        directory=self.root/'cloud-observation'
        original={p.name:p.read_bytes() for p in directory.iterdir()}
        for partial in (False,True):
            if partial:(directory/'service.json').unlink();original.pop('service.json')
            with self.assertRaises(AccountObservationError):initialize_observation(self.root,'gateway',**self.args)
            self.assertEqual({p.name:p.read_bytes() for p in directory.iterdir()},original)

    def test_wrong_identity_or_malformed_key_leaves_nonready_partial_for_review(self):
        for index,changes in enumerate(({'bind_host':'127.0.0.2'},{'private_key':b'PRIVATE_BAD_KEY'})):
            root=self.root/str(index);root.mkdir(mode=0o755)
            with self.assertRaises(AccountObservationError) as error:
                initialize_observation(root,'gateway',**dict(self.args,**changes))
            self.assertNotIn('PRIVATE_BAD_KEY',str(error.exception))
            directory=root/'cloud-observation'
            self.assertTrue(directory.exists());self.assertFalse((directory/'service.json').exists())
            self.assertFalse((directory/'preservation.key').exists())

    def test_invalid_listener_or_root_is_denied_before_claim(self):
        for changes in ({'bind_host':'0.0.0.0'},{'bind_host':'example.com'},{'bind_port':True},{'bind_port':0}):
            with self.assertRaises(AccountObservationError):initialize_observation(self.root,'gateway',**dict(self.args,**changes))
            self.assertFalse((self.root/'cloud-observation').exists())
        self.root.chmod(0o777)
        with self.assertRaises(AccountObservationError):initialize_observation(self.root,'gateway',**self.args)
        self.assertFalse((self.root/'cloud-observation').exists())

    def test_write_failure_keeps_partial_and_cannot_be_retried_as_fresh(self):
        from cloud_maintenance_provision import _write
        calls=[]
        def interrupted(path,data):
            calls.append(path.name)
            if path.name=='preservation.key':raise OSError('fixture interruption')
            _write(path,data)
        with patch('cloud_observation_provision._write',side_effect=interrupted):
            with self.assertRaises(AccountObservationError):initialize_observation(self.root,'gateway',**self.args)
        self.assertEqual(calls,['tls-cert.pem','tls-key.pem','preservation.key'])
        self.assertFalse((self.root/'cloud-observation/service.json').exists())
        with self.assertRaises(AccountObservationError):initialize_observation(self.root,'gateway',**self.args)


if __name__=='__main__':unittest.main()
