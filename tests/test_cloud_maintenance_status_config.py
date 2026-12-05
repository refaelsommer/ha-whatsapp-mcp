import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import AccountObservationError
from cloud_maintenance_status_config import initialize_status,load_status


class StatusConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.path=self.root/'status'
    def load(self,account='person-a',**kwargs):
        return load_status(self.path,account,owner_uid=kwargs.get('owner_uid',os.geteuid()))
    def test_separate_tokens_no_output_and_private_modes(self):
        self.assertIsNone(initialize_status(self.path,'person-a',client_uid=0))
        first=self.load();self.assertEqual(first['client_uid'],0);self.assertEqual(len(first['token']),64)
        self.assertEqual(self.path.stat().st_mode&0o777,0o700)
        self.assertEqual((self.path/'credentials.json').stat().st_mode&0o777,0o600)
        other=self.root/'other';initialize_status(other,'person-b',client_uid=0)
        self.assertNotEqual(first['token'],load_status(other,'person-b',owner_uid=os.geteuid())['token'])
    def test_existing_partial_directory_never_repaired(self):
        self.path.mkdir(mode=0o700)
        with self.assertRaises(AccountObservationError):initialize_status(self.path,'person-a',client_uid=0)
        self.assertEqual(list(self.path.iterdir()),[])
        with self.assertRaises(AccountObservationError):self.load()
    def test_account_owner_modes_links_and_malformed_data_rejected(self):
        initialize_status(self.path,'person-a',client_uid=0)
        file=self.path/'credentials.json';original=file.read_bytes()
        with self.assertRaises(AccountObservationError):self.load('person-b')
        with self.assertRaises(AccountObservationError):self.load(owner_uid=os.geteuid()+1)
        file.chmod(0o644)
        with self.assertRaises(AccountObservationError):self.load()
        file.chmod(0o600);os.link(file,self.root/'copy')
        with self.assertRaises(AccountObservationError):self.load()
        (self.root/'copy').unlink();file.unlink();file.symlink_to(self.root/'missing')
        with self.assertRaises(AccountObservationError):self.load()
        file.unlink();file.write_bytes(original);file.chmod(0o600)
        for mutate in (lambda v:v.update(version=True),lambda v:v.update(client_uid=True),lambda v:v.update(extra='secret')):
            value=json.loads(original);mutate(value);file.write_text(json.dumps(value))
            with self.assertRaises(AccountObservationError):self.load()
        file.write_bytes(original[:-1]+b',"version":1}')
        with self.assertRaises(AccountObservationError):self.load()
    def test_invalid_provisioning_does_not_claim_directory(self):
        for account,uid in [('other',0),('person-a',True),('person-a',-1)]:
            with self.assertRaises(AccountObservationError):initialize_status(self.path,account,client_uid=uid)
            self.assertFalse(self.path.exists())


if __name__=='__main__':unittest.main()
