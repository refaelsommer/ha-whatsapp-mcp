"""Server-owned setup actions for a future authenticated HA administrator bridge.

Not an HTTP/MCP API or authentication layer. HA must derive actor identity from
its authenticated connection and enforce administrator access before every call.
The caller binds the plan, window, recovery reference and adapter server-side.
Browser input cannot construct an approval or replace collector evidence.
"""
import math
import re

from cloud_artifact_check import COMPONENTS
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval, RolloutExecutor
from cloud_rollout_journal import identifier
from cloud_standby_dispatch import StandbyDispatch
from cloud_backup_operation import ApprovedBackupOperation


class AdminRolloutError(ValueError):
    pass


class RolloutAdminController:
    def __init__(self, journal, approval, adapter, consent, *, clock, inspection=None, standby=None, standby_check=None, backup_operation=None, replacement_standby=None):
        if (type(approval) is not MaintenanceApproval or type(consent) is not RolloutConsent
                or consent.journal is not journal or approval.plan_fingerprint != journal.fingerprint):
            raise AdminRolloutError('Setup controller unavailable')
        if inspection is not None and not callable(inspection):raise AdminRolloutError('Invalid inspection provider')
        if standby is not None and (type(standby) is not dict or set(standby) != set(COMPONENTS)
                or any(type(value) is not StandbyDispatch or value.journal is not journal
                       or value.approval != approval or value.consent is not consent or value.account != role
                       for role,value in standby.items())):
            raise AdminRolloutError('Invalid standby providers')
        if standby_check is not None and (standby is None or not callable(standby_check)):
            raise AdminRolloutError('Invalid standby readiness provider')
        self._standby_check = standby_check
        if backup_operation is not None and (type(backup_operation) is not ApprovedBackupOperation
                or backup_operation.consent is not consent or backup_operation.approval != approval):
            raise AdminRolloutError('Invalid backup review provider')
        self._backup_operation = backup_operation
        if replacement_standby is not None and (not callable(replacement_standby) or standby is None or backup_operation is None):
            raise AdminRolloutError('Invalid replacement standby provider')
        self._replacement_standby=replacement_standby
        self._replacement_states={role:'new' for role in COMPONENTS}
        self._standby = dict(standby) if standby is not None else None
        self._inspection,self._clock=inspection,clock
        self.journal, self.approval, self.consent = journal, approval, consent
        # Mandatory durable consent here: never fall back to the older internal
        # memory-only executor contract when storage is unavailable.
        self.executor = RolloutExecutor(journal, approval, adapter, clock=clock, consent=consent)

    def _actor(self, actor_id):
        if not identifier(actor_id): raise AdminRolloutError('Setup request unavailable')

    def _request(self, request):
        if (type(request) is not dict or set(request) != {'plan_fingerprint','approval_id'}
                or request['plan_fingerprint'] != self.journal.fingerprint
                or request['approval_id'] != self.approval.approval_id):
            raise AdminRolloutError('Setup request unavailable')

    def _status(self):
        status = self.journal.status()
        # Do not return private recovery references, reconciliation records,
        # actor identities, job receipts, slugs or configuration digests.
        return dict(plan_fingerprint=self.journal.fingerprint,
            approval_id=self.approval.approval_id,
            starts=self.approval.starts, expires=self.approval.expires,
            maintenance_enabled=self.approval.enabled,
            consent_active=self.consent.is_active(self.approval),
            standby_available=self._standby is not None,
            backup_available=self._backup_operation is not None,
            components=[dict(component=row['role'],state=row['state']) for row in status['components']],
            installation_observations_complete=status['installation_observations_complete'],
            cloud_acceptance_verified=False)

    def status(self, *, actor_id):
        self._actor(actor_id)
        try:
            with self.journal.lock: return self._status()
        except Exception:
            raise AdminRolloutError('Setup status unavailable') from None

    def review(self, *, actor_id):
        """Present the bound proposal; never activate consent or collect chats."""
        self._actor(actor_id)
        try:
            with self.journal.lock:
                report = self._status()
                report['changes'] = [dict(component=step['component'],action=step['proposed_action'],
                    installed_version=self.journal.spec['snapshot']['components'][step['component']]['installed_version'],
                    target_version=step['target_version']) for step in self.journal.spec['steps']]
                report['fresh_execution_checks_required'] = True
                report['whatsapp_scope_changed'] = False
                return report
        except Exception:
            raise AdminRolloutError('Setup review unavailable') from None

    def inspect(self, *, actor_id):
        """Fresh server-bound read, never approval, stored verification or rollout."""
        self._actor(actor_id)
        try:
            with self.journal.lock:
                if self._inspection is None:raise ValueError()
                started=self._clock();value=self._inspection();now=self._clock()
                if (any(type(v) not in (int,float) or not math.isfinite(v) for v in (started,now))
                        or started<0 or not 0<=now-started<=30 or type(value) is not dict
                        or value.get('result')!='rollout_review_collected'
                        or type(value.get('observed_at')) is not int
                        or not math.floor(started)<=value['observed_at']<=now
                        or value.get('execution_authorized') is not False
                        or type(value.get('components')) is not dict
                        or set(value['components'])!=set(self.journal.spec['bindings'])):raise ValueError()
                rows=[]
                for role in COMPONENTS:
                    binding=self.journal.spec['bindings'][role]
                    item=value['components'][role];inventory=item['inventory']
                    installed,offered=inventory['installed_version'],inventory['store_version']
                    if (any(type(v) is not str or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+\-]{0,63}',v) is None for v in (installed,offered))
                            or type(inventory['available']) is not bool or type(inventory['auto_update']) is not bool
                            or type(item['configuration_digest']) is not str
                            or re.fullmatch('[a-f0-9]{64}',item['configuration_digest']) is None):raise ValueError()
                    rows.append(dict(component=role,installed_version=installed,store_version=offered,
                        available=inventory['available'],auto_update=inventory['auto_update'],configuration_matches_review=item['configuration_digest']==binding['configuration_digest']))
                return dict(result='installation_inspection',plan_fingerprint=self.journal.fingerprint,observed_at=value['observed_at'],components=rows,
                    execution_authorized=False,cloud_acceptance_verified=False,
                    fresh_execution_checks_required=True)
        except Exception:
            raise AdminRolloutError('Installation inspection unavailable') from None

    def dispatch(self, action, request, *, actor_id):
        """One explicit admin action; no background resume, retries or renewal.

        Actor is a separate server-derived argument, forbidden in request JSON.
        HA's outer command schema must also enforce this exact request shape.
        """
        self._actor(actor_id)
        self._request(request)
        if action not in ('approve','revoke','advance','reconcile','standby','backup_review'):
            raise AdminRolloutError('Setup request unavailable')
        try:
            with self.journal.lock:
                if (action in ('advance','reconcile','standby') and self._backup_operation is not None
                        and self._backup_operation.status()['state']=='running'):
                    return dict(result='backup_review_in_progress',status=self._status())
                if action == 'approve':
                    self.consent.record(self.approval, actor_id=actor_id)
                    result = 'consent_recorded'
                elif action == 'revoke':
                    self.consent.revoke(self.approval.approval_id, actor_id=actor_id)
                    result = 'consent_revoked'
                elif action == 'backup_review':
                    if self._backup_operation is None:raise AdminRolloutError('Backup review unavailable')
                    result = 'backup_review_' + self._backup_operation.start()['state']
                elif action == 'standby':
                    if self._standby is None:raise AdminRolloutError('Standby providers unavailable')
                    if not self.consent.is_active(self.approval):
                        result = 'maintenance_approval_inactive'
                    elif any(row['state'] in ('claimed','waiting','unknown','failed') for row in self.journal.status()['components']):
                        result = 'standby_requires_review'
                    else:
                        result = 'standby_requests_recorded'
                        for role in COMPONENTS:
                            if self._standby_check is not None:self._standby_check()
                            if not self.consent.is_active(self.approval):
                                result = 'maintenance_approval_inactive'
                                break
                            row=next(row for row in self.journal.status()['components'] if row['role']==role)
                            step=next(step for step in self.journal.spec['steps'] if step['component']==role)
                            if (self._replacement_standby is not None and row['state'] in ('verify','verified')
                                    and step['proposed_action']=='update'):
                                state=self._replacement_states[role]
                                if state in ('preparing','failed'):
                                    result='standby_requires_review';break
                                if state=='new':
                                    self._replacement_states[role]='preparing'
                                    try:
                                        sender=self._replacement_standby(role)
                                        if (type(sender) is not StandbyDispatch or sender.journal is not self.journal
                                                or sender.consent is not self.consent or sender.approval!=self.approval
                                                or sender.account!=role or sender.runtime==self._standby[role].runtime):raise ValueError()
                                        self._standby[role]=sender
                                        self._replacement_states[role]='ready'
                                    except Exception:
                                        self._replacement_states[role]='failed'
                                        raise
                            report = self._standby[role].dispatch()
                            if report['phase'] not in ('requested','held'):
                                result = 'standby_requires_review'
                                break
                else:
                    report = self.executor.advance() if action == 'advance' else self.executor.reconcile_current()
                    result = report['result']
                return dict(result=result,status=self._status())
        except Exception:
            raise AdminRolloutError('Setup action unavailable; inspect persisted status before retrying') from None

    def backup_status(self, *, actor_id):
        self._actor(actor_id)
        if self._backup_operation is None:raise AdminRolloutError('Backup review unavailable')
        return dict(self._backup_operation.status(),plan_fingerprint=self.journal.fingerprint,
                    approval_id=self.approval.approval_id)

    def standby_status(self, *, actor_id):
        """Read-only remote reconciliation; retained state is not a barrier grant."""
        self._actor(actor_id)
        try:
            with self.journal.lock:
                if self._standby is None:raise AdminRolloutError('Standby providers unavailable')
                return dict(result='standby_status', plan_fingerprint=self.journal.fingerprint,
                    components=[self._standby[role].reconcile() for role in COMPONENTS],
                    live_barrier_verified=False, execution_authorized=False)
        except Exception:
            raise AdminRolloutError('Standby status unavailable') from None
