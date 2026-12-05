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
from cloud_rollout_admin import RolloutAdminController
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal
from supervisor_rollout_adapter import SupervisorRolloutAdapter
import ha_bridge


class OperatorState:
    def __init__(self, journal, controller):
        self.journal, self.controller = journal, controller

    def close(self):
        self.journal.close()


def initialize_operator(*, journal_directory, staging_directory, snapshot, bindings,
                        platform, approval, request, observe, preflight, clock=time.time):
    """Blocking trusted initializer: no provider calls, consent or execution."""
    journal = None
    try:
        if type(approval) is not MaintenanceApproval or not all(callable(v) for v in (request, observe, preflight, clock)):
            raise ValueError()
        reconcile_backup_staging(staging_directory)
        journal = RolloutJournal(journal_directory, copy.deepcopy(snapshot), copy.deepcopy(bindings), platform)
        if approval.plan_fingerprint != journal.fingerprint:
            raise ValueError()
        consent = RolloutConsent(journal, clock=clock)
        adapter = SupervisorRolloutAdapter(journal, request, observe, preflight)
        controller = RolloutAdminController(journal, approval, adapter, consent, clock=clock)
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


async def async_start_operator(hass, **bindings):
    """Acquire storage in the executor, register only after successful completion.

    Cancelling startup never registers commands. If initialization is still
    running, its completed state is closed by an executor cleanup callback.
    The caller must retain/await the returned runtime's stop hook on unload.
    """
    # Snapshot mutable configuration before scheduling; providers stay server-owned.
    frozen = dict(bindings)
    for key in ('snapshot', 'bindings'):
        if key in frozen:
            frozen[key] = copy.deepcopy(frozen[key])
    future = hass.async_add_executor_job(partial(initialize_operator, **frozen))
    try:
        state = await asyncio.shield(future)
    except asyncio.CancelledError:
        def abandoned(done):
            if done.cancelled():
                return
            try:
                orphan = done.result()
            except Exception:
                return
            cleanup = hass.async_add_executor_job(orphan.close)
            cleanup.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        future.add_done_callback(abandoned)
        raise
    try:
        stop_bridge = ha_bridge.register(hass, state.controller)
    except BaseException:
        cleanup = hass.async_add_executor_job(state.close)
        cleanup.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        await asyncio.shield(cleanup)
        raise
    return OperatorRuntime(hass, state, stop_bridge)
