from contextlib import ExitStack
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch
import hashlib

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from prepare_cloud_account_candidate import prepare
from invocation_registry import migrate_registry
from cloud_maintenance_gate import MaintenanceError
from cloud_standby_request import StandbyRequestError
from cloud_standby_service import StandbyService
from standby_fixture import accepted_standby
from cloud_protected_inventory import observation_profile


class ManagedEntrypointTests(unittest.TestCase):
    def test_explicit_recovery_service_owned_by_both_account_parents(self):
        for account in ('a','b'):
            for recovery in (True,'persisted'):
                self.run_parent(account,observation_mode='bound',recovery=recovery)

    def run_parent(self,account,enabled=True,publisher_failure=False,stop_during_start=False,media_failure=None,observation_mode=None,standby=False,recovery=False,resume=False):
        with tempfile.TemporaryDirectory(prefix='entry-',dir='/tmp') as directory:
            root=Path(directory).resolve();context=root/'context';prepare(ROOT,context,account,'a'*40)
            paths=[str(context),str(context/'cloud_media')]
            sys.path[:0]=paths
            try:
                spec=importlib.util.spec_from_file_location('managed_parent_'+account,context/'run.py')
                module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            finally:
                for path in paths:sys.path.remove(path)
            data=root/'data';data.mkdir(mode=0o700);store=data/'store';store.mkdir(mode=0o700)
            legacy=data/'slack-watch-chats.json';legacy.write_bytes(b'{}');legacy.chmod(0o600)
            destination=store/'invocation-registry'
            migrate_registry(legacy,destination,'person-'+account,hashlib.sha256(b'{}').hexdigest(),os.getuid(),os.getgid())
            module.DATA=data;module.UID=os.getuid();module.GID=os.getgid()
            order=[];controller,publisher,media,owner=[Mock() for _ in range(4)]
            controller.request_drain.side_effect=lambda:order.append('drain')
            controller.confirm_workers_stopped.side_effect=lambda:order.append('confirmed')
            controller.stop.side_effect=lambda:order.append('controller-exit') or True
            publisher.stop.side_effect=lambda:order.append('publisher-exit') or True
            media.stop.side_effect=lambda:order.append('media-exit') or True
            if media_failure:
                media.check.side_effect=([None,RuntimeError('fixture media loss')] if media_failure=='runtime'
                    else RuntimeError('fixture media launch'))
                media.stop.side_effect=lambda:order.append('media-exit') or False
            owner.close.side_effect=lambda:order.append('owner-release')
            backend=Mock();backend.returncode=0;backend.poll.side_effect=[None,0,0];backend.wait.return_value=0
            recovery_server=Mock()
            observation=Mock()
            observation.close.side_effect=lambda:order.append('observation-exit')
            if observation_mode=='runtime':observation.check.side_effect=[None,RuntimeError('fixture listener loss')]
            def observation_start(*args):
                order.append('observation-start')
                self.assertEqual(args[1],'person-'+account)
                self.assertEqual(args[2],'b'*64)
                if observation_mode=='startup':raise RuntimeError('fixture observation setup failure')
                return observation
            binding=None if observation_mode is None else dict(version=1,account='person-'+account,artifact_digest='b'*64,
                features=dict(generated_token=False,tls=False,cloud=True,download=False,media=True,
                              archive=False,managed=enabled,publisher=True))
            from managed_runtime import RestartedWorkers
            from cloud_resume_transport import ResumeServer
            resume_server=object.__new__(ResumeServer)
            for method in ('start','check','close','verify_binding'):setattr(resume_server,method,Mock())
            resume_factory=Mock(return_value=resume_server)
            captured={}
            def restart_owner(controller,backend_factory,**factories):
                captured.update(backend=backend_factory,**factories)
                value=object.__new__(RestartedWorkers);value.controller=controller
                value._attempted=False;value.failed=False
                value.publisher=value.media=value.backend=None
                return value
            controller.reserved_start_pending.return_value=False
            handlers={}
            request=module.threading.Event() if standby else None
            requests=status=None
            if standby in ('owned','owned_failure','owned_bad','service','service_lost','service_startup','persisted_service'):
                profile=observation_profile('person-'+account,binding['features'],'b'*64,root_owner=0,traversable_directories=True)['profile_digest']
                requests,status=accepted_standby('person-'+account,'b'*64 if standby=='owned_bad' else profile)
                request=requests.event
            service_mode=isinstance(standby,str) and (standby.startswith('service') or standby=='persisted_service')
            server=Mock();service=StandbyService(server,requests) if service_mode else None
            authorize=Mock(return_value=True)
            if standby=='service_lost':
                def service_check():
                    if 'held' in order:raise StandbyRequestError('fixture listener lost')
                server.check.side_effect=service_check
            if status:
                def closing():
                    with self.assertRaises(StandbyRequestError):status()
                    order.append('observation-exit')
                observation.close.side_effect=closing
            held_checks=[]
            if standby:
                request.set();backend.poll.side_effect=None;backend.poll.return_value=None
                backend.terminate.side_effect=lambda:setattr(backend.poll,'return_value',0)
                controller.hold_stopped_runtime.side_effect=lambda:order.append('held')
                if standby=='owned_failure':controller.hold_stopped_runtime.side_effect=RuntimeError('fixture hold failure')
                def observed_check():
                    if 'held' in order:
                        self.assertNotIn('owner-release',order);self.assertNotIn('controller-exit',order)
                        if status and held_checks:self.assertEqual(status()['phase'],'held')
                        held_checks.append(True)
                        request.clear()
                        if len(held_checks)==2:handlers[module.signal.SIGTERM]()
                observation.check.side_effect=observed_check
            def controller_start(*args,**kwargs):
                order.append('controller-start')
                if stop_during_start:handlers[module.signal.SIGTERM]()
                return controller
            def publisher_start(*args,**kwargs):
                order.append('publisher-start')
                if publisher_failure:raise ValueError('synthetic publisher startup failure')
                args[-1].close();return publisher
            def media_start(*args,**kwargs):order.append('media-start');return media
            def backend_start(*args,**kwargs):order.append('backend-start');return backend
            cfg={'mcp_token':'fixture-token-'*4,'account_label':'PERSON_'+account.upper(),
                 'slack_webhook':'https://hooks.slack.com/services/T/B/fixture'}
            recovery_factory=Mock(return_value=recovery_server)
            recovery_loader=Mock(return_value=('t'*32,) if recovery=='persisted' else None)
            with ExitStack() as patches:
                patches.enter_context(patch.dict(os.environ, {'HA_DOT_MAINTENANCE_ENABLED': 'true' if enabled else 'false', 'HA_DOT_OPERATOR_HEALTH_ENABLED': 'true'}))
                patches.enter_context(patch.object(module, 'options', return_value=cfg))
                callback_loader = patches.enter_context(patch.object(module, 'load_parent_callback', return_value=authorize if standby == 'persisted_service' else None))
                loader = patches.enter_context(patch.object(module, 'load_startup_binding', return_value=binding if observation_mode == 'persisted' else None))
                patches.enter_context(patch.object(module, 'configure_cloud', return_value=True))
                patches.enter_context(patch.object(module, 'configure_download', return_value=True))
                patches.enter_context(patch.object(module, 'configure_media', return_value=owner))
                patches.enter_context(patch.object(module, 'configure_archive'))
                standby_factory = patches.enter_context(patch.object(module, 'open_standby', side_effect=StandbyRequestError('fixture startup') if standby == 'service_startup' else None, return_value=service))
                observation_factory = patches.enter_context(patch.object(module, 'open_observation', side_effect=observation_start))
                patches.enter_context(patch.multiple('cloud_recovery_service', open_recovery=recovery_factory, load_recovery_activation=recovery_loader))
                restart_factory = patches.enter_context(patch.object(module, 'RestartedWorkers', side_effect=restart_owner))
                controller_factory = patches.enter_context(patch.object(module, 'MaintenanceChild', side_effect=controller_start))
                publisher_factory = patches.enter_context(patch.object(module, 'InvocationChild', side_effect=publisher_start))
                patches.enter_context(patch.object(module, 'MediaChild', side_effect=media_start))
                spawn = patches.enter_context(patch.object(module.subprocess, 'Popen', side_effect=backend_start))
                patches.enter_context(patch.object(module.http.server, 'ThreadingHTTPServer'))
                patches.enter_context(patch.object(module.threading.Thread, 'start'))
                patches.enter_context(patch.object(module.signal, 'signal', side_effect=lambda event, handler: handlers.__setitem__(event, handler)))
                if observation_mode in ('startup','runtime'):
                    with self.assertRaises(MaintenanceError):module.main(observation_binding=binding)
                    controller.request_drain.assert_called_once();controller.stop.assert_called_once()
                    controller.confirm_workers_stopped.assert_not_called();owner.close.assert_not_called()
                    self.assertEqual(observation.close.call_count,1 if observation_mode=='runtime' else 0)
                    return
                if publisher_failure:
                    with self.assertRaises(MaintenanceError):module.main()
                    spawn.assert_not_called();controller.stop.assert_called_once()
                    self.assertEqual(order,['controller-start','publisher-start','drain','controller-exit'])
                    controller.confirm_workers_stopped.assert_not_called();owner.close.assert_not_called()
                    return
                if media_failure:
                    with self.assertRaises(MaintenanceError):module.main()
                    self.assertEqual(spawn.call_count,1 if media_failure=='runtime' else 0)
                    controller.request_drain.assert_called_once();publisher.stop.assert_called_once()
                    media.stop.assert_called_once();controller.stop.assert_called_once();owner.close.assert_not_called()
                    controller.confirm_workers_stopped.assert_not_called()
                    self.assertEqual(media.check.call_count,2 if media_failure=='runtime' else 1)
                    return
                kwargs=dict(observation_binding=None if observation_mode=='persisted' else binding,
                            standby_requested=None if requests else request,standby_requests=None if service_mode else requests,
                            standby_authorize=authorize if service_mode and standby!='persisted_service' else None)
                if standby=='service_startup':
                    with self.assertRaises(StandbyRequestError):module.main(**kwargs)
                    spawn.assert_not_called();controller_factory.assert_not_called();authorize.assert_not_called()
                    return
                if standby=='service_lost':
                    with self.assertRaises(MaintenanceError):module.main(**kwargs)
                    with self.assertRaises(StandbyRequestError):status()
                    server.close.assert_called_once();owner.close.assert_not_called();authorize.assert_not_called()
                    return
                if standby=='owned_bad':
                    with self.assertRaises(StandbyRequestError):module.main(**kwargs)
                    with self.assertRaises(StandbyRequestError):status()
                    spawn.assert_not_called();controller_factory.assert_not_called()
                    return
                if standby=='owned_failure':
                    with self.assertRaises(MaintenanceError):module.main(**kwargs)
                    with self.assertRaises(StandbyRequestError):status()
                    owner.close.assert_not_called()
                    return
                if recovery is True:kwargs['recovery_tokens']=('t'*32,)
                if resume:kwargs['resume_factory']=resume_factory
                self.assertEqual(module.main(**kwargs),0)
                if recovery:
                    if recovery=='persisted':recovery_loader.assert_called_once_with(data,'person-'+account)
                    else:recovery_loader.assert_not_called()
                    recovery_factory.assert_called_once_with(data,'person-'+account,'b'*64,binding['features'],other_tokens=('t'*32,))
                    self.assertGreaterEqual(recovery_server.check.call_count,2)
                    self.assertGreaterEqual(recovery_server.close.call_count,1)
                else:recovery_factory.assert_not_called()
                if standby=='persisted_service':
                    callback_loader.assert_called_once_with(data,'person-'+account,'b'*64,binding['features'])
                elif service_mode:callback_loader.assert_not_called()
                if service_mode:
                    standby_factory.assert_called_once_with(data,'person-'+account,'b'*64,binding['features'],authorize)
                    server.close.assert_called_once();authorize.assert_not_called()
                else:standby_factory.assert_not_called()
                if status:
                    with self.assertRaises(StandbyRequestError):status()
                if resume:
                    self.assertTrue(controller_factory.call_args.kwargs['reviewed_restart'])
                    restart_factory.assert_called_once();resume_factory.assert_called_once()
                    self.assertIs(resume_factory.call_args.args[0],controller)
                    resume_server.verify_binding.assert_called_once_with(resume_factory.call_args.args[1])
                    resume_server.start.assert_called_once();self.assertGreaterEqual(resume_server.close.call_count,1)
                    original=dict(spawn.call_args.kwargs['env'])
                    spawn.call_args.kwargs['env']['WHATSAPP_MCP_ALLOW_RECIPIENTS']='changed by consumer'
                    captured['backend']()
                    self.assertEqual(spawn.call_args.kwargs['env'],original)
                    captured['publisher_factory']();publisher.replacement.assert_called_once()
                    captured['media_factory']()
                else:restart_factory.assert_not_called();resume_factory.assert_not_called()
                if standby:
                    self.assertEqual(len(held_checks),2);self.assertEqual(spawn.call_count,2 if resume else 1)
                    controller.hold_stopped_runtime.assert_called_once();backend.terminate.assert_called_once()
                    owner.close.assert_called_once();controller.stop.assert_called_once();observation.close.assert_called_once()
                    return
                if observation_mode=='persisted':loader.assert_called_once_with(data,'person-'+account,binding['features'])
                if stop_during_start:
                    spawn.assert_not_called();publisher_factory.assert_not_called()
                    self.assertEqual(order,['controller-start','drain','confirmed','controller-exit','owner-release'])
                    return
                runtime_env=spawn.call_args.kwargs['env']
                self.assertNotIn('HA_DOT_OPERATOR_HEALTH_ENABLED',runtime_env)
                expected=destination/'slack-watch-chats.json' if enabled else legacy
                self.assertEqual(runtime_env['HA_DOT_WATCH_REGISTRY'],str(expected))
                if enabled:
                    self.assertEqual(runtime_env['HA_DOT_MAINTENANCE_ACCOUNT'],'person-'+account)
                    self.assertEqual(order[:4],['controller-start','publisher-start','media-start','backend-start'])
                    ending=['drain','publisher-exit','media-exit']
                    if observation_mode:ending.append('observation-exit')
                    ending+=['confirmed','controller-exit','owner-release']
                    self.assertEqual(order[-len(ending):],ending)
                    if observation_mode:
                        self.assertEqual(controller_factory.call_args.kwargs['status_directory'],str(data/'cloud-maintenance/observation'))
                        self.assertEqual(observation.check.call_count,2)
                        observation_factory.assert_called_once()
                    else:
                        self.assertIsNone(controller_factory.call_args.kwargs['status_directory'])
                        observation_factory.assert_not_called()
                    controller.check.assert_called_once();publisher.check.assert_called_once()
                    self.assertEqual(media.check.call_count,2)
                    self.assertEqual(controller_factory.call_args.args[0],'person-'+account)
                    self.assertEqual(publisher_factory.call_args.args[0],'person-'+account)
                else:
                    controller_factory.assert_not_called();publisher_factory.assert_not_called()
                    media.check.assert_not_called()
                    self.assertEqual(order[:2],['media-start','backend-start'])
                    self.assertEqual(order[-1],'owner-release')
                self.assertEqual(legacy.read_bytes(),b'{}')

    def test_generated_accounts_explicit_resume_owns_service_and_frozen_factories(self):
        for account in ('a','b'):
            self.run_parent(account,observation_mode='bound',standby='owned',resume=True)

    def test_generated_accounts_serve_observation_while_held_until_parent_stop(self):
        for account in ('a','b'):self.run_parent(account,observation_mode='enabled',standby=True)

    def test_generated_accounts_publish_hold_only_after_lifecycle_acknowledgement(self):
        for account in ('a','b'):
            for mode in ('owned','owned_failure','owned_bad','service','service_lost','service_startup','persisted_service'):
                self.run_parent(account,observation_mode='enabled',standby=mode)

    def test_explicit_observation_binding_lifecycle_for_both_accounts(self):
        for account in ('a','b'):
            for mode in ('enabled','persisted','startup','runtime'):self.run_parent(account,observation_mode=mode)

    def test_both_accounts_start_and_stop_managed_children_in_order(self):
        for account in ('a','b'):self.run_parent(account)

    def test_disabled_parent_preserves_existing_registry_and_process_path(self):
        for account in ('a','b'):self.run_parent(account,enabled=False)

    def test_media_launch_and_runtime_loss_stop_both_managed_parents(self):
        for account in ('a','b'):
            for failure in ('startup','runtime'):self.run_parent(account,media_failure=failure)

    def test_stop_during_controller_start_prevents_remaining_children(self):
        for account in ('a','b'):self.run_parent(account,stop_during_start=True)

    def test_partial_startup_never_launches_backend_and_closes_controller(self):
        for account in ('a','b'):self.run_parent(account,publisher_failure=True)


if __name__=='__main__':unittest.main()
