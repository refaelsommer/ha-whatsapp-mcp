"""Bounded internal archive checks; no public tool, payload or send operation."""
from pathlib import Path
from http.client import HTTPException
import time

from media_reconciliation import ArchiveSendVerifier
from media_reconciliation_config import load_archive_config


class ArchiveReconciliationAttempts:
    def __init__(self, directory, account, ledger, clock=time.time):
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
            verifier = ArchiveSendVerifier(self.directory/'archive.sock', config.grant, config.approval,
                                           config.read_starts, config.read_expires, self.clock)
            verifier.reconcile(self.ledger, config.job)
            self.done = True
        except (ValueError, OSError, HTTPException):
            # Missing archive/network errors never justify another send.
            if self.attempts == 0 or self.attempts >= 3:
                self.done = True
