"""Private durable maintenance consent; authenticated HA boundary remains external.

Only trusted operator code may record actual explicit owner/admin consent. No
HTTP/CLI/MCP endpoint, identity lookup, approval inference or automatic renewal.
"""
from dataclasses import asdict
import math
import time

from cloud_rollout_journal import canonical, identifier, RolloutError


class RolloutConsent:
    def __init__(self, journal, clock=time.time):
        self.journal, self.clock = journal, clock
        with journal.lock, journal.db:
            journal.db.execute('''CREATE TABLE IF NOT EXISTS maintenance_consents (
                approval_id TEXT PRIMARY KEY, approval TEXT NOT NULL,
                actor_id TEXT NOT NULL, recorded_at INTEGER NOT NULL,
                revoked_at INTEGER, revoked_by TEXT)''')

    def _now(self):
        value = self.clock()
        if type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= 253402300799:
            raise RolloutError('Invalid consent clock')
        return value

    def _document(self, approval):
        from cloud_rollout_executor import MaintenanceApproval
        if type(approval) is not MaintenanceApproval or approval.plan_fingerprint != self.journal.fingerprint:
            raise RolloutError('Consent plan mismatch')
        return canonical(asdict(approval))

    def record(self, approval, *, actor_id):
        """Persist exact consent after the caller authenticates the administrator.

        The actor ID is server-derived, never taken from a browser request body.
        An identical retry is harmless; a revoked ID cannot become active again.
        """
        document = self._document(approval)
        if not identifier(actor_id): raise RolloutError('Invalid consent actor')
        with self.journal.lock, self.journal.db:
            now = self._now()
            if not approval.enabled or not approval.starts <= now < approval.expires:
                raise RolloutError('Consent window inactive')
            old = self.journal.db.execute('SELECT * FROM maintenance_consents WHERE approval_id=?',
                                         (approval.approval_id,)).fetchone()
            if old is not None:
                if old['approval'] != document or old['actor_id'] != actor_id or old['revoked_at'] is not None:
                    raise RolloutError('Consent identity already used')
            else:
                self.journal.db.execute('INSERT INTO maintenance_consents VALUES (?,?,?,?,NULL,NULL)',
                    (approval.approval_id, document, actor_id, int(now)))
        return dict(approval_id=approval.approval_id, recorded=True, execution_started=False)

    def revoke(self, approval_id, *, actor_id):
        if not identifier(approval_id) or not identifier(actor_id): raise RolloutError('Invalid consent identity')
        with self.journal.lock, self.journal.db:
            now = self._now()
            row = self.journal.db.execute('SELECT recorded_at FROM maintenance_consents WHERE approval_id=?',
                                         (approval_id,)).fetchone()
            if row is None or now < row['recorded_at']: raise RolloutError('Consent unavailable')
            self.journal.db.execute('UPDATE maintenance_consents SET revoked_at=?,revoked_by=? WHERE approval_id=? AND revoked_at IS NULL',
                                    (int(now), actor_id, approval_id))
        # Does not cancel an already accepted Supervisor operation or reset jobs.
        return dict(approval_id=approval_id, revoked=True)

    def is_active(self, approval):
        try:
            document = self._document(approval)
            with self.journal.lock:
                row = self.journal.db.execute('SELECT * FROM maintenance_consents WHERE approval_id=?',
                                             (approval.approval_id,)).fetchone()
                now = self._now()
                return bool(row is not None and row['approval'] == document and row['revoked_at'] is None
                    and row['recorded_at'] <= now and approval.enabled and approval.starts <= now < approval.expires)
        except Exception:
            return False
