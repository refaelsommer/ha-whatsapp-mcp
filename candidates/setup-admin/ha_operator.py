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
from cloud_backup_operation import ApprovedBackupOperation
from cloud_approved_recovery import ApprovedRecoveryCollection
from cloud_operator_recovery_config import load_operator_recovery_configuration
from cloud_setup_recovery import load_setup_recovery
from cloud_remote_preservation import RemotePreservationCollector
from cloud_operator_saved_plan import load_saved_plan
from cloud_operator_inspection_config import open_operator_inspection, load_inspection_configuration, RolloutPhaseInspection, ApprovedMaintenanceExecutorEvidence
from cloud_installation_inspection import RemoteInstallationInspection
from cloud_rollout_admin import RolloutAdminController
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal
from supervisor_rollout_adapter import SupervisorRolloutAdapter
from cloud_standby_dispatch import StandbyDispatch
from cloud_standby_callbacks import StandbyCallbacks
from cloud_standby_bootstrap import bind_standby_parents
from cloud_operator_callback_config import load_operator_callbacks
from cloud_operator_parent_config import load_operator_parents
from cloud_operator_supervisor_config import load_operator_supervisor
import ha_bridge


def _maintenance_not_ready(*args):
    raise ValueError('Approved maintenance evidence not bound')


class OperatorState:
    def __init__(self, journal, controller, callbacks=None, recovery_source=None, backup_operation=None):
        self.journal, self.controller, self.callbacks = journal, controller, callbacks
        self.recovery_source = recovery_source
        self.backup_operation = backup_operation

    def start(self):
        if self.callbacks is not None:self.callbacks.start()

    def close(self):
        if self.backup_operation is not None:self.backup_operation.close()
        if self.callbacks is not None:self.callbacks.close()
        self.journal.close()


