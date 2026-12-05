"""Private durable resume intentions; no transport, evidence checks or execution.

Only a trusted dispatcher may claim after independently checking current held
state. This ledger additionally requires exact active resume consent and all
installation observations verified. A claimed intent is never replayable.
"""
from dataclasses import asdict
import secrets

from cloud_resume_consent import ResumeApproval, ResumeConsent
from cloud_rollout_journal import canonical, identifier, RolloutError


class ResumeIntents:
    def __init__(self,journal,consent):
        if type(consent) is not ResumeConsent or consent.journal is not journal:
            raise RolloutError('Invalid resume intent binding')
        self.journal,self.consent=journal,consent
        with journal.lock,journal.db:
            journal.db.execute('''CREATE TABLE IF NOT EXISTS resume_intents (
                request_id TEXT PRIMARY KEY, account TEXT NOT NULL,
                runtime_id TEXT NOT NULL, maintenance_id TEXT NOT NULL,
                approval TEXT NOT NULL, phase TEXT NOT NULL,
                UNIQUE(account,runtime_id,maintenance_id))''')
            journal.db.execute("UPDATE resume_intents SET phase='unknown' WHERE phase='claimed'")

    def _row(self,approval):
        if type(approval) is not ResumeApproval or approval.plan_fingerprint!=self.journal.fingerprint:
            raise RolloutError('Resume intent plan mismatch')
        row=self.journal.db.execute('SELECT * FROM resume_intents WHERE account=? AND runtime_id=? AND maintenance_id=?',
            (approval.account,approval.runtime_id,approval.maintenance_id)).fetchone()
        if row is not None and (row['approval']!=canonical(asdict(approval)) or not identifier(row['request_id'])
                or row['phase'] not in ('claimed','unknown','reserved','failed')):
            raise RolloutError('Stored resume intent mismatch')
        return row

    def _report(self,row,fresh=False):
        return dict(request_id=None if row is None else row['request_id'],
            phase=None if row is None else row['phase'],fresh_claim=fresh,execution_started=False)

    def status(self,approval):
        """Historical local state only, never a new claim or parent observation."""
        with self.journal.lock:return self._report(self._row(approval))

    def claim(self,approval):
        """Commit before possible delivery; exact retries return fresh_claim=False."""
        with self.journal.lock:
            row=self._row(approval)
            if row is not None:return self._report(row)
            if not self.consent.is_active(approval):raise RolloutError('Resume consent inactive')
            components=self.journal.status()['components']
            if not components or any(row['state']!='verified' for row in components):
                raise RolloutError('Installation observations incomplete')
            if self.journal.db.execute("SELECT 1 FROM resume_intents WHERE account=? AND phase!='reserved' LIMIT 1",
                    (approval.account,)).fetchone():raise RolloutError('Earlier resume requires review')
            request_id='resume_'+secrets.token_hex(16)
            with self.journal.db:
                self.journal.db.execute('INSERT INTO resume_intents VALUES (?,?,?,?,?,?)',
                    (request_id,approval.account,approval.runtime_id,approval.maintenance_id,canonical(asdict(approval)),'claimed'))
            if not self.consent.is_active(approval):
                self.record_outcome(approval,request_id,'unknown')
                raise RolloutError('Resume consent changed during claim')
            return self._report(self._row(approval),fresh=True)

    def record_outcome(self,approval,request_id,phase):
        """Trusted validated receipt only; reserved does not prove worker health."""
        if not identifier(request_id) or phase not in ('unknown','reserved','failed'):
            raise RolloutError('Invalid resume outcome')
        with self.journal.lock,self.journal.db:
            row=self._row(approval)
            if row is None or row['request_id']!=request_id:raise RolloutError('Resume intent missing')
            if row['phase'] not in ('claimed','unknown',phase):raise RolloutError('Resume outcome regression')
            self.journal.db.execute('UPDATE resume_intents SET phase=? WHERE request_id=?',(phase,request_id))
            return self._report(self._row(approval))
