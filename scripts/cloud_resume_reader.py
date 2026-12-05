"""Independent read-only check for a committed resume claim and exact consent.

No application lock, table creation, transport or authorization inference. This
reader remains in the trusted operator process; never share its journal mount
with an account container. Private file/owner checks reuse the standby reader.
"""
from dataclasses import asdict
import hashlib
import math
import os
from pathlib import Path
import sqlite3
import time

from cloud_account_observation import ROLES
from cloud_parent_resume import FIELDS
from cloud_resume_consent import ResumeApproval
from cloud_rollout_journal import canonical,identifier
from cloud_standby_consent import StandbyConsentReader,_clock


class ResumeConsentReader:
    MAX_DATABASE=StandbyConsentReader.MAX_DATABASE
    MAX_SECONDS=StandbyConsentReader.MAX_SECONDS
    _files=StandbyConsentReader._files
    _owner_active=StandbyConsentReader._owner_active

    def __init__(self,directory,approval,*,clock=time.time,monotonic=time.monotonic):
        try:
            if type(approval) is not ResumeApproval or not callable(clock) or not callable(monotonic):raise ValueError()
            self._directory=Path(directory);self._approval=approval
            self._clock,self._monotonic=clock,monotonic;self._owner=os.geteuid()
            self._identity=self._files();self._document=canonical(asdict(approval))
        except Exception:raise ValueError('Invalid private resume consent binding') from None

    def __call__(self,request):
        db=None
        try:
            approval=self._approval
            if (type(request) is not dict or set(request)!=FIELDS or not identifier(request['request_id'])
                    or any(request[key]!=getattr(approval,key) for key in FIELDS-{'request_id'})
                    or not approval.enabled):return False
            request_id=request['request_id'];started=_clock(self._monotonic);now=_clock(self._clock)
            if not approval.starts<=now<approval.expires or self._files()!=self._identity or not self._owner_active():return False
            db=sqlite3.connect((self._directory/'rollout.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=.05)
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
            db.set_progress_handler(lambda:int(not 0<=_clock(self._monotonic)-started<=self.MAX_SECONDS),100)
            db.execute('BEGIN')
            row=db.execute('''SELECT b.spec,c.approval,c.actor_id,c.recorded_at,c.revoked_at,c.revoked_by,
                i.approval AS intent_approval,i.phase FROM binding b,resume_consents c,resume_intents i
                WHERE b.id=1 AND c.approval_id=? AND i.account=? AND i.runtime_id=?
                AND i.maintenance_id=? AND i.request_id=?''',
                (approval.approval_id,approval.account,approval.runtime_id,approval.maintenance_id,request_id)).fetchone()
            steps=db.execute('SELECT role,state FROM steps').fetchall()
            if (row is None or type(row['spec']) is not str or len(row['spec'])>65536
                    or hashlib.sha256(row['spec'].encode()).hexdigest()!=approval.plan_fingerprint
                    or row['approval']!=self._document or row['intent_approval']!=self._document
                    or not identifier(row['actor_id']) or type(row['recorded_at']) not in (int,float)
                    or not math.isfinite(row['recorded_at']) or not approval.starts<=row['recorded_at']<=now
                    or row['revoked_at'] is not None or row['revoked_by'] is not None or row['phase']!='claimed'
                    or len(steps)!=len(ROLES) or {s['role'] for s in steps}!=set(ROLES)
                    or any(s['state']!='verified' for s in steps)):return False
            end=_clock(self._clock)
            return bool(now<=end<approval.expires and 0<=_clock(self._monotonic)-started<=self.MAX_SECONDS
                and self._files()==self._identity and self._owner_active())
        except Exception:return False
        finally:
            if db is not None:db.close()
