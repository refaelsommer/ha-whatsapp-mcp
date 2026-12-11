"""Independent read-only check for a committed resume claim and exact consent.

No application lock, table creation, transport or authorization inference. This
reader remains in the trusted operator process; never share its journal mount
with an account container. Both operations use the same read-only journal checks.
"""
from dataclasses import asdict
import math
import time

from cloud_consent_journal import ConsentJournal, MAX_DATABASE_BYTES, MAX_READ_SECONDS, plan_matches, steps_match

from cloud_parent_resume import FIELDS
from cloud_resume_consent import ResumeApproval
from cloud_rollout_journal import canonical,identifier


class ResumeConsentReader:
    MAX_DATABASE = MAX_DATABASE_BYTES
    MAX_SECONDS = MAX_READ_SECONDS

    def __init__(self,directory,approval,*,clock=time.time,monotonic=time.monotonic):
        try:
            if type(approval) is not ResumeApproval:
                raise ValueError()
            self._approval = approval
            self._journal = ConsentJournal(directory, clock, monotonic)
            self._document = canonical(asdict(approval))
        except Exception:raise ValueError('Invalid private resume consent binding') from None

    def __call__(self,request):
        try:
            approval=self._approval
            if (type(request) is not dict or set(request)!=FIELDS or not identifier(request['request_id'])
                    or any(request[key]!=getattr(approval,key) for key in FIELDS-{'request_id'})
                    or not approval.enabled):return False
            request_id=request['request_id']
            with self._journal.read(approval.starts, approval.expires) as (db, now):
                row=db.execute('''SELECT b.spec,c.approval,c.actor_id,c.recorded_at,c.revoked_at,c.revoked_by,
                    i.approval AS intent_approval,i.phase FROM binding b,resume_consents c,resume_intents i
                    WHERE b.id=1 AND c.approval_id=? AND i.account=? AND i.runtime_id=?
                    AND i.maintenance_id=? AND i.request_id=?''',
                    (approval.approval_id,approval.account,approval.runtime_id,approval.maintenance_id,request_id)).fetchone()
                if (row is None or not plan_matches(row['spec'], approval.plan_fingerprint)
                        or row['approval']!=self._document or row['intent_approval']!=self._document
                        or not identifier(row['actor_id']) or type(row['recorded_at']) not in (int,float)
                        or not math.isfinite(row['recorded_at']) or not approval.starts<=row['recorded_at']<=now
                        or row['revoked_at'] is not None or row['revoked_by'] is not None or row['phase']!='claimed'
                        or not steps_match(db, ('verified',))):
                    return False
                return True
        except Exception:return False
