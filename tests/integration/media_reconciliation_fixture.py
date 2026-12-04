"""Synthetic account-local verifier -> audited ledger acceptance; no WhatsApp."""
from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'candidates'))
from media_admission import MediaAdmissionPolicy
from media_ledger import MediaLedger, TransferError
from media_reconciliation import ArchiveSendVerifier, reconcile_configured_archive
from media_reconciliation_worker import ArchiveReconciliationAttempts

config = json.load(sys.stdin)
config['policy']['recipients'] = tuple(config['policy']['recipients'])
policy = MediaAdmissionPolicy(**config['policy'])
with tempfile.TemporaryDirectory() as root:
    ledger = MediaLedger(Path(root)/'ledger', clock=lambda: config['accepted_at'])
    try:
        status, grant = ledger.begin_admitted(policy, config['declaration'])
        job = status['job']
        assert grant.fingerprint() == config['grant_fingerprint']
        ledger.verified(policy.account, job, grant.size, grant.sha256)
        assert ledger.claim(policy.account, job, grant.fingerprint(), bind_dispatch_identity=True)
        ledger.finish(policy.account, job)
        ledger.clock = time.time
        assert grant.expires < time.time()  # Original send approval is expired.
        for approval, starts, expires in [('wrong', config['read_starts'], config['read_expires']),
                                         ('fresh_read', config['read_starts']-3600, config['read_starts'])]:
            verifier = ArchiveSendVerifier(sys.argv[1], grant, approval, starts, expires)
            try: verifier.reconcile(ledger, job)
            except TransferError: pass
            else: raise AssertionError('unauthorized reconciliation accepted')
            assert ledger.status(policy.account, job)['state'] == 'unknown_outcome'
        verifier = ArchiveSendVerifier(sys.argv[1], grant, 'fresh_read', config['read_starts'], config['read_expires'])
        protected = Path(sys.argv[1]).parent/'archive.json'
        protected.write_text(json.dumps(dict(version=1,job=job,approval='fresh_read',grant=asdict(grant),
                                              read_starts=config['read_starts'],read_expires=config['read_expires'])))
        protected.chmod(0o600)
        worker = ArchiveReconciliationAttempts(protected.parent, policy.account, ledger)
        worker.tick()
        assert worker.attempts == 1
        if config['missing']:
            assert not worker.done
            try: reconcile_configured_archive(protected.parent, policy.account, ledger)
            except TransferError: pass
            else: raise AssertionError('missing archive became success')
            assert ledger.status(policy.account, job)['state'] == 'unknown_outcome'
            assert ledger.db.execute('SELECT count(*) FROM archive_reconciliations').fetchone()[0] == 0
        else:
            assert worker.done
            result = reconcile_configured_archive(protected.parent, policy.account, ledger)
            assert result['state'] == 'succeeded'
            assert result['receipt'] == ledger.dispatch_identity(policy.account, job, grant.fingerprint())
            verifier.verify = lambda: (_ for _ in ()).throw(AssertionError('unneeded second read'))
            assert verifier.reconcile(ledger, job) == result
            assert ledger.db.execute('SELECT previous_state FROM archive_reconciliations').fetchone()[0] == 'unknown_outcome'
    finally:
        ledger.close()
