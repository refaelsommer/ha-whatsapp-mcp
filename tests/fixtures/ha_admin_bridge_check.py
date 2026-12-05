"""Real pinned HA decorators/schemas/executor; synthetic rollout adapter only."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace

sys.path[:0] = ['/verification/scripts','/verification/tests','/verification/bridge']
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from homeassistant.auth import auth_manager_from_config
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components.http import KEY_HASS
from homeassistant.components.websocket_api.http import WebsocketAPIView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry
from homeassistant.const import __version__
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_admin import RolloutAdminController
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal
from test_cloud_rollout_executor import FakeHA
import ha_bridge


class Connection:
    def __init__(self, *, admin=True, owner=True, active=True, system=False):
        self.user=SimpleNamespace(id='authenticated_owner',is_admin=admin,is_owner=owner,
                                  is_active=active,system_generated=system)
        self.messages=[];self.ready=asyncio.Event()
    def send_result(self,id,result):self.send_message(dict(id=id,success=True,result=result))
    def send_error(self,id,code,message):self.send_message(dict(id=id,success=False,error=dict(code=code,message=message)))
    def send_message(self,message):self.messages.append(message);self.ready.set()
    def async_handle_exception(self,msg,error):self.send_error(msg['id'],'unexpected','Unexpected fixture failure')


async def main():
    assert __version__=='2026.12.0'
    with tempfile.TemporaryDirectory() as directory:
        hass=HomeAssistant(directory)
        bundles=json.loads(CATALOG.read_text())['bundles']
        snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
            installed_version=bundles[0]['components'][r]['version'],store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
        bindings={r:dict(slug='PRIVATE_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        journal=RolloutJournal(Path(directory)/'journal',snapshot,bindings,'arm64')
        now=[1000]
        approval=MaintenanceApproval('fixture_approval',journal.fingerprint,'PRIVATE_recovery',900,1500,True)
        consent=RolloutConsent(journal,clock=lambda:now[0])
        adapter=FakeHA(journal,now)
        main_thread=threading.get_ident()
        observe=adapter.observe
        def worker_observe(slug):
            assert threading.get_ident()!=main_thread
            return observe(slug)
        adapter.observe=worker_observe
        controller=RolloutAdminController(journal,approval,adapter,consent,clock=lambda:now[0])
        client = None
        try:
            ha_bridge.register(hass,controller)
            handlers=hass.data['websocket_api']
            assert set(handlers)=={ha_bridge.DOMAIN+'/'+x for x in ha_bridge.READS+ha_bridge.WRITES}
            original=dict(handlers)
            try:ha_bridge.register(hass,controller)
            except ValueError:pass
            else:raise AssertionError('Duplicate commands replaced')
            assert handlers==original
            async def call(action,connection=None,extra=None):
                connection=connection or Connection()
                msg=dict(id=1,type=ha_bridge.DOMAIN+'/'+action)
                if action in ha_bridge.WRITES:msg.update(plan_fingerprint=journal.fingerprint,approval_id=approval.approval_id)
                if extra:msg.update(extra)
                handler,schema=handlers[msg['type']]
                try:
                    if schema:msg=schema(msg)
                except Exception:
                    return dict(success=False,error={'code':'schema_rejected'})
                try:handler(hass,connection,msg)
                except Unauthorized:return dict(success=False,error={'code':'unauthorized'})
                await asyncio.wait_for(connection.ready.wait(),5)
                assert len(connection.messages)==1
                result=connection.messages[0]
                assert 'PRIVATE' not in json.dumps(result)
                return result
            assert (await call('review'))['result']['consent_active'] is False
            assert not adapter.calls
            for conn in (Connection(admin=False),Connection(active=False),Connection(system=True)):
                assert (await call('status',conn))['success'] is False
            assert (await call('approve',Connection(owner=False)))['success'] is False
            assert (await call('approve',extra={'actor_id':'forged'}))['success'] is False
            assert (await call('review',extra={'secret':'PRIVATE'}))['success'] is False
            assert not consent.is_active(approval) and not adapter.calls
            # Real loopback HTTP upgrade, HA token validation, ActiveConnection and
            # command dispatch. No patched authentication and no external network.
            device_registry.async_setup(hass)
            hass.auth = await auth_manager_from_config(hass, [], [])
            owner = await hass.auth.async_create_user('Fixture owner', group_ids=[GROUP_ID_ADMIN])
            admin = await hass.auth.async_create_user('Fixture admin', group_ids=[GROUP_ID_ADMIN])
            member = await hass.auth.async_create_user('Fixture member')
            assert owner.is_owner and not admin.is_owner and not member.is_admin
            app = web.Application()
            app[KEY_HASS] = hass
            app.router.add_get('/api/websocket', WebsocketAPIView().get)
            client = TestClient(TestServer(app, host='127.0.0.1'))
            await client.start_server()

            async def connect(user):
                refresh = await hass.auth.async_create_refresh_token(user, client_id='http://fixture.invalid')
                token = hass.auth.async_create_access_token(refresh)
                ws = await client.ws_connect('/api/websocket')
                assert (await ws.receive_json(timeout=5))['type'] == 'auth_required'
                await ws.send_json({'type':'auth','access_token':token})
                assert (await ws.receive_json(timeout=5))['type'] == 'auth_ok'
                return ws

            counter = 0
            async def wire_call(ws, action, extra=None):
                nonlocal counter
                counter += 1
                msg = dict(id=counter,type=ha_bridge.DOMAIN+'/'+action)
                if action in ha_bridge.WRITES:
                    msg.update(plan_fingerprint=journal.fingerprint,approval_id=approval.approval_id)
                if extra: msg.update(extra)
                await ws.send_json(msg)
                result = await ws.receive_json(timeout=5)
                assert result['id'] == counter and result['type'] == 'result'
                assert 'PRIVATE' not in json.dumps(result)
                return result

            for user in (admin, member):
                ws = await connect(user)
                assert (await wire_call(ws,'review'))['success'] == user.is_admin
                assert not (await wire_call(ws,'approve'))['success']
                await ws.close()
            ws = await connect(owner)
            assert not (await wire_call(ws,'approve',{'actor_id':'forged'}))['success']
            # Core schema errors may echo rejected client values; the PRIVATE
            # sentinel is reserved for server-owned data in wire responses.
            assert not (await wire_call(ws,'review',{'unexpected':'client_supplied_value'}))['success']
            assert not consent.is_active(approval) and not adapter.calls
            async def call(action):
                return await wire_call(ws, action)
            result=await call('approve')
            assert result['success'] and result['result']['result']=='consent_recorded'
            assert not adapter.calls
            row=journal.db.execute('SELECT actor_id FROM maintenance_consents').fetchone()
            assert row['actor_id']==owner.id
            adapter.lost_receipt=True
            assert (await call('advance'))['result']['result']=='operation_outcome_unknown'
            assert (await call('advance'))['result']['result']=='operation_requires_review'
            assert len([c for c in adapter.calls if c[0]=='submit'])==1
            assert (await call('revoke'))['result']['result']=='consent_revoked'
            assert (await call('advance'))['result']['result']=='maintenance_approval_inactive'
            assert not (await call('approve'))['success']
            await ws.close()
            print('Pinned HA Core authenticated WebSocket bridge: real schema/admin/owner gates, executor thread, durable consent, unknown retry and revocation PASS')
        finally:
            if client is not None:
                await client.close()
            journal.close()
            await hass.async_stop(force=True)


asyncio.run(main())
