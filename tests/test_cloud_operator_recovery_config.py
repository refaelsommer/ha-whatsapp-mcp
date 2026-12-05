import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import ROLES
from cloud_protected_inventory import FEATURES
from cloud_recovery_inventory import recovery_inventory
from cloud_operator_recovery_config import _clients, _configuration, initialize_operator_recovery, load_operator_recovery, load_operator_recovery_configuration
import test_cloud_recovery_transport as tls_fixture


class RecoveryConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): tls_fixture.RecoveryTransportTests.setUpClass()
    @classmethod
    def tearDownClass(cls): tls_fixture.RecoveryTransportTests.tearDownClass()

    def setUp(self):
        self.accounts = {}; self.reviewed = {}
        for n,role in enumerate(ROLES):
            features = {} if role == 'gateway' else dict.fromkeys(FEATURES,False)
            url = 'https://127.0.0.1:'+str(9500+n)+'/internal/recovery-collections'
            self.accounts[role] = dict(url=url, ca_pem=tls_fixture.RecoveryTransportTests.cert.read_text(), token=str(n)*32)
            self.reviewed[role] = dict(url=url, features=features, artifact_digest='a'*64,
                                      profile_digest=recovery_inventory(role,features,'a'*64)['profile_digest'])

    def raw(self): return json.dumps(dict(version=1,accounts=self.accounts)).encode()

    def test_offline_clients_for_three_reviewed_accounts(self):
        with patch('socket.create_connection',side_effect=AssertionError('offline only')):
            clients = _clients(self.raw(),self.reviewed,[])
        self.assertEqual(set(clients),set(ROLES))
        for role,client in clients.items(): self.assertEqual(client.account,role)

    def test_wrong_profile_url_token_reuse_and_missing_role(self):
        for mode in ('profile','url','reuse','missing','other'):
            accounts,reviewed = copy.deepcopy(self.accounts),copy.deepcopy(self.reviewed)
            if mode=='profile': reviewed['person-a']['profile_digest']='f'*64
            elif mode=='url': reviewed['person-a']['url']=reviewed['person-b']['url']
            elif mode=='reuse': accounts['person-a']['token']=accounts['person-b']['token']
            elif mode=='missing': del accounts['gateway']
            with self.assertRaises(ValueError):
                _clients(json.dumps(dict(version=1,accounts=accounts)).encode(),reviewed,
                         [accounts['person-a']['token']] if mode=='other' else [])

    def test_combined_setup_recovery_is_frozen_and_checks_other_provider_tokens(self):
        from cloud_setup_recovery import reviewed_setup_recovery
        expected={role:item['profile_digest'] for role,item in self.reviewed.items()}
        value=dict(accounts=self.accounts,reviewed=self.reviewed,
            device_jids={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'})
        with patch('socket.create_connection',side_effect=AssertionError('offline only')):
            frozen=reviewed_setup_recovery(value,expected,['z'*32])
        value['device_jids'].clear()
        self.assertEqual(len(frozen['device_jids']),2)
        with self.assertRaises(ValueError):reviewed_setup_recovery(frozen,expected,['0'*32])
        wrong=dict(expected);wrong['person-a']='f'*64
        with self.assertRaises(ValueError):reviewed_setup_recovery(frozen,wrong,[])

    def test_device_configuration_requires_pin_and_exact_distinct_account_bindings(self):
        devices={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
        def raw(value):return json.dumps(dict(version=2,accounts=self.accounts,device_jids=value)).encode()
        encoded=raw(devices);pin=hashlib.sha256(encoded).hexdigest()
        with patch('socket.create_connection',side_effect=AssertionError('offline only')):
            loaded=_configuration(encoded,self.reviewed,[],pin)
        self.assertEqual(loaded['device_jids'],devices);self.assertEqual(loaded['configuration_digest'],pin)
        devices['person-a']='changed'
        self.assertEqual(loaded['device_jids']['person-a'],'31600000001:7@s.whatsapp.net')
        for expected in (None,'f'*64,True,'bad'):
            with self.assertRaises(ValueError):_configuration(encoded,self.reviewed,[],expected)
        for changed in ({},dict.fromkeys(('person-a','person-b'),'same'),devices):
            encoded_changed=raw(changed)
            with self.assertRaises(ValueError):
                _configuration(encoded_changed,self.reviewed,[],pin)
        for invalid in ({},dict.fromkeys(('person-a','person-b'),'same'),{'person-a':False,'person-b':'fixture'}):
            malformed=raw(invalid)
            with self.assertRaises(ValueError):
                _configuration(malformed,self.reviewed,[],hashlib.sha256(malformed).hexdigest())
        legacy=_configuration(self.raw(),self.reviewed,[])
        self.assertIsNone(legacy['device_jids'])

    @unittest.skipUnless(os.geteuid()==0,'Root-private persistence fixture')
    def test_persisted_devices_survive_reload_but_not_changed_file_or_missing_pin(self):
        devices={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
        with tempfile.TemporaryDirectory() as directory:
            parent=Path(directory);parent.chmod(0o700);root=parent/'recovery'
            pin=initialize_operator_recovery(root,self.accounts,self.reviewed,other_tokens=[],device_jids=devices)
            original=(root/'recovery.json').read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(),pin)
            loaded=load_operator_recovery_configuration(root,self.reviewed,other_tokens=[],expected_digest=pin)
            self.assertEqual(loaded['device_jids'],devices)
            with self.assertRaises(ValueError):load_operator_recovery(root,self.reviewed,other_tokens=[])
            with self.assertRaises(ValueError):
                load_operator_recovery_configuration(root,self.reviewed,other_tokens=[],expected_digest='f'*64)
            changed=json.loads(original);changed['device_jids']['person-a']='31600000003:7@s.whatsapp.net'
            (root/'recovery.json').write_text(json.dumps(changed))
            with self.assertRaises(ValueError):
                load_operator_recovery_configuration(root,self.reviewed,other_tokens=[],expected_digest=pin)

    @unittest.skipUnless(os.geteuid()==0,'Root-private persistence fixture')
    def test_private_persistence_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            parent=Path(directory); parent.chmod(0o700); root=parent/'recovery'
            initialize_operator_recovery(root,self.accounts,self.reviewed,other_tokens=[])
            original=(root/'recovery.json').read_bytes()
            self.assertEqual(set(load_operator_recovery(root,self.reviewed,other_tokens=[])),set(ROLES))
            with self.assertRaises(ValueError): initialize_operator_recovery(root,self.accounts,self.reviewed,other_tokens=[])
            self.assertEqual((root/'recovery.json').read_bytes(),original)
            (root/'recovery.json').chmod(0o644)
            with self.assertRaises(ValueError): load_operator_recovery(root,self.reviewed,other_tokens=[])


if __name__=='__main__': unittest.main()
