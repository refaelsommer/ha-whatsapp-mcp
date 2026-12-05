"""Private recovery-job protocol. No listener activation or WhatsApp access.

Startup must supply a dedicated token and all other service tokens for collision
checks. Calls bind one fixed source account/profile; callers cannot choose paths.
"""
import hmac
import json

from cloud_account_observation import ROLES, _decode, _hex, _token
from cloud_recovery_jobs import RecoveryJobs


class RecoveryRPCError(ValueError):
    pass


def recovery_request(raw):
    value = _decode(raw)
    common = {'operation', 'nonce', 'account', 'profile_digest'}
    if (type(value) is not dict or not _hex(value.get('nonce'), 32)
            or value.get('account') not in ROLES
            or not _hex(value.get('profile_digest'), 64)):
        raise ValueError()
    operation = value.get('operation')
    if operation == 'begin':
        if (set(value) != common | {'request_key', 'maintenance_cycle_digest'}
                or not _hex(value['request_key'], 32)
                or not _hex(value['maintenance_cycle_digest'], 64)):
            raise ValueError()
    elif operation in ('status', 'result', 'release'):
        if set(value) != common | {'job_id'} or not _hex(value['job_id'], 32):
            raise ValueError()
    else:
        raise ValueError()
    return value


class RecoveryRPC:
    def __init__(self, owner, token, *, other_tokens):
        if (type(owner) is not RecoveryJobs or not _token(token)
                or type(other_tokens) not in (tuple, list)
                or any(not _token(item) for item in other_tokens)):
            raise RecoveryRPCError('Invalid private recovery binding')
        forbidden = tuple(other_tokens) + (owner._source._token,)
        if any(hmac.compare_digest(token, item) for item in forbidden):
            raise RecoveryRPCError('Recovery requires a separate credential')
        self._owner, self._token = owner, token
        self._account = owner._source._account
        self._profile = owner._source._catalog['profile_digest']

    def call(self, token, raw):
        try:
            if not _token(token) or not hmac.compare_digest(token, self._token):
                raise ValueError()
            request = recovery_request(raw)
            if request['account'] != self._account or request['profile_digest'] != self._profile:
                raise ValueError()
            operation = request['operation']
            if operation == 'begin':
                data = self._owner.begin(request['request_key'], request['maintenance_cycle_digest'])
            elif operation == 'status':
                data = self._owner.status(request['job_id'])
            elif operation == 'release':
                data = self._owner.release(request['job_id'])
            else:
                data = dict(job_id=request['job_id'], state='ready', manifest=self._owner.result(request['job_id']))
            response = dict(protocol=1, account=self._account, profile_digest=self._profile,
                            nonce=request['nonce'], operation=operation, data=data,
                            recovery_verified=False, execution_authorized=False)
            raw_response = json.dumps(response, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
            # Use the same bound as private transport; never truncate a manifest.
            _decode(raw_response)
            return raw_response
        except Exception:
            raise RecoveryRPCError('Private recovery request unavailable or denied') from None

    def close(self):
        self._owner.close()
