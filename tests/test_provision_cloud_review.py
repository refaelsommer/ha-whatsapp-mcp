import json
import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import provision_cloud_review as provision
import cloud_operator_bootstrap as bootstrap
import cloud_operator_inspection_config as inspection
import test_cloud_operator_inspection_config as fixtures
from cloud_observation_service import _private_directory, _private_file


class ReviewProvisioningTests(unittest.TestCase):
    def setUp(self):
        fixtures.OperatorInspectionConfigTests.setUp(self)
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve();self.root.chmod(0o755)
        parent=bootstrap._parent
        for module in (provision,bootstrap):
            self.enterContext(patch.object(module,'_parent',side_effect=lambda p:parent(p,owner=os.geteuid())))
        for module in (provision,bootstrap,inspection):
            self.enterContext(patch.object(module,'_private_directory',side_effect=lambda p:_private_directory(p,owner=os.geteuid())))
            if hasattr(module,'_private_file'):
                self.enterContext(patch.object(module,'_private_file',side_effect=lambda p:_private_file(p,owner=os.geteuid())))
        self.document=dict(version=1,ha_config_directory=str(self.root),entry_unique_id='fixture',snapshot=self.snapshot,
            bindings=self.bindings,platform='arm64',inspection_configuration=self.config)

    def test_complete_private_review_can_bootstrap_without_consent_or_requests(self):
        result=provision.provision_review(self.document)
        self.assertEqual(result,dict(result='review_provisioned',integration_installed=False,entry_registered=False,
                                    execution_authorized=False,live_scope_authorized=False))
        loaded=bootstrap.load_review_bootstrap(self.root/bootstrap.DIRECTORY,'fixture',platform='arm64')
        self.assertFalse(loaded['approval'].enabled)
        for provider in (self.request,self.docker,self.preservation,*self.clients.values()):self.assertEqual(provider.mock_calls,[])
        self.assertEqual(self.root.stat().st_mode&0o777,0o755)
        self.assertTrue((self.root/provision.STATE_DIRECTORY/'journal'/'rollout.sqlite3').is_file())
        self.assertNotIn(str(self.root),json.dumps(result))

    def test_existing_setup_is_not_overwritten_and_inputs_are_frozen(self):
        original=provision.open_operator_inspection
        def change(*args,**kwargs):
            result=original(*args,**kwargs)
            self.document['bindings']['person-a']['slug']='changed_after_validation'
            return result
        with patch.object(provision,'open_operator_inspection',side_effect=change):provision.provision_review(self.document)
        path=self.root/provision.STATE_DIRECTORY/'journal'/'rollout.sqlite3';before=path.read_bytes()
        from cloud_operator_saved_plan import load_saved_plan
        saved=load_saved_plan(path.parent,platform='arm64')
        self.assertEqual(saved['bindings']['person-a']['slug'],'fixture_person-a')
        with self.assertRaises(ValueError):provision.provision_review(self.document)
        self.assertEqual(path.read_bytes(),before)

    def paired_document(self):
        value=copy.deepcopy(self.document);value['version']=2
        target=next(b for b in json.loads(inspection.CATALOG.read_text())['bundles'] if b['id']==self.snapshot['target_bundle'])
        config=copy.deepcopy(self.config)
        for role in config['expected_bundles']:
            config['expected_bundles'][role]=target['id'];config['expected_profiles'][role]='b'*64
            config['docker_reviewed']['bindings'][role]['image_id']=target['components'][role]['config_digests']['arm64']
        value['inspection_target_configuration']=config
        return value

    def test_target_pair_rejects_endpoint_changes_before_any_write(self):
        value=self.paired_document();value['inspection_target_configuration']['observation_directory']='/other'
        with self.assertRaises(ValueError):provision.provision_review(value)
        self.assertEqual(list(self.root.iterdir()),[]);self.supervisor.assert_not_called()

    def test_target_pair_provisioning_reconstructs_both_pins_without_authority(self):
        value=self.paired_document();provision.provision_review(value)
        loaded=bootstrap.load_review_bootstrap(self.root/bootstrap.DIRECTORY,'fixture',platform='arm64')
        target=inspection.load_inspection_configuration(loaded['inspection_target_directory'],loaded['inspection_target_digest'],
            snapshot=self.snapshot,bindings=self.bindings,platform='arm64')
        self.assertEqual(target,value['inspection_target_configuration'])
        self.assertFalse(loaded['approval'].enabled)
        self.request.assert_not_called();self.preservation.assert_not_called()

    def test_second_descriptor_failure_retains_first_and_never_creates_bootstrap(self):
        original=provision.initialize_inspection_configuration
        def write(path,*args,**kwargs):
            if Path(path).name=='target-inspection':raise ValueError('private')
            return original(path,*args,**kwargs)
        with patch.object(provision,'initialize_inspection_configuration',side_effect=write):
            with self.assertRaises(ValueError):provision.provision_review(self.paired_document())
        self.assertTrue((self.root/provision.STATE_DIRECTORY/'inspection'/'inspection.json').exists())
        self.assertFalse((self.root/bootstrap.DIRECTORY).exists())
        with self.assertRaises(ValueError):provision.provision_review(self.paired_document())

    def test_provider_failure_creates_nothing(self):
        self.supervisor.side_effect=ValueError('private provider details')
        with self.assertRaisesRegex(ValueError,'^Review provisioning unavailable; inspect retained private state before retrying$'):
            provision.provision_review(self.document)
        self.assertEqual(list(self.root.iterdir()),[])

    def test_partial_failure_retains_state_without_bootstrap_or_automatic_retry(self):
        with patch.object(provision,'initialize_inspection_configuration',side_effect=ValueError('private')):
            with self.assertRaises(ValueError):provision.provision_review(self.document)
        state=self.root/provision.STATE_DIRECTORY
        self.assertTrue((state/'journal'/'rollout.sqlite3').exists())
        self.assertFalse((self.root/bootstrap.DIRECTORY).exists())
        before={str(p.relative_to(state)):p.read_bytes() for p in state.rglob('*') if p.is_file()}
        self.supervisor.reset_mock()
        with self.assertRaises(ValueError):provision.provision_review(self.document)
        self.supervisor.assert_not_called()
        self.assertEqual(before,{str(p.relative_to(state)):p.read_bytes() for p in state.rglob('*') if p.is_file()})

    def test_cli_rejects_unknown_fields_without_echoing_private_input(self):
        result=subprocess.run([sys.executable,str(Path(provision.__file__))],input=b'{"private":"do-not-echo"}',capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertNotIn(b'do-not-echo',result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout)['result'],'review_provisioning_unavailable')
