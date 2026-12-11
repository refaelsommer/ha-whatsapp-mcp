"""Approved rollout coordinator with an injected adapter; no live HA adapter.

Not exposed as an MCP tool or CLI. Only trusted operator code may construct a
maintenance approval after actual owner consent. Supplied booleans are not proof
of consent, backups or live readiness. Adapter calls must be bounded and must
never retry a submission internally.
"""
from dataclasses import dataclass
import math
import re
import time

from cloud_consent_policy import PREFLIGHT_WINDOW_SECONDS, valid_window
from cloud_rollout_journal import identifier


@dataclass(frozen=True, repr=False)
class MaintenanceApproval:
    approval_id: str
    plan_fingerprint: str
    recovery_reference: str
    starts: int
    expires: int
    enabled: bool = False

    def __post_init__(self):
        if (not identifier(self.approval_id) or not identifier(self.recovery_reference)
                or type(self.plan_fingerprint) is not str
                or re.fullmatch(r'[a-f0-9]{64}', self.plan_fingerprint) is None
                or not valid_window(self.starts, self.expires) or type(self.enabled) is not bool):
            raise ValueError('Invalid maintenance approval')


class RolloutExecutor:
    def __init__(self, journal, approval, adapter, clock=time.time, *, consent=None):
        if type(approval) is not MaintenanceApproval or approval.plan_fingerprint != journal.fingerprint:
            raise ValueError('Maintenance approval does not match rollout')
        if consent is not None:
            from cloud_rollout_consent import RolloutConsent
            if type(consent) is not RolloutConsent or consent.journal is not journal:
                raise ValueError('Consent store does not match rollout')
        self.consent = consent
        self.journal, self.approval, self.adapter, self.clock = journal, approval, adapter, clock

    def _now(self):
        value = self.clock()
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Invalid maintenance clock')
        return value

    def _active(self):
        return (self.approval.enabled and self.approval.starts <= self._now() < self.approval.expires
                and (self.consent is None or self.consent.is_active(self.approval)))

    def _fresh(self, observed_at):
        return type(observed_at) is int and 0 <= self._now() - observed_at <= PREFLIGHT_WINDOW_SECONDS

    def _observe(self, slug):
        result = self.adapter.observe(slug)
        if (type(result) is not dict or set(result) != {'observed_at', 'observation'}
                or not self._fresh(result['observed_at'])):
            raise ValueError('Fresh component observation unavailable')
        return result['observation']

    def _verify_previous(self, role):
        """A persisted verification is historical evidence, not current health."""
        started = self._now()
        for row in self.journal.status()['components']:
            if row['role'] == role: break
            if row['state'] != 'verified': raise ValueError('Earlier component unverified')
            if not self._active(): raise ValueError('Maintenance approval inactive')
            slug = self.journal.spec['bindings'][row['role']]['slug']
            observation = self._observe(slug)
            if not self._active(): raise ValueError('Maintenance approval inactive')
            self.journal.verify(row['role'], observation)
        return started

    def _preflight(self, slug):
        result = self.adapter.preflight(slug, self.approval.recovery_reference)
        fields = {'observed_at', 'recovery_reference', 'recovery_verified', 'jobs_quiescent'}
        valid = (type(result) is dict and set(result) == fields
                and result['recovery_reference'] == self.approval.recovery_reference
                and result['recovery_verified'] is True and result['jobs_quiescent'] is True
                and self._fresh(result['observed_at']))
        return result if valid else None

    def _report(self, result, role=None):
        return dict(result=result, component=role, journal=self.journal.status())

    def advance(self):
        """Perform one rollout step or a final fresh audit; never sleep/retry."""
        # Shared journal lock also serializes multiple executor instances using
        # this owner. Adapter operations must have short transport timeouts.
        with self.journal.lock:
            if not self._active(): return self._report('maintenance_approval_inactive')
            rows = self.journal.status()['components']
            row = next((row for row in rows if row['state'] != 'verified'), None)
            if row is None:
                # Completed rows are historical. Recheck the entire installation
                # under fresh maintenance conditions before reporting completion.
                try:
                    started = self._now()
                    for completed in rows:
                        slug = self.journal.spec['bindings'][completed['role']]['slug']
                        if not self._active(): return self._report('maintenance_approval_inactive')
                        preflight = self._preflight(slug)
                        if preflight is None: return self._report('maintenance_preconditions_unverified', completed['role'])
                        observation = self._observe(slug)
                        if not self._active(): return self._report('maintenance_approval_inactive')
                        if not self._fresh(preflight['observed_at']) or not 0 <= self._now() - started <= PREFLIGHT_WINDOW_SECONDS:
                            return self._report('maintenance_preconditions_unverified', completed['role'])
                        self.journal.verify(completed['role'], observation)
                except Exception:
                    return self._report('component_verification_unavailable')
                return self._report('installation_observations_complete')
            role, state = row['role'], row['state']
            slug = self.journal.spec['bindings'][role]['slug']
            if state in ('unknown', 'claimed', 'failed'):
                return self._report('operation_requires_review', role)
            if state == 'waiting':
                try:
                    result = self.adapter.poll(row['job'])
                    if (type(result) is not dict or set(result) != {'job_id', 'state'}
                            or result['job_id'] != row['job']):
                        raise ValueError()
                    # Recording an already-issued operation's outcome does not
                    # dispatch anything, even if approval expired during polling.
                    self.journal.record_result(role, row['job'], result['state'])
                except Exception:
                    return self._report('operation_status_unavailable', role)
                return self._report('operation_'+result['state'], role)
            action = next(step['proposed_action'] for step in self.journal.spec['steps'] if step['component']==role)
            if state == 'verify' or (state == 'pending' and action == 'verify_existing'):
                try:
                    preflight = self._preflight(slug)
                    if preflight is None: return self._report('maintenance_preconditions_unverified', role)
                    checked = self._verify_previous(role)
                    observation = self._observe(slug)
                    if not 0 <= self._now() - checked <= PREFLIGHT_WINDOW_SECONDS: raise ValueError('Component checks became stale')
                    if not self._active(): return self._report('maintenance_approval_inactive', role)
                    if not self._fresh(preflight['observed_at']): return self._report('maintenance_preconditions_unverified', role)
                    self.journal.verify(role, observation)
                except Exception:
                    return self._report('component_verification_unavailable', role)
                return self._report('component_verified', role)
            if state != 'pending': return self._report('operation_requires_review', role)
            try:
                preflight = self._preflight(slug)
                if preflight is None: return self._report('maintenance_preconditions_unverified', role)
                self._verify_previous(role)
                observation = self._observe(slug)  # Fresh store/baseline check last.
                if not self._active(): return self._report('maintenance_approval_inactive', role)
                if not self._fresh(preflight['observed_at']): return self._report('maintenance_preconditions_unverified', role)
                self.journal.claim(role, observation)
            except Exception:
                return self._report('maintenance_preconditions_unverified', role)
            # The durable claim is committed before this one possible mutation.
            # If approval expires while committing, stop without submitting.
            try:
                if not self._active():
                    self.journal.record_unknown(role)
                    return self._report('maintenance_approval_inactive', role)
                if not self._fresh(preflight['observed_at']):
                    self.journal.record_unknown(role)
                    return self._report('maintenance_preconditions_unverified', role)
                result = self.adapter.submit(slug, action)
                if type(result) is not dict or set(result) != {'job_id'}:
                    raise ValueError()
                self.journal.record_job(role, result['job_id'])
            except Exception:
                # Do not expose backend errors, request bodies or credentials.
                # An unavailable database may propagate instead; the committed
                # claim still prevents a resend after reopening the journal.
                self.journal.record_unknown(role)
                return self._report('operation_outcome_unknown', role)
            return self._report('operation_submitted', role)

    def reconcile_current(self):
        """Explicit operator action; advance() never auto-reconciles unknown jobs.

        Require the approved target to be independently observed, preserved and
        healthy, plus fresh recovery/quiescence evidence. Never infer a receipt
        or reset to pending. A subsequent advance re-verifies before continuing.
        """
        with self.journal.lock:
            if not self._active(): return self._report('maintenance_approval_inactive')
            row = next((row for row in self.journal.status()['components'] if row['state'] != 'verified'), None)
            if row is None or row['state'] != 'unknown':
                return self._report('reconciliation_not_applicable')
            role = row['role']
            slug = self.journal.spec['bindings'][role]['slug']
            try:
                preflight = self._preflight(slug)
                if preflight is None: return self._report('maintenance_preconditions_unverified', role)
                self._verify_previous(role)
                observation = self._observe(slug)
                if not self._active(): return self._report('maintenance_approval_inactive', role)
                if not self._fresh(preflight['observed_at']):
                    return self._report('maintenance_preconditions_unverified', role)
                self.journal.reconcile_observed_target(role, observation,
                    observed_at=int(self._now()), approval_id=self.approval.approval_id,
                    recovery_reference=self.approval.recovery_reference)
            except Exception:
                return self._report('reconciliation_evidence_unavailable', role)
            return self._report('target_observation_reconciled', role)
