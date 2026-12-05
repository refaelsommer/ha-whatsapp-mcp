import importlib.util
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import unittest
import threading
from unittest.mock import patch,Mock

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from prepare_cloud_gateway_candidate import prepare_gateway
from setup_view import gateway_page
from cloud_maintenance_gate import MaintenanceError
from cloud_standby_request import StandbyRequestError
from cloud_standby_service import StandbyService
from standby_fixture import accepted_standby
from cloud_protected_inventory import observation_profile


class SetupCandidateTests(unittest.TestCase):
    def test_strict_view_has_only_generic_route_values(self):
        page=gateway_page({'person-a':'pilot','person-b':'direct'})
        self.assertIn(b'Person A',page);self.assertIn(b'Direct MCP route',page)
        self.assertNotIn(b'<script',page);self.assertNotIn(b'<form',page)
        for modes in ({'person-a':'PRIVATE','person-b':'pilot'}, {'person-a':'pilot'},
                      {'person-a':'pilot','person-b':'pilot','token':'PRIVATE'}):
            with self.assertRaises(ValueError):gateway_page(modes)

    def test_profile_is_explicit_and_adds_no_management_or_host_ports(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);repo=Path(__file__).parents[1]
            prepare_gateway(repo,root/'default')
            self.assertIn('ingress_port: 8100',(root/'default/config.yaml').read_text())
            self.assertFalse((root/'default/setup_daemon.py').exists())
            prepare_gateway(repo,root/'panel',setup_panel=True)
            config=(root/'panel/config.yaml').read_text()
            self.assertIn('ingress: true',config);self.assertIn('panel_admin: true',config)
            for forbidden in ('hassio_api: true','docker_api: true','homeassistant_api: true','ports:'):
                self.assertNotIn(forbidden,config)
            for name in ('setup_daemon.py','setup_view.py','setup_supervisor.py','setup_storage.py','private_child.py','cloud_maintenance_gate.py'):
                self.assertTrue((root/'panel'/name).is_file())
                self.assertIn(name,(root/'panel/Dockerfile').read_text())

    def test_explicit_observer_gateway_entrypoint_and_failure_cleanup(self):
        for panel_enabled in (False,True):
            with tempfile.TemporaryDirectory() as directory:
                output=Path(directory)/'gateway'
                prepare_gateway(Path(__file__).parents[1],output,setup_panel=panel_enabled)
                spec=importlib.util.spec_from_file_location('observed_gateway_fixture',output/'run.py')
                module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
                options={f'person_{a}_{field}':value for a in ('a','b') for field,value in
                         [('tunnel_id','tunnel_'+a*32),('runtime_key','PRIVATE_'+a)]}
                binding=dict(version=1,account='gateway',artifact_digest='a'*64,features={})
                with ExitStack() as stack:
                    stack.enter_context(patch.object(module,'load_parent_callback',return_value=None))
                    stack.enter_context(patch.object(module.Path,'read_text',return_value=json.dumps(options)))
                    stack.enter_context(patch.object(module.signal,'signal'))
                    stack.enter_context(patch.object(module,'wait_for_server'))
                    children=[]
                    def launch(*args,**kwargs):
                        child=Mock();child.poll.return_value=1;children.append(child);return child
                    spawn=stack.enter_context(patch.object(module.subprocess,'Popen',side_effect=launch))
                    owner=Mock();factory=stack.enter_context(patch.object(module,'GatewayObservation',return_value=owner))
                    if panel_enabled:
                        stack.enter_context(patch.object(module,'SetupChild',return_value=Mock()))
                        stack.enter_context(patch.object(module,'check_private_storage'))
                    with patch.object(module,'load_startup_binding',return_value=binding) as loader:
                        self.assertEqual(module.main(),1)
                        loader.assert_called_once_with(Path('/data'),'gateway',{})
                    factory.assert_called_once_with('/data','a'*64)
                    self.assertEqual(len(children),3)
                    self.assertEqual(owner.close.call_args.args[0],children)
                    self.assertTrue(owner.close.call_args.kwargs['failure_pending'])
                    # The test double owns no processes; clean its real temporary CA folder.
                    owner.close.call_args.args[2].cleanup()
                    spawn.reset_mock();factory.side_effect=MaintenanceError('fixture startup failure')
                    try:module.main(observation_binding=binding)
                    except MaintenanceError:pass
                    spawn.assert_not_called()

    def test_gateway_recovery_startup_polling_failure_and_fallback_cleanup(self):
        for panel_enabled in (False,True):
            for mode in ('normal','startup','poll','persisted','bad_marker'):
                with tempfile.TemporaryDirectory() as directory:
                    output=Path(directory)/'gateway'
                    prepare_gateway(Path(__file__).parents[1],output,setup_panel=panel_enabled)
                    spec=importlib.util.spec_from_file_location('recovery_gateway_fixture',output/'run.py')
                    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
                    options={f'person_{a}_{field}':value for a in ('a','b') for field,value in
                             [('tunnel_id','tunnel_'+a*32),('runtime_key','PRIVATE_'+a)]}
                    binding=dict(version=1,account='gateway',artifact_digest='a'*64,features={})
                    owner=Mock();recovery=Mock();children=[]
                    if mode=='poll': recovery.check.side_effect=[None,RuntimeError('fixture listener lost')]
                    def launch(*args,**kwargs):
                        child=Mock();child.poll.return_value=None if mode=='poll' else 1
                        children.append(child);return child
                    with ExitStack() as stack:
                        stack.enter_context(patch.object(module,'load_parent_callback',return_value=None))
                        stack.enter_context(patch.object(module.Path,'read_text',return_value=json.dumps(options)))
                        stack.enter_context(patch.object(module.signal,'signal'))
                        stack.enter_context(patch.object(module,'wait_for_server'))
                        stack.enter_context(patch.object(module,'GatewayObservation',return_value=owner))
                        spawn=stack.enter_context(patch.object(module.subprocess,'Popen',side_effect=launch))
                        loader=stack.enter_context(patch('cloud_recovery_service.load_recovery_activation',return_value=('t'*32,),
                            side_effect=ValueError('invalid private marker') if mode=='bad_marker' else None))
                        opener=stack.enter_context(patch('cloud_recovery_service.open_recovery',return_value=recovery,
                            side_effect=RuntimeError('fixture startup') if mode=='startup' else None))
                        if panel_enabled:
                            stack.enter_context(patch.object(module,'SetupChild',return_value=Mock()))
                            stack.enter_context(patch.object(module,'check_private_storage'))
                        if mode=='bad_marker':
                            with self.assertRaises(ValueError):module.main(observation_binding=binding)
                            opener.assert_not_called()
                        else:
                            self.assertEqual(module.main(observation_binding=binding,recovery_tokens=None if mode=='persisted' else ['t'*32]),1)
                            opener.assert_called_once_with(Path('/data'),'gateway','a'*64,{},other_tokens=('t'*32,))
                        if mode in ('persisted','bad_marker'):loader.assert_called_once_with(Path('/data'),'gateway')
                        else:loader.assert_not_called()
                        owner.close.assert_called_once()
                        self.assertTrue(owner.close.call_args.kwargs['failure_pending'])
                        self.assertIs(owner.close.call_args.kwargs['recovery_service'],None if mode in ('startup','bad_marker') else recovery)
                        owner.close.call_args.args[2].cleanup()
                        if mode in ('startup','bad_marker'): spawn.assert_not_called();recovery.close.assert_not_called()
                        else:
                            recovery.close.assert_called_once()  # fallback despite mocked parent owner
                            self.assertEqual(spawn.call_count,3)
                            self.assertEqual(recovery.check.call_count,2 if mode=='poll' else 1)

    def test_generated_gateway_standby_waits_without_restarting_routes(self):
        for panel_enabled in (False,True):
            for lost in (False,True,'binding','service','service_lost','service_startup','persisted_service'):
                with tempfile.TemporaryDirectory() as directory:
                    output=Path(directory)/'gateway';prepare_gateway(Path(__file__).parents[1],output,setup_panel=panel_enabled)
                    spec=importlib.util.spec_from_file_location('standby_gateway_fixture',output/'run.py')
                    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
                    options={f'person_{a}_{field}':value for a in ('a','b') for field,value in
                             [('tunnel_id','tunnel_'+a*32),('runtime_key','PRIVATE_'+a)]}
                    binding=dict(version=1,account='gateway',artifact_digest='a'*64,features={})
                    profile=observation_profile('gateway',{},'a'*64,root_owner=0,traversable_directories=True)['profile_digest']
                    requests,status=accepted_standby('gateway','a'*64 if lost=='binding' else profile)
                    request=requests.event;handlers={};children=[];held=[]
                    owner=Mock();panel=Mock()
                    service_mode=isinstance(lost,str) and (lost.startswith('service') or lost=='persisted_service')
                    server=Mock();service=StandbyService(server,requests);authorize=Mock(return_value=True)
                    def service_check():
                        if held and lost=='service_lost':raise StandbyRequestError('fixture listener lost')
                    server.check.side_effect=service_check
                    def launch(*args,**kwargs):
                        child=Mock();child.poll.return_value=None;children.append(child);return child
                    def standby(routes,view):
                        self.assertEqual(routes,children);self.assertIs(view,panel if panel_enabled else None)
                        self.assertEqual(status()['phase'],'requested')
                        for child in children:child.poll.return_value=0
                        request.clear();held.append(True)
                    owner.standby.side_effect=standby
                    def check():
                        if held:
                            self.assertEqual(status()['phase'],'held')
                            owner.close.assert_not_called()
                            if lost is True:raise MaintenanceError('fixture observer loss')
                            handlers[module.signal.SIGTERM]()
                    owner.check.side_effect=check
                    def closing(*args,**kwargs):
                        with self.assertRaises(StandbyRequestError):status()
                    owner.close.side_effect=closing
                    with ExitStack() as stack:
                        callback_loader=stack.enter_context(patch.object(module,'load_parent_callback',return_value=authorize if lost=='persisted_service' else None))
                        stack.enter_context(patch.object(module.Path,'read_text',return_value=json.dumps(options)))
                        stack.enter_context(patch.object(module.signal,'signal',side_effect=lambda key,fn:handlers.__setitem__(key,fn)))
                        stack.enter_context(patch.object(module,'wait_for_server'))
                        stack.enter_context(patch.object(module.time,'sleep'))
                        spawn=stack.enter_context(patch.object(module.subprocess,'Popen',side_effect=launch))
                        stack.enter_context(patch.object(module,'GatewayObservation',return_value=owner))
                        opener=stack.enter_context(patch.object(module,'open_standby',return_value=service,
                            side_effect=StandbyRequestError('fixture startup') if lost=='service_startup' else None))
                        if panel_enabled:
                            stack.enter_context(patch.object(module,'SetupChild',return_value=panel))
                            stack.enter_context(patch.object(module,'check_private_storage'))
                        kwargs=dict(observation_binding=binding,standby_requests=None if service_mode else requests,
                                    standby_authorize=authorize if service_mode and lost!='persisted_service' else None)
                        if lost=='service_startup':
                            self.assertEqual(module.main(**kwargs),1)
                            spawn.assert_not_called();authorize.assert_not_called()
                            continue
                        if lost=='binding':
                            self.assertEqual(module.main(observation_binding=binding,standby_requests=requests),1)
                            with self.assertRaises(StandbyRequestError):status()
                            spawn.assert_not_called();owner.standby.assert_not_called()
                            continue
                        if lost is True or lost=='service_lost':
                            with self.assertRaises((MaintenanceError,StandbyRequestError)):module.main(**kwargs)
                        else:self.assertEqual(module.main(**kwargs),0)
                        if lost=='persisted_service':
                            callback_loader.assert_called_once_with(Path('/data'),'gateway','a'*64,{})
                        elif service_mode:callback_loader.assert_not_called()
                        if service_mode:
                            opener.assert_called_once_with(Path('/data'),'gateway','a'*64,{},authorize)
                            server.close.assert_called_once();authorize.assert_not_called()
                        else:opener.assert_not_called()
                        with self.assertRaises(StandbyRequestError):status()
                        self.assertEqual(spawn.call_count,3);owner.standby.assert_called_once();owner.close.assert_called_once()
                        self.assertEqual(owner.close.call_args.kwargs['failure_pending'],lost is True or lost=='service_lost')
                        owner.close.call_args.args[2].cleanup()

    def test_assembled_panel_failure_preserves_route_launch_and_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'gateway';prepare_gateway(Path(__file__).parents[1],output,setup_panel=True)
            spec=importlib.util.spec_from_file_location('setup_candidate_fixture',output/'run.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            options={f'person_{a}_{field}':value for a in ('a','b') for field,value in
                     [('tunnel_id','tunnel_'+a*32),('runtime_key','PRIVATE_'+a)]}
            children=[]
            class Child:
                def __init__(self):self.code=1
                def poll(self):return self.code
                def wait(self,timeout=None):return self.code
                def terminate(self):self.code=0
            def launch(*args,**kw):
                child=Child();children.append(child);return child
            with patch.object(module,'load_startup_binding',return_value=None),patch.object(module.Path,'read_text',return_value=json.dumps(options)),patch.object(module.signal,'signal'),\
                 patch.object(module,'check_private_storage'),patch.object(module,'wait_for_server'),patch.object(module.subprocess,'Popen',side_effect=launch),\
                 patch.object(module,'SetupChild',side_effect=MaintenanceError('fixture')) as panel:
                self.assertEqual(module.main(),1)
            self.assertEqual(len(children),3)
            self.assertNotIn(b'PRIVATE',panel.call_args.args[0])
            self.assertTrue(panel.call_args.kwargs['drop_privileges'])
            children.clear()
            with patch.object(module,'load_startup_binding',return_value=None),patch.object(module.Path,'read_text',return_value=json.dumps(options)),patch.object(module.signal,'signal'),\
                 patch.object(module,'check_private_storage'),patch.object(module,'wait_for_server'),patch.object(module.subprocess,'Popen',side_effect=launch),\
                 patch.object(module,'SetupChild') as panel:
                self.assertEqual(module.main(),1)
                panel.return_value.stop.assert_called_once_with(timeout=5)

            children.clear()
            with patch.object(module,'load_startup_binding',return_value=None),patch.object(module.Path,'read_text',return_value=json.dumps(options)),patch.object(module.signal,'signal'),\
                 patch.object(module,'check_private_storage',side_effect=MaintenanceError('fixture')),\
                 patch.object(module,'wait_for_server'),patch.object(module.subprocess,'Popen',side_effect=launch),\
                 patch.object(module,'SetupChild') as panel:
                self.assertEqual(module.main(),1)
                panel.assert_not_called()
            self.assertEqual(len(children),3)
