"""Uninstalled operator lifecycle with explicit server-owned bindings/providers.

No config-file/token discovery, live collector construction or automatic rollout.
The integration supplies trusted request/observation/preflight providers; their
provenance and permissions cannot come from browser arguments.
"""
import asyncio
import copy
from functools import partial
import time

from cloud_backup_acquisition import reconcile_backup_staging
from cloud_installation_inspection import RemoteInstallationInspection
from cloud_rollout_admin import RolloutAdminController
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal
from supervisor_rollout_adapter import SupervisorRolloutAdapter
from cloud_standby_dispatch import StandbyDispatch
import ha_bridge


class OperatorState:
    def __init__(self, journal, controller):
        self.journal, self.controller = journal, controller

    def close(self):
        self.journal.close()


def initialize_operator(*, journal_directory, staging_directory, snapshot, bindings,
                        platform, approval, request, observe, preflight, clock=time.time, inspection=None,
                        standby_bindings=None):
    """Blocking trusted initializer: no provider calls, consent or execution."""
    journal = None
    try:
        if type(approval) is not MaintenanceApproval or not all(callable(v) for v in (request, observe, preflight, clock)):
            raise ValueError()
        if inspection is not None and type(inspection) is not RemoteInstallationInspection:
            raise ValueError('Bound remote inspection provider required')
        reconcile_backup_staging(staging_directory)
        journal = RolloutJournal(journal_directory, copy.deepcopy(snapshot), copy.deepcopy(bindings), platform)
        if approval.plan_fingerprint != journal.fingerprint:
            raise ValueError()
        consent = RolloutConsent(journal, clock=clock)
        adapter = SupervisorRolloutAdapter(journal, request, observe, preflight)
        standby = None
        if standby_bindings is not None:
            if (type(standby_bindings) is not dict or set(standby_bindings) != set(journal.spec['bindings'])
                    or any(type(value) is not dict or set(value) != {'profile_digest','runtime_id','request'}
                           for value in standby_bindings.values())):raise ValueError('Invalid standby binding')
            standby = {role:StandbyDispatch(journal,approval,consent,role,
                        value['profile_digest'],value['runtime_id'],value['request'])
                       for role,value in standby_bindings.items()}
        controller = RolloutAdminController(journal, approval, adapter, consent, clock=clock,
                                           inspection=inspection,standby=standby)
        return OperatorState(journal, controller)
    except Exception:
        if journal is not None:
            journal.close()
        raise ValueError('Operator initialization unavailable') from None


class OperatorRuntime:
    def __init__(self, hass, state, stop_bridge):
        self._hass, self._state, self._stop_bridge = hass, state, stop_bridge
        self._stopping = None

    async def async_stop(self):
        """Remove admission, drain commands, then close storage; safe to reawait."""
        if self._stopping is None:
            async def stop():
                await self._stop_bridge()
                await self._hass.async_add_executor_job(self._state.close)
            self._stopping = asyncio.create_task(stop())
        await asyncio.shield(self._stopping)


class OperatorManager:
    """Loop-owned barrier for startup, abandoned cleanup and runtime shutdown."""
    def __init__(self, hass):
        self._hass = hass
        self._pending = set()
        self._runtimes = set()
        self._stopping = False
        self._stop_task = None
        self._cleanup_failed = False

    def _track(self, task):
        self._pending.add(task)
        def finished(done):
            self._pending.discard(done)
            if not done.cancelled():
                done.exception()
        task.add_done_callback(finished)
        return task

    async def _close(self, state):
        try:
            await self._hass.async_add_executor_job(state.close)
        except BaseException:
            self._cleanup_failed = True
            raise

    async def async_start(self, **bindings):
        if self._stopping:
            raise ValueError('Operator is stopping')
        frozen = dict(bindings)
        for key in ('snapshot', 'bindings'):
            if key in frozen:
                frozen[key] = copy.deepcopy(frozen[key])
        if frozen.get('standby_bindings') is not None:
            frozen['standby_bindings'] = {role:dict(value) for role,value in frozen['standby_bindings'].items()}
        slot = dict(abandoned=False, runtime=None)
        async def start():
            state = await self._hass.async_add_executor_job(partial(initialize_operator, **frozen))
            if self._stopping or slot['abandoned']:
                await self._close(state)
                return None
            try:
                stop_bridge = ha_bridge.register(self._hass, state.controller)
            except BaseException:
                await self._close(state)
                raise
            runtime = OperatorRuntime(self._hass, state, stop_bridge)
            slot['runtime'] = runtime
            self._runtimes.add(runtime)
            return runtime
        task = self._track(asyncio.create_task(start()))
        try:
            runtime = await asyncio.shield(task)
            if runtime is None:
                raise ValueError('Operator startup stopped')
            return runtime
        except asyncio.CancelledError:
            slot['abandoned'] = True
            # The inner task may already have registered just before the caller's
            # cancellation was delivered. Its runtime still belongs to this owner.
            if slot['runtime'] is not None:
                self._track(asyncio.create_task(slot['runtime'].async_stop()))
            raise

    async def async_stop(self):
        """Reject starts immediately; drain all owned tasks before executor teardown.

        Cancelling a waiter does not cancel this barrier. Reawait to establish
        completion. Do not shut down HA's executor until this returns successfully.
        """
        self._stopping = True
        if self._stop_task is None:
            async def stop():
                results = await asyncio.gather(*(r.async_stop() for r in self._runtimes), return_exceptions=True)
                while self._pending:
                    await asyncio.gather(*tuple(self._pending), return_exceptions=True)
                if self._cleanup_failed or any(isinstance(v, BaseException) for v in results):
                    raise ValueError('Operator cleanup incomplete')
                self._runtimes.clear()
            self._stop_task = asyncio.create_task(stop())
        await asyncio.shield(self._stop_task)


_MANAGER_KEY = 'whatsapp_cloud_setup_operator_manager'


async def async_start_operator(hass, **bindings):
    """Compatibility entry point using one tracked lifecycle owner per HA instance."""
    manager = hass.data.get(_MANAGER_KEY)
    if manager is None:
        manager = hass.data[_MANAGER_KEY] = OperatorManager(hass)
    if type(manager) is not OperatorManager:
        raise ValueError('Operator lifecycle owner unavailable')
    return await manager.async_start(**bindings)


async def async_stop_operators(hass):
    """Integration unload must await this before HA executor teardown."""
    manager = hass.data.get(_MANAGER_KEY)
    if manager is None:
        return
    if type(manager) is not OperatorManager:
        raise ValueError('Operator lifecycle owner unavailable')
    await manager.async_stop()
