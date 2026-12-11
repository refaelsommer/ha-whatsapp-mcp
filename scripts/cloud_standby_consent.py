"""Independent read-only check of committed standby intent and maintenance consent.

Runs in the trusted operator environment, not in a WhatsApp container with a
shared journal mount. No grants, writes, table creation, lock acquisition on the
RolloutJournal object, network endpoint or credential loading. A future bounded
authenticated callback must bind this reader to the correct parent identity.
"""
from dataclasses import asdict
import time

from cloud_consent_journal import ConsentJournal, MAX_DATABASE_BYTES, MAX_READ_SECONDS, plan_matches, steps_match

from cloud_account_observation import ROLES, _hex
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import canonical, identifier


class StandbyConsentError(ValueError):
    pass


class StandbyConsentReader:
    MAX_DATABASE = MAX_DATABASE_BYTES
    MAX_SECONDS = MAX_READ_SECONDS

    def __init__(self, directory, approval, account, profile_digest, runtime_id,
                 *, clock=time.time, monotonic=time.monotonic):
        try:
            if (type(approval) is not MaintenanceApproval or account not in ROLES
                    or not _hex(profile_digest,64) or not _hex(runtime_id,64)):
                raise ValueError()
            self._journal = ConsentJournal(directory, clock, monotonic)
            self._approval=approval
            self._account,self._profile,self._runtime=account,profile_digest,runtime_id
            self._approval_document=canonical(asdict(approval))
        except Exception:
            raise StandbyConsentError('Invalid private standby consent binding') from None

    def allows_replacement(self, expected_runtime, replacement):
        return (type(replacement) is StandbyConsentReader and self._runtime == expected_runtime
                and replacement._runtime != expected_runtime and replacement._account == self._account
                and replacement._approval == self._approval and self._journal.same_binding(replacement._journal))

    def __call__(self, request):
        """Return literal False on any missing, late, changed or uncertain state.

        Only an already committed `claimed` intent can authorize initial parent
        acceptance. Accepted parent retries/status never call this authorizer.
        The result describes a checked transaction, not a reusable permission.
        """
        try:
            approval=self._approval
            expected={'account','profile_digest','runtime_id','request_id','approval_id','plan_fingerprint'}
            if (type(request) is not dict or set(request)!=expected
                    or request['account']!=self._account or request['profile_digest']!=self._profile
                    or request['runtime_id']!=self._runtime or not identifier(request['request_id'])
                    or request['approval_id']!=approval.approval_id
                    or request['plan_fingerprint']!=approval.plan_fingerprint or not approval.enabled):
                return False
            request_id=request['request_id']
            request=canonical(request)
            with self._journal.read(approval.starts, approval.expires) as (db, now):
                row=db.execute('''SELECT b.spec,c.approval,c.actor_id,c.recorded_at,c.revoked_at,c.revoked_by,
                    i.document,i.phase FROM binding b,maintenance_consents c,standby_intents i
                    WHERE b.id=1 AND c.approval_id=? AND i.account=? AND i.runtime_id=? AND i.request_id=?''',
                    (approval.approval_id,self._account,self._runtime,request_id)).fetchone()
                if (row is None or not plan_matches(row['spec'], approval.plan_fingerprint)
                        or row['approval']!=self._approval_document or not identifier(row['actor_id'])
                        or type(row['recorded_at']) is not int or not approval.starts <= row['recorded_at'] <= now
                        or row['revoked_at'] is not None or row['revoked_by'] is not None
                        or row['document']!=request or row['phase']!='claimed'
                        or not steps_match(db, ('pending', 'verify', 'verified'))):
                    return False
                return True
        except Exception:
            return False
