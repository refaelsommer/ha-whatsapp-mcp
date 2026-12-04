"""Bounded Supervisor REST response parsing; no network or authorization API."""
import json

from cloud_rollout_journal import identifier


class SupervisorProtocolError(ValueError):
    pass


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError()
        result[key] = value
    return result


def _data(raw):
    try:
        if type(raw) is not bytes or not 0 < len(raw) <= 1024*1024:
            raise ValueError()
        value = json.loads(raw.decode('utf-8'),object_pairs_hook=_unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(value) is not dict or value.get('result') != 'ok' or 'data' not in value:
            raise ValueError()
        return value['data']
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise SupervisorProtocolError('Supervisor response unavailable') from None


def submission_receipt(raw):
    """No job ID means unknown to this workflow, never permission to resubmit."""
    value = _data(raw)
    if type(value) is not dict or set(value) != {'job_id'} or not identifier(value['job_id']):
        raise SupervisorProtocolError('Supervisor operation receipt unavailable')
    return dict(job_id=value['job_id'])


def job_status(raw, expected_job, expected_slug):
    """Translate a bound complete job tree; progress/stage alone prove nothing."""
    if not identifier(expected_job) or not identifier(expected_slug):
        raise SupervisorProtocolError('Invalid Supervisor operation binding')
    root = _data(raw)
    denied = 'Supervisor operation status unavailable'
    if type(root) is not dict or root.get('uuid') != expected_job:
        raise SupervisorProtocolError(denied)
    # A not-yet-started job may not have assigned its app reference. It cannot
    # complete successfully without an exact binding to the intended app.
    if root.get('reference') != expected_slug and not (root.get('reference') is None and root.get('done', 'missing') is None):
        raise SupervisorProtocolError(denied)
    pending, errors, seen = False, False, set()
    queue = [(root, 0)]
    while queue:
        job, depth = queue.pop()
        if (depth > 16 or len(seen) >= 256 or type(job) is not dict
                or not {'uuid', 'done', 'errors', 'child_jobs'}.issubset(job)
                or not identifier(job['uuid']) or job['uuid'] in seen
                or (job['done'] is not None and type(job['done']) is not bool)
                or type(job['errors']) is not list or type(job['child_jobs']) is not list
                or len(job['child_jobs']) > 256 or len(job['errors']) > 256
                or any(type(error) is not dict for error in job['errors'])):
            raise SupervisorProtocolError(denied)
        seen.add(job['uuid'])
        pending = pending or job['done'] is not True
        errors = errors or bool(job['errors'])
        queue.extend((child,depth+1) for child in job['child_jobs'])
    # Keep polling while any child is active, even if another child failed. This
    # avoids treating a still-running update as safely finished or replaceable.
    state = 'running' if pending else ('failed' if errors else 'succeeded')
    return dict(job_id=expected_job,state=state)
