"""Bounded internal archive checks; no public tool, payload or send operation."""
from pathlib import Path
from http.client import HTTPException
import time
import hashlib

from media_reconciliation import ArchiveSendVerifier
from media_reconciliation_config import load_archive_config


class ArchiveReconciliationAttempts:
    def __init__(self, directory, account, ledger, clock=time.time, *, maintenance=None):
        if maintenance is not None and any(not callable(getattr(maintenance,name,None)) for name in ('admit','finish')):
            raise ValueError('Invalid archive maintenance participant')
        self.maintenance = maintenance
        self.config = load_archive_config(directory, account)
        self.directory, self.ledger, self.clock = Path(directory), ledger, clock
        self.attempts, self.next_check, self.done = 0, 0, False

    def tick(self):
        if self.done or self.clock() < self.next_check:
            return
        config = self.config
        now = self.clock()
        if not config.read_starts <= now < config.read_expires:
            self.done = True
            return
        self.next_check = now+5
        try:
            status = self.ledger.bound_status(config.grant.account, config.job, config.grant.fingerprint())
            if status['state'] in ('receiving', 'verified', 'dispatching'):
                return  # No archive read while this process might still send.
            if status['state'] != 'unknown_outcome':
                self.done = True
                return
            self.attempts += 1
            if self.maintenance is not None:
                # Stable per-account/job/read-approval ticket. A lost reply must
                # not cause another read attempt under a replacement identity.
                ticket = hashlib.sha256((config.grant.account+'\0'+config.job+'\0'+config.approval).encode()).hexdigest()
                try:
                    self.maintenance.admit(ticket,'reconciliation')
                except Exception:
                    self.done = True
                    return
                try:
                    self._reconcile(config)
                except Exception:
                    try: self.maintenance.finish(ticket,unknown=True)
                    except Exception: pass
                    self.done = True
                    return
                try: self.maintenance.finish(ticket)
                finally: self.done = True
            else:
                self._reconcile(config)
                self.done = True
        except (ValueError, OSError, HTTPException):
            # Missing archive/network errors never justify another send.
            if self.attempts == 0 or self.attempts >= 3:
                self.done = True


    def _reconcile(self, config):
        verifier = ArchiveSendVerifier(self.directory/'archive.sock', config.grant, config.approval,
                                       config.read_starts, config.read_expires, self.clock)
        verifier.reconcile(self.ledger, config.job)
