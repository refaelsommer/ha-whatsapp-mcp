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
import provision_cloud_maintenance as maintenance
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

    def maintenance_fixture(self):
        import copy
        from dataclasses import asdict
        from cloud_rollout_executor import MaintenanceApproval
        target=next(b for b in json.loads(inspection.CATALOG.read_text())['bundles'] if b['id']==self.snapshot['target_bundle'])
        config=copy.deepcopy(self.config)
        for role in config['expected_bundles']:
            config['expected_bundles'][role]=target['id'];config['expected_profiles'][role]='b'*64
            config['docker_reviewed']['bindings'][role]['image_id']=target['components'][role]['config_digests']['arm64']
        path=self.private/'target'
        digest=inspection.initialize_inspection_configuration(path,config,snapshot=self.snapshot,bindings=self.bindings,platform='arm64')
        bootstrap.initialize_review_bootstrap(self.path,**self.args,inspection_target_directory=path,inspection_target_digest=digest)
        review=self.load()
        for name in ('callbacks','recovery'):(self.private/name).mkdir(mode=0o700)
        proposal=MaintenanceApproval('fixture_maintenance',review['approval'].plan_fingerprint,'fixture_backup',900,1500,True)
        document=dict(version=1,plan_fingerprint=proposal.plan_fingerprint,approval=asdict(proposal),
            standby_private_directory=str(self.private/'callbacks'),recovery_setup_directory=str(self.private/'recovery'),
            recovery_other_tokens=['o'*32],backup=dict(token='s'*32,password='synthetic-password',
                backup_slug='fixture_backup',location=None,created_after=1,created_before=2))
        return review,document,self.private/'maintenance'

    def test_private_maintenance_restart_preserves_window_and_never_records_consent(self):
        review,document,path=self.maintenance_fixture()
        before=(self.journal/'rollout.sqlite3').read_bytes()
        digest=bootstrap.initialize_maintenance_configuration(path,document,review_bindings=review)
        loaded=bootstrap.load_maintenance_configuration(path,digest,review_bindings=review)
        self.assertTrue(loaded['maintenance_executor']);self.assertEqual(loaded['approval'].expires,1500)
        self.assertEqual(loaded['approval'].starts,900);self.assertIsNone(loaded['observe']);self.assertIsNone(loaded['preflight'])
        self.assertEqual(loaded['backup_configuration']['bindings'],{r:dict(slug=b['slug'],version=self.snapshot['components'][r]['installed_version']) for r,b in self.bindings.items()})
        self.assertEqual((self.journal/'rollout.sqlite3').read_bytes(),before)
        self.assertFalse(self.load()['approval'].enabled)  # Review bootstrap remains disabled.
        self.assertEqual((path/'maintenance.json').stat().st_mode&0o777,0o600)
        self.supervisor.assert_not_called();self.preserve.assert_not_called()
        with self.assertRaises(ValueError):bootstrap.initialize_maintenance_configuration(path,document,review_bindings=review)
        changed=json.loads((path/'maintenance.json').read_text());changed['approval']['expires']=1600
        (path/'maintenance.json').write_text(json.dumps(changed))
        with self.assertRaises(ValueError):bootstrap.load_maintenance_configuration(path,digest,review_bindings=review)

    def test_maintenance_wrong_plan_or_backup_denied_before_write(self):
        import copy
        review,document,path=self.maintenance_fixture()
        for changed in (dict(document,plan_fingerprint='f'*64),dict(document,unexpected=True)):
            with self.assertRaises(ValueError):bootstrap.initialize_maintenance_configuration(path,changed,review_bindings=review)
            self.assertFalse(path.exists())
        changed=copy.deepcopy(document);changed['backup']['backup_slug']='other'
        with self.assertRaises(ValueError):bootstrap.initialize_maintenance_configuration(path,changed,review_bindings=review)
        self.assertFalse(path.exists())

    def test_entry_selection_is_explicit_pinned_and_preserves_consent(self):
        review,document,path=self.maintenance_fixture()
        digest=bootstrap.initialize_maintenance_configuration(path,document,review_bindings=review)
        load=lambda:bootstrap.load_entry_bootstrap(self.path,'fixture',platform='arm64')
        self.assertFalse(load()['approval'].enabled)
        before=(self.journal/'rollout.sqlite3').read_bytes()
        args=dict(entry_unique_id='fixture',platform='arm64',maintenance_directory=path,maintenance_digest=digest)
        bootstrap.initialize_maintenance_selection(self.path,**args)
        loaded=load()
        self.assertTrue(loaded['maintenance_executor'])
        self.assertEqual((loaded['approval'].starts,loaded['approval'].expires),(900,1500))
        self.assertEqual((self.journal/'rollout.sqlite3').read_bytes(),before)
        self.assertFalse(self.load()['approval'].enabled)
        selection=self.path/'maintenance-selection.json'
        self.assertEqual(selection.stat().st_mode&0o777,0o600)
        with self.assertRaises(ValueError):bootstrap.initialize_maintenance_selection(self.path,**args)
        raw=selection.read_bytes()
        for changed in (dict(json.loads(raw),maintenance_digest='0'*64),dict(json.loads(raw),bootstrap_digest='0'*64),
                        dict(json.loads(raw),unexpected=True)):
            selection.write_text(json.dumps(changed))
            with self.assertRaises(ValueError):load()
        selection.write_bytes(raw)
        selection.chmod(0o644)
        with self.assertRaises(ValueError):load()
        selection.chmod(0o600);selection.unlink();selection.symlink_to(self.path/'missing')
        with self.assertRaises(ValueError):load()
        self.supervisor.assert_not_called();self.preserve.assert_not_called()

    def test_selection_rejects_wrong_entry_before_writing(self):
        review,document,path=self.maintenance_fixture()
        digest=bootstrap.initialize_maintenance_configuration(path,document,review_bindings=review)
        with self.assertRaises(ValueError):
            bootstrap.initialize_maintenance_selection(self.path,entry_unique_id='other',platform='arm64',
                maintenance_directory=path,maintenance_digest=digest)
        self.assertFalse((self.path/'maintenance-selection.json').exists())

    def test_stdin_preparation_selects_record_without_changing_consent(self):
        review,document,_=self.maintenance_fixture()
        value=dict(version=1,ha_config_directory=str(self.root),entry_unique_id='fixture',
                   platform='arm64',maintenance=document)
        before=(self.journal/'rollout.sqlite3').read_bytes()
        result=maintenance.provision_maintenance(value)
        self.assertEqual(result,dict(result='maintenance_prepared',entry_reloaded=False,consent_recorded=False,
            execution_authorized=False,live_scope_authorized=False))
        loaded=bootstrap.load_entry_bootstrap(self.path,'fixture',platform='arm64')
        self.assertEqual(loaded['approval'].expires,1500)
        self.assertEqual((self.journal/'rollout.sqlite3').read_bytes(),before)
        with self.assertRaises(ValueError):maintenance.provision_maintenance(value)
        self.supervisor.assert_not_called();self.preserve.assert_not_called()

    def test_preparation_retains_partial_record_and_requires_review(self):
        _,document,_=self.maintenance_fixture()
        value=dict(version=1,ha_config_directory=str(self.root),entry_unique_id='fixture',
                   platform='arm64',maintenance=document)
        with patch.object(maintenance,'initialize_maintenance_selection',side_effect=ValueError('private')):
            with self.assertRaisesRegex(ValueError,'^Maintenance preparation unavailable; inspect retained private state before retrying$'):
                maintenance.provision_maintenance(value)
        record=self.path/'maintenance'/'maintenance.json'
        before=record.read_bytes()
        self.assertFalse((self.path/'maintenance-selection.json').exists())
        self.assertFalse(bootstrap.load_entry_bootstrap(self.path,'fixture',platform='arm64')['approval'].enabled)
        with self.assertRaises(ValueError):maintenance.provision_maintenance(value)
        self.assertEqual(record.read_bytes(),before)

    def test_preparation_cli_rejects_private_invalid_input_without_echo(self):
        import subprocess
        for payload in (b'{"secret":"private-test-token"}',b'{"version":1,"version":1}',b'x'*65537):
            result=subprocess.run([sys.executable,str(Path(maintenance.__file__))],input=payload,capture_output=True)
            self.assertEqual(result.returncode,2)
            self.assertNotIn(b'private-test-token',result.stdout+result.stderr)
            self.assertEqual(result.stderr,b'')
            self.assertEqual(json.loads(result.stdout)['result'],'maintenance_preparation_unavailable')

    def test_preparation_v2_derives_standby_path_and_reviews_before_write(self):
        _,document,_=self.maintenance_fixture()
        document.pop('standby_private_directory')
        value=dict(version=2,ha_config_directory=str(self.root),entry_unique_id='fixture',
            platform='arm64',maintenance=document,standby={'synthetic':'provider'})
        def provision(path,accounts,profiles):
            self.assertEqual(Path(path),self.path/'standby')
            self.assertEqual(profiles,self.config['expected_profiles'])
            Path(path).mkdir(mode=0o700)
        with patch.object(maintenance,'review_setup_standby',side_effect=ValueError('invalid')):
            with self.assertRaises(ValueError):maintenance.provision_maintenance(value)
        self.assertFalse((self.path/'standby').exists())
        self.assertFalse((self.path/'maintenance').exists())
        with patch.object(maintenance,'review_setup_standby') as reviewed,patch.object(maintenance,'provision_setup_standby',side_effect=provision):
            self.assertEqual(maintenance.provision_maintenance(value)['result'],'maintenance_prepared')
            reviewed.assert_called_once_with(value['standby'],self.config['expected_profiles'])
        loaded=bootstrap.load_entry_bootstrap(self.path,'fixture',platform='arm64')
        self.assertEqual(loaded['standby_private_directory'],str(self.path/'standby'))
        self.assertEqual(loaded['approval'].expires,1500)

    @unittest.skipUnless(os.geteuid()==0 and os.environ.get('WA_TEST_TLS_DIRECTORY'),'Native root TLS fixture required')
    def test_preparation_v2_real_private_tls_and_selected_restart_without_network(self):
        from cloud_operator_callback_config import load_operator_callbacks
        from cloud_operator_parent_config import load_operator_parents
        from cloud_standby_transport import StandbyTransport
        _,document,_=self.maintenance_fixture()
        document.pop('standby_private_directory')
        tls=Path(os.environ['WA_TEST_TLS_DIRECTORY'])
        cert=(tls/'cert.pem').read_text();key=(tls/'key.pem').read_text()
        roles=('person-a','person-b','gateway')
        accounts={role:dict(host='127.0.0.1',port=9700+i,certificate=cert,private_key=key,
            callback_token=str(i*3+1)*64,parent_control_token=str(i*3+2)*64,observation_token=str(i*3+3)*64,
            parent_url='https://127.0.0.1:'+str(9800+i)+StandbyTransport.PATH,parent_ca=cert)
            for i,role in enumerate(roles)}
        value=dict(version=2,ha_config_directory=str(self.root),entry_unique_id='fixture',
            platform='arm64',maintenance=document,standby=accounts)
        before=(self.journal/'rollout.sqlite3').read_bytes()
        with patch('socket.socket',side_effect=AssertionError('preparation must remain offline')):
            result=maintenance.provision_maintenance(value)
            loaded=bootstrap.load_entry_bootstrap(self.path,'fixture',platform='arm64')
            callbacks=load_operator_callbacks(loaded['standby_private_directory'])
            clients=load_operator_parents(loaded['standby_private_directory'],callbacks)
        self.assertEqual(result['result'],'maintenance_prepared')
        self.assertFalse(result['consent_recorded']);self.assertFalse(result['entry_reloaded'])
        self.assertEqual((self.journal/'rollout.sqlite3').read_bytes(),before)
        self.assertEqual(loaded['approval'].expires,1500)
        self.assertFalse(self.load()['approval'].enabled)
        for role,client in clients.items():
            self.assertEqual(client.profile,self.config['expected_profiles'][role])
            self.assertIsNone(client._runtime)
        self.supervisor.assert_not_called();self.preserve.assert_not_called()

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
