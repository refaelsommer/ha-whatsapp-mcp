from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_protected_inventory import source_inventory,FEATURES,observation_profile


class ProtectedInventoryTests(unittest.TestCase):
    def test_accounts_share_layout_and_disabled_files_remain_in_inventory(self):
        off=dict.fromkeys(FEATURES,False);on=dict.fromkeys(FEATURES,True)
        a=source_inventory('person-a',off);b=source_inventory('person-b',off)
        self.assertEqual(a,b);self.assertEqual(set(a),set(source_inventory('person-a',on)))
        self.assertTrue(a['cloud_token']['optional']);self.assertFalse(source_inventory('person-a',on)['cloud_token']['optional'])
        self.assertTrue(a['maintenance_cloud']['optional']);self.assertFalse(source_inventory('person-a',on)['maintenance_cloud']['optional'])
        self.assertEqual({name for name,v in a.items() if v['public']},{'tls_certificate','tls_host'})
        self.assertFalse(a['effective_options']['public']);self.assertFalse(a['effective_options']['optional'])
        self.assertLessEqual(len(a),64)
        for key in ('standby_config','standby_certificate','standby_tls_key','standby_callback','standby_callback_ca'):
            self.assertTrue(a[key]['optional']);self.assertFalse(a[key]['public']);self.assertEqual(a[key]['owner'],0)
        for key in ('backend_health_config','backend_health_certificate','backend_health_key'):
            self.assertTrue(a[key]['optional']);self.assertFalse(a[key]['public']);self.assertEqual(a[key]['owner'],65532)
        self.assertFalse(any(v['path'].endswith(('.db','.sqlite','.sock')) for v in a.values()))

    def test_gateway_options_and_optional_observer_material_without_implicit_profile(self):
        self.assertEqual(set(source_inventory('gateway',{})),{'recovery_activation','recovery_config','recovery_certificate','recovery_tls_key','effective_options','observation_config','observation_certificate','observation_tls_key','observation_preservation_key','observation_status','maintenance_manifest','standby_config','standby_certificate','standby_tls_key','standby_callback','standby_callback_ca'})
        self.assertTrue(all(v['optional'] for k,v in source_inventory('gateway',{}).items() if k!='effective_options'))
        for account,profile in [('gateway',dict.fromkeys(FEATURES,False)),('person-a',{}),('other',{})]:
            with self.assertRaises(ValueError):source_inventory(account,profile)
        for updates in ({'cloud':1},{'media':True},{'download':True},{'archive':True}):
            profile=dict.fromkeys(FEATURES,False);profile.update(updates)
            with self.assertRaises(ValueError):source_inventory('person-a',profile)

    def test_expected_profile_derivation_needs_no_files_or_live_response(self):
        features=dict.fromkeys(FEATURES,False)
        def derive(artifact='a'*64,**kwargs):
            return observation_profile('person-a',features,artifact,root_owner=0,
                traversable_directories=kwargs.get('traversable',True))
        first=derive();second=derive('b'*64)
        self.assertNotEqual(first['profile_digest'],second['profile_digest'])
        self.assertEqual(first['inventory_digest'],second['inventory_digest'])
        self.assertEqual(first['inventory'],second['inventory'])
        self.assertEqual(first,derive())
        self.assertNotEqual(first['inventory_digest'],derive(traversable=False)['inventory_digest'])
        with self.assertRaises(ValueError):derive('unknown')

    def test_managed_base_and_optional_components(self):
        profile=dict.fromkeys(FEATURES,False);profile['managed']=True
        result=source_inventory('person-a',profile)
        for name in ('managed_aliases','registry_migration','maintenance_manifest','maintenance_legacy','maintenance_http'):
            self.assertFalse(result[name]['optional'])
        self.assertTrue(result['maintenance_publisher']['optional'])
        profile['publisher']=True
        self.assertFalse(source_inventory('person-a',profile)['maintenance_publisher']['optional'])
