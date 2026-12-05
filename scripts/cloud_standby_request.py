"""Parent-local standby requests; no listener, provisioning or automatic consent.

Trusted startup supplies a separate control token and a current authorization
provider. A durable operator intent must precede dispatch. State is scoped to
this parent boot; restarting never restores or replays an accepted request.
"""
import hmac
import json
import re
import secrets
import threading
import time

from cloud_account_observation import ROLES, _decode, _hex, _time, _token


class StandbyRequestError(ValueError):
    pass


def _identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) is not None


class ParentStandbyRequests:
    def __init__(self, account, profile_digest, control_token, observation_token,
                 authorize, *, clock=time.time, monotonic=time.monotonic):
        if (account not in ROLES or not _hex(profile_digest, 64)
                or not _token(control_token) or not _token(observation_token)
                or hmac.compare_digest(control_token, observation_token)
                or not callable(authorize) or not callable(clock) or not callable(monotonic)):
            raise StandbyRequestError('Invalid parent standby binding')
        self._account, self._profile, self._token = account, profile_digest, control_token
        self._authorize, self._clock, self._monotonic = authorize, clock, monotonic
        self._runtime = secrets.token_hex(32)
        self._event = threading.Event()
        self._lock = threading.RLock()
        self._request = None
        self._phase = 'idle'
        self._closed = False

    def verify_binding(self, account, profile_digest):
        """Validate against the owning parent's loaded observation profile."""
        with self._lock:
            if self._closed or account != self._account or profile_digest != self._profile:
                raise StandbyRequestError('Parent standby binding mismatch')

    def parent_binding(self):
        """Local owning-parent identity only; no credential or consent."""
        with self._lock:
            if self._closed:raise StandbyRequestError('Parent standby owner closed')
            return dict(account=self._account,profile_digest=self._profile,runtime_id=self._runtime)

    @property
    def event(self):
        """For the owning parent loop only; clearing it is never a resume action."""
        return self._event

    def mark_held(self):
        """Parent-only callback after clean exits and controller hold acknowledgement.

        Not callable through the RPC. Deployment must wire this to the actual
        lifecycle, not caller-provided evidence or a sampled event/counter.
        """
        with self._lock:
            if self._closed or self._request is None or self._phase not in ('requested', 'held'):
                raise StandbyRequestError('Parent standby transition unavailable')
            self._phase = 'held'

    def mark_failed(self):
        with self._lock:
            if self._request is not None:
                self._phase = 'failed'

    def close(self):
        with self._lock:
            self._closed = True
            self.mark_failed()
            # Do not clear an accepted event or reopen admission on channel loss.

    def call(self, token, raw):
        try:
            if not _token(token) or not hmac.compare_digest(token, self._token):
                raise ValueError()
            value = _decode(raw)
            common = {'operation', 'nonce', 'account', 'profile_digest'}
            bound = {'runtime_id', 'request_id', 'approval_id', 'plan_fingerprint'}
            if (type(value) is not dict or not _hex(value.get('nonce'), 32)
                    or value.get('account') != self._account
                    or value.get('profile_digest') != self._profile):
                raise ValueError()
            operation = value.get('operation')
            if operation == 'identity':
                if set(value) != common:
                    raise ValueError()
            elif operation in ('standby', 'status'):
                if (set(value) != common | bound or value['runtime_id'] != self._runtime
                        or not _identifier(value['request_id']) or not _identifier(value['approval_id'])
                        or not _hex(value['plan_fingerprint'], 64)):
                    raise ValueError()
            else:
                raise ValueError()
            with self._lock:
                if self._closed:
                    raise ValueError()
                before, tick = _time(self._clock), _time(self._monotonic)
                if operation != 'identity':
                    request = {key: value[key] for key in common | bound if key not in ('operation', 'nonce')}
                    if self._request is not None:
                        if request != self._request:
                            raise ValueError()
                        # Identical retries observe the same request, never set
                        # its event again or turn a failed request into a new one.
                    elif operation == 'status':
                        raise ValueError()
                    else:
                        if self._authorize(dict(request)) is not True:
                            raise ValueError()
                        now, elapsed = _time(self._clock), _time(self._monotonic) - tick
                        if (self._closed or self._request is not None
                                or not 0 <= now - before <= 5 or not 0 <= elapsed <= 5):
                            raise ValueError()
                        self._request = request
                        self._phase = 'requested'
                        self._event.set()
                result = dict(protocol=1, account=self._account, profile_digest=self._profile,
                              runtime_id=self._runtime, nonce=value['nonce'],
                              live_barrier_verified=False, execution_authorized=False)
                if operation != 'identity':
                    result.update(request_id=self._request['request_id'], phase=self._phase)
                return json.dumps(result, sort_keys=True, separators=(',', ':')).encode()
        except Exception:
            raise StandbyRequestError('Parent standby request unavailable or denied') from None
