import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_observation_provision import initialize_observation
from cloud_protected_inventory import observation_profile
from cloud_standby_request import StandbyRequestError
from cloud_standby_service import initialize_standby, open_standby
from cloud_standby_transport import StandbyClient, StandbyTransport


class StandbyServiceBoundaryTests(unittest.TestCase):
    def test_nonroot_cannot_provision_or_open_or_call_authorizer(self):
        with tempfile.TemporaryDirectory() as directory,patch('cloud_standby_service.os.geteuid',return_value=65532):
            authorize=Mock()
            with self.assertRaises(StandbyRequestError):initialize_standby(directory,'gateway',bind_host='127.0.0.1',bind_port=9444,certificate=b'private',private_key=b'private')
            with self.assertRaises(StandbyRequestError):open_standby(directory,'gateway','a'*64,{},authorize)
            authorize.assert_not_called();self.assertEqual(list(Path(directory).iterdir()),[])


@unittest.skipUnless(os.geteuid()==0 and os.environ.get('WA_TEST_TLS_DIRECTORY'),'Native root TLS fixture required')
class StandbyServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.root.chmod(0o755)
        fixture=Path(os.environ['WA_TEST_TLS_DIRECTORY'])
        self.tls=dict(certificate=(fixture/'cert.pem').read_bytes(),private_key=(fixture/'key.pem').read_bytes())

    def provision(self,role='gateway'):
        root=self.root/role;root.mkdir(mode=0o755)
        initialize_observation(root,role,bind_host='127.0.0.1',bind_port=9443,**self.tls)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        args=dict(bind_host='127.0.0.1',bind_port=port,**self.tls)
        with patch('socket.socket',side_effect=AssertionError('provisioning must not bind')):
            self.assertIsNone(initialize_standby(root,role,**args))
        return root,args

    def features(self,role):
        return {} if role=='gateway' else dict(generated_token=False,tls=False,cloud=False,
            download=False,media=False,archive=False,managed=True,publisher=False)

    def client(self,root,role,service,artifact='a'*64,features=None,token=None):
        config=json.loads((root/'cloud-standby/service.json').read_bytes())
        profile=observation_profile(role,self.features(role) if features is None else features,artifact,
            root_owner=0,traversable_directories=True)['profile_digest']
        url='https://127.0.0.1:'+str(service.address[1])+StandbyTransport.PATH
        return StandbyClient(role,profile,token or config['token'],StandbyTransport(url,self.tls['certificate'].decode()))

    def test_all_roles_private_provisioning_and_actual_tls_lifecycle(self):
        tokens=set()
        for role in ('person-a','person-b','gateway'):
            root,_=self.provision(role);directory=root/'cloud-standby'
            self.assertEqual(directory.stat().st_mode&0o777,0o700)
            self.assertEqual({p.name for p in directory.iterdir()},{'tls-cert.pem','tls-key.pem','service.json'})
            for path in directory.iterdir():self.assertEqual(path.stat().st_mode&0o777,0o600)
            config=json.loads((directory/'service.json').read_bytes());tokens.add(config['token'])
            observation=json.loads((root/'cloud-observation/service.json').read_bytes())
            self.assertNotEqual(config['token'],observation['token'])
            authorize=Mock(return_value=True)
            service=open_standby(root,role,'a'*64,self.features(role),authorize);self.addCleanup(service.close)
            service.check();authorize.assert_not_called()
            client=self.client(root,role,service);identity=client.identity();authorize.assert_not_called()
            self.assertNotEqual(identity['profile_digest'],'a'*64)
            service.requests.verify_binding(role,identity['profile_digest'])
            with self.assertRaises(StandbyRequestError):self.client(root,role,service,token=observation['token']).identity()
            request=dict(operation='standby',nonce='0'*32,account=role,profile_digest=identity['profile_digest'],
                runtime_id=identity['runtime_id'],request_id='fixture_request',approval_id='fixture_approval',plan_fingerprint='b'*64)
            self.assertEqual(client.request(request)['phase'],'requested');authorize.assert_called_once()
            service.requests.mark_held();self.assertEqual(client.request(dict(request,operation='status'))['phase'],'held')
            service.close();service.close()
            with self.assertRaises(StandbyRequestError):client.request(dict(request,operation='status'))
        self.assertEqual(len(tokens),3)

    def test_existing_and_partial_material_never_overwritten(self):
        root,args=self.provision();directory=root/'cloud-standby'
        for partial in (False,True):
            if partial:(directory/'service.json').unlink()
            before={p.name:p.read_bytes() for p in directory.iterdir()}
            with self.assertRaises(StandbyRequestError):initialize_standby(root,'gateway',**args)
            self.assertEqual({p.name:p.read_bytes() for p in directory.iterdir()},before)
            if partial:
                with self.assertRaises(StandbyRequestError):open_standby(root,'gateway','a'*64,{},Mock())

    def test_observation_missing_or_wrong_account_prevents_claim(self):
        root=self.root/'empty';root.mkdir()
        args=dict(bind_host='127.0.0.1',bind_port=9444,**self.tls)
        with self.assertRaises(StandbyRequestError):initialize_standby(root,'gateway',**args)
        self.assertFalse((root/'cloud-standby').exists())
        initialize_observation(root,'person-a',bind_host='127.0.0.1',bind_port=9443,**self.tls)
        with self.assertRaises(StandbyRequestError):initialize_standby(root,'gateway',**args)
        self.assertFalse((root/'cloud-standby').exists())

    def test_bad_tls_keeps_nonready_partial_material(self):
        root=self.root/'bad';root.mkdir()
        initialize_observation(root,'gateway',bind_host='127.0.0.1',bind_port=9443,**self.tls)
        with self.assertRaises(StandbyRequestError) as error:
            initialize_standby(root,'gateway',bind_host='127.0.0.2',bind_port=9444,**self.tls)
        self.assertNotIn('PRIVATE',str(error.exception))
        self.assertTrue((root/'cloud-standby').exists());self.assertFalse((root/'cloud-standby/service.json').exists())

    def test_credential_reuse_and_private_file_violations_refuse_start(self):
        root,_=self.provision();path=root/'cloud-standby/service.json';original=path.read_bytes()
        value=json.loads(original);value['token']=json.loads((root/'cloud-observation/service.json').read_bytes())['token']
        path.write_text(json.dumps(value))
        with self.assertRaises(StandbyRequestError):open_standby(root,'gateway','a'*64,{},Mock())
        path.write_bytes(original);path.chmod(0o644)
        with self.assertRaises(StandbyRequestError):open_standby(root,'gateway','a'*64,{},Mock())
        path.chmod(0o600);saved=path.with_name('saved.json');path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(StandbyRequestError):open_standby(root,'gateway','a'*64,{},Mock())
        path.unlink();os.link(saved,path)
        with self.assertRaises(StandbyRequestError):open_standby(root,'gateway','a'*64,{},Mock())

    def test_authorization_is_current_at_request_and_not_inferred_from_private_files(self):
        root,_=self.provision();authorize=Mock(return_value=False)
        service=open_standby(root,'gateway','a'*64,{},authorize);self.addCleanup(service.close)
        client=self.client(root,'gateway',service);identity=client.identity();authorize.assert_not_called()
        with self.assertRaises(StandbyRequestError):client.request(dict(operation='standby',nonce='0'*32,account='gateway',
            profile_digest=identity['profile_digest'],runtime_id=identity['runtime_id'],request_id='fixture_request',
            approval_id='fixture_approval',plan_fingerprint='b'*64))
        authorize.assert_called_once();self.assertFalse(service.requests.event.is_set())

    def test_material_drift_during_tls_validation_prevents_listener(self):
        root,_=self.provision();path=root/'cloud-standby/service.json'
        from cloud_standby_service import _verify_tls
        def changed(*args):
            _verify_tls(*args);value=json.loads(path.read_bytes());value['token']='d'*64;path.write_text(json.dumps(value))
        with patch('cloud_standby_service._verify_tls',side_effect=changed),patch('cloud_standby_service.StandbyServer') as server:
            with self.assertRaises(StandbyRequestError):open_standby(root,'gateway','a'*64,{},Mock())
            server.assert_not_called()

    def test_disabled_managed_account_and_foreign_profile_are_rejected(self):
        root,_=self.provision('person-a');features=self.features('person-a')
        with self.assertRaises(StandbyRequestError):open_standby(root,'person-a','a'*64,dict(features,managed=False),Mock())
        service=open_standby(root,'person-a','a'*64,features,Mock());self.addCleanup(service.close)
        with self.assertRaises(StandbyRequestError):self.client(root,'person-a',service,artifact='b'*64).identity()
        with self.assertRaises(StandbyRequestError):self.client(root,'person-a',service,features=dict(features,tls=True)).identity()
