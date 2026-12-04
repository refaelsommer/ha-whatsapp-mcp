"""Private exact-attempt archive reconciliation; no public MCP/RPC registration.

The original declaration must come from protected operator configuration. A fresh
read approval is separate from the expired send grant. Callers never supply
archive evidence; only the account-local verifier can return it.
"""
import time
from types import SimpleNamespace

from media_ledger import TransferError, identifier
from media_provider import LocalWhatsAppProvider


class ArchiveSendVerifier(LocalWhatsAppProvider):
    def __init__(self, path, grant, approval, starts, expires, clock=time.time):
        identifier(approval)
        if (type(starts) is not int or type(expires) is not int
                or not 0 < expires - starts <= 3600):
            raise TransferError('Invalid archive read scope')
        self.grant, self.approval = grant, approval
        self.scope = SimpleNamespace(starts=starts, expires=expires)
        super().__init__(path, clock)

    def verify(self):
        connection = self._connection(self.scope, 5)
        try:
            connection.request('POST', '/archive-send', body=b'', headers={
                'X-Archive-Approval': self.approval,
                'X-Media-Grant': self.grant.fingerprint(),
            })
            evidence = self._result(connection)
            if not self.scope.starts <= self.clock() < self.scope.expires:
                raise TransferError('Archive read scope expired')
            if (evidence.get('account') != self.grant.account or evidence.get('approval') != self.approval
                    or evidence.get('grant_fingerprint') != self.grant.fingerprint()):
                raise TransferError('Archive evidence scope mismatch')
            return evidence
        finally:
            connection.close()

    def reconcile(self, ledger, job):
        # Verify durable identity before reading anything. Historical unbound
        # attempts cannot use a newly calculated identity as evidence.
        grant = self.grant
        status = ledger.bound_status(grant.account, job, grant.fingerprint())
        if status['state'] == 'succeeded':
            return status
        if status['state'] != 'unknown_outcome' or ledger.dispatch_identity(grant.account, job, grant.fingerprint()) is None:
            raise TransferError('Transfer is not eligible for archive reconciliation')
        evidence = self.verify()
        return ledger.record_archive_send(grant.account, job, grant.fingerprint(), evidence)


def reconcile_configured_archive(directory, account, ledger):
    """Explicit internal operation on the running coordinator's existing ledger.

    This does not open a second ledger or bypass its owner lock. No existing
    daemon, worker or public RPC calls it automatically.
    """
    from pathlib import Path
    from media_reconciliation_config import load_archive_config
    config = load_archive_config(directory, account)
    verifier = ArchiveSendVerifier(Path(directory)/'archive.sock', config.grant,
                                  config.approval, config.read_starts, config.read_expires)
    return verifier.reconcile(ledger, config.job)
