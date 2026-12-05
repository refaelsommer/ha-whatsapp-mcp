import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_recovery_inventory import recovery_inventory,bind_sqlite_checks
from cloud_protected_inventory import FEATURES,source_inventory
from cloud_account_observation import ROLES


class RecoveryInventoryTests(unittest.TestCase):
    def test_accounts_share_layout_but_keep_distinct_software_profiles(self):
        features=dict.fromkeys(FEATURES,True)
        a=recovery_inventory('person-a',features,'a'*64)
        b=recovery_inventory('person-b',features,'a'*64)
        self.assertEqual(a['inventory'],b['inventory']);self.assertNotEqual(a['profile_digest'],b['profile_digest'])
        self.assertFalse(a['inventory_complete']);self.assertFalse(a['execution_authorized'])
        for item in source_inventory('person-a',features).values():
            self.assertEqual(a['inventory'][item['path']]['owner'],item['owner'])
        self.assertEqual(len(a['sqlite_paths']),4)
        for name in a['sqlite_paths']:
            self.assertFalse(a['inventory'][name]['optional'])
            self.assertFalse(a['inventory'][name]['public'])
            for suffix in ('-wal','-shm','-journal'):self.assertTrue(a['inventory'][name+suffix]['optional'])

    def test_disabled_features_preserve_optional_existing_journals_and_gateway_is_separate(self):
        a=recovery_inventory('person-a',dict.fromkeys(FEATURES,False),'a'*64)
        self.assertFalse(a['inventory']['store/whatsapp.db']['optional'])
        for path in a['sqlite_paths']:
            if path!='store/whatsapp.db':self.assertTrue(a['inventory'][path]['optional'])
        gateway=recovery_inventory('gateway',{},'b'*64)
        self.assertEqual(gateway['sqlite_paths'],['cloud-maintenance/gate/maintenance.sqlite3'])
        self.assertNotIn('store/whatsapp.db',gateway['inventory'])
        self.assertNotIn('cloud-media/ledger/media.sqlite3',gateway['inventory'])

    def test_revision_three_keeps_disabled_feature_lock_files_explicit(self):
        for role in ('person-a','person-b','gateway'):
            catalog=recovery_inventory(role,{} if role=='gateway' else dict.fromkeys(FEATURES,False),'a'*64)
            self.assertEqual(catalog['inventory_revision'],3)
            locks={p:v for p,v in catalog['inventory'].items() if p.endswith('.lock')}
            self.assertEqual(len(locks),1 if role=='gateway' else 4)
            for item in catalog['inventory'].values():self.assertEqual(item['group'],item['owner'])
            for path,item in locks.items():
                self.assertTrue(item['optional']);self.assertFalse(item['public'])
                self.assertEqual(item['owner'],0 if path.endswith('supervisor.lock') else 65532)
            if role!='gateway':self.assertEqual(locks['cloud-media/supervisor.lock']['parent_owner'],65532)

    def test_recovery_digest_binds_layout_even_with_same_configuration_profile(self):
        from unittest.mock import patch
        from cloud_protected_inventory import observation_profile
        features=dict.fromkeys(FEATURES,False)
        baseline=recovery_inventory('person-a',features,'a'*64)
        repeated=recovery_inventory('person-a',dict(reversed(list(features.items()))),'a'*64)
        self.assertEqual(baseline['inventory_digest'],repeated['inventory_digest'])
        self.assertNotEqual(baseline['inventory_digest'],recovery_inventory('person-b',features,'a'*64)['inventory_digest'])
        profile=observation_profile('person-a',features,'a'*64,root_owner=0,traversable_directories=True)
        profile['inventory']['effective_options']['owner']=65532
        with patch('cloud_recovery_inventory.observation_profile',return_value=profile):
            changed=recovery_inventory('person-a',features,'a'*64)
        self.assertEqual(changed['profile_digest'],baseline['profile_digest'])
        self.assertNotEqual(changed['inventory_digest'],baseline['inventory_digest'])

    def manifest(self):
        return {role:{'data/state':dict(size=1024,sha256='a'*64),
            **{'data/state'+suffix:{'absent':True} for suffix in ('-wal','-shm','-journal')}} for role in ROLES}

    def test_sqlite_selection_copies_manifest_and_does_not_hide_sidecars(self):
        value=self.manifest();paths={role:['state'] for role in ROLES}
        bound=bind_sqlite_checks(value,paths)
        self.assertNotIn('sqlite',value['person-a']['data/state'])
        self.assertTrue(bound['person-a']['data/state']['sqlite'])
        for suffix in ('-wal','-shm','-journal'):
            invalid=copy.deepcopy(value);invalid['person-b']['data/state'+suffix]=dict(size=1,sha256='b'*64)
            with self.assertRaises(ValueError):bind_sqlite_checks(invalid,paths)
        value['person-a']['data/state']={'absent':True}
        self.assertEqual(bind_sqlite_checks(value,paths)['person-a']['data/state'],{'absent':True})

    def test_missing_duplicate_or_foreign_selection_is_rejected(self):
        for paths in ({}, {role:['missing'] for role in ROLES},{role:['state','state'] for role in ROLES}):
            with self.assertRaises(ValueError):bind_sqlite_checks(self.manifest(),paths)


if __name__=='__main__':unittest.main()
