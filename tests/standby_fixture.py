"""Synthetic parent request fixture; no network or live authorization."""
import json
from cloud_standby_request import ParentStandbyRequests


def accepted_standby(role, profile):
    owner = ParentStandbyRequests(role, profile, 'c'*32, 'o'*32, lambda _: True)
    base = dict(nonce='0'*32, account=role, profile_digest=profile)
    def call(operation, **fields):
        return json.loads(owner.call('c'*32, json.dumps(dict(base, operation=operation, **fields)).encode()))
    identity = call('identity')
    request = dict(runtime_id=identity['runtime_id'], request_id='fixture_request',
                   approval_id='fixture_approval', plan_fingerprint='b'*64)
    assert call('standby', **request)['phase'] == 'requested'
    return owner, lambda: call('status', **request)
