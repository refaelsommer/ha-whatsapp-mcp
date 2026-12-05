"""Actual HA executor/registry lifecycle, synthetic providers, no live access."""
import asyncio
import copy
from dataclasses import replace
from pathlib import Path
import tempfile
import ssl
import threading
from unittest.mock import Mock,patch

from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal, RolloutError
import ha_bridge
import ha_operator


async def check_operator(hass, snapshot, bindings):
    with tempfile.TemporaryDirectory(prefix='operator-lifecycle-') as directory:
        root=Path(directory);stage=root/'stage';stage.mkdir(mode=0o700)
        path=root/'journal'
        initial=RolloutJournal(path,snapshot,bindings,'arm64')
        approval=MaintenanceApproval('operator_fixture',initial.fingerprint,'synthetic_recovery',900,1500,True)
        initial.close()
        def forbidden(*args):raise AssertionError('Provider invoked during lifecycle')
        args=dict(journal_directory=path,staging_directory=stage,snapshot=snapshot,bindings=bindings,
            platform='arm64',approval=approval,request=forbidden,observe=forbidden,preflight=forbidden,clock=lambda:1000,
            standby_bindings={role:dict(profile_digest='a'*64,runtime_id=str(i)*64,request=forbidden)
                              for i,role in enumerate(bindings)})
        # Failed initialization must release journal ownership.
        try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(args,approval=replace(approval,plan_fingerprint='0'*64))))
        except ValueError:pass
        else:raise AssertionError('Mismatched approval initialized')
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        saved_args=dict(args,snapshot=None,bindings=None,saved_plan_directory=path)
        from cloud_rollout_consent import RolloutConsent
        expired=replace(approval,approval_id='expired_saved_fixture',starts=100,expires=500)
        prior=RolloutJournal(path,snapshot,bindings,'arm64')
        try:RolloutConsent(prior,clock=lambda:200).record(expired,actor_id='fixture')
        finally:prior.close()
        for selected in (approval,expired):
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(saved_args,approval=selected)))
            try:
                assert state.journal.spec['snapshot']==snapshot and state.journal.spec['bindings']==bindings
                assert state.journal.fingerprint==approval.plan_fingerprint
                assert not state.controller.status(actor_id='fixture')['consent_active']
                assert state.controller.executor.advance()['result']=='maintenance_approval_inactive'
            finally:await hass.async_add_executor_job(state.close)
        for changed in (dict(snapshot=snapshot),dict(bindings=bindings),dict(platform='amd64'),dict(approval=None)):
            try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(saved_args,**changed)))
            except ValueError:pass
            else:raise AssertionError('Conflicting or unapproved saved-plan bindings initialized')
        print('HA operator saved plan: existing plan restored, no consent revived, expired approval inactive, conflicting inputs denied PASS')

        import json
        from cloud_artifact_check import CATALOG, COMPONENTS
        old=json.loads(CATALOG.read_text())['bundles'][0]
        inspection_config=dict(observation_directory='/private/observation',supervisor_directory='/private/supervisor',
            docker_directory='/private/docker',health_directory='/private/health',
            repositories=dict.fromkeys(COMPONENTS,'fixture'),expected_profiles=dict.fromkeys(COMPONENTS,'a'*64),
            expected_bundles=dict.fromkeys(COMPONENTS,old['id']),health_urls=dict.fromkeys(COMPONENTS[:2],'fixture'),
            docker_reviewed=dict(version=1,mode='name',socket_path='/private/docker.sock',owner_uid=0,api_version='v1.45',bindings={r:dict(container_name='/fixture_'+r,
                image_id=old['components'][r]['config_digests']['arm64']) for r in COMPONENTS}))
        request,docker,preservation=Mock(side_effect=forbidden),Mock(),Mock(side_effect=forbidden)
        health={r:Mock() for r in COMPONENTS[:2]}
        with patch('cloud_installation_inspection.load_operator_inventory',return_value=request), \
             patch('cloud_installation_inspection.load_operator_docker',return_value=docker), \
             patch('cloud_installation_inspection.load_operator_health',return_value=health), \
             patch('cloud_installation_inspection.open_preservation_collector',return_value=preservation):
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(
                **dict(saved_args,inspection_configuration=inspection_config)))
            try:
                inspection=state.controller._inspection
                assert inspection._target==snapshot['target_bundle']
                assert {r:v['slug'] for r,v in inspection._bindings.items()}=={r:v['slug'] for r,v in bindings.items()}
                assert not state.controller.status(actor_id='fixture')['consent_active']
                assert state.controller.executor.advance()['result']=='maintenance_approval_inactive'
                for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
            finally:await hass.async_add_executor_job(state.close)
            from cloud_operator_inspection_config import initialize_inspection_configuration
            from cloud_operator_inspection_config import RolloutPhaseInspection
            target_config=copy.deepcopy(inspection_config)
            target=next(b for b in json.loads(CATALOG.read_text())['bundles'] if b['id']==snapshot['target_bundle'])
            for role in COMPONENTS:
                target_config['expected_bundles'][role]=target['id']
                target_config['expected_profiles'][role]='b'*64
                target_config['docker_reviewed']['bindings'][role]['image_id']=target['components'][role]['config_digests']['arm64']
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(
                **dict(saved_args,inspection_configuration=inspection_config,inspection_target_configuration=target_config)))
            try:
                assert type(state.controller._inspection) is RolloutPhaseInspection
                assert state.controller._inspection._journal is state.journal
                target_config['expected_profiles']['person-a']='changed'
                assert state.controller._inspection._after['expected_profiles']['person-a']=='b'*64
                assert not state.controller.status(actor_id='fixture')['consent_active']
                for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
            finally:await hass.async_add_executor_job(state.close)
            print('HA phase inspection: journal-bound frozen source/target descriptors, no startup reads or consent PASS')
            inspection_path=root/'saved-inspection'
            digest=await hass.async_add_executor_job(lambda:initialize_inspection_configuration(
                inspection_path,inspection_config,snapshot=snapshot,bindings=bindings,platform='arm64'))
            persisted_args=dict(saved_args,inspection_directory=inspection_path,inspection_digest=digest)
            target_config['expected_profiles']['person-a']='b'*64
            target_path=root/'saved-target-inspection'
            target_digest=await hass.async_add_executor_job(lambda:initialize_inspection_configuration(
                target_path,target_config,snapshot=snapshot,bindings=bindings,platform='arm64'))
            phase_args=dict(persisted_args,inspection_target_directory=target_path,inspection_target_digest=target_digest)
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**phase_args))
            try:
                assert type(state.controller._inspection) is RolloutPhaseInspection
                assert state.controller._inspection._before==inspection_config
                assert state.controller._inspection._after==target_config
                assert not state.controller.status(actor_id='fixture')['consent_active']
                for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
            finally:await hass.async_add_executor_job(state.close)
            for change in (dict(inspection_target_digest=None),dict(inspection_target_directory=None),
                           dict(inspection_target_digest='0'*64),dict(inspection_target_configuration=target_config),
                           dict(inspection_directory=None,inspection_digest=None)):
                try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(phase_args,**change)))
                except ValueError:pass
                else:raise AssertionError('Incomplete or conflicting saved target inspection accepted')
            target_file=target_path/'inspection.json';raw_target=target_file.read_bytes()
            changed=json.loads(raw_target);changed['configuration']['expected_profiles']['person-a']='c'*64
            target_file.write_text(json.dumps(changed))
            try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**phase_args))
            except ValueError:pass
            else:raise AssertionError('Changed target inspection pin accepted')
            target_file.write_bytes(raw_target)
            print('HA phase inspection restart: two pinned descriptors restored, changed target and competing sources denied PASS')
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**persisted_args))
            try:
                assert state.controller._inspection._bindings==inspection._bindings
                assert not state.controller.status(actor_id='fixture')['consent_active']
                assert state.controller.executor.advance()['result']=='maintenance_approval_inactive'
                for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
            finally:await hass.async_add_executor_job(state.close)
            for change in (dict(inspection_digest='0'*64),dict(inspection_digest=None),
                           dict(inspection_directory=None),dict(inspection_configuration=inspection_config)):
                try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(persisted_args,**change)))
                except ValueError:pass
                else:raise AssertionError('Conflicting or unpinned saved inspection accepted')
            try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(
                **dict(saved_args,inspection_configuration=inspection_config,inspection=inspection)))
            except ValueError:pass
            else:raise AssertionError('Conflicting saved inspection sources accepted')
        print('HA operator inspection startup: saved plan and pinned private descriptor restored, no startup calls or renewed consent PASS')

        try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(args,standby_bindings={})))
        except ValueError:pass
        else:raise AssertionError('Incomplete standby providers initialized')
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        # Recovery construction binds the same standby/consent owners without
        # collecting files or creating a new grant during initialization.
        from cloud_recovery_transport import RecoveryClient
        from cloud_recovery_inventory import recovery_inventory
        from cloud_protected_inventory import FEATURES
        from cloud_account_observation import AccountObservationClient
        from cloud_remote_preservation import RemotePreservationCollector
        recovery_clients={};observation_clients={};recovery_standby={}
        for index,role in enumerate(bindings):
            features={} if role=='gateway' else dict.fromkeys(FEATURES,False)
            profile=recovery_inventory(role,features,'a'*64)['profile_digest']
            recovery_clients[role]=RecoveryClient(role,features,'a'*64,profile,'r'*32,forbidden)
            observation_clients[role]=AccountObservationClient(role,profile,'o'*32,forbidden)
            recovery_standby[role]=dict(profile_digest=profile,runtime_id=str(index)*64,request=forbidden)
        preservation=RemotePreservationCollector(forbidden,
            {role:dict(slug='fixture_'+role,repository='fixture') for role in bindings},
            observation_clients,b'k'*32)
        devices={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
        recovery_args=dict(args,standby_bindings=recovery_standby,recovery_clients=recovery_clients,
                           recovery_preservation=preservation,recovery_device_jids=devices)
        state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**recovery_args))
        try:
            assert state.recovery_source is not None
            assert state.recovery_source._devices==devices
            original_device=devices['person-a'];devices['person-a']='changed'
            assert state.recovery_source._devices['person-a']==original_device
            devices['person-a']=original_device
            assert state.recovery_source._dispatches==state.controller._standby
            assert not state.controller.status(actor_id='fixture')['consent_active']
            try:await hass.async_add_executor_job(state.recovery_source)
            except ValueError:pass
            else:raise AssertionError('Unapproved recovery collection accepted')
        finally:await hass.async_add_executor_job(state.close)
        for changes in (dict(recovery_preservation=None),dict(standby_bindings=None),
                        dict(recovery_other_tokens=[]),dict(recovery_device_jids={}),
                        dict(recovery_device_jids={'person-a':devices['person-a'],'person-b':devices['person-a']}),
                        dict(recovery_clients=None,recovery_preservation=None)):
            try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(recovery_args,**changes)))
            except ValueError:pass
            else:raise AssertionError('Incomplete recovery binding initialized')
            reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        persisted_recovery_args=dict(recovery_args)
        persisted_recovery_args.pop('recovery_clients');persisted_recovery_args.pop('recovery_device_jids')
        persisted_recovery_args.update(recovery_directory='/synthetic/private/recovery',
            recovery_reviewed={'synthetic':'review'},recovery_other_tokens=[],recovery_digest='e'*64)
        with patch('ha_operator.load_operator_recovery_configuration',return_value=dict(
                clients=recovery_clients,device_jids=dict(devices),configuration_digest='e'*64)) as loader:
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**persisted_recovery_args))
            try:
                assert state.recovery_source._devices==devices
                assert loader.call_args.kwargs['expected_digest']=='e'*64
            finally:await hass.async_add_executor_job(state.close)
            try:
                await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(
                    persisted_recovery_args,recovery_device_jids=dict(devices))))
            except ValueError:pass
            else:raise AssertionError('Two competing recovery identity sources accepted')
        print('HA operator recovery: pinned saved device identities reach collector, conflicting input rejected PASS')
        combined_recovery_args=dict(recovery_args)
        combined_recovery_args.pop('recovery_clients');combined_recovery_args.pop('recovery_device_jids')
        combined_recovery_args.update(recovery_setup_directory='/synthetic/private/providers',recovery_other_tokens=[])
        with patch('ha_operator.load_setup_recovery',return_value=dict(
                clients=recovery_clients,device_jids=dict(devices),configuration_digest='e'*64)) as loader:
            state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**combined_recovery_args))
            try:
                assert state.recovery_source._devices==devices
                assert loader.call_args.args==('/synthetic/private/providers',
                    {role:client.profile_digest for role,client in observation_clients.items()},[])
            finally:await hass.async_add_executor_job(state.close)
            for extra in (dict(recovery_clients=recovery_clients),dict(recovery_device_jids=devices),
                          dict(recovery_directory='/conflicting'),dict(recovery_digest='e'*64),
                          dict(recovery_reviewed={}),dict(recovery_preservation=None)):
                loader.reset_mock()
                try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(combined_recovery_args,**extra)))
                except ValueError:pass
                else:raise AssertionError('Competing combined recovery configuration accepted')
                loader.assert_not_called()
        print('HA operator recovery: combined setup loader bound to preservation profiles, competing sources rejected before load PASS')
        backup_configuration=dict(token='synthetic-token',password='synthetic-password',
            backup_slug=approval.recovery_reference,location=None,created_after=1,created_before=2,
            bindings={role:dict(slug=value['slug'],version=snapshot['components'][role]['installed_version'])
                      for role,value in bindings.items()})
        state=await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(
            **dict(recovery_args,journal_directory=root/'backup-operation-journal',backup_configuration=backup_configuration)))
        try:
            assert state.backup_operation.source is state.recovery_source
            request=dict(plan_fingerprint=state.journal.fingerprint,approval_id=approval.approval_id)
            def action(name):return state.controller.dispatch(name,request,actor_id='fixture')
            try:await hass.async_add_executor_job(action,'backup_review')
            except ValueError:pass
            else:raise AssertionError('Backup review started without consent')
            await hass.async_add_executor_job(action,'approve')
            with patch('cloud_backup_operation.acquire_approved_backup_review',return_value=dict(
                    result='backup_copy_read_verified',temporary_copy_removed=True,
                    execution_authorized=False,recovery_verified=False)) as acquired:
                report=await hass.async_add_executor_job(action,'backup_review')
                assert report['result']=='backup_review_running'
                assert await hass.async_add_executor_job(state.backup_operation._finished.wait,5)
                assert state.controller.backup_status(actor_id='fixture')['state']=='verified_copy'
                await hass.async_add_executor_job(action,'backup_review')
                assert acquired.call_count==1
            await hass.async_add_executor_job(action,'revoke')
        finally:await hass.async_add_executor_job(state.close)
        assert not state.backup_operation._worker.is_alive()
        assert not state.backup_operation._monitor.is_alive()
        print('HA operator backup review: bound asynchronous acquisition, consent, retry and shutdown ownership PASS')
        # The executor may start after the caller changes its input mapping.
        # Manager admission must freeze the reviewed identities before yielding.
        entered_device=asyncio.Event();release_device=threading.Event()
        original_device_init=ha_operator.initialize_operator
        expected_devices=dict(devices);delayed_args=dict(recovery_args,recovery_device_jids=dict(devices))
        manager_device=ha_operator.OperatorManager(hass)
        def delayed_device_init(**kwargs):
            hass.loop.call_soon_threadsafe(entered_device.set)
            if not release_device.wait(5):raise AssertionError('Device-binding fixture stalled')
            return original_device_init(**kwargs)
        try:
            with patch('ha_operator.initialize_operator',delayed_device_init):
                pending_device=asyncio.create_task(manager_device.async_start(**delayed_args))
                await asyncio.wait_for(entered_device.wait(),5)
                delayed_args['recovery_device_jids'].clear()
                release_device.set()
                runtime_device=await asyncio.wait_for(pending_device,5)
                assert runtime_device._state.recovery_source._devices==expected_devices
        finally:
            release_device.set()
            await manager_device.async_stop()
        print('HA operator recovery: bound standby owners/devices, immutable device input, no startup calls, unapproved collection denied, invalid initialization releases journal PASS')
        # Cancellation while a worker owns the journal must close it after return.
        entered=asyncio.Event();closed=asyncio.Event();release=threading.Event()
        original=ha_operator.initialize_operator
        def slow_init(**kwargs):
            state=original(**kwargs)
            close=state.close
            def record_close():
                close();hass.loop.call_soon_threadsafe(closed.set)
            state.close=record_close
            hass.loop.call_soon_threadsafe(entered.set)
            if not release.wait(5):state.close();raise AssertionError('Fixture initialization stalled')
            return state
        with patch('ha_operator.initialize_operator',slow_init):
            pending=asyncio.create_task(ha_operator.async_start_operator(hass,**args))
            await asyncio.wait_for(entered.wait(),5)
            pending.cancel()
            try:await pending
            except asyncio.CancelledError:pass
            else:raise AssertionError('Startup cancellation ignored')
            assert not hass.data.get('websocket_api')
            release.set()
            await asyncio.wait_for(closed.wait(),5)
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        # Successful startup registers, without consent or provider calls.
        runtime=await ha_operator.async_start_operator(hass,**args)
        assert set(hass.data['websocket_api'])=={ha_bridge.DOMAIN+'/'+a for a in ha_bridge.READS+ha_bridge.WRITES}
        assert not runtime._state.controller.status(actor_id='fixture')['consent_active']
        assert set(runtime._state.controller._standby)==set(bindings)
        assert runtime._state.journal.db.execute('SELECT count(*) FROM standby_intents').fetchone()[0]==0
        print('HA operator standby bindings: exact roles, no startup provider calls or dispatch, invalid binding releases journal PASS')
        # Duplicate registration must not leak a second journal.
        other=root/'other'
        try:await ha_operator.async_start_operator(hass,**dict(args,journal_directory=other))
        except ValueError:pass
        else:raise AssertionError('Duplicate bridge registered')
        reopened=RolloutJournal(other,snapshot,bindings,'arm64');reopened.close()
        # A cancelled unload waiter must not close storage before drain completes.
        draining=asyncio.Event();finish=asyncio.Event();stop=runtime._stop_bridge
        async def held_stop():
            await stop();draining.set();await finish.wait()
        runtime._stop_bridge=held_stop
        waiter=asyncio.create_task(runtime.async_stop())
        await asyncio.wait_for(draining.wait(),5)
        waiter.cancel()
        try:await waiter
        except asyncio.CancelledError:pass
        assert runtime._state.journal.db is not None and not hass.data['websocket_api']
        finish.set()
        await asyncio.wait_for(runtime.async_stop(),5)
        await runtime.async_stop()
        assert runtime._state.journal.db is None
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        await ha_operator.async_stop_operators(hass)
        await ha_operator.async_stop_operators(hass)
        try:await ha_operator.async_start_operator(hass,**args)
        except ValueError:pass
        else:raise AssertionError('Stopped lifecycle owner accepted startup')
        # Integration-wide stop must retain cancelled startup cleanup, rather
        # than return while an executor callback can still need journal closure.
        manager=ha_operator.OperatorManager(hass)
        entered.clear();closed.clear();release.clear()
        with patch('ha_operator.initialize_operator',slow_init):
            pending=asyncio.create_task(manager.async_start(**args))
            await asyncio.wait_for(entered.wait(),5)
            pending.cancel()
            try:await pending
            except asyncio.CancelledError:pass
            stopper=asyncio.create_task(manager.async_stop())
            await asyncio.sleep(0)
            assert not stopper.done() and not closed.is_set()
            try:await manager.async_start(**args)
            except ValueError:pass
            else:raise AssertionError('Drain accepted startup')
            stopper.cancel()
            try:await stopper
            except asyncio.CancelledError:pass
            assert not manager._stop_task.done()
            release.set()
            await asyncio.wait_for(manager.async_stop(),5)
            assert closed.is_set() and not manager._pending and not hass.data['websocket_api']
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        # A non-cancelled start racing stop is rejected after its state closes.
        manager=ha_operator.OperatorManager(hass)
        entered.clear();closed.clear();release.clear()
        with patch('ha_operator.initialize_operator',slow_init):
            pending=asyncio.create_task(manager.async_start(**args))
            await asyncio.wait_for(entered.wait(),5)
            stopper=asyncio.create_task(manager.async_stop())
            await asyncio.sleep(0);release.set()
            try:await asyncio.wait_for(pending,5)
            except ValueError:pass
            else:raise AssertionError('Startup registered during shutdown')
            await asyncio.wait_for(stopper,5)
            assert closed.is_set() and not hass.data['websocket_api']
        # Saved Supervisor credentials are resolved only by the trusted initializer.
        with patch('ha_operator.load_operator_supervisor',return_value=forbidden) as loader:
            state=await hass.async_add_executor_job(lambda:original(**dict(args,request=None,supervisor_directory='/private/supervisor')))
            loader.assert_called_once_with('/private/supervisor',bindings)
            assert not state.controller.status(actor_id='fixture')['consent_active']
            await hass.async_add_executor_job(state.close)
        with patch('ha_operator.load_operator_supervisor') as loader:
            try:await hass.async_add_executor_job(lambda:original(**dict(args,supervisor_directory='/private/supervisor')))
            except ValueError:pass
            else:raise AssertionError('Supervisor authority sources silently combined')
            loader.assert_not_called()
        with patch('ha_operator.load_operator_supervisor',side_effect=ValueError('private fixture detail')):
            try:await hass.async_add_executor_job(lambda:original(**dict(args,request=None,supervisor_directory='/private/supervisor')))
            except ValueError as error:assert 'private fixture detail' not in str(error)
            else:raise AssertionError('Invalid saved Supervisor config initialized')
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        print('HA Supervisor binding: explicit private loading, no requests, conflicts/failures denied PASS')
        # Explicit parent clients acquire identities, not standby permission.
        from cloud_standby_request import ParentStandbyRequests
        from cloud_standby_transport import StandbyClient
        parents={role:ParentStandbyRequests(role,'a'*64,'c'*32,'o'*32,Mock()) for role in bindings}
        clients={role:StandbyClient(role,'a'*64,'c'*32,parent.call) for role,parent in parents.items()}
        state=await hass.async_add_executor_job(lambda:original(**dict(args,standby_bindings=None,standby_clients=clients)))
        for role,parent in parents.items():
            assert clients[role]._runtime is not None and not parent.event.is_set()
        assert state.journal.db.execute('SELECT count(*) FROM standby_intents').fetchone()[0]==0
        await hass.async_add_executor_job(state.close)
        with patch('ha_operator.bind_standby_parents') as binder:
            try:await hass.async_add_executor_job(lambda:original(**dict(args,standby_clients=clients)))
            except ValueError:pass
            else:raise AssertionError('Conflicting parent sources accepted')
            binder.assert_not_called()
        with patch('ha_operator.bind_standby_parents',side_effect=ValueError('fixture identity denied')):
            try:await hass.async_add_executor_job(lambda:original(**dict(args,standby_bindings=None,standby_clients=clients)))
            except ValueError:pass
            else:raise AssertionError('Failed identity acquisition initialized')
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        print('HA parent bootstrap: explicit identity-only clients, no intents, conflicting sources denied PASS')
        # Explicit callback startup is owned separately from initialization.
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
        callback_bindings={role:dict(host='127.0.0.1',port=0,tls_context=context,
            callback_token='def'[i]*32,parent_control_token='c'*32,observation_token='o'*32)
            for i,role in enumerate(bindings)}
        replacement_parents={role:ParentStandbyRequests(role,observation_clients[role].profile_digest,
            'c'*32,'o'*32,Mock()) for role in bindings}
        replacement_clients={role:StandbyClient(role,observation_clients[role].profile_digest,
            'c'*32,parent.call) for role,parent in replacement_parents.items()}
        before=copy.deepcopy(inspection_config);after=copy.deepcopy(target_config)
        before['expected_profiles']={r:c.profile_digest for r,c in observation_clients.items()}
        for invalid in (dict(maintenance_executor='true'),dict(maintenance_executor=True),
                        dict(maintenance_executor=True,observe=None,preflight=None)):
            try:await hass.async_add_executor_job(lambda:original(**dict(args,**invalid)))
            except ValueError:pass
            else:raise AssertionError('Invalid, competing or incomplete maintenance executor accepted')
        with patch('cloud_installation_inspection.load_operator_inventory',return_value=Mock(side_effect=forbidden)), \
             patch('cloud_installation_inspection.load_operator_docker',return_value=Mock()), \
             patch('cloud_installation_inspection.load_operator_health',return_value={r:Mock() for r in COMPONENTS[:2]}), \
             patch('cloud_installation_inspection.open_preservation_collector',return_value=preservation):
            state=await hass.async_add_executor_job(lambda:original(**dict(recovery_args,
                journal_directory=root/'replacement-wiring',standby_bindings=None,
                standby_clients=replacement_clients,standby_callbacks=callback_bindings,
                backup_configuration=backup_configuration,inspection_configuration=before,
                inspection_target_configuration=after,maintenance_executor=True,observe=None,preflight=None,
                recovery_preservation=None)))
        try:
            assert state.controller._replacement_standby is not None
            from cloud_operator_inspection_config import ApprovedMaintenanceExecutorEvidence
            adapter=state.controller.executor.adapter
            evidence=adapter.observe_provider.__self__
            assert type(evidence) is ApprovedMaintenanceExecutorEvidence
            assert adapter.preflight_provider.__self__ is evidence
            assert evidence._dispatches is state.controller._standby
            assert evidence._backup is state.backup_operation
            assert state.recovery_source._preservation is preservation
            assert state.controller.executor.advance()['result']=='maintenance_approval_inactive'
            saved_client=replacement_clients['person-a'];replacement_clients['person-a']=None
            with patch.object(state.controller._inspection,'prepare_replacement_standby',return_value='synthetic-dispatch') as prepare:
                assert await hass.async_add_executor_job(state.controller._replacement_standby,'person-a')=='synthetic-dispatch'
                prepare.assert_called_once_with(state.backup_operation,saved_client,state.callbacks,'synthetic-token')
            assert not state.controller.status(actor_id='fixture')['consent_active']
            assert state.callbacks._phase=='new'
            assert state.journal.db.execute('SELECT count(*) FROM standby_intents').fetchone()[0]==0
        finally:await hass.async_add_executor_job(state.close)
        print('HA replacement standby wiring: frozen original clients, phase inspector, backup and callbacks bound without startup writes PASS')
        print('HA maintenance executor: explicit provider selection, shared owned dispatch map, no startup consent or updates PASS')
        callback_args=dict(args,standby_callbacks=callback_bindings)
        servers=[Mock(),Mock(),Mock()]
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers) as factory:
            state=await hass.async_add_executor_job(lambda:original(**callback_args))
            factory.assert_not_called()
            assert state.callbacks._phase=='new'
            await hass.async_add_executor_job(state.start)
            assert factory.call_count==3 and state.callbacks._phase=='running'
            assert not state.controller.status(actor_id='fixture')['consent_active']
            assert state.journal.db.execute('SELECT count(*) FROM standby_intents').fetchone()[0]==0
            await hass.async_add_executor_job(state.close)
            assert state.journal.db is None
            for server in servers:server.close.assert_called_once()
        # Private config loading happens in the trusted executor initializer.
        with patch('ha_operator.load_operator_callbacks',return_value=callback_bindings) as loader:
            state=await hass.async_add_executor_job(lambda:original(**dict(args,standby_callback_directory='/private/callbacks')))
            loader.assert_called_once_with('/private/callbacks')
            assert state.callbacks._phase=='new'
            await hass.async_add_executor_job(state.close)
        for invalid in (dict(callback_args,standby_callback_directory='/private/callbacks'),
                        dict(args,standby_bindings=None,standby_callback_directory='/private/callbacks')):
            with patch('ha_operator.load_operator_callbacks') as loader:
                try:await hass.async_add_executor_job(lambda:original(**invalid))
                except ValueError:pass
                else:raise AssertionError('Invalid private callback binding accepted')
                loader.assert_not_called()
        with patch('ha_operator.load_operator_callbacks',side_effect=ValueError('fixture unavailable')):
            try:await hass.async_add_executor_job(lambda:original(**dict(args,standby_callback_directory='/private/callbacks')))
            except ValueError:pass
            else:raise AssertionError('Invalid private callback config accepted')
        print('HA private callback startup: loaded before ownership, conflicting/missing bindings denied PASS')
        with patch('ha_operator.load_operator_callbacks',return_value=callback_bindings) as loader, \
             patch('ha_operator.load_operator_parents',return_value=clients) as parent_loader:
            state=await hass.async_add_executor_job(lambda:original(**dict(args,standby_bindings=None,standby_private_directory='/private/combined')))
            loader.assert_called_once_with('/private/combined')
            parent_loader.assert_called_once_with('/private/combined',callback_bindings)
            assert state.callbacks._phase=='new'
            assert state.journal.db.execute('SELECT count(*) FROM standby_intents').fetchone()[0]==0
            await hass.async_add_executor_job(state.close)
        with patch('ha_operator.load_operator_callbacks') as loader:
            try:await hass.async_add_executor_job(lambda:original(**dict(args,standby_private_directory='/private/combined')))
            except ValueError:pass
            else:raise AssertionError('Private startup silently overrode explicit bindings')
            loader.assert_not_called()
        print('HA saved parent startup: combined private loading, identity reads, no intents PASS')
        # Partial listener startup cannot register HA commands or leak the journal.
        servers=[Mock(),Mock()];servers[1].start.side_effect=RuntimeError('fixture callback startup')
        manager=ha_operator.OperatorManager(hass)
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers):
            try:await manager.async_start(**callback_args)
            except ValueError:pass
            else:raise AssertionError('Partial callbacks registered bridge')
        await manager.async_stop()
        assert not hass.data['websocket_api']
        for server in servers:server.close.assert_called_once()
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        # Failed cleanup keeps an explicit state owner and storage lock; stop
        # attempts remaining cleanup but preserves the historical review latch.
        servers=[Mock(),Mock(),Mock()];manager=ha_operator.OperatorManager(hass)
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers):
            state=await hass.async_add_executor_job(lambda:original(**callback_args))
            await hass.async_add_executor_job(state.start)
        servers[0].close.side_effect=RuntimeError('fixture callback close')
        try:await manager._close(state)
        except ValueError:pass
        else:raise AssertionError('Uncertain callback close released storage')
        assert state in manager._unclosed_states and state.journal.db is not None
        for _,rpc,_ in state.callbacks._servers:assert rpc._closed.is_set()
        servers[0].close.side_effect=None
        try:await manager.async_stop()
        except ValueError:pass
        else:raise AssertionError('Historical cleanup failure lost review latch')
        assert not manager._unclosed_states and state.journal.db is None
        # Cancelling while callback startup runs still drains the owned startup.
        manager=ha_operator.OperatorManager(hass);entered.clear();release.clear()
        servers=[Mock(),Mock(),Mock()]
        def hold_callback_start():
            hass.loop.call_soon_threadsafe(entered.set)
            if not release.wait(5):raise AssertionError('Fixture callback startup stalled')
        servers[0].start.side_effect=hold_callback_start
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers):
            pending=asyncio.create_task(manager.async_start(**callback_args))
            await asyncio.wait_for(entered.wait(),5);pending.cancel()
            try:await pending
            except asyncio.CancelledError:pass
            release.set();await asyncio.wait_for(manager.async_stop(),5)
        assert not hass.data['websocket_api'] and not manager._unclosed_states
        for server in servers:server.close.assert_called_once()
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
        # Registered runtime close failures are retained by the same manager,
        # not only failures during an abandoned startup.
        manager=ha_operator.OperatorManager(hass);servers=[Mock(),Mock(),Mock()]
        with patch('cloud_standby_callbacks.StandbyAuthorizationServer',side_effect=servers):
            runtime=await manager.async_start(**callback_args)
        servers[0].close.side_effect=RuntimeError('fixture registered close')
        try:await runtime.async_stop()
        except ValueError:pass
        else:raise AssertionError('Runtime lost failed listener cleanup')
        assert runtime._state in manager._unclosed_states and not hass.data['websocket_api']
        assert runtime._state.journal.db is not None
        servers[0].close.side_effect=None
        try:await manager.async_stop()
        except ValueError:pass
        else:raise AssertionError('Runtime cleanup failure lost review latch')
        assert runtime._state.journal.db is None and not manager._unclosed_states
        print('HA callback ownership: explicit startup, no consent/sends, partial-start cleanup, retained failed cleanup and cancelled-start drain PASS')
        assert sorted(p.name for p in stage.iterdir())==['.backup-review.lock']
        print('HA operator shutdown barrier: cancelled startup cleanup drained, cancelled stop reawaited, late starts denied and racing start closed PASS')
    print('HA operator lifecycle: initialization failure/cancellation releases journal; no automatic consent/provider calls; drain before close and repeat stop PASS')
