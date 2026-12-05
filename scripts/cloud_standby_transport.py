"""Explicit private standby HTTPS; no discovery, provisioning or auto retries.

Transport reuses bounded TLS framing from observation, with a different fixed
path and protocol. A separately supplied control token is required by the parent.
"""
import ipaddress
import json
import secrets
import threading
import time
from urllib.parse import urlsplit

from cloud_account_observation import ROLES, _decode, _hex, _token
from cloud_observation_transport import ObservationTransport
from cloud_observation_server import ObservationServer
from cloud_standby_request import ParentStandbyRequests, StandbyRequestError, _identifier


def _request(body):
    value = _decode(body)
    common = {'operation', 'nonce', 'account', 'profile_digest'}
    bound = {'runtime_id', 'request_id', 'approval_id', 'plan_fingerprint'}
    if (type(value) is not dict or not _hex(value.get('nonce'), 32)
            or value.get('account') not in ROLES or not _hex(value.get('profile_digest'), 64)):
        raise ValueError()
    if value['operation'] == 'identity':
        if set(value) != common:raise ValueError()
    elif value['operation'] in ('standby', 'status'):
        if (set(value) != common | bound or not _hex(value['runtime_id'], 64)
                or not _identifier(value['request_id']) or not _identifier(value['approval_id'])
                or not _hex(value['plan_fingerprint'], 64)):
            raise ValueError()
    else:raise ValueError()
    return value


class StandbyTransport(ObservationTransport):
    PATH = '/internal/parent-standby'

    def __init__(self, url, ca_pem, *, timeout=4):
        try:
            ip = ipaddress.ip_address(urlsplit(url).hostname)
            if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast:
                raise ValueError()
            super().__init__(url, ca_pem, timeout=timeout)
        except Exception:
            raise StandbyRequestError('Invalid private standby transport binding') from None

    def _validate_request(self, body):
        _request(body)

    def __call__(self, token, body):
        try:return super().__call__(token, body)
        except Exception:
            raise StandbyRequestError('Private standby transport unavailable; reconcile before retry') from None


class StandbyServer(ObservationServer):
    RPC_TYPE = ParentStandbyRequests
    PATH = StandbyTransport.PATH

    def close(self):
        # A failed stop retains ownership for later cleanup, as in observation.
        super().close()
        self._server.rpc.close()


class StandbyClient:
    """Explicit identity read followed by requests pinned to that parent boot.

    Pass request to StandbyDispatch only after identity succeeds. No construction
    performs I/O; identity cannot silently replace a previously bound parent.
    Permission and durable write intent remain the caller/server's responsibility.
    """
    def __init__(self, account, profile_digest, control_token, transport):
        if (account not in ROLES or not _hex(profile_digest, 64)
                or not _token(control_token) or not callable(transport)):
            raise StandbyRequestError('Invalid standby client binding')
        self.account, self.profile = account, profile_digest
        self._token, self._transport = control_token, transport
        self._runtime = None
        self._lock = threading.Lock()

    def _exchange(self, value):
        raw = json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
        _request(raw)
        started = time.monotonic()
        reply = _decode(self._transport(self._token, raw))
        if not 0 <= time.monotonic() - started <= 5:raise ValueError()
        fields = {'protocol','account','profile_digest','runtime_id','nonce',
                  'live_barrier_verified','execution_authorized'}
        if value['operation'] != 'identity':fields |= {'request_id','phase'}
        if (type(reply) is not dict or set(reply) != fields or type(reply['protocol']) is not int
                or reply['protocol'] != 1 or reply['account'] != self.account
                or reply['profile_digest'] != self.profile or reply['nonce'] != value['nonce']
                or not _hex(reply['runtime_id'], 64) or reply['live_barrier_verified'] is not False
                or reply['execution_authorized'] is not False
                or (self._runtime is not None and reply['runtime_id'] != self._runtime)):
            raise ValueError()
        if value['operation'] != 'identity' and (reply['request_id'] != value['request_id']
                or reply['runtime_id'] != value['runtime_id'] or reply['phase'] not in ('requested','held','failed')):
            raise ValueError()
        return reply

    def identity(self):
        try:
            with self._lock:
                reply = self._exchange(dict(operation='identity', nonce=secrets.token_hex(16),
                    account=self.account, profile_digest=self.profile))
                self._runtime = reply['runtime_id']
                return reply
        except Exception:
            raise StandbyRequestError('Standby identity unavailable or changed') from None

    def request(self, value):
        try:
            with self._lock:
                if (type(value) is not dict or self._runtime is None
                        or value.get('operation') not in ('standby','status')
                        or value.get('account') != self.account or value.get('profile_digest') != self.profile
                        or value.get('runtime_id') != self._runtime):
                    raise ValueError()
                return self._exchange(dict(value))
        except Exception:
            raise StandbyRequestError('Standby request unavailable; reconcile the existing intent') from None

    def inspect_replacement(self, *, previous_runtime, target_profile):
        """Return a separately pinned client after explicit replacement review.

        Reuses the exact endpoint, trust and credential; never changes this
        client's boot binding. Identity reads alone do not approve standby,
        prove image provenance or establish maintenance custody.
        """
        try:
            with self._lock:
                if (not _hex(previous_runtime,64) or self._runtime!=previous_runtime
                        or not _hex(target_profile,64)):raise ValueError()
                replacement=StandbyClient(self.account,target_profile,self._token,self._transport)
                first=replacement.identity()
                if first['runtime_id']==previous_runtime:raise ValueError()
                # The second read uses the new client's own immutable boot pin.
                replacement.identity()
                return replacement
        except Exception:
            raise StandbyRequestError('Replacement parent identity unavailable or changed') from None
