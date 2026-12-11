"""Consistent checkpoint, export and restore reads within the caller's transaction."""
import json

from automation_state import digest


def checkpoint(revision, data):
    return dict(checkpoint_revision=revision, checkpoint=json.loads(data), actions=[])


def journal_entry(action, state, evidence):
    return dict(action_key=action, state=state, evidence=json.loads(evidence))


def read_checkpoint(db, key):
    row = db.execute('SELECT revision,checkpoint FROM automation_runtime WHERE key=?', (key,)).fetchone()
    snapshot = checkpoint(*(row or (0, '{}')))
    snapshot['actions'] = [journal_entry(*row) for row in db.execute(
        'SELECT action,state,evidence FROM automation_actions WHERE key=? ORDER BY action', (key,))]

    lanes = {lane: checkpoint(revision, data) for lane, revision, data in db.execute("""
        SELECT l.lane,r.revision,r.checkpoint FROM invocation_lanes l
        JOIN automation_runtime r ON r.key=l.lane WHERE l.responder=? ORDER BY l.lane""", (key,))}
    if lanes:
        # Fetch checkpoint text once per chat, including chats without any actions.
        for lane, action, state, evidence in db.execute("""
            SELECT a.key,a.action,a.state,a.evidence FROM invocation_lanes l
            JOIN automation_runtime r ON r.key=l.lane JOIN automation_actions a ON a.key=r.key
            WHERE l.responder=? ORDER BY l.lane,a.action""", (key,)):
            lanes[lane]['actions'].append(journal_entry(action, state, evidence))
        snapshot['invocation_lanes'] = lanes
    return snapshot


def snapshot_result(db, name, key, args, definition_row):
    snapshot = read_checkpoint(db, key)
    if name == 'checkpoint_get':
        return snapshot
    checksum = digest(json.dumps(snapshot, sort_keys=True, ensure_ascii=False))
    definition = json.loads(definition_row[2])
    result = dict(key=key, definition_revision=definition_row[0],
                  definition_sha256=digest(definition_row[2]), checkpoint_sha256=checksum)
    if name == 'automation_backup':
        return dict(result, definition=definition, **snapshot)
    if result['definition_sha256'] != args['definition_sha256'] or checksum != args['checkpoint_sha256']:
        raise ValueError('Snapshot changed')
    capabilities = args['available_capabilities']
    if not isinstance(capabilities, list) or not all(isinstance(c, str) for c in capabilities):
        raise ValueError('Invalid capabilities')
    missing = [d for d in definition['dependencies'] if d['capability'] not in capabilities]
    journals = [snapshot, *snapshot.get('invocation_lanes', {}).values()]
    return dict(result, restore_enabled=False, owner_setup_required=['scheduler and subscriptions','connector grants'],
                missing_required=[d['capability'] for d in missing if d['required']],
                missing_optional=[d['capability'] for d in missing if not d['required']],
                unresolved_actions=[a['action_key'] for journal in journals for a in journal['actions']
                                    if a['state'] != 'complete'],
                checkpoint_verification=snapshot['checkpoint'].get('verification', 'unknown'))
