import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_operator_bootstrap as bootstrap
import cloud_operator_inspection_config as inspection
import test_cloud_operator_inspection_config as fixtures
from cloud_observation_service import _private_directory, _private_file
from cloud_rollout_journal import RolloutJournal


class ReviewBootstrapTests(unittest.TestCase):
    def setUp(self):
        fixtures.OperatorInspectionConfigTests.setUp(self)
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve();self.root.chmod(0o755)
        self.path=self.root/bootstrap.DIRECTORY
        self.stage=self.root/'stage';self.stage.mkdir(mode=0o700)
        self.journal=self.root/'journal'
        journal=RolloutJournal(self.journal,self.snapshot,self.bindings,'arm64');journal.close()
        for module in (bootstrap,inspection):
            self.enterContext(patch.object(module,'_private_directory',side_effect=lambda p:_private_directory(p,owner=os.geteuid())))
            self.enterContext(patch.object(module,'_private_file',side_effect=lambda p:_private_file(p,owner=os.geteuid())))
        parent=bootstrap._parent
        self.enterContext(patch.object(bootstrap,'_parent',side_effect=lambda p:parent(p,owner=os.geteuid())))
        # Descriptor provisioning requires its private parent, unlike HA's /config.
        self.private=self.root/'private';self.private.mkdir(mode=0o700)
        self.inspection_path=self.private/'inspection'
        self.digest=inspection.initialize_inspection_configuration(self.inspection_path,self.config,
            snapshot=self.snapshot,bindings=self.bindings,platform='arm64')
        self.args=dict(entry_unique_id='fixture',journal_directory=self.journal,staging_directory=self.stage,
            platform='arm64',inspection_directory=self.inspection_path,inspection_digest=self.digest)

    def load(self,**changes):
        args=dict(platform='arm64');args.update(changes)
        return bootstrap.load_review_bootstrap(self.path,'fixture',**args)

    def test_restart_returns_disabled_review_and_no_live_providers(self):
        bootstrap.initialize_review_bootstrap(self.path,**self.args)
        before={p:p.read_bytes() for p in (self.path/'bootstrap.json',self.journal/'rollout.sqlite3',self.inspection_path/'inspection.json')}
        loaded=self.load()
        self.assertFalse(loaded['approval'].enabled)
        self.assertEqual((loaded['approval'].starts,loaded['approval'].expires),(0,1))
        self.assertEqual(loaded['saved_plan_directory'],str(self.journal))
        for key in ('request','observe','preflight'):
            with self.assertRaises(ValueError):loaded[key]('fixture')
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.supervisor.assert_not_called();self.preserve.assert_not_called()
        self.assertEqual(self.root.stat().st_mode&0o777,0o755)
        self.assertEqual(self.path.stat().st_mode&0o777,0o700)
        self.assertEqual((self.path/'bootstrap.json').stat().st_mode&0o777,0o600)

    def test_entry_platform_pin_and_unknown_fields_rejected(self):
        bootstrap.initialize_review_bootstrap(self.path,**self.args)
        with self.assertRaises(ValueError):self.load(platform='amd64')
        with self.assertRaises(ValueError):bootstrap.load_review_bootstrap(self.path,'foreign',platform='arm64')
        path=self.path/'bootstrap.json';raw=path.read_bytes()
        for extra in ({'inspection_digest':'0'*64},{'enabled':True}):
            value=json.loads(raw);value.update(extra);path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):self.load()
        self.supervisor.assert_not_called()

    def test_pinned_target_restart_remains_disabled_and_detects_changed_descriptor(self):
        import copy
        target=next(b for b in json.loads(inspection.CATALOG.read_text())['bundles'] if b['id']==self.snapshot['target_bundle'])
        config=copy.deepcopy(self.config)
        for role in config['expected_bundles']:
            config['expected_bundles'][role]=target['id'];config['expected_profiles'][role]='b'*64
            config['docker_reviewed']['bindings'][role]['image_id']=target['components'][role]['config_digests']['arm64']
        path=self.private/'target-inspection'
        digest=inspection.initialize_inspection_configuration(path,config,snapshot=self.snapshot,bindings=self.bindings,platform='arm64')
        for extra in (dict(inspection_target_directory=path),dict(inspection_target_digest=digest)):
            with self.assertRaises(ValueError):bootstrap.initialize_review_bootstrap(self.path,**self.args,**extra)
            self.assertFalse(self.path.exists())
        bootstrap.initialize_review_bootstrap(self.path,**self.args,
            inspection_target_directory=path,inspection_target_digest=digest)
        loaded=self.load()
        self.assertEqual(loaded['inspection_target_directory'],str(path))
        self.assertEqual(loaded['inspection_target_digest'],digest)
        self.assertFalse(loaded['approval'].enabled)
        self.assertEqual((loaded['approval'].starts,loaded['approval'].expires),(0,1))
        descriptor=path/'inspection.json';value=json.loads(descriptor.read_text())
        value['configuration']['expected_profiles']['person-a']='c'*64
        descriptor.write_text(json.dumps(value))
        with self.assertRaises(ValueError):self.load()
        self.supervisor.assert_not_called();self.preserve.assert_not_called()

    def test_private_bootstrap_not_overwritten_or_repaired(self):
        bootstrap.initialize_review_bootstrap(self.path,**self.args)
        path=self.path/'bootstrap.json';raw=path.read_bytes()
        with self.assertRaises(ValueError):bootstrap.initialize_review_bootstrap(self.path,**self.args)
        self.assertEqual(path.read_bytes(),raw)
        path.chmod(0o644)
        with self.assertRaises(ValueError):self.load()
        self.assertEqual(path.stat().st_mode&0o777,0o644)
        path.chmod(0o600);saved=path.with_name('saved.json');path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(ValueError):self.load()

    def test_non_private_or_writable_parent_and_active_journal_rejected(self):
        self.root.chmod(0o777)
        with self.assertRaises(ValueError):bootstrap.initialize_review_bootstrap(self.path,**self.args)
        self.assertFalse(self.path.exists());self.root.chmod(0o755)
        journal=RolloutJournal(self.journal,self.snapshot,self.bindings,'arm64')
        try:
            with self.assertRaises(ValueError):bootstrap.initialize_review_bootstrap(self.path,**self.args)
        finally:journal.close()
        self.assertFalse(self.path.exists())

    def test_flow_identity_is_validated_and_returns_only_identity_and_pin(self):
        bootstrap.initialize_review_bootstrap(self.path,**self.args)
        value=bootstrap.review_bootstrap_identity(self.path,platform='arm64')
        self.assertEqual(set(value),{'unique_id','bootstrap_digest'})
        self.assertEqual(value['unique_id'],'fixture')
        self.assertEqual(len(value['bootstrap_digest']),64)
        self.assertNotIn(str(self.root),json.dumps(value))
        with self.assertRaises(ValueError):bootstrap.review_bootstrap_identity(self.path,platform='amd64')
        self.supervisor.assert_not_called();self.preserve.assert_not_called()