def initialize_operator(*, journal_directory, staging_directory, snapshot=None, bindings=None,
                        platform, approval, request=None, observe, preflight, clock=time.time, inspection=None,
                        standby_bindings=None, standby_callbacks=None, standby_callback_directory=None, standby_clients=None, standby_private_directory=None, supervisor_directory=None,
                        recovery_clients=None, recovery_preservation=None, recovery_directory=None, recovery_setup_directory=None,
                        recovery_reviewed=None, recovery_other_tokens=None, recovery_device_jids=None, recovery_digest=None, saved_plan_directory=None, backup_configuration=None,
                        inspection_configuration=None, inspection_directory=None, inspection_digest=None, inspection_target_configuration=None,
                        inspection_target_directory=None, inspection_target_digest=None, maintenance_executor=False):
    """Trusted initializer; optional explicit parent identity reads, never writes."""
    journal = None
    try:
        if type(maintenance_executor) is not bool:raise ValueError('Invalid maintenance executor selection')
        if maintenance_executor:
            if observe is not None or preflight is not None:raise ValueError('Competing executor evidence providers')
            observe=preflight=_maintenance_not_ready
        if saved_plan_directory is not None:
            from pathlib import Path
            if (snapshot is not None or bindings is not None
                    or Path(saved_plan_directory).resolve(strict=True) != Path(journal_directory).resolve(strict=True)):
                raise ValueError('Conflicting saved operator plan bindings')
            saved = load_saved_plan(saved_plan_directory,platform=platform)
            snapshot,bindings = saved['snapshot'],saved['bindings']
        if supervisor_directory is not None:
            if request is not None:raise ValueError('Conflicting Supervisor startup bindings')
            request = load_operator_supervisor(supervisor_directory,bindings)
        if type(approval) is not MaintenanceApproval or not all(callable(v) for v in (request, observe, preflight, clock)):
            raise ValueError()
        if inspection_directory is not None or inspection_digest is not None:
            if (inspection_directory is None or inspection_digest is None
                    or inspection_configuration is not None or inspection is not None):
                raise ValueError('Conflicting or incomplete saved inspection bindings')
            inspection_configuration=load_inspection_configuration(inspection_directory,inspection_digest,
                snapshot=snapshot,bindings=bindings,platform=platform)
        if inspection_target_directory is not None or inspection_target_digest is not None:
            if (inspection_target_directory is None or inspection_target_digest is None
                    or inspection_target_configuration is not None or inspection_configuration is None):
                raise ValueError('Conflicting or incomplete saved target inspection bindings')
            inspection_target_configuration=load_inspection_configuration(
                inspection_target_directory,inspection_target_digest,snapshot=snapshot,bindings=bindings,platform=platform)
        if inspection_configuration is not None:
            if inspection is not None:raise ValueError('Conflicting inspection startup bindings')
            inspection=open_operator_inspection(inspection_configuration,snapshot=snapshot,
                                                bindings=bindings,platform=platform)
        if inspection is not None and type(inspection) is not RemoteInstallationInspection:
            raise ValueError('Bound remote inspection provider required')
        if inspection_target_configuration is not None and inspection_configuration is None:
            raise ValueError('Phase inspection requires both reviewed descriptors')
        if standby_private_directory is not None:
            if any(value is not None for value in (standby_clients,standby_bindings,standby_callbacks,standby_callback_directory)):
                raise ValueError('Conflicting private startup bindings')
            standby_callbacks = load_operator_callbacks(standby_private_directory)
            standby_clients = load_operator_parents(standby_private_directory,standby_callbacks)
        if standby_clients is not None and standby_bindings is not None:
            raise ValueError('Conflicting parent startup bindings')
        if standby_callback_directory is not None:
            if standby_callbacks is not None or (standby_bindings is None and standby_clients is None):
                raise ValueError('Conflicting or missing callback startup bindings')
            standby_callbacks = load_operator_callbacks(standby_callback_directory)
        if maintenance_executor:
            if type(inspection) is not RemoteInstallationInspection:raise ValueError('Maintenance executor requires bound inspection')
            if recovery_preservation is None:
                recovery_preservation=inspection._preservation
            elif recovery_preservation is not inspection._preservation:
                raise ValueError('Competing maintenance preservation providers')
        if recovery_setup_directory is not None:
            if (any(value is not None for value in (recovery_directory,recovery_clients,recovery_reviewed,
                    recovery_digest,recovery_device_jids)) or recovery_other_tokens is None
                    or type(recovery_preservation) is not RemotePreservationCollector):
                raise ValueError('Conflicting or incomplete combined recovery bindings')
            expected_profiles={role:client.profile_digest for role,client in recovery_preservation._clients.items()}
            recovered=load_setup_recovery(recovery_setup_directory,expected_profiles,recovery_other_tokens)
            recovery_clients=recovered['clients'];recovery_device_jids=recovered['device_jids']
        elif recovery_directory is not None:
            if recovery_clients is not None or recovery_reviewed is None or recovery_other_tokens is None:
                raise ValueError('Conflicting or missing recovery configuration bindings')
            recovered=load_operator_recovery_configuration(recovery_directory,recovery_reviewed,
                other_tokens=recovery_other_tokens,expected_digest=recovery_digest)
            recovery_clients=recovered['clients']
            if recovered['device_jids'] is not None:
                if recovery_device_jids is not None:raise ValueError('Conflicting persisted recovery device bindings')
                recovery_device_jids=recovered['device_jids']
        elif recovery_reviewed is not None or recovery_other_tokens is not None or recovery_digest is not None:
            raise ValueError('Recovery configuration requires its private directory')
        if recovery_device_jids is not None:
            from cloud_recovery_inventory import reviewed_device_bindings
            if recovery_clients is None:raise ValueError('Recovery devices require bound sources')
            recovery_device_jids=reviewed_device_bindings(recovery_device_jids)
        if (recovery_clients is None) != (recovery_preservation is None):
            raise ValueError('Recovery requires matched clients and approved observations')
        if standby_clients is not None:
            # Explicit identity reads occur in the HA executor before ownership.
            standby_bindings = bind_standby_parents(standby_clients)
        reconcile_backup_staging(staging_directory)
        journal = RolloutJournal(journal_directory, copy.deepcopy(snapshot), copy.deepcopy(bindings), platform)
        if approval.plan_fingerprint != journal.fingerprint:
            raise ValueError()
        if inspection_target_configuration is not None:
            inspection=RolloutPhaseInspection(inspection_configuration,inspection_target_configuration,journal)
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
        recovery_source = None
        if recovery_clients is not None:
            if standby is None:raise ValueError('Recovery requires approved standby bindings')
            recovery_source = ApprovedRecoveryCollection(recovery_clients, recovery_preservation, standby,
                expected_device_jids=recovery_device_jids)
        callbacks = None if standby_callbacks is None else StandbyCallbacks(
            journal_directory,approval,standby_bindings,standby_callbacks,clock=clock)
        backup_operation = None
        if backup_configuration is not None:
            if (recovery_source is None or type(backup_configuration) is not dict
                    or set(backup_configuration) != {'token','backup_slug','bindings','location',
                        'created_after','created_before','password'}):raise ValueError('Invalid backup configuration')
            backup_operation = ApprovedBackupOperation(recovery_source,consent,approval,
                directory=staging_directory,**copy.deepcopy(backup_configuration))
        replacement_standby=None
        if (backup_operation is not None and type(inspection) is RolloutPhaseInspection
                and callbacks is not None and standby_clients is not None):
            original_clients=dict(standby_clients)
            backup_token=backup_configuration['token']
            def replacement_standby(role):
                return inspection.prepare_replacement_standby(backup_operation,
                    original_clients[role],callbacks,backup_token)
        controller = RolloutAdminController(journal, approval, adapter, consent, clock=clock,
                                           inspection=inspection,standby=standby,standby_check=None if callbacks is None else callbacks.check,
                                           backup_operation=backup_operation,replacement_standby=replacement_standby)
        if maintenance_executor:
            if replacement_standby is None:raise ValueError('Complete approved maintenance providers required')
            evidence=ApprovedMaintenanceExecutorEvidence(inspection,backup_operation,
                backup_configuration['token'],controller._standby)
            adapter.observe_provider=evidence.observe
            adapter.preflight_provider=evidence.preflight
        return OperatorState(journal, controller, callbacks, recovery_source, backup_operation)
    except Exception:
        if journal is not None:
            journal.close()
        raise ValueError('Operator initialization unavailable') from None


