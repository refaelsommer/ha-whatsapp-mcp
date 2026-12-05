"""Real pinned HA decorators/schemas/executor; synthetic rollout adapter only."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch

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
from cloud_standby_request import ParentStandbyRequests
from cloud_standby_dispatch import StandbyDispatch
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
        standby_calls=[];standby={};parents={}
        for role in COMPONENTS:
            parent=ParentStandbyRequests(role,'a'*64,'c'*32,'o'*32,lambda _:consent.is_active(approval))
            parents[role]=parent
            identity=json.loads(parent.call('c'*32,json.dumps(dict(operation='identity',nonce='0'*32,
                account=role,profile_digest='a'*64)).encode()))
            def exchange(body,parent=parent):
                assert threading.get_ident()!=main_thread
                standby_calls.append(dict(body))
                return json.loads(parent.call('c'*32,json.dumps(body).encode()))
            standby[role]=StandbyDispatch(journal,approval,consent,role,'a'*64,identity['runtime_id'],exchange)
        controller=RolloutAdminController(journal,approval,adapter,consent,clock=lambda:now[0],standby=standby)
        client = None
        stop_bridge = None
        release_worker = threading.Event()
        try:
            stage=Path(directory)/'backup-stage';stage.mkdir(mode=0o700)
            foreign=stage/'foreign';foreign.write_bytes(b'keep')
            try:await ha_bridge.async_register_with_staging(hass,controller,stage)
            except ValueError:pass
            else:raise AssertionError('Unsafe staging registered commands')
            assert not hass.data.get('websocket_api') and foreign.read_bytes()==b'keep'
            foreign.unlink()
            import cloud_backup_acquisition
            original_reconcile=cloud_backup_acquisition.reconcile_backup_staging
            cleanup_entered=asyncio.Event();cleanup_done=asyncio.Event();cleanup_release=threading.Event()
            def slow_cleanup(path):
                assert threading.get_ident()!=main_thread
                hass.loop.call_soon_threadsafe(cleanup_entered.set)
                try:
                    if not cleanup_release.wait(5):raise AssertionError('Cleanup not released')
                    return original_reconcile(path)
                finally:hass.loop.call_soon_threadsafe(cleanup_done.set)
            with patch('cloud_backup_acquisition.reconcile_backup_staging',slow_cleanup):
                startup=asyncio.create_task(ha_bridge.async_register_with_staging(hass,controller,stage))
                await asyncio.wait_for(cleanup_entered.wait(),5)
                startup.cancel()
                try:await startup
                except asyncio.CancelledError:pass
                else:raise AssertionError('Startup did not cancel')
                cleanup_release.set()
                await asyncio.wait_for(cleanup_done.wait(),5)
            assert not hass.data.get('websocket_api')
            stale=stage/('.backup-review-'+'a'*32+'.tar');stale.write_bytes(b'synthetic orphan');stale.chmod(0o600)
            stop_bridge = await ha_bridge.async_register_with_staging(hass,controller,stage)
            assert not stale.exists() and sorted(p.name for p in stage.iterdir())==['.backup-review.lock']
            assert not adapter.calls and not consent.is_active(approval)
            print('HA backup startup: unsafe/cancelled setup exposes no commands; orphan cleanup before registration PASS')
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
            assert (await call('inspect'))['success'] is False  # No implicit provider.
            inspection_calls=[]
            def inspect_current():
                inspection_calls.append(True)
                return dict(result='rollout_review_collected',observed_at=now[0],execution_authorized=False,
                    private='PRIVATE',components={r:dict(inventory=dict(installed_version='1.0',store_version='2.0',available=True,auto_update=False),
                        configuration_digest=b['configuration_digest']) for r,b in bindings.items()})
            controller._inspection=inspect_current
            assert (await call('inspect'))['result']['execution_authorized'] is False
            assert (await call('inspect',extra={'expected_profiles':{}}))['success'] is False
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
                assert result['id'] == msg['id'] and result['type'] == 'result'
                assert 'PRIVATE' not in json.dumps(result)
                return result

            for user in (admin, member):
                ws = await connect(user)
                assert (await wire_call(ws,'review'))['success'] == user.is_admin
                before=len(inspection_calls)
                assert (await wire_call(ws,'inspect'))['success'] == user.is_admin
                assert len(inspection_calls)==before+int(user.is_admin)
                assert not (await wire_call(ws,'approve'))['success']
                assert not (await wire_call(ws,'standby'))['success']
                assert not (await wire_call(ws,'backup_review'))['success']
                assert not standby_calls
                await ws.close()
            ws = await connect(owner)
            assert not (await wire_call(ws,'approve',{'actor_id':'forged'}))['success']
            assert not (await wire_call(ws,'backup_review',{'password':'client_supplied_value'}))['success']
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
            assert not (await wire_call(ws,'standby',{'runtime_id':'forged'}))['success']
            assert (await call('standby'))['result']['result']=='standby_requests_recorded'
            assert (await call('standby'))['result']['result']=='standby_requests_recorded'
            assert len(standby_calls)==3 and all(p.event.is_set() for p in parents.values())
            standby_report=(await call('standby_status'))['result']
            assert all(row['phase']=='requested' and row['observed_now'] for row in standby_report['components'])
            assert standby_report['execution_authorized'] is False
            assert [row['operation'] for row in standby_calls]==['standby']*3+['status']*3
            print('HA owner-only standby: exact schema, durable consent, one request per role, read-only status and no resends PASS')
            adapter.lost_receipt=True
            assert (await call('advance'))['result']['result']=='operation_outcome_unknown'
            assert (await call('advance'))['result']['result']=='operation_requires_review'
            assert len([c for c in adapter.calls if c[0]=='submit'])==1
            assert (await call('revoke'))['result']['result']=='consent_revoked'
            assert (await call('advance'))['result']['result']=='maintenance_approval_inactive'
            assert (await call('standby'))['result']['result']=='maintenance_approval_inactive'
            assert len(standby_calls)==6
            assert (await call('standby_status'))['result']['execution_authorized'] is False
            assert len(standby_calls)==9 and all(row['operation']=='status' for row in standby_calls[-3:])
            assert not (await call('approve'))['success']
            # Unload must drain actual executor threads even if its first caller
            # is cancelled. Already-scheduled handlers must not dispatch afterward.
            entered = asyncio.Event()
            original_status = controller.status
            def slow_status(*, actor_id):
                hass.loop.call_soon_threadsafe(entered.set)
                if not release_worker.wait(10):
                    raise AssertionError('Fixture failed to release worker')
                return original_status(actor_id=actor_id)
            controller.status = slow_status
            in_flight = asyncio.create_task(call('status'))
            await asyncio.wait_for(entered.wait(),5)
            late_handler = handlers[ha_bridge.DOMAIN+'/status'][0]
            # A foreign replacement must not be removed by this registration.
            replacement = (object(),False)
            handlers[ha_bridge.DOMAIN+'/review'] = replacement
            drain = asyncio.create_task(stop_bridge())
            await asyncio.sleep(0)
            assert not drain.done()
            assert handlers == {ha_bridge.DOMAIN+'/review':replacement}
            late = Connection()
            late_handler(hass,late,dict(id=1,type=ha_bridge.DOMAIN+'/status'))
            await asyncio.wait_for(late.ready.wait(),5)
            assert late.messages[0]['success'] is False
            drain.cancel()
            try: await drain
            except asyncio.CancelledError: pass
            else: raise AssertionError('Expected cancelled drain waiter')
            assert not in_flight.done()
            drain = asyncio.create_task(stop_bridge())
            await asyncio.sleep(0)
            assert not drain.done()
            release_worker.set()
            assert (await asyncio.wait_for(in_flight,5))['success']
            await asyncio.wait_for(drain,5)
            await stop_bridge()
            del handlers[ha_bridge.DOMAIN+'/review']
            assert not (await call('status'))['success']
            await ws.close()
            from ha_operator_check import check_operator
            await check_operator(hass,snapshot,bindings)
            print('Pinned HA Core bridge unload: pending worker drain, cancelled waiter, late-handler denial and foreign-registration preservation PASS')
            print('Pinned HA Core authenticated WebSocket bridge: real schema/admin/owner gates, executor thread, durable consent, unknown retry and revocation PASS')
        finally:
            release_worker.set()
            if stop_bridge is not None:
                await stop_bridge()
            if client is not None:
                await client.close()
            journal.close()
            await hass.async_stop(force=True)


asyncio.run(main())
