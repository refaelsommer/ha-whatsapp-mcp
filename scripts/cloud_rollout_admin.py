"""Server-owned setup actions for a future authenticated HA administrator bridge.

Not an HTTP/MCP API or authentication layer. HA must derive actor identity from
its authenticated connection and enforce administrator access before every call.
The caller binds the plan, window, recovery reference and adapter server-side.
Browser input cannot construct an approval or replace collector evidence.
"""
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval, RolloutExecutor
from cloud_rollout_journal import identifier


class AdminRolloutError(ValueError):
    pass


class RolloutAdminController:
    def __init__(self, journal, approval, adapter, consent, *, clock):
        if (type(approval) is not MaintenanceApproval or type(consent) is not RolloutConsent
                or consent.journal is not journal or approval.plan_fingerprint != journal.fingerprint):
            raise AdminRolloutError('Setup controller unavailable')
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
            consent_active=self.consent.is_active(self.approval),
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

    def dispatch(self, action, request, *, actor_id):
        """One explicit admin action; no background resume, retries or renewal.

        Actor is a separate server-derived argument, forbidden in request JSON.
        HA's outer command schema must also enforce this exact request shape.
        """
        self._actor(actor_id)
        self._request(request)
        if action not in ('approve','revoke','advance','reconcile'):
            raise AdminRolloutError('Setup request unavailable')
        try:
            with self.journal.lock:
                if action == 'approve':
                    self.consent.record(self.approval, actor_id=actor_id)
                    result = 'consent_recorded'
                elif action == 'revoke':
                    self.consent.revoke(self.approval.approval_id, actor_id=actor_id)
                    result = 'consent_revoked'
                else:
                    report = self.executor.advance() if action == 'advance' else self.executor.reconcile_current()
                    result = report['result']
                return dict(result=result,status=self._status())
        except Exception:
            raise AdminRolloutError('Setup action unavailable; inspect persisted status before retrying') from None