class OperatorRuntime:
    def __init__(self, hass, state, stop_bridge, close_state):
        self._hass, self._state, self._stop_bridge = hass, state, stop_bridge
        self._close_state = close_state
        self._stopping = None

    async def async_stop(self):
        """Remove admission, drain commands, then close storage; safe to reawait."""
        if self._stopping is None:
            async def stop():
                await self._stop_bridge()
                await self._close_state(self._state)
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
        self._unclosed_states = set()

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
            self._unclosed_states.discard(state)
        except BaseException:
            self._unclosed_states.add(state)
            self._cleanup_failed = True
            raise

    async def async_start(self, **bindings):
        if self._stopping:
            raise ValueError('Operator is stopping')
        frozen = dict(bindings)
        for key in ('snapshot', 'bindings', 'inspection_configuration', 'inspection_target_configuration', 'recovery_device_jids', 'backup_configuration'):
            if key in frozen:
                frozen[key] = copy.deepcopy(frozen[key])
        if frozen.get('recovery_clients') is not None:
            frozen['recovery_clients'] = dict(frozen['recovery_clients'])
        if frozen.get('recovery_reviewed') is not None:
            frozen['recovery_reviewed'] = copy.deepcopy(frozen['recovery_reviewed'])
        if frozen.get('recovery_other_tokens') is not None:
            frozen['recovery_other_tokens'] = tuple(frozen['recovery_other_tokens'])
        if frozen.get('standby_clients') is not None:
            frozen['standby_clients'] = dict(frozen['standby_clients'])
        if frozen.get('standby_bindings') is not None:
            frozen['standby_bindings'] = {role:dict(value) for role,value in frozen['standby_bindings'].items()}
        if frozen.get('standby_callbacks') is not None:
            frozen['standby_callbacks'] = {role:dict(value) for role,value in frozen['standby_callbacks'].items()}
        slot = dict(abandoned=False, runtime=None)
        async def start():
            state = await self._hass.async_add_executor_job(partial(initialize_operator, **frozen))
            if self._stopping or slot['abandoned']:
                await self._close(state)
                return None
            try:
                await self._hass.async_add_executor_job(state.start)
            except BaseException:
                await self._close(state)
                raise
            if self._stopping or slot['abandoned']:
                await self._close(state)
                return None
            try:
                stop_bridge = ha_bridge.register(self._hass, state.controller)
            except BaseException:
                await self._close(state)
                raise
            runtime = OperatorRuntime(self._hass, state, stop_bridge, self._close)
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
                if self._unclosed_states:
                    await asyncio.gather(*(self._close(state) for state in tuple(self._unclosed_states)), return_exceptions=True)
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
