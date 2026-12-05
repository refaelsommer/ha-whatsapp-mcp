import copy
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
from cloud_operator_recovery_config import _clients, initialize_operator_recovery, load_operator_recovery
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
