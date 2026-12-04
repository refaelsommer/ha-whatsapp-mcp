"""Trusted offline recovery only; not an MCP tool or automatic replay policy.

Caller must stop the publisher and independently verify Slack delivery evidence.
Digests record that review, not proof of delivery or permission to reopen admission.
"""
import hashlib
import json
from cloud_maintenance_gate import MaintenanceError, _evidence


def reconcile_invocation(gate,queue,*,work_id,batch_id,outcome,
                         maintenance_snapshot,queue_snapshot,evidence_digest):
    """Commit queue review before clearing its matching maintenance uncertainty.

    Retry with the exact same arguments after interruption. Never clears an
    unattributed ticket, sends a trigger, changes recipients or releases the gate.
    """
    for digest in (maintenance_snapshot,queue_snapshot,evidence_digest):_evidence(digest)
    if outcome not in ('delivered','not_sent'):
        raise MaintenanceError('Explicit invocation outcome required')
    with gate.lock,queue.lock:
        state=gate.status()
        if state['phase']=='open' or state['active'] or gate.account!=queue.account:
            raise MaintenanceError('Invocation recovery requires a quiescent closed account')
        ticket=gate.review_work(work_id)
        if (ticket['kind']!='invocation' or ticket.get('participant')!='publisher_invocation'
                or ticket.get('local_work_id')!=batch_id or ticket['snapshot']!=maintenance_snapshot):
            raise MaintenanceError('Invocation recovery binding changed')
        record=dict(account=gate.account,work_id=work_id,batch_id=batch_id,outcome=outcome,
            maintenance_snapshot=maintenance_snapshot,queue_snapshot=queue_snapshot,evidence=evidence_digest)
        binding=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        if ticket['state']=='done' and ticket['evidence']!=binding:
            raise MaintenanceError('Invocation recovery conflicts with recorded review')
        queue.resolve_unknown(batch_id,outcome,evidence_digest=binding,expected_snapshot=queue_snapshot)
        # Separate durable commits deliberately leave maintenance closed if the
        # second fails. Queue's exact review receipt makes recovery idempotent.
        gate.reconcile(work_id,binding)
        return dict(account=gate.account,batch=batch_id,state='reviewed_'+outcome,
            maintenance_reconciled=True,execution_authorized=False)
