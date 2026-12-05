"""Offline custom-integration loading through the actual pinned HA entry manager."""
import asyncio
import importlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import MappingProxyType
import zipfile

sys.path.insert(0,'/verification/scripts')
from build_cloud_integration import build, DOMAIN
from homeassistant.core import HomeAssistant, CoreState
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant import loader
from homeassistant.helpers import device_registry, entity_registry, issue_registry


async def main():
    with tempfile.TemporaryDirectory(prefix='ha-custom-integration-') as directory:
        root=Path(directory)
        with zipfile.ZipFile(io.BytesIO(build())) as archive:archive.extractall(root)
        sys.path.insert(0,str(root))
        package='custom_components.'+DOMAIN+'.whatsapp_cloud_operator.'
        entry_api=importlib.import_module(package+'ha_config_entry')
        artifacts=importlib.import_module(package+'cloud_artifact_check')
        journal_module=importlib.import_module(package+'cloud_rollout_journal')
        approval_module=importlib.import_module(package+'cloud_rollout_executor')
        hass=HomeAssistant(directory)
        try:
            loader.async_setup(hass)
            hass.config_entries=ConfigEntries(hass,{})
            await hass.config_entries.async_initialize()
            device_registry.async_setup(hass)
            await device_registry.async_load(hass)
            await entity_registry.async_load(hass)
            await issue_registry.async_load(hass)
            integration=await loader.async_get_integration(hass,DOMAIN)
            assert integration.domain==DOMAIN and not integration.is_built_in
            bundles=json.loads(artifacts.CATALOG.read_text())['bundles']
            snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
                installed_version=bundles[0]['components'][r]['version'],
                store_version=bundles[-1]['components'][r]['version'],available=True) for r in artifacts.COMPONENTS})
            bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(artifacts.COMPONENTS)}
            stage=root/'stage';stage.mkdir(mode=0o700);path=root/'journal'
            journal=journal_module.RolloutJournal(path,snapshot,bindings,'arm64')
            approval=approval_module.MaintenanceApproval('fixture',journal.fingerprint,'recovery',900,1500,True)
            journal.close()
            def forbidden(*args):raise AssertionError('Live provider called')
            kwargs=dict(journal_directory=path,staging_directory=stage,snapshot=snapshot,bindings=bindings,
                platform='arm64',approval=approval,request=forbidden,observe=forbidden,preflight=forbidden,clock=lambda:1000)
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
            flow=importlib.import_module('custom_components.'+DOMAIN+'.config_flow').WhatsAppSetupFlow()
            flow.hass=hass
            result=await flow.async_step_user({'private_path':'/not/authority'})
            assert result['type']=='abort' and result['reason']=='private_provisioning_required'
            assert not hass.data.get('websocket_api')
            print('HA custom integration: actual loader, entry manager setup/unload/reload and unprovisioned denial PASS')
        finally:
            if hass.state is not CoreState.stopped:await hass.async_stop(force=True)
            sys.path.remove(str(root))


asyncio.run(main())
