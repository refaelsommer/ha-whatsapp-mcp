import copy
import json
import os
import tempfile
from unittest.mock import patch
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_observation_startup import validate_startup_binding, load_startup_binding, initialize_startup_binding, replace_startup_binding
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


class StartupFileBoundaryTests(unittest.TestCase):
    def test_absent_directory_does_not_activate_or_create_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            self.assertIsNone(load_startup_binding(root,'gateway',{}))
            self.assertEqual(list(root.iterdir()),[])

    def test_nonroot_cannot_provision(self):
        with tempfile.TemporaryDirectory() as temp,patch('os.geteuid',return_value=65532):
            with self.assertRaises(AccountObservationError):initialize_startup_binding(temp,{})
            with self.assertRaises(AccountObservationError):replace_startup_binding(temp,{}, {})
            self.assertEqual(list(Path(temp).iterdir()),[])


@unittest.skipUnless(os.geteuid()==0,'Native root file ownership required')
class StartupFileTests(unittest.TestCase):
    def test_private_roundtrip_all_roles_and_no_overwrite(self):
        for account in ('person-a','person-b','gateway'):
            with self.subTest(account=account),tempfile.TemporaryDirectory() as temp:
                root=Path(temp).resolve();directory=root/'cloud-observation';directory.mkdir(mode=0o700)
                service=directory/'service.json';service.write_text(json.dumps(dict(version=1,account=account)));service.chmod(0o600)
                features={} if account=='gateway' else dict.fromkeys(FEATURES,False)
                if features:features['managed']=True
                binding=dict(version=1,account=account,artifact_digest='a'*64,features=features)
                self.assertIsNone(load_startup_binding(root,account,features))
                initialize_startup_binding(root,binding)
                self.assertEqual(load_startup_binding(root,account,features),binding)
                path=directory/'startup.json';original=path.read_bytes()
                self.assertEqual(path.stat().st_mode&0o777,0o600)
                with self.assertRaises(AccountObservationError):initialize_startup_binding(root,dict(binding,artifact_digest='b'*64))
                self.assertEqual(path.read_bytes(),original)
                for raw in (b'null',b'{"PRIVATE":true}',json.dumps(dict(binding,account='foreign')).encode()):
                    path.write_bytes(raw)
                    with self.assertRaises(AccountObservationError) as error:load_startup_binding(root,account,features)
                    self.assertNotIn('PRIVATE',str(error.exception))
                path.write_bytes(original);path.chmod(0o644)
                with self.assertRaises(AccountObservationError):load_startup_binding(root,account,features)
                path.chmod(0o600);path.rename(directory/'saved.json');path.symlink_to('saved.json')
                with self.assertRaises(AccountObservationError):load_startup_binding(root,account,features)

    def test_foreign_service_and_changed_source_do_not_create_binding(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();directory=root/'cloud-observation';directory.mkdir(mode=0o700)
            service=directory/'service.json';service.write_text('{"version":1,"account":"person-a"}');service.chmod(0o600)
            binding=dict(version=1,account='gateway',artifact_digest='a'*64,features={})
            with self.assertRaises(AccountObservationError):initialize_startup_binding(root,binding)
            self.assertFalse((directory/'startup.json').exists())
            service.write_text('{"version":1,"account":"gateway"}')
            from cloud_observation_service import _private_file
            calls=0
            def read(path):
                nonlocal calls
                calls+=1;result=_private_file(path)
                return result if calls==1 else (result[0]+b' ',result[1])
            with patch('cloud_observation_service._private_file',side_effect=read):
                with self.assertRaises(AccountObservationError):initialize_startup_binding(root,binding)
            self.assertFalse((directory/'startup.json').exists())


    def transition_fixture(self,root,account='gateway'):
        directory=root/'cloud-observation';directory.mkdir(mode=0o700)
        service=directory/'service.json';service.write_text(json.dumps(dict(version=1,account=account)));service.chmod(0o600)
        features={} if account=='gateway' else dict.fromkeys(FEATURES,False)
        if features:features['managed']=True
        before=dict(version=1,account=account,artifact_digest='a'*64,features=features)
        after=dict(before,artifact_digest='b'*64)
        initialize_startup_binding(root,before)
        return before,after,directory

    def test_software_replacement_retry_and_reverse_for_all_roles(self):
        for account in ('person-a','person-b','gateway'):
            with self.subTest(account=account),tempfile.TemporaryDirectory() as temp:
                root=Path(temp).resolve();before,after,directory=self.transition_fixture(root,account)
                service=(directory/'service.json').read_bytes()
                self.assertEqual(replace_startup_binding(root,before,after),'replaced')
                self.assertEqual(load_startup_binding(root,account,after['features']),after)
                self.assertEqual(replace_startup_binding(root,before,after),'already_target')
                self.assertEqual(replace_startup_binding(root,after,before),'replaced')
                self.assertEqual(load_startup_binding(root,account,before['features']),before)
                self.assertEqual((directory/'service.json').read_bytes(),service)
                self.assertEqual(set(p.name for p in directory.iterdir()),{'startup.json','service.json'})

    def test_transition_rejects_scope_changes_drift_and_busy_owner(self):
        import fcntl
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();before,after,directory=self.transition_fixture(root,'person-a')
            path=directory/'startup.json';original=path.read_bytes()
            bad_targets=[dict(after,account='person-b'),dict(after,features=dict(after['features'],publisher=True)),before]
            for target in bad_targets:
                with self.assertRaises(AccountObservationError):replace_startup_binding(root,before,target)
                self.assertEqual(path.read_bytes(),original)
            path.write_text(json.dumps(dict(before,artifact_digest='c'*64)))
            with self.assertRaises(AccountObservationError):replace_startup_binding(root,before,after)
            path.write_bytes(original)
            descriptor=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
            try:
                fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(AccountObservationError):replace_startup_binding(root,before,after)
            finally:os.close(descriptor)
            self.assertEqual(path.read_bytes(),original)
            self.assertFalse((directory/'.startup-next.json').exists())

    def test_interrupted_staging_is_retained_and_never_reused(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();before,after,directory=self.transition_fixture(root)
            with patch('os.replace',side_effect=OSError('PRIVATE fixture')):
                with self.assertRaises(AccountObservationError) as error:replace_startup_binding(root,before,after)
                self.assertNotIn('PRIVATE',str(error.exception))
            pending=directory/'.startup-next.json';retained=pending.read_bytes()
            self.assertEqual(load_startup_binding(root,'gateway',{}),before)
            with self.assertRaises(AccountObservationError):replace_startup_binding(root,before,after)
            self.assertEqual(pending.read_bytes(),retained)

    def test_failure_after_atomic_replace_is_reconciled_by_exact_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();before,after,directory=self.transition_fixture(root)
            actual=os.replace
            def replace_then_fail(*args,**kwargs):
                actual(*args,**kwargs);raise OSError('synthetic lost acknowledgement')
            with patch('os.replace',side_effect=replace_then_fail):
                with self.assertRaises(AccountObservationError):replace_startup_binding(root,before,after)
            self.assertEqual(load_startup_binding(root,'gateway',{}),after)
            self.assertEqual(replace_startup_binding(root,before,after),'already_target')
            self.assertFalse((directory/'.startup-next.json').exists())


if __name__=='__main__':unittest.main()
