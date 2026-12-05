"""Actual HA executor/registry lifecycle, synthetic providers, no live access."""
import asyncio
from dataclasses import replace
from pathlib import Path
import tempfile
import threading
from unittest.mock import patch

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
        try:await hass.async_add_executor_job(lambda:ha_operator.initialize_operator(**dict(args,standby_bindings={})))
        except ValueError:pass
        else:raise AssertionError('Incomplete standby providers initialized')
        reopened=RolloutJournal(path,snapshot,bindings,'arm64');reopened.close()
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
        assert sorted(p.name for p in stage.iterdir())==['.backup-review.lock']
        print('HA operator shutdown barrier: cancelled startup cleanup drained, cancelled stop reawaited, late starts denied and racing start closed PASS')
    print('HA operator lifecycle: initialization failure/cancellation releases journal; no automatic consent/provider calls; drain before close and repeat stop PASS')
