"""Offline custom-integration loading through the actual pinned HA entry manager."""
import asyncio
import importlib
import hashlib
import json
import logging
import platform
import threading
from unittest.mock import Mock, patch
from pathlib import Path
import sys
import tempfile
from types import MappingProxyType

sys.path.insert(0,'/verification/scripts')
from build_cloud_integration import build, DOMAIN
from install_cloud_integration import install
from homeassistant.core import HomeAssistant, CoreState
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant import auth, loader
from homeassistant.components import frontend
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from homeassistant.helpers import device_registry, entity_registry, issue_registry


async def main():
    logging.basicConfig(level=logging.INFO, force=True)
    with tempfile.TemporaryDirectory(prefix='ha-custom-integration-') as directory:
        architecture={"aarch64":"arm64","x86_64":"amd64","arm64":"arm64","AMD64":"amd64"}[platform.machine()]
        root=Path(directory)
        archive_bytes=build();archive_path=root/'integration.zip';archive_path.write_bytes(archive_bytes)
        installed=install(archive_path,hashlib.sha256(archive_bytes).hexdigest(),root)
        assert installed==dict(result='integration_installed',restart_performed=False,entry_registered=False,
                               execution_authorized=False,live_scope_authorized=False)
        sys.path.insert(0,str(root))
        package='custom_components.'+DOMAIN+'.whatsapp_cloud_operator.'
        entry_api=importlib.import_module(package+'ha_config_entry')
        artifacts=importlib.import_module(package+'cloud_artifact_check')
        journal_module=importlib.import_module(package+'cloud_rollout_journal')
        approval_module=importlib.import_module(package+'cloud_rollout_executor')
        hass=HomeAssistant(directory)
        http_client=None
        try:
            loader.async_setup(hass)
            hass.config_entries=ConfigEntries(hass,{})
            await hass.config_entries.async_initialize()
            device_registry.async_setup(hass)
            await device_registry.async_load(hass)
            await entity_registry.async_load(hass)
            await issue_registry.async_load(hass)
            hass.auth=await auth.auth_manager_from_config(hass,[{"type":"homeassistant"}],[])
            integration=await loader.async_get_integration(hass,DOMAIN)
            assert integration.domain==DOMAIN and not integration.is_built_in
            frontend_integration=await loader.async_get_integration(hass,'frontend')
            frontend_dependencies=await frontend_integration.resolve_dependencies()
            assert frontend_dependencies is not None, ('Frontend dependency resolution failed',
                type(frontend_integration._all_dependencies).__name__,str(frontend_integration._all_dependencies))
            missing=await hass.config_entries.flow.async_init(DOMAIN,context={'source':'user'})
            assert missing['type']=='abort' and missing['reason']=='private_provisioning_required',missing
            bundles=json.loads(artifacts.CATALOG.read_text())['bundles']
            snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
                installed_version=bundles[0]['components'][r]['version'],
                store_version=bundles[-1]['components'][r]['version'],available=True) for r in artifacts.COMPONENTS})
            bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(artifacts.COMPONENTS)}
            stage=root/'stage';stage.mkdir(mode=0o700);path=root/'journal'
            journal=journal_module.RolloutJournal(path,snapshot,bindings,architecture)
            approval=approval_module.MaintenanceApproval('fixture',journal.fingerprint,'recovery',900,1500,True)
            journal.close()
            def forbidden(*args):raise AssertionError('Live provider called')
            kwargs=dict(journal_directory=path,staging_directory=stage,snapshot=snapshot,bindings=bindings,
                platform=architecture,approval=approval,request=forbidden,observe=forbidden,preflight=forbidden,clock=lambda:1000)
            entry=ConfigEntry(version=1,minor_version=1,domain=DOMAIN,title='WhatsApp setup',data={},options={},
                source='user',unique_id='fixture',discovery_keys=MappingProxyType({}),subentries_data=[])
            remove=entry_api.register_entry_bindings(hass,entry,kwargs)
            await hass.config_entries.async_add(entry)
            assert entry.state is ConfigEntryState.LOADED,entry.state
            first=entry.runtime_data
            assert not first.runtime._state.controller.status(actor_id='fixture')['consent_active']
            assert await hass.config_entries.async_unload(entry.entry_id)
            assert first.closed and first.runtime._state.journal.db is None
            assert entry.state is ConfigEntryState.NOT_LOADED
            assert await hass.config_entries.async_setup(entry.entry_id)
            assert entry.state is ConfigEntryState.LOADED and entry.runtime_data is not first
            assert await hass.config_entries.async_unload(entry.entry_id)
            remove()
            assert not await hass.config_entries.async_setup(entry.entry_id)
            assert entry.state is ConfigEntryState.SETUP_ERROR
            bootstrap=importlib.import_module(package+'cloud_operator_bootstrap')
            provisioning=importlib.import_module(package+'provision_cloud_review')
            roles=artifacts.COMPONENTS;old=bundles[0]
            descriptor=dict(observation_directory='/private/observation',supervisor_directory='/private/supervisor',
                docker_directory='/private/docker',health_directory='/private/health',repositories=dict.fromkeys(roles,'fixture'),
                expected_profiles=dict.fromkeys(roles,'a'*64),expected_bundles=dict.fromkeys(roles,old['id']),
                health_urls=dict.fromkeys(roles[:2],'fixture'),docker_reviewed=dict(version=1,mode='name',
                    socket_path='/private/docker.sock',owner_uid=0,api_version='v1.45',bindings={r:dict(
                        container_name='/fixture_'+r,image_id=old['components'][r]['config_digests'][architecture]) for r in roles}))
            request,docker,preservation=Mock(side_effect=forbidden),Mock(),Mock(side_effect=forbidden)
            health={r:Mock() for r in roles[:2]}
            # No registry binding survives here: each reload reconstructs from disk.
            with patch(package+'cloud_installation_inspection.load_operator_inventory',return_value=request), \
                 patch(package+'cloud_installation_inspection.load_operator_docker',return_value=docker), \
                 patch(package+'cloud_installation_inspection.load_operator_health',return_value=health), \
                 patch(package+'cloud_installation_inspection.open_preservation_collector',return_value=preservation):
                provisioned=await hass.async_add_executor_job(lambda:provisioning.provision_review(dict(
                    version=1,ha_config_directory=str(root),entry_unique_id=entry.unique_id,snapshot=snapshot,
                    bindings=bindings,platform=architecture,inspection_configuration=descriptor)))
                assert provisioned==dict(result='review_provisioned',integration_installed=False,
                    entry_registered=False,execution_authorized=False,live_scope_authorized=False)
                for _ in range(2):
                    assert not hass.data.get(entry_api._BINDINGS_KEY)
                    # Reload handles the intentionally retained SETUP_ERROR state.
                    assert await hass.config_entries.async_reload(entry.entry_id)
                    controller=entry.runtime_data.runtime._state.controller
                    assert not controller.approval.enabled
                    panel_api=importlib.import_module(package+'ha_panel')
                    panel=hass.data[frontend.DATA_PANELS][panel_api.PANEL_PATH]
                    assert panel.require_admin is True
                    assert panel.config['coordinator_enabled'] is True
                    assert panel.config['bindings']=={r:dict(slug=bindings[r]['slug'],repository='fixture') for r in roles}
                    asset_view=hass.data[panel_api._ASSETS_KEY]
                    revision=next(iter(asset_view._revisions))
                    response=await asset_view.get(None,revision,'panel.mjs')
                    assert response.body and response.content_type=='text/javascript'
                    if http_client is None:
                        http_client=TestClient(TestServer(hass.http.app))
                        await http_client.start_server()
                    asset_url='/api/whatsapp_cloud_setup/assets/'+revision+'/panel.mjs'
                    async with http_client.get(asset_url) as served:
                        assert served.status==200,served.status
                        assert await served.read()==response.body
                        assert served.headers['X-Content-Type-Options']=='nosniff'
                    for filename in ('bootstrap.json','private.txt'):
                        async with http_client.get(asset_url.rsplit('/',1)[0]+'/'+filename) as denied:
                            assert denied.status==404,denied.status
                    for name in ('bootstrap.json','../bootstrap.json','private.txt'):
                        try:await asset_view.get(None,revision,name)
                        except web.HTTPNotFound:pass
                        else:raise AssertionError('Private or unknown asset exposed')
                    assert not controller.status(actor_id='fixture')['consent_active']
                    assert controller.executor.advance()['result']=='maintenance_approval_inactive'
                    try:controller.dispatch('approve',dict(plan_fingerprint=controller.journal.fingerprint,
                        approval_id=controller.approval.approval_id),actor_id='fixture')
                    except ValueError:pass
                    else:raise AssertionError('Review bootstrap acquired execution consent')
                    for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
                    assert await hass.config_entries.async_unload(entry.entry_id)
                    assert not frontend.async_panel_exists(hass,panel_api.PANEL_PATH)
                    assert not asset_view._revisions
                    try:await asset_view.get(None,revision,'panel.mjs')
                    except web.HTTPNotFound:pass
                    else:raise AssertionError('Unloaded frontend bytes retained')
                    async with http_client.get(asset_url) as unloaded:
                        assert unloaded.status==404,unloaded.status
                # Exercise the actual packaged entry loader, not only the helper:
                # a present invalid maintenance selection must not silently load
                # the still-valid disabled review bootstrap or retain a panel.
                selection=root/bootstrap.DIRECTORY/'maintenance-selection.json'
                def invalid_selection():
                    import os
                    fd=os.open(selection,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                    with os.fdopen(fd,'w') as target:target.write('{"version":1}')
                await hass.async_add_executor_job(invalid_selection)
                assert not await hass.config_entries.async_reload(entry.entry_id)
                assert entry.state is ConfigEntryState.SETUP_ERROR
                assert getattr(entry,'runtime_data',None) is None
                assert not frontend.async_panel_exists(hass,panel_api.PANEL_PATH)
                for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
                await hass.async_add_executor_job(selection.unlink)
                assert await hass.config_entries.async_reload(entry.entry_id)
                assert not entry.runtime_data.runtime._state.controller.approval.enabled
                assert await hass.config_entries.async_unload(entry.entry_id)
                print('Packaged HA entry: invalid maintenance selection denied without review fallback or provider calls PASS')
                frontend.async_register_built_in_panel(hass,'custom',frontend_url_path=panel_api.PANEL_PATH,
                    sidebar_title='Unrelated fixture',require_admin=True)
                foreign=hass.data[frontend.DATA_PANELS][panel_api.PANEL_PATH]
                assert not await hass.config_entries.async_reload(entry.entry_id)
                assert hass.data[frontend.DATA_PANELS][panel_api.PANEL_PATH] is foreign
                assert not asset_view._revisions
                frontend.async_remove_panel(hass,panel_api.PANEL_PATH)
                assert await hass.config_entries.async_remove(entry.entry_id)
                started=await hass.config_entries.flow.async_init(DOMAIN,context={'source':'user'})
                assert started['type']=='form' and started['step_id']=='user',started
                bootstrap_file=root/bootstrap.DIRECTORY/'bootstrap.json'
                original_bootstrap=await hass.async_add_executor_job(bootstrap_file.read_bytes)
                await hass.async_add_executor_job(bootstrap_file.write_bytes,original_bootstrap+b' ')
                changed=await hass.config_entries.flow.async_configure(started['flow_id'],{})
                assert changed['type']=='abort' and changed['reason']=='private_provisioning_changed',changed
                await hass.async_add_executor_job(bootstrap_file.write_bytes,original_bootstrap)
                started=await hass.config_entries.flow.async_init(DOMAIN,context={'source':'user'})
                assert started['type']=='form',started
                created=await hass.config_entries.flow.async_configure(started['flow_id'],{})
                assert created['type']=='create_entry',created
                await hass.async_block_till_done()
                created_entry=created['result']
                assert created_entry.data=={} and created_entry.options=={}
                assert created_entry.unique_id=='fixture' and created_entry.state is ConfigEntryState.LOADED
                assert not created_entry.runtime_data.runtime._state.controller.approval.enabled
                duplicate=await hass.config_entries.flow.async_init(DOMAIN,context={'source':'user'})
                assert duplicate['type']=='abort',duplicate
                for provider in (request,docker,preservation,*health.values()):assert not provider.mock_calls
                frontend.async_remove_panel(hass,panel_api.PANEL_PATH)
                frontend.async_register_built_in_panel(hass,'custom',frontend_url_path=panel_api.PANEL_PATH,
                    sidebar_title='Replacement fixture',require_admin=True)
                replacement=hass.data[frontend.DATA_PANELS][panel_api.PANEL_PATH]
                assert await hass.config_entries.async_unload(created_entry.entry_id)
                assert hass.data[frontend.DATA_PANELS][panel_api.PANEL_PATH] is replacement
                frontend.async_remove_panel(hass,panel_api.PANEL_PATH)
                assert not asset_view._revisions
                entered=asyncio.Event();release=threading.Event();active=[True]
                original_loader=panel_api.load_frontend_assets
                def delayed_assets(directory):
                    result=original_loader(directory)
                    hass.loop.call_soon_threadsafe(entered.set)
                    if not release.wait(5):raise AssertionError('Asset fixture stalled')
                    return result
                with patch.object(panel_api,'load_frontend_assets',side_effect=delayed_assets):
                    task=asyncio.create_task(panel_api.async_register_operator_panel(hass,
                        root/'custom_components'/DOMAIN,controller._inspection,active=lambda:active[0]))
                    try:
                        await asyncio.wait_for(entered.wait(),5)
                        active[0]=False;release.set()
                        try:await task
                        except ValueError:pass
                        else:raise AssertionError('Stopped operator registered a panel')
                    finally:release.set()
                assert not frontend.async_panel_exists(hass,panel_api.PANEL_PATH)
                assert not asset_view._revisions
                print('HA setup flow: provisioned confirmation, empty entry, duplicate denial and disabled runtime PASS')
            print('HA installation and provisioning commands: exact archive, private review, no live authority PASS')
            print('HA private review bootstrap: disk reconstruction, admin-only panel, fixed assets, unload cleanup and collision denial PASS')
            flow=importlib.import_module('custom_components.'+DOMAIN+'.config_flow').WhatsAppSetupFlow()
            flow.hass=hass
            result=await flow.async_step_user({'private_path':'/not/authority'})
            assert result['type']=='abort' and result['reason']=='private_provisioning_required'
            assert not any(str(key).startswith(DOMAIN+'/') for key in hass.data.get('websocket_api',{}))
            print('HA custom integration: actual loader, entry manager setup/unload/reload and unprovisioned denial PASS')
        finally:
            if http_client is not None:await http_client.close()
            if hass.state is not CoreState.stopped:await hass.async_stop(force=True)
            sys.path.remove(str(root))


asyncio.run(main())
