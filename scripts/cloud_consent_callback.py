"""One authenticated consent check against the configured operator callback."""
import hashlib
import json
import secrets

from cloud_account_observation import _decode, _time as clock_value
from cloud_consent_policy import LAST_UTC_SECOND

MAX_REPLY_AGE_SECONDS = 1
MAX_ROUND_TRIP_SECONDS = 1.5
NONCE_BYTES = 16
REPLY_FIELDS = {'protocol', 'nonce', 'request_digest', 'allowed', 'checked_at', 'expires_at'}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


class ConsentCallbackClient:
    def __init__(self, account, profile, token, transport, clock, monotonic, encode_request):
        self._account = account
        self._profile = profile
        self._token = token
        self._transport = transport
        self._clock = clock
        self._monotonic = monotonic
        self._encode_request = encode_request

    def __call__(self, request):
        try:
            encoded = self._encode_request(request)
            if request['account'] != self._account or request['profile_digest'] != self._profile:
                return False
            nonce = secrets.token_hex(NONCE_BYTES)
            started = clock_value(self._monotonic)
            before = clock_value(self._clock)
            packet = canonical(dict(operation='check', nonce=nonce, request=json.loads(encoded))).encode()
            reply = _decode(self._transport(self._token, packet))
            now = clock_value(self._clock)
            if type(reply) is not dict or reply.keys() != REPLY_FIELDS:
                return False
            if (type(reply['protocol']) is not int or reply['protocol'] != 1 or reply['nonce'] != nonce
                    or reply['request_digest'] != hashlib.sha256(encoded.encode()).hexdigest()
                    or type(reply['allowed']) is not bool):
                return False
            expires, checked = reply['expires_at'], reply['checked_at']
            if (type(expires) is not int or not 0 <= expires <= LAST_UTC_SECOND
                    or type(checked) not in (int, float) or not 0 <= now - checked <= MAX_REPLY_AGE_SECONDS
                    or now < before):
                return False
            elapsed = clock_value(self._monotonic) - started
            return 0 <= elapsed <= MAX_ROUND_TRIP_SECONDS and reply['allowed'] and now < expires
        except Exception:
            # An invalid request, unavailable transport or invalid reply grants no consent.
            return False
