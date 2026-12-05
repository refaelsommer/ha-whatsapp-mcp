import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_observation_startup import validate_startup_binding
from cloud_account_observation import AccountObservationError
from cloud_protected_inventory import FEATURES


class ObservationStartupTests(unittest.TestCase):
    def fixture(self,account='person-a'):
        features=dict.fromkeys(FEATURES,False);features['managed']=True
        return features,dict(version=1,account=account,artifact_digest='a'*64,features=features.copy())

    def test_disabled_has_no_activation_or_dependency(self):
        self.assertIsNone(validate_startup_binding(None,'person-a',{}))

    def test_both_accounts_bind_without_mutating_input(self):
        for account in ('person-a','person-b'):
            features,binding=self.fixture(account);before=copy.deepcopy(binding)
            self.assertEqual(validate_startup_binding(binding,account,features),'a'*64)
            self.assertEqual(binding,before)

    def test_malformed_foreign_and_mismatched_bindings_are_denied(self):
        features,binding=self.fixture()
        cases=[False,{},dict(binding,version=True),dict(binding,account='person-b'),
               dict(binding,artifact_digest='a'*40),dict(binding,extra='private'),
               dict(binding,features=dict(binding['features'],publisher=True)),
               dict(binding,features=dict(binding['features'],managed=1))]
        for value in cases:
            with self.subTest(value=value),self.assertRaisesRegex(AccountObservationError,'^Observation startup binding does not match effective account state$'):
                validate_startup_binding(value,'person-a',features)

    def test_gateway_requires_empty_feature_profile(self):
        binding=dict(version=1,account='gateway',artifact_digest='a'*64,features={})
        self.assertEqual(validate_startup_binding(binding,'gateway',{}),'a'*64)
        with self.assertRaises(AccountObservationError):
            validate_startup_binding(dict(binding,features={'managed':True}),'gateway',{'managed':True})

    def test_nonmanaged_or_inconsistent_effective_features_denied(self):
        for changes in ({'managed':False},{'managed':1},{'download':True},{'archive':True}):
            features,binding=self.fixture();features.update(changes);binding['features']=features.copy()
            with self.assertRaises(AccountObservationError):validate_startup_binding(binding,'person-a',features)


if __name__=='__main__':unittest.main()
