"""Trusted offline recovery only; not an MCP tool or automatic replay policy.

Caller must stop the publisher and independently verify Slack delivery evidence.
Digests record that review, not proof of delivery or permission to reopen admission.
"""
import hashlib
import json
from cloud_maintenance_gate import MaintenanceError, _evidence


def inspect_invocation_recovery(gate,queue,*,limit=20,after=None):
    """Observe one bounded page without resolving, sending or opening anything.

    Use already-owned journals; opening them has separate restart semantics.
    A reported review mode identifies a path, never authority or outcome evidence.
    """
    with gate.lock,queue.lock:
        if gate.account!=queue.account:
            raise MaintenanceError('Invocation recovery account mismatch')
        inventory=gate.unknown_work(limit=limit,after=after)
        items=[]
        for ticket in inventory['items']:
            item=dict(ticket,review_mode=None,queue=None)
            if ticket['kind']=='invocation' and ticket['participant']=='publisher_invocation':
                observation=queue.recovery_observation(ticket['local_work_id'])
                item.update(queue=observation,review_mode=observation['review_mode'])
                item['saved_requests']=queue.saved_recovery_requests(ticket['local_work_id'],limit=5)
            items.append(item)
        return dict(inventory,items=items,active=gate.status()['active'],
            observation_only=True,execution_authorized=False)


def reconcile_invocation(gate,queue,*,work_id,batch_id,outcome,
                         maintenance_snapshot,queue_snapshot,evidence_digest,recorded=False):
    """Commit queue review before clearing its matching maintenance uncertainty.

    Retry with the exact same arguments after interruption. Never clears an
    unattributed ticket, sends a trigger, changes recipients or releases the gate.
    recorded=True requires a retained terminal receipt; it cannot change that
    outcome or current queue state. The default reviews an uncertain delivery.
    """
    for digest in (maintenance_snapshot,queue_snapshot,evidence_digest):_evidence(digest)
    if type(recorded) is not bool or outcome not in ('delivered','not_sent'):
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
        # Preserve existing unknown-review digests and distinguish receipt mode.
        if recorded:record['source']='terminal_receipt'
        binding=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        if ticket['state']=='done' and ticket['evidence']!=binding:
            raise MaintenanceError('Invocation recovery conflicts with recorded review')
        # Keep original inputs before the first outcome commit. The request ID
        # equals the retained review digest, including for interrupted retries.
        request=queue.remember_recovery_request(record)
        if request!=binding:raise MaintenanceError('Invocation recovery request binding changed')
        review=queue.record_terminal_review if recorded else queue.resolve_unknown
        review(batch_id,outcome,evidence_digest=binding,expected_snapshot=queue_snapshot)
        # Separate durable commits deliberately leave maintenance closed if the
        # second fails. Queue's exact review receipt makes recovery idempotent.
        gate.reconcile(work_id,binding)
        return dict(account=gate.account,batch=batch_id,state='reviewed_'+outcome,
            request_id=request,maintenance_reconciled=True,execution_authorized=False)


def resume_invocation_review(gate,queue,request_id):
    """Retry retained exact inputs; current scope/snapshot checks still apply."""
    packet=queue.recovery_request(request_id)
    return reconcile_invocation(gate,queue,work_id=packet['work_id'],batch_id=packet['batch_id'],
        outcome=packet['outcome'],maintenance_snapshot=packet['maintenance_snapshot'],
        queue_snapshot=packet['queue_snapshot'],evidence_digest=packet['evidence'],
        recorded=packet.get('source')=='terminal_receipt')
