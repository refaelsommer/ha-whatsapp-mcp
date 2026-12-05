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
from cloud_standby_callback_config import initialize_parent_callback, load_parent_callback
from cloud_standby_transport import StandbyClient, StandbyTransport


class StandbyServiceBoundaryTests(unittest.TestCase):
    def test_parent_callback_cli_invalid_input_is_redacted(self):
        import subprocess
        import cloud_standby_callback_config as module
        for payload in (b'{"private":"do-not-echo"}',b'{"version":1,"version":1}',b'x'*65537):
            result=subprocess.run([sys.executable,module.__file__],input=payload,capture_output=True)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stderr,b'')
            self.assertNotIn(b'do-not-echo',result.stdout)
            self.assertEqual(json.loads(result.stdout)['result'],'parent_callback_preparation_unavailable')

    def test_nonroot_cannot_provision_or_open_or_call_authorizer(self):
        with tempfile.TemporaryDirectory() as directory,patch('cloud_standby_service.os.geteuid',return_value=65532):
            authorize=Mock()
            with self.assertRaises(StandbyRequestError):initialize_standby(directory,'gateway',bind_host='127.0.0.1',bind_port=9444,certificate=b'private',private_key=b'private')
            with self.assertRaises(StandbyRequestError):open_standby(directory,'gateway','a'*64,{},authorize)
            with self.assertRaises(StandbyRequestError):load_parent_callback(directory,'gateway','a'*64,{})
            with self.assertRaises(StandbyRequestError):initialize_parent_callback(directory,'gateway',url='https://127.0.0.1:9445/internal/standby-consent',ca_pem=b'invalid',callback_token='c'*64)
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

    def callback_args(self):
        return dict(url='https://127.0.0.1:9445/internal/standby-consent',
                    ca_pem=self.tls['certificate'],callback_token='c'*64)

    def test_callback_private_configuration_all_roles_without_network(self):
        for role in ('person-a','person-b','gateway'):
            root,_=self.provision(role)
            with patch('socket.socket',side_effect=AssertionError('configuration must not connect')):
                self.assertIsNone(load_parent_callback(root,role,'a'*64,self.features(role)))
                self.assertIsNone(initialize_parent_callback(root,role,**self.callback_args()))
                client=load_parent_callback(root,role,'a'*64,self.features(role))
            expected=observation_profile(role,self.features(role),'a'*64,root_owner=0,
                                         traversable_directories=True)['profile_digest']
            self.assertEqual(client._account,role);self.assertEqual(client._profile,expected)
            for name in ('callback.json','callback-ca.pem'):
                self.assertEqual((root/'cloud-standby'/name).stat().st_mode&0o777,0o600)
            before={p.name:p.read_bytes() for p in (root/'cloud-standby').iterdir()}
            with self.assertRaises(StandbyRequestError):initialize_parent_callback(root,role,**self.callback_args())
            self.assertEqual(before,{p.name:p.read_bytes() for p in (root/'cloud-standby').iterdir()})

    def test_parent_callback_stdin_preparation_all_roles_without_activation(self):
        import io
        from types import SimpleNamespace
        import cloud_standby_callback_config as module
        for role in ('person-a','person-b','gateway'):
            root,_=self.provision(role);args=self.callback_args()
            payload=json.dumps(dict(version=1,data_root=str(root),account=role,
                url=args['url'],ca_pem=args['ca_pem'].decode(),callback_token=args['callback_token'])).encode()
            for expected in (0,2):
                output=io.StringIO()
                with patch.object(module.sys,'stdin',SimpleNamespace(buffer=io.BytesIO(payload))), \
                     patch.object(module.sys,'stdout',output), \
                     patch('socket.socket',side_effect=AssertionError('preparation must not use sockets')):
                    self.assertEqual(module.main(),expected)
                report=json.loads(output.getvalue())
                self.assertFalse(report['execution_authorized']);self.assertFalse(report['live_scope_authorized'])
                self.assertNotIn(args['callback_token'],output.getvalue())
                if expected==0:
                    self.assertEqual(report['result'],'parent_callback_prepared')
                    self.assertFalse(report['parent_restarted'])
                else:self.assertEqual(report['result'],'parent_callback_preparation_unavailable')
            client=load_parent_callback(root,role,'a'*64,self.features(role))
            self.assertEqual(client._account,role)

    def test_callback_invalid_credentials_endpoint_and_ca_do_not_write(self):
        root,_=self.provision();args=self.callback_args()
        tokens=[json.loads((root/f'{folder}/service.json').read_bytes())['token']
                for folder in ('cloud-standby','cloud-observation')]
        for changes in [dict(callback_token=t) for t in tokens]+[
                dict(url='https://example.com/internal/standby-consent'),dict(ca_pem=b'invalid'),
                dict(url='http://127.0.0.1:9445/internal/standby-consent')]:
            with self.assertRaises(StandbyRequestError):initialize_parent_callback(root,'gateway',**dict(args,**changes))
            self.assertFalse((root/'cloud-standby/callback.json').exists())
            self.assertFalse((root/'cloud-standby/callback-ca.pem').exists())

    def test_callback_interrupted_write_retains_nonready_state(self):
        root,_=self.provision()
        from cloud_standby_callback_config import _write
        def interrupted(path,data):
            if path.name=='callback.json':raise OSError('fixture interrupted')
            _write(path,data)
        with patch('cloud_standby_callback_config._write',side_effect=interrupted):
            with self.assertRaises(StandbyRequestError):initialize_parent_callback(root,'gateway',**self.callback_args())
        self.assertTrue((root/'cloud-standby/callback-ca.pem').exists())
        self.assertFalse((root/'cloud-standby/callback.json').exists())
        with self.assertRaises(StandbyRequestError):load_parent_callback(root,'gateway','a'*64,{})
        with self.assertRaises(StandbyRequestError):initialize_parent_callback(root,'gateway',**self.callback_args())

    def test_callback_private_files_and_account_are_checked(self):
        root,_=self.provision();initialize_parent_callback(root,'gateway',**self.callback_args())
        path=root/'cloud-standby/callback.json';original=path.read_bytes()
        wrong=json.loads(original);wrong['account']='person-a';path.write_text(json.dumps(wrong))
        with self.assertRaises(StandbyRequestError):load_parent_callback(root,'gateway','a'*64,{})
        path.write_bytes(original);path.chmod(0o644)
        with self.assertRaises(StandbyRequestError):load_parent_callback(root,'gateway','a'*64,{})
        path.chmod(0o600);saved=path.with_name('saved-callback.json');path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(StandbyRequestError):load_parent_callback(root,'gateway','a'*64,{})
        path.unlink();os.link(saved,path)
        with self.assertRaises(StandbyRequestError):load_parent_callback(root,'gateway','a'*64,{})

    def test_callback_configuration_drift_during_load_is_denied(self):
        root,_=self.provision();initialize_parent_callback(root,'gateway',**self.callback_args())
        from cloud_standby_callback_config import _binding
        def changed(*args):
            result=_binding(*args)
            path=root/'cloud-standby/callback.json';value=json.loads(path.read_bytes())
            value['token']='d'*64;path.write_text(json.dumps(value))
            return result
        with patch('cloud_standby_callback_config._binding',side_effect=changed):
            with self.assertRaises(StandbyRequestError):load_parent_callback(root,'gateway','a'*64,{})

    def test_callback_account_requires_managed_startup(self):
        root,_=self.provision('person-a');initialize_parent_callback(root,'person-a',**self.callback_args())
        with self.assertRaises(StandbyRequestError):
            load_parent_callback(root,'person-a','a'*64,dict(self.features('person-a'),managed=False))

    def operator_config(self):
        from cloud_operator_callback_config import initialize_operator_callback
        root=self.root/'operator-callbacks';root.mkdir(mode=0o700)
        for index,role in enumerate(('person-a','person-b','gateway')):
            initialize_operator_callback(root,role,host='127.0.0.1',port=9500+index,
                callback_token=str(index+1)*64,parent_control_token='a'*64,observation_token='b'*64,**self.tls)
        return root

    def test_grouped_standby_provisioning_validates_all_roles_without_network(self):
        from cloud_setup_standby import provision_setup_standby
        from cloud_operator_callback_config import load_operator_callbacks
        from cloud_operator_parent_config import load_operator_parents
        roles=('person-a','person-b','gateway')
        profiles=dict.fromkeys(roles,'a'*64)
        accounts={role:dict(host='127.0.0.1',port=9500+i,
            certificate=self.tls['certificate'].decode(),private_key=self.tls['private_key'].decode(),
            callback_token=str(i*3+1)*64,parent_control_token=str(i*3+2)*64,observation_token=str(i*3+3)*64,
            parent_url='https://127.0.0.1:'+str(9600+i)+StandbyTransport.PATH,
            parent_ca=self.tls['certificate'].decode()) for i,role in enumerate(roles)}
        parent=self.root/'private';parent.mkdir(mode=0o700);root=parent/'standby'
        with patch('socket.socket',side_effect=AssertionError('provisioning cannot connect or listen')):
            provision_setup_standby(root,accounts,profiles)
            callbacks=load_operator_callbacks(root);clients=load_operator_parents(root,callbacks)
        self.assertEqual(set(clients),set(roles))
        self.assertTrue(all(c.profile=='a'*64 and c._runtime is None for c in clients.values()))
        for path in root.rglob('*'):
            self.assertEqual(path.stat().st_mode&0o777,0o700 if path.is_dir() else 0o600)
        with self.assertRaises(ValueError):provision_setup_standby(root,accounts,profiles)
        accounts['person-b']['callback_token']=accounts['person-a']['parent_control_token']
        with self.assertRaises(ValueError):provision_setup_standby(parent/'invalid',accounts,profiles)
        self.assertFalse((parent/'invalid').exists())

    def test_operator_callback_private_configuration_is_offline(self):
        from cloud_operator_callback_config import load_operator_callbacks
        with patch('socket.socket',side_effect=AssertionError('configuration must not connect')):
            root=self.operator_config();bindings=load_operator_callbacks(root)
        self.assertEqual(set(bindings),{'person-a','person-b','gateway'})
        for index,role in enumerate(('person-a','person-b','gateway')):
            self.assertEqual(bindings[role]['port'],9500+index)
            for path in (root/role).iterdir():self.assertEqual(path.stat().st_mode&0o777,0o600)
        from cloud_standby_callbacks import StandbyCallbacks
        from cloud_rollout_executor import MaintenanceApproval
        parents={role:dict(profile_digest='a'*64,runtime_id='b'*64,request=Mock()) for role in bindings}
        group=StandbyCallbacks(root,MaintenanceApproval('fixture','a'*64,'recovery',100,200),parents,bindings)
        self.assertEqual(group._phase,'new');group.close()
        # The returned shape is the actual lifecycle input, not a parallel schema.
        self.assertEqual(set(bindings['person-a']),{'host','port','callback_token','parent_control_token','observation_token','tls_context'})

    def test_operator_callback_rejects_partial_duplicate_and_foreign_configuration(self):
        from cloud_operator_callback_config import load_operator_callbacks,initialize_operator_callback
        root=self.operator_config();path=root/'person-b/callback.json';original=path.read_bytes()
        value=json.loads(original)
        for changes in ({'account':'person-a'},{'callback_token':'1'*64},{'port':9500}):
            path.write_text(json.dumps(dict(value,**changes)))
            with self.assertRaises(ValueError):load_operator_callbacks(root)
        path.write_bytes(original);path.unlink()
        with self.assertRaises(ValueError):load_operator_callbacks(root)
        with self.assertRaises(ValueError):initialize_operator_callback(root,'person-b',host='127.0.0.1',port=9501,
            callback_token='2'*64,parent_control_token='a'*64,observation_token='b'*64,**self.tls)
        self.assertFalse(path.exists())

    def test_operator_callback_rejects_private_file_and_tls_drift(self):
        from cloud_operator_callback_config import load_operator_callbacks,_verify_tls
        root=self.operator_config();path=root/'person-a/callback.json';path.chmod(0o644)
        with self.assertRaises(ValueError):load_operator_callbacks(root)
        path.chmod(0o600)
        def changed(*args):
            _verify_tls(*args)
            value=json.loads(path.read_bytes());value['callback_token']='d'*64;path.write_text(json.dumps(value))
        with patch('cloud_operator_callback_config._verify_tls',side_effect=changed):
            with self.assertRaises(ValueError):load_operator_callbacks(root)

    def test_saved_operator_endpoints_bootstrap_all_real_parent_services(self):
        from cloud_operator_callback_config import initialize_operator_callback,load_operator_callbacks
        from cloud_operator_parent_config import initialize_operator_parent,load_operator_parents
        from cloud_standby_bootstrap import bind_standby_parents
        operator=self.root/'operator';operator.mkdir(mode=0o700);authorizers=[];services=[]
        for index,role in enumerate(('person-a','person-b','gateway')):
            root,_=self.provision(role);authorize=Mock(return_value=False);authorizers.append(authorize)
            service=open_standby(root,role,'a'*64,self.features(role),authorize)
            self.addCleanup(service.close);services.append(service)
            control=json.loads((root/'cloud-standby/service.json').read_bytes())['token']
            observation=json.loads((root/'cloud-observation/service.json').read_bytes())['token']
            profile=observation_profile(role,self.features(role),'a'*64,root_owner=0,traversable_directories=True)['profile_digest']
            with patch('socket.socket',side_effect=AssertionError('configuration must remain offline')):
                initialize_operator_callback(operator,role,host='127.0.0.1',port=9600+index,**self.tls,
                    callback_token=str(index+1)*64,parent_control_token=control,observation_token=observation)
                initialize_operator_parent(operator,role,url='https://127.0.0.1:'+str(service.address[1])+StandbyTransport.PATH,
                    profile_digest=profile,ca_pem=self.tls['certificate'])
        with patch('socket.socket',side_effect=AssertionError('load must remain offline')):
            callbacks=load_operator_callbacks(operator);clients=load_operator_parents(operator,callbacks)
        bindings=bind_standby_parents(clients)
        self.assertEqual(set(bindings),{'person-a','person-b','gateway'})
        for role,client in clients.items():
            self.assertEqual(bindings[role]['profile_digest'],client.profile)
            self.assertIsNotNone(client._runtime)
            for name in ('parent.json','parent-ca.pem'):
                self.assertEqual((operator/role/name).stat().st_mode&0o777,0o600)
        for service,authorize in zip(services,authorizers):
            self.assertFalse(service.requests.event.is_set());authorize.assert_not_called()

    def parent_config(self):
        from cloud_operator_callback_config import load_operator_callbacks
        from cloud_operator_parent_config import initialize_operator_parent
        root=self.operator_config()
        for role in ('person-a','person-b','gateway'):
            initialize_operator_parent(root,role,url='https://127.0.0.1:9444'+StandbyTransport.PATH,
                profile_digest='a'*64,ca_pem=self.tls['certificate'])
        return root,load_operator_callbacks(root)

    def test_saved_operator_parent_rejects_foreign_profile_config_and_credential_drift(self):
        from cloud_operator_parent_config import load_operator_parents
        root,callbacks=self.parent_config();path=root/'person-a/parent.json';original=path.read_bytes()
        value=json.loads(original)
        for changes in ({'account':'person-b'},{'profile_digest':'invalid'},{'url':'https://example.com'+StandbyTransport.PATH}):
            path.write_text(json.dumps(dict(value,**changes)))
            with self.assertRaises(ValueError):load_operator_parents(root,callbacks)
        path.write_bytes(original)
        callbacks['person-a']['parent_control_token']='e'*64
        with self.assertRaises(ValueError):load_operator_parents(root,callbacks)

    def test_saved_operator_parent_partial_write_and_private_permissions(self):
        from cloud_operator_parent_config import initialize_operator_parent,load_operator_parents
        root,callbacks=self.parent_config();path=root/'person-b/parent.json';path.chmod(0o644)
        with self.assertRaises(ValueError):load_operator_parents(root,callbacks)
        path.chmod(0o600);path.unlink()
        with self.assertRaises(ValueError):load_operator_parents(root,callbacks)
        before=(root/'person-b/parent-ca.pem').read_bytes()
        with self.assertRaises(ValueError):initialize_operator_parent(root,'person-b',url='https://127.0.0.1:9444'+StandbyTransport.PATH,
            profile_digest='a'*64,ca_pem=self.tls['certificate'])
        self.assertFalse(path.exists());self.assertEqual((root/'person-b/parent-ca.pem').read_bytes(),before)
