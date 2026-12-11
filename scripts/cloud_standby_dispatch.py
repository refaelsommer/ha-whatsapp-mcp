"""Durable standby intent on the existing private rollout journal.

No identity discovery, transport construction, HA action or approval creation.
Trusted operator code binds a freshly verified parent and authenticated I/O.
Retained phases are historical evidence, never a current maintenance barrier.
"""
import json
import secrets
import time

from cloud_account_observation import ROLES, _hex, _time
from cloud_consent_policy import PARENT_REPLY_TIMEOUT_SECONDS
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import canonical, identifier


class StandbyDispatchError(ValueError):
    pass


class StandbyDispatch:
    def __init__(self, journal, approval, consent, account, profile_digest, runtime_id, request,
                 *, monotonic=time.monotonic):
        if (type(approval) is not MaintenanceApproval or type(consent) is not RolloutConsent
                or consent.journal is not journal or approval.plan_fingerprint != journal.fingerprint
                or account not in ROLES or not _hex(profile_digest, 64)
                or not _hex(runtime_id, 64) or not callable(request) or not callable(monotonic)):
            raise StandbyDispatchError('Invalid standby dispatch binding')
        self.journal, self.approval, self.consent = journal, approval, consent
        self.account, self.profile, self.runtime = account, profile_digest, runtime_id
        self._request = request
        self._monotonic = monotonic
        with journal.lock, journal.db:
            journal.db.execute('''CREATE TABLE IF NOT EXISTS standby_intents (
                request_id TEXT PRIMARY KEY, account TEXT NOT NULL,
                runtime_id TEXT NOT NULL, document TEXT NOT NULL, phase TEXT NOT NULL,
                UNIQUE(account,runtime_id))''')
            # No submission survives process loss as an eligible fresh request.
            journal.db.execute("UPDATE standby_intents SET phase='unknown' WHERE phase='claimed'")

    def _row(self):
        row = self.journal.db.execute('SELECT * FROM standby_intents WHERE account=? AND runtime_id=?',
                                      (self.account, self.runtime)).fetchone()
        if row is not None:
            value = json.loads(row['document'])
            if (type(value) is not dict or set(value) != {'account','profile_digest','runtime_id',
                    'request_id','approval_id','plan_fingerprint'}
                    or value['request_id'] != row['request_id'] or not identifier(value['request_id'])
                    or not identifier(value['approval_id'])
                    or row['phase'] not in ('claimed','unknown','requested','held','failed')
                    or value['account'] != self.account or value['profile_digest'] != self.profile
                    or value['runtime_id'] != self.runtime
                    or value['plan_fingerprint'] != self.journal.fingerprint):
                raise StandbyDispatchError('Stored standby binding mismatch')
        return row

    def _report(self, result, *, observed_now=False):
        row = self._row()
        return dict(result=result, account=self.account,
                    phase=row['phase'] if row else None, observed_now=observed_now,
                    live_barrier_verified=False, execution_authorized=False)

    def _exchange(self, row, operation):
        value = json.loads(row['document'])
        nonce = secrets.token_hex(16)
        body = dict(value, operation=operation, nonce=nonce)
        tick = _time(self._monotonic)
        response = self._request(body)
        elapsed = _time(self._monotonic) - tick
        fields = {'protocol','account','profile_digest','runtime_id','nonce','request_id',
                  'phase','live_barrier_verified','execution_authorized'}
        if (not 0 <= elapsed <= PARENT_REPLY_TIMEOUT_SECONDS or type(response) is not dict or set(response) != fields
                or type(response['protocol']) is not int or response['protocol'] != 1
                or response['account'] != self.account or response['profile_digest'] != self.profile
                or response['runtime_id'] != self.runtime or response['nonce'] != nonce
                or response['request_id'] != row['request_id']
                or response['phase'] not in ('requested','held','failed')
                or response['live_barrier_verified'] is not False
                or response['execution_authorized'] is not False):
            raise StandbyDispatchError('Standby response mismatch')
        old, new = row['phase'], response['phase']
        if (old == 'held' and new == 'requested') or (old == 'failed' and new != 'failed'):
            raise StandbyDispatchError('Standby response regressed')
        with self.journal.db:
            self.journal.db.execute('UPDATE standby_intents SET phase=? WHERE request_id=?',
                                    (new, row['request_id']))

    def dispatch(self):
        """Commit one intent before one possible write; never retry an intent.

        A new parent binding is a separate, explicitly reviewed operation, not a
        retry. It is blocked while this role has any unresolved earlier intent.
        """
        try:
            with self.journal.lock:
                row = self._row()
                if row is not None:
                    return self._report('standby_intent_exists')
                if not self.consent.is_active(self.approval):
                    return self._report('maintenance_approval_inactive')
                if self.journal.db.execute(
                        "SELECT 1 FROM standby_intents WHERE account=? AND phase!='held' LIMIT 1",
                        (self.account,)).fetchone():
                    return self._report('earlier_standby_requires_review')
                request_id = 'standby_' + secrets.token_hex(16)
                value = dict(account=self.account, profile_digest=self.profile, runtime_id=self.runtime,
                             request_id=request_id, approval_id=self.approval.approval_id,
                             plan_fingerprint=self.journal.fingerprint)
                with self.journal.db:
                    self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
                        (request_id, self.account, self.runtime, canonical(value), 'claimed'))
                # The transaction above commits before callback I/O. Expiry or
                # revocation during commit prevents the send; the claim stays
                # review-required and cannot silently become dispatchable again.
                try:
                    if not self.consent.is_active(self.approval):
                        raise StandbyDispatchError('Consent no longer active')
                    self._exchange(self._row(), 'standby')
                except Exception:
                    with self.journal.db:
                        self.journal.db.execute("UPDATE standby_intents SET phase='unknown' WHERE request_id=?",
                                                (request_id,))
                    return self._report('standby_outcome_unknown')
                return self._report('standby_response_recorded', observed_now=True)
        except Exception:
            raise StandbyDispatchError('Standby dispatch unavailable; inspect the existing intent') from None

    def reconcile(self):
        """Read the exact stored request, including after consent expiry.

        A failed observation leaves prior evidence historical. It never changes
        the runtime binding, makes a new request or claims a current held barrier.
        """
        try:
            with self.journal.lock:
                row = self._row()
                if row is None:
                    return self._report('standby_intent_missing')
                try:
                    self._exchange(row, 'status')
                except Exception:
                    return self._report('standby_status_unavailable')
                return self._report('standby_status_recorded', observed_now=True)
        except Exception:
            raise StandbyDispatchError('Standby reconciliation unavailable') from None

    def observe_approved_hold(self):
        """Read fresh parent hold evidence for this exact active approval.

        Unlike historical reconciliation this fails on expiry, revoked consent,
        another approval's intent or an unavailable/non-held parent. It never
        dispatches standby, changes the boot binding, or certifies recovery/image
        provenance. The private result is input for trusted rollout preflight,
        not public authorization or a replacement for complete maintenance proof.
        """
        try:
            with self.journal.lock:
                if not self.consent.is_active(self.approval): raise ValueError()
                row = self._row()
                if row is None: raise ValueError()
                document = json.loads(row['document'])
                if document['approval_id'] != self.approval.approval_id: raise ValueError()
                self._exchange(row, 'status')
                # A revoked/expired approval cannot acquire fresh usable evidence
                # merely because the parent remains physically held.
                if not self.consent.is_active(self.approval): raise ValueError()
                current = self._row()
                if current['phase'] != 'held': raise ValueError()
                return dict(account=self.account, profile_digest=self.profile,
                    runtime_id=self.runtime, request_id=current['request_id'],
                    approval_id=self.approval.approval_id,
                    plan_fingerprint=self.journal.fingerprint, phase='held',
                    observed_now=True, live_barrier_verified=False,
                    execution_authorized=False)
        except Exception:
            raise StandbyDispatchError('Current approved parent hold unavailable') from None
