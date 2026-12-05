"""Separate durable resume consent; no endpoint, delivery or execution authority.

Trusted callers must authenticate the administrator and establish current held
state/evidence separately. This record alone never releases a parent or gate.
"""
from dataclasses import asdict, dataclass
import math
import time

from cloud_account_observation import ROLES, _hex
from cloud_rollout_journal import canonical, identifier, RolloutError


@dataclass(frozen=True, repr=False)
class ResumeApproval:
    approval_id: str
    plan_fingerprint: str
    account: str
    profile_digest: str
    runtime_id: str
    maintenance_id: str
    evidence_digest: str
    starts: int
    expires: int
    enabled: bool = False

    def __post_init__(self):
        if (not identifier(self.approval_id) or self.account not in ROLES
                or not identifier(self.maintenance_id)
                or any(not _hex(value,64) for value in (self.plan_fingerprint,self.profile_digest,self.runtime_id,self.evidence_digest))
                or type(self.starts) is not int or type(self.expires) is not int
                or not 0<=self.starts<self.expires<=253402300799
                or self.expires-self.starts>3600 or type(self.enabled) is not bool):
            raise ValueError('Invalid resume approval')


class ResumeConsent:
    def __init__(self,journal,clock=time.time):
        self.journal,self.clock=journal,clock
        with journal.lock,journal.db:
            journal.db.execute('''CREATE TABLE IF NOT EXISTS resume_consents (
                approval_id TEXT PRIMARY KEY, approval TEXT NOT NULL,
                actor_id TEXT NOT NULL, recorded_at REAL NOT NULL,
                revoked_at REAL, revoked_by TEXT)''')

    def _now(self):
        value=self.clock()
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=253402300799:
            raise RolloutError('Invalid resume consent clock')
        return value

    def _document(self,approval):
        if type(approval) is not ResumeApproval or approval.plan_fingerprint!=self.journal.fingerprint:
            raise RolloutError('Resume consent plan mismatch')
        return canonical(asdict(approval))

    def record(self,approval,*,actor_id):
        document=self._document(approval)
        if not identifier(actor_id):raise RolloutError('Invalid resume consent actor')
        with self.journal.lock,self.journal.db:
            now=self._now()
            if not approval.enabled or not approval.starts<=now<approval.expires:
                raise RolloutError('Resume consent window inactive')
            row=self.journal.db.execute('SELECT * FROM resume_consents WHERE approval_id=?',(approval.approval_id,)).fetchone()
            if row is not None:
                if (row['approval']!=document or row['actor_id']!=actor_id or row['revoked_at'] is not None
                        or now<row['recorded_at']):raise RolloutError('Resume consent identity already used')
            else:
                self.journal.db.execute('INSERT INTO resume_consents VALUES (?,?,?,?,NULL,NULL)',
                    (approval.approval_id,document,actor_id,now))
        return dict(approval_id=approval.approval_id,recorded=True,execution_started=False)

    def revoke(self,approval_id,*,actor_id):
        if not identifier(approval_id) or not identifier(actor_id):raise RolloutError('Invalid resume consent identity')
        with self.journal.lock,self.journal.db:
            now=self._now()
            row=self.journal.db.execute('SELECT recorded_at FROM resume_consents WHERE approval_id=?',(approval_id,)).fetchone()
            if row is None or now<row['recorded_at']:raise RolloutError('Resume consent unavailable')
            self.journal.db.execute('UPDATE resume_consents SET revoked_at=?,revoked_by=? WHERE approval_id=? AND revoked_at IS NULL',
                (now,actor_id,approval_id))
        return dict(approval_id=approval_id,revoked=True)

    def is_active(self,approval):
        try:
            document=self._document(approval)
            with self.journal.lock:
                row=self.journal.db.execute('SELECT * FROM resume_consents WHERE approval_id=?',(approval.approval_id,)).fetchone()
                now=self._now()
                return bool(row is not None and row['approval']==document and row['revoked_at'] is None
                    and row['recorded_at']<=now and approval.enabled and approval.starts<=now<approval.expires)
        except Exception:return False
