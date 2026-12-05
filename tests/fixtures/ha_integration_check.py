"""Actual Core STOP event + unload/reload ownership, synthetic providers only."""
import asyncio
import json
import logging
from pathlib import Path
import sys
import tempfile

sys.path[:0]=['/verification/scripts','/verification/bridge']
from homeassistant.core import HomeAssistant, CoreState
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError
from types import MappingProxyType
from unittest.mock import AsyncMock, patch
if len(sys.argv)==2:
    sys.path.insert(0,sys.argv[1])
    import types
    for path in (Path(sys.argv[1])/'whatsapp_cloud_operator').glob('*.py'):
        if path.stem!='__init__':sys.modules[path.stem]=types.ModuleType(path.stem)
    from whatsapp_cloud_operator.cloud_artifact_check import CATALOG, COMPONENTS
    from whatsapp_cloud_operator.cloud_rollout_executor import MaintenanceApproval
    from whatsapp_cloud_operator.cloud_rollout_journal import RolloutJournal
    from whatsapp_cloud_operator import ha_integration, ha_config_entry
else:
    from cloud_artifact_check import CATALOG, COMPONENTS
    from cloud_rollout_executor import MaintenanceApproval
    from cloud_rollout_journal import RolloutJournal
    import ha_integration, ha_config_entry


