import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import provision_cloud_setup as setup
from cloud_artifact_check import COMPONENTS, CATALOG
from cloud_operator_bootstrap import load_review_bootstrap, DIRECTORY
from cloud_observation_transport import ObservationTransport
import test_cloud_observation_transport as tls_fixture


class SetupInputTests(unittest.TestCase):
    def test_bad_private_stdin_is_redacted(self):
        result=subprocess.run([sys.executable,setup.__file__],input=b'{"token":"private-do-not-echo"}',capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertNotIn(b'private-do-not-echo',result.stdout+result.stderr)
        self.assertFalse(json.loads(result.stdout)['live_scope_authorized'])

    def test_invalid_setup_creates_no_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            document=dict(version=1,ha_config_directory=temporary,entry_unique_id='fixture',snapshot={},
                          bindings={},platform='arm64',providers=dict.fromkeys(setup.PROVIDER_FIELDS))
            with self.assertRaises(ValueError):setup.provision_setup(document)
            self.assertEqual(list(Path(temporary).iterdir()),[])


@unittest.skipUnless(os.geteuid()==0,'Native root fixture required')
class PrivateSetupTests(unittest.TestCase):
    setUpClass=classmethod(tls_fixture.ObservationTLSTests.setUpClass.__func__)
    tearDownClass=classmethod(tls_fixture.ObservationTLSTests.tearDownClass.__func__)

    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve();self.root.chmod(0o700)
        self.config=self.root/'config';self.config.mkdir(mode=0o755)
        self.socket=socket.socket(socket.AF_UNIX);self.addCleanup(self.socket.close)
        self.socket_path=self.root/'docker.sock';self.socket.bind(str(self.socket_path));self.socket_path.chmod(0o600)
        bundles=json.loads(CATALOG.read_text())['bundles'];old,target=bundles[0],bundles[-1]
        self.document=dict(version=1,ha_config_directory=str(self.config),entry_unique_id='fixture',platform='arm64',
            snapshot=dict(target_bundle=target['id'],components={r:dict(installed_version=old['components'][r]['version'],
                store_version=target['components'][r]['version'],available=True) for r in COMPONENTS}),
            bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)},
            providers=dict(supervisor_token='z'*32,repositories=dict.fromkeys(COMPONENTS,'fixture'),
                expected_profiles=dict.fromkeys(COMPONENTS,'a'*64),expected_bundles=dict.fromkeys(COMPONENTS,old['id']),
                observation_accounts={r:dict(url=f'https://127.0.0.1:{9000+i}'+ObservationTransport.PATH,
                    ca_pem=self.cert.read_text(),token=chr(97+i)*32) for i,r in enumerate(COMPONENTS)},
                health_accounts={r:dict(url=f'https://127.0.0.1:{9100+i}/internal/operator-health',
                    ca_pem=self.cert.read_text(),token=chr(100+i)*32) for i,r in enumerate(COMPONENTS[:2])},
                docker_reviewed=dict(version=1,mode='name',socket_path=str(self.socket_path),owner_uid=0,
                    api_version='v1.45',bindings={r:dict(container_name='/fixture_'+r,
                        image_id=old['components'][r]['config_digests']['arm64']) for r in COMPONENTS})))
        self.enterContext(patch('socket.socket.connect',side_effect=AssertionError('No remote access')))
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('No remote access')))

    def test_actual_private_providers_feed_disabled_bootstrap_without_connections(self):
        result=setup.provision_setup(self.document)
        self.assertEqual(result,dict(result='setup_review_provisioned',integration_installed=False,
                                    entry_registered=False,execution_authorized=False,live_scope_authorized=False))
        loaded=load_review_bootstrap(self.config/DIRECTORY,'fixture',platform='arm64')
        self.assertFalse(loaded['approval'].enabled)
        provider=self.config/setup.PROVIDERS_DIRECTORY
        for path in provider.rglob('*'):
            self.assertEqual(path.stat().st_mode&0o777,0o700 if path.is_dir() else 0o600)
        self.assertEqual(len((provider/'observation'/'preservation.key').read_bytes()),32)
        before={str(p.relative_to(provider)):p.read_bytes() for p in provider.rglob('*') if p.is_file()}
        with self.assertRaises(ValueError):setup.provision_setup(self.document)
        self.assertEqual(before,{str(p.relative_to(provider)):p.read_bytes() for p in provider.rglob('*') if p.is_file()})

    def test_duplicate_cross_purpose_tokens_and_wrong_images_create_nothing(self):
        for mode in ('token','image','identity'):
            document=copy.deepcopy(self.document)
            if mode=='token':document['providers']['health_accounts']['person-a']['token']='a'*32
            if mode=='image':document['providers']['docker_reviewed']['bindings']['person-a']['image_id']='sha256:'+'0'*64
            if mode=='identity':document['entry_unique_id']='../invalid'
            with self.subTest(mode=mode),self.assertRaises(ValueError):setup.provision_setup(document)
            self.assertEqual(list(self.config.iterdir()),[])

    def recovery_document(self):
        from cloud_recovery_inventory import recovery_inventory
        from cloud_protected_inventory import FEATURES
        document=copy.deepcopy(self.document);document['version']=2
        accounts={};reviewed={}
        for i,role in enumerate(COMPONENTS):
            features={} if role=='gateway' else dict.fromkeys(FEATURES,False)
            profile=recovery_inventory(role,features,'a'*64)['profile_digest']
            url=f'https://127.0.0.1:{9200+i}/internal/recovery-collections'
            accounts[role]=dict(url=url,ca_pem=self.cert.read_text(),token=chr(106+i)*32)
            reviewed[role]=dict(url=url,features=features,artifact_digest='a'*64,profile_digest=profile)
            document['providers']['expected_profiles'][role]=profile
        document['providers']['recovery']=dict(accounts=accounts,reviewed=reviewed,
            device_jids={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'})
        return document

    def test_combined_recovery_provisioning_and_pinned_reload_keep_review_disabled(self):
        from cloud_setup_recovery import load_setup_recovery
        document=self.recovery_document();result=setup.provision_setup(document)
        self.assertIs(result['execution_authorized'],False)
        provider=self.config/setup.PROVIDERS_DIRECTORY
        tokens=[document['providers']['supervisor_token']]+[
            row['token'] for kind in ('observation_accounts','health_accounts')
            for row in document['providers'][kind].values()]
        loaded=load_setup_recovery(provider,document['providers']['expected_profiles'],tokens)
        self.assertEqual(set(loaded['clients']),set(COMPONENTS))
        self.assertEqual(loaded['device_jids'],document['providers']['recovery']['device_jids'])
        bootstrap=load_review_bootstrap(self.config/DIRECTORY,'fixture',platform='arm64')
        self.assertFalse(bootstrap['approval'].enabled)
        raw=(provider/'recovery'/'recovery.json').read_bytes();changed=json.loads(raw)
        changed['device_jids']['person-a']='31600000003:7@s.whatsapp.net'
        (provider/'recovery'/'recovery.json').write_text(json.dumps(changed))
        with self.assertRaises(ValueError):load_setup_recovery(provider,document['providers']['expected_profiles'],tokens)
        (provider/'recovery'/'recovery.json').write_bytes(raw)
        before={str(p.relative_to(provider)):p.read_bytes() for p in provider.rglob('*') if p.is_file()}
        with self.assertRaises(ValueError):setup.provision_setup(document)
        self.assertEqual(before,{str(p.relative_to(provider)):p.read_bytes() for p in provider.rglob('*') if p.is_file()})
        for path in provider.rglob('*'):
            self.assertEqual(path.stat().st_mode&0o777,0o700 if path.is_dir() else 0o600)

    def test_failed_review_after_recovery_write_retains_state_without_bootstrap(self):
        document=self.recovery_document()
        with patch.object(setup,'provision_review',side_effect=ValueError('private details')):
            with self.assertRaisesRegex(ValueError,'^Setup provisioning unavailable; inspect retained private state before retrying$'):
                setup.provision_setup(document)
        provider=self.config/setup.PROVIDERS_DIRECTORY
        self.assertTrue((provider/'recovery'/'recovery.json').exists())
        self.assertTrue((provider/'recovery-startup.json').exists())
        self.assertFalse((self.config/DIRECTORY).exists())
        with patch.object(setup,'initialize_operator_supervisor') as write:
            with self.assertRaises(ValueError):setup.provision_setup(document)
            write.assert_not_called()

    def test_combined_target_profiles_create_paired_pinned_disabled_review(self):
        from cloud_operator_inspection_config import load_inspection_configuration
        document=self.recovery_document()
        document['providers']['target_profiles']=dict.fromkeys(COMPONENTS,'b'*64)
        setup.provision_setup(document)
        loaded=load_review_bootstrap(self.config/DIRECTORY,'fixture',platform='arm64')
        self.assertFalse(loaded['approval'].enabled)
        target=load_inspection_configuration(loaded['inspection_target_directory'],loaded['inspection_target_digest'],
            snapshot=document['snapshot'],bindings=document['bindings'],platform='arm64')
        self.assertEqual(target['expected_profiles'],dict.fromkeys(COMPONENTS,'b'*64))
        self.assertEqual(target['expected_bundles'],dict.fromkeys(COMPONENTS,document['snapshot']['target_bundle']))
        original=json.loads((self.config/setup.PROVIDERS_DIRECTORY/'docker'/'docker.json').read_text())
        self.assertEqual(original,document['providers']['docker_reviewed'])
        target_path=Path(loaded['inspection_target_directory'])/'inspection.json'
        changed=json.loads(target_path.read_text());changed['configuration']['expected_profiles']['person-a']='c'*64
        target_path.write_text(json.dumps(changed))
        with self.assertRaises(ValueError):load_review_bootstrap(self.config/DIRECTORY,'fixture',platform='arm64')

    def test_bad_recovery_scope_is_rejected_before_any_provider_write(self):
        for mode in ('token','profile','devices','version','target_profiles'):
            document=self.recovery_document();recovery=document['providers']['recovery']
            if mode=='token':recovery['accounts']['person-a']['token']=document['providers']['supervisor_token']
            elif mode=='profile':recovery['reviewed']['person-a']['profile_digest']='f'*64
            elif mode=='devices':recovery['device_jids']['person-b']=recovery['device_jids']['person-a']
            elif mode=='target_profiles':document['providers']['target_profiles']=dict.fromkeys(COMPONENTS,'invalid')
            else:document['version']=1
            with self.subTest(mode=mode),self.assertRaises(ValueError):setup.provision_setup(document)
            self.assertEqual(list(self.config.iterdir()),[])

    def test_failure_after_credential_write_retains_state_and_blocks_retry(self):
        with patch.object(setup,'initialize_operator_health',side_effect=ValueError('private details')):
            with self.assertRaisesRegex(ValueError,'^Setup provisioning unavailable; inspect retained private state before retrying$'):
                setup.provision_setup(self.document)
        provider=self.config/setup.PROVIDERS_DIRECTORY
        self.assertTrue((provider/'supervisor'/'supervisor.json').exists())
        self.assertFalse((self.config/DIRECTORY).exists())
        with patch.object(setup,'initialize_operator_supervisor') as write:
            with self.assertRaises(ValueError):setup.provision_setup(self.document)
            write.assert_not_called()
