"""Single-attempt resume delivery with trusted fresh evidence providers.

No provider discovery, transport creation or HA endpoint. Production must supply
authenticated parent I/O and complete held-state/preservation checks; bare fields
or this class do not establish that those checks happened.
"""
import secrets
import time

from cloud_account_observation import _time
from cloud_consent_policy import PARENT_REPLY_TIMEOUT_SECONDS, PREFLIGHT_WINDOW_SECONDS
from cloud_resume_consent import ResumeApproval,ResumeConsent
from cloud_resume_intent import ResumeIntents


class ResumeDispatch:
    def __init__(self,intents,preflight,request,*,monotonic=time.monotonic):
        if (type(intents) is not ResumeIntents or type(intents.consent) is not ResumeConsent
                or not all(callable(f) for f in (preflight,request,monotonic))):
            raise ValueError('Invalid resume dispatch binding')
        self.intents,self.consent,self.journal=intents,intents.consent,intents.journal
        self._preflight,self._request,self._monotonic=preflight,request,monotonic

    def _check(self,approval):
        if not self.consent.is_active(approval):raise ValueError()
        before=_time(self.consent.clock);tick=_time(self._monotonic)
        report=self._preflight(approval)
        now=_time(self.consent.clock);elapsed=_time(self._monotonic)-tick
        binding={name:getattr(approval,name) for name in
            ('account','plan_fingerprint','profile_digest','runtime_id','maintenance_id','evidence_digest')}
        if (type(report) is not dict or set(report)!=set(binding)|{'observed_at','held_state_verified','preservation_verified'}
                or any(report[key]!=value for key,value in binding.items())
                or report['held_state_verified'] is not True or report['preservation_verified'] is not True
                or type(report['observed_at']) not in (int,float)
                or not before <= report['observed_at'] <= now
                or not 0 <= now - before <= PREFLIGHT_WINDOW_SECONDS or not 0 <= elapsed <= PREFLIGHT_WINDOW_SECONDS
                or not self.consent.is_active(approval)):
            raise ValueError()
        if any(row['state']!='verified' for row in self.journal.status()['components']):raise ValueError()

    def _exchange(self,approval,request_id,operation):
        body={name:getattr(approval,name) for name in
            ('approval_id','account','plan_fingerprint','profile_digest','runtime_id','maintenance_id','evidence_digest')}
        body.update(operation=operation,request_id=request_id,nonce=secrets.token_hex(16))
        # Freeze expected identity before transport receives a mutable copy.
        expected={key:value for key,value in body.items() if key!='operation'}
        tick=_time(self._monotonic)
        if operation=='resume' and not self.consent.is_active(approval):raise ValueError()
        response=self._request(dict(body))
        elapsed=_time(self._monotonic)-tick
        if (not 0 <= elapsed <= PARENT_REPLY_TIMEOUT_SECONDS or type(response) is not dict
                or set(response)!=set(expected)|{'protocol','phase','workers_started','cloud_acceptance_verified'}
                or any(response[key]!=value for key,value in expected.items())
                or type(response['protocol']) is not int or response['protocol']!=1
                or response['phase'] not in ('reserved','failed','unknown')
                or response['workers_started'] is not False or response['cloud_acceptance_verified'] is not False):raise ValueError()
        return response

    def reconcile(self,approval):
        """Query only the existing uncertain request; never claim or resume.

        This historical receipt read can outlive consent. It cannot renew consent,
        prove current worker health, or recover receipts from a different parent
        boot. Missing or invalid replies leave the original uncertainty intact.
        """
        try:
            if type(approval) is not ResumeApproval:raise ValueError()
            with self.journal.lock:
                old=self.intents.status(approval)
                if old['phase']!='unknown':return old
                try:
                    response=self._exchange(approval,old['request_id'],'status')
                    return self.intents.record_outcome(approval,old['request_id'],response['phase'])
                except Exception:return self.intents.status(approval)
        except Exception:
            raise ValueError('Resume reconciliation unavailable; retained intent requires review') from None

    def dispatch(self,approval):
        """No automatic retransmission, including after lost replies or reload."""
        claimed=None
        try:
            if type(approval) is not ResumeApproval:raise ValueError()
            with self.journal.lock:
                old=self.intents.status(approval)
                if old['request_id'] is not None:return old
                self._check(approval)
                claimed=self.intents.claim(approval)
                if not claimed['fresh_claim']:return claimed
                try:
                    self._check(approval)  # Changed evidence after commit cannot send.
                    response=self._exchange(approval,claimed['request_id'],'resume')
                    return self.intents.record_outcome(approval,claimed['request_id'],response['phase'])
                except Exception:
                    return self.intents.record_outcome(approval,claimed['request_id'],'unknown')
        except Exception:
            raise ValueError('Resume delivery unavailable; inspect retained intent before retrying') from None