async def main():
    with tempfile.TemporaryDirectory(prefix='ha-operator-integration-') as directory:
        root=Path(directory);hass=HomeAssistant(directory)
        bundles=json.loads(CATALOG.read_text())['bundles']
        snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
            installed_version=bundles[0]['components'][r]['version'],
            store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
        bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        path=root/'journal';stage=root/'stage';stage.mkdir(mode=0o700)
        journal=RolloutJournal(path,snapshot,bindings,'arm64')
        approval=MaintenanceApproval('integration_fixture',journal.fingerprint,'synthetic_recovery',900,1500,True)
        journal.close()
        def forbidden(*args):raise AssertionError('Provider called during integration lifecycle')
        args=dict(journal_directory=path,staging_directory=stage,snapshot=snapshot,bindings=bindings,
            platform='arm64',approval=approval,request=forbidden,observe=forbidden,preflight=forbidden,clock=lambda:1000)
        try:
            # Real ConfigEntry object; no credentials or binding inputs in HA data.
            entry=ConfigEntry(version=1,minor_version=1,domain=ha_config_entry.DOMAIN,title='WhatsApp setup',
                data={},options={},source='user',unique_id='fixture',discovery_keys=MappingProxyType({}),subentries_data=[])
            try:await ha_config_entry.async_setup_entry(hass,entry)
            except ConfigEntryError:pass
            else:raise AssertionError('Unprovisioned entry started')
            object.__setattr__(entry,'data',MappingProxyType({'private_path':'/fixture/not-authority'}))
            try:ha_config_entry.register_entry_bindings(hass,entry,args)
            except ValueError:pass
            else:raise AssertionError('Config data accepted as provisioning authority')
            object.__setattr__(entry,'data',MappingProxyType({}))
            # Registration can precede a later reload. Freeze caller-owned
            # recovery maps now, not only when the manager eventually starts.
            client=object()
            recovery_args=dict(args,recovery_clients={'person-a':client},
                recovery_reviewed={'person-a':{'features':{'managed':True}}},
                recovery_device_jids={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'},
                inspection_configuration={'repositories':{'person-a':'fixture'}},
                recovery_other_tokens=['synthetic-private-token'])
            remove_probe=ha_config_entry.register_entry_bindings(hass,entry,recovery_args)
            recovery_args['recovery_device_jids'].clear()
            recovery_args['recovery_clients'].clear()
            recovery_args['recovery_reviewed']['person-a']['features']['managed']=False
            recovery_args['inspection_configuration']['repositories']['person-a']='changed'
            recovery_args['recovery_other_tokens'].clear()
            registered=hass.data[ha_config_entry._BINDINGS_KEY][entry.entry_id]
            assert registered['recovery_device_jids']=={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
            assert registered['recovery_clients']=={'person-a':client}
            assert registered['recovery_reviewed']['person-a']['features']['managed'] is True
            assert registered['inspection_configuration']['repositories']['person-a']=='fixture'
            assert registered['recovery_other_tokens']==('synthetic-private-token',)
            remove_probe()
            print('HA config entry: recovery mappings frozen at registration before reload PASS')
            remove=ha_config_entry.register_entry_bindings(hass,entry,args)
            try:ha_config_entry.register_entry_bindings(hass,entry,args)
            except ValueError:pass
            else:raise AssertionError('Duplicate registration replaced authority')
            assert await ha_config_entry.async_setup_entry(hass,entry) is None
            entry_owner=entry.runtime_data
            assert not entry_owner.closed and not entry_owner.runtime._state.controller.status(actor_id='fixture')['consent_active']
            try:await ha_config_entry.async_setup_entry(hass,entry)
            except ConfigEntryError:pass
            else:raise AssertionError('Duplicate entry setup accepted')
            with patch.object(entry_owner,'async_unload',new=AsyncMock(side_effect=ValueError('private fixture error'))):
                try:await ha_config_entry.async_unload_entry(hass,entry)
                except HomeAssistantError as error:assert 'private fixture error' not in str(error)
                else:raise AssertionError('Failed unload reported success')
                assert entry.runtime_data is entry_owner
            object.__setattr__(entry,'options',MappingProxyType({'unsupported_fixture':True}))
            assert await ha_config_entry.async_unload_entry(hass,entry) is None
            assert entry.runtime_data is None and entry_owner.closed
            object.__setattr__(entry,'options',MappingProxyType({}))
            await ha_config_entry.async_setup_entry(hass,entry)
            assert entry.runtime_data is not entry_owner
            await ha_config_entry.async_unload_entry(hass,entry)
            remove();remove()
            try:await ha_config_entry.async_setup_entry(hass,entry)
            except ConfigEntryError:pass
            else:raise AssertionError('Removed provisioning started')
            print('HA config entry: actual runtime_data lifecycle, missing/duplicate provisioning denied, failed unload retained, explicit reload PASS')
            # Failed setup removes the reserved owner and its listener.
            try:await ha_integration.async_load_operator_integration(hass,**dict(args,approval=None))
            except ValueError:pass
            else:raise AssertionError('Invalid setup accepted')
            assert ha_integration._KEY not in hass.data
            owner=await ha_integration.async_load_operator_integration(hass,**args)
            try:await ha_integration.async_load_operator_integration(hass,**args)
            except ValueError:pass
            else:raise AssertionError('Duplicate owner accepted')
            # Unload cancellation must keep ownership until drain completes.
            original=owner.runtime._stop_bridge;entered=asyncio.Event();release=asyncio.Event()
            async def held_stop():
                await original();entered.set();await release.wait()
            owner.runtime._stop_bridge=held_stop
            waiter=asyncio.create_task(owner.async_unload())
            await asyncio.wait_for(entered.wait(),5)
            waiter.cancel()
            try:await waiter
            except asyncio.CancelledError:pass
            assert hass.data[ha_integration._KEY] is owner and not owner.closed
            try:await ha_integration.async_load_operator_integration(hass,**args)
            except ValueError:pass
            else:raise AssertionError('Reload bypassed drain')
            release.set();await asyncio.wait_for(owner.async_unload(),5)
            assert owner.closed and ha_integration._KEY not in hass.data
            # A completed unload permits a fresh owner against the same journal.
            fresh=await ha_integration.async_load_operator_integration(hass,**args)
            assert fresh is not owner and not fresh.runtime._state.controller.status(actor_id='fixture')['consent_active']
            await owner.async_unload()
            assert hass.data[ha_integration._KEY] is fresh
            # Real HA stop must invoke the event listener and close SQLite before
            # async_stop returns and shuts down callback/executor facilities.
            errors=[]
            class CoreErrors(logging.Handler):
                def emit(self,record):
                    if record.levelno>=logging.ERROR:errors.append(record)
            logger=logging.getLogger('homeassistant.core');handler=CoreErrors();logger.addHandler(handler)
            try:
                await hass.async_stop(force=True)
            finally:
                logger.removeHandler(handler)
            assert not errors,'Core logged an error during operator STOP lifecycle'
            assert fresh.closed and fresh.runtime._state.journal.db is None
            assert not hass.data.get('websocket_api') and ha_integration._KEY not in hass.data
            assert hass.data[ha_integration._STOPPING] is True
            try:await ha_integration.async_load_operator_integration(hass,**args)
            except ValueError:pass
            else:raise AssertionError('Stopped HA accepted reload')
            print('HA integration lifecycle: failed setup cleanup, duplicate denial, cancelled unload barrier, fresh reload and real Core STOP journal closure PASS')
        finally:
            if hass.state is not CoreState.stopped:
                await hass.async_stop(force=True)


asyncio.run(main())
