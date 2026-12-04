import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import COMPONENTS
from cloud_preservation_collection import collect_configuration_digests,PreservationCollectionError

KEY=b'fixture-only-preservation-key-001'
BINDINGS={role:dict(slug='fixture_'+role.replace('-','_'),repository='fixture_repo') for role in COMPONENTS}


def raw(role):
    return json.dumps(dict(component=role,**BINDINGS[role],options={'private':'PRIVATE_TOKEN'},
        system_options={'auto_update':False},protected_state={'private':'PRIVATE_CONFIG'})).encode()


class PreservationCollectionTests(unittest.TestCase):
    def test_bound_two_passes_return_only_digests(self):
        calls=[]
        def read(role,slug):calls.append((role,slug));return raw(role)
        result=collect_configuration_digests(read,BINDINGS,KEY)
        self.assertEqual(calls,[(role,BINDINGS[role]['slug']) for role in COMPONENTS]*2)
        self.assertTrue(result['stable_across_reads'])
        self.assertFalse(result['source_authenticated']);self.assertFalse(result['snapshot_complete'])
        self.assertFalse(result['execution_authorized']);self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertEqual(len({row['configuration_digest'] for row in result['components'].values()}),3)

    def test_changed_second_pass_rejects_without_partial_report(self):
        calls=[]
        def read(role,slug):
            calls.append(role)
            return raw(role).replace(b'PRIVATE_TOKEN',b'CHANGED') if len(calls)>3 else raw(role)
        with self.assertRaises(PreservationCollectionError):collect_configuration_digests(read,BINDINGS,KEY)
        self.assertEqual(len(calls),4)

    def test_wrong_account_repository_or_missing_state_rejected(self):
        for field,value in (('component','other'),('slug','other'),('repository','other'),('protected_state',{})):
            def read(role,slug):
                item=json.loads(raw(role));item[field]=value;return json.dumps(item).encode()
            with self.assertRaises(PreservationCollectionError):collect_configuration_digests(read,BINDINGS,KEY)

    def test_invalid_bindings_or_key_fail_before_provider(self):
        calls=[]
        def read(*args):calls.append(args);return b''
        for bindings,key in (({},KEY),(BINDINGS,b'x'),({r:BINDINGS['person-a'] for r in COMPONENTS},KEY)):
            with self.assertRaises(PreservationCollectionError):collect_configuration_digests(read,bindings,key)
        self.assertFalse(calls)

    def test_provider_mutation_does_not_change_bound_account(self):
        bindings=copy.deepcopy(BINDINGS);calls=[]
        def read(role,slug):
            calls.append(slug);bindings['person-b']['slug']='other';return raw(role)
        collect_configuration_digests(read,bindings,KEY)
        self.assertEqual(calls,[BINDINGS[role]['slug'] for role in COMPONENTS]*2)

    def test_slow_provider_and_errors_fail_closed_without_secret_echo(self):
        ticks=[0]
        def slow(role,slug):ticks[0]=31;return raw(role)
        with self.assertRaises(PreservationCollectionError):
            collect_configuration_digests(slow,BINDINGS,KEY,monotonic=lambda:ticks[0])
        def failure(*args):raise ValueError('PRIVATE_TOKEN')
        with self.assertRaises(PreservationCollectionError) as caught:
            collect_configuration_digests(failure,BINDINGS,KEY)
        self.assertNotIn('PRIVATE',str(caught.exception))
