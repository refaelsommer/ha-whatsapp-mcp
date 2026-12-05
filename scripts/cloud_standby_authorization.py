"""Explicit authenticated read callback for an existing standby intent.

No approvals are created, no journal is mounted in the parent container, and no
network service starts at import/construction. Trusted operator startup supplies
an exact consent reader; parent startup supplies an independent callback token.
"""
import hashlib
import hmac
import json
import secrets
import threading
import time

from cloud_account_observation import ROLES, _decode, _hex, _token, _time as _clock
from cloud_standby_request import _identifier as identifier
from cloud_standby_transport import StandbyTransport
from cloud_observation_server import ObservationServer


class StandbyAuthorizationError(ValueError):
    pass


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'))


def _request(value):
    if (type(value) is not dict or set(value)!={'account','profile_digest','runtime_id',
            'request_id','approval_id','plan_fingerprint'} or value['account'] not in ROLES
            or not _hex(value['profile_digest'],64) or not _hex(value['runtime_id'],64)
            or not _hex(value['plan_fingerprint'],64) or not identifier(value['request_id'])
            or not identifier(value['approval_id'])):raise ValueError()
    return canonical(value)


def _packet(raw):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'operation','nonce','request'}
            or value['operation']!='check' or not _hex(value['nonce'],32)):raise ValueError()
    _request(value['request'])
    return value


class StandbyAuthorizationRPC:
    def __init__(self, reader, callback_token, parent_control_token, observation_token,
                 *, clock=time.time, monotonic=time.monotonic):
        # The parent-side client does not import or access the operator journal.
        from cloud_standby_consent import StandbyConsentReader
        if (type(reader) is not StandbyConsentReader or not callable(clock) or not callable(monotonic)
                or any(not _token(t) for t in (callback_token,parent_control_token,observation_token))
                or len({callback_token,parent_control_token,observation_token})!=3):
            raise StandbyAuthorizationError('Invalid standby authorization binding')
        self._reader,self._token=reader,callback_token
        self._clock,self._monotonic=clock,monotonic
        self._closed=threading.Event()
        self._reader_lock=threading.Lock()

    def close(self):self._closed.set()

    def replace_reader(self, expected_runtime, reader):
        """Trusted handoff within one account, journal and existing approval."""
        from cloud_standby_consent import StandbyConsentReader
        with self._reader_lock:
            old=self._reader
            if (self._closed.is_set() or type(reader) is not StandbyConsentReader
                    or expected_runtime!=old._runtime or reader._runtime==old._runtime
                    or reader._account!=old._account or reader._directory!=old._directory
                    or reader._identity!=old._identity or reader._approval!=old._approval
                    or reader._owner!=old._owner):
                raise StandbyAuthorizationError('Callback handoff binding mismatch')
            self._reader=reader

    def call(self,token,raw):
        try:
            if self._closed.is_set() or not _token(token) or not hmac.compare_digest(token,self._token):raise ValueError()
            packet=_packet(raw);request=packet['request']
            with self._reader_lock:reader=self._reader
            if (request['account']!=reader._account or request['profile_digest']!=reader._profile
                    or request['runtime_id']!=reader._runtime or request['approval_id']!=reader._approval.approval_id
                    or request['plan_fingerprint']!=reader._approval.plan_fingerprint):raise ValueError()
            started=_clock(self._monotonic);before=_clock(self._clock)
            allowed=reader(request) is True
            now=_clock(self._clock)
            if self._closed.is_set() or not 0 <= _clock(self._monotonic)-started <= 1 or now<before:raise ValueError()
            allowed=allowed and reader._approval.starts <= now < reader._approval.expires
            with self._reader_lock:
                if self._reader is not reader or self._closed.is_set():raise ValueError()
                return canonical(dict(protocol=1,nonce=packet['nonce'],
                    request_digest=hashlib.sha256(_request(request).encode()).hexdigest(),
                    allowed=allowed,checked_at=now,expires_at=reader._approval.expires)).encode()
        except Exception:
            raise StandbyAuthorizationError('Standby authorization check unavailable or denied') from None


class StandbyAuthorizationTransport(StandbyTransport):
    PATH='/internal/standby-consent'

    def __init__(self,url,ca_pem,*,timeout=1):
        if type(timeout) not in (int,float) or not 0 < timeout <= 1:
            raise StandbyAuthorizationError('Invalid callback timeout')
        super().__init__(url,ca_pem,timeout=timeout)

    def _validate_request(self,body):_packet(body)


class StandbyAuthorizationServer(ObservationServer):
    PATH=StandbyAuthorizationTransport.PATH
    RPC_TYPE=StandbyAuthorizationRPC

    def close(self):
        # Deny an in-flight result before waiting for listener shutdown.
        self._server.rpc.close()
        super().close()


class StandbyAuthorizationClient:
    """Parent's fail-closed authorize callable; one fresh exchange, never cached."""
    def __init__(self,account,profile_digest,callback_token,transport,*,clock=time.time,monotonic=time.monotonic):
        if (account not in ROLES or not _hex(profile_digest,64) or not _token(callback_token)
                or not callable(transport) or not callable(clock) or not callable(monotonic)):
            raise StandbyAuthorizationError('Invalid standby callback client')
        self._account,self._profile,self._token=account,profile_digest,callback_token
        self._transport,self._clock,self._monotonic=transport,clock,monotonic

    def __call__(self,request):
        try:
            encoded=_request(request)
            if request['account']!=self._account or request['profile_digest']!=self._profile:return False
            nonce=secrets.token_hex(16);started=_clock(self._monotonic);before=_clock(self._clock)
            packet=canonical(dict(operation='check',nonce=nonce,request=json.loads(encoded))).encode()
            reply=_decode(self._transport(self._token,packet));now=_clock(self._clock)
            if (type(reply) is not dict or set(reply)!={'protocol','nonce','request_digest','allowed','checked_at','expires_at'}
                    or type(reply['protocol']) is not int or reply['protocol']!=1 or reply['nonce']!=nonce
                    or reply['request_digest']!=hashlib.sha256(encoded.encode()).hexdigest()
                    or type(reply['allowed']) is not bool or type(reply['expires_at']) is not int
                    or not 0 <= reply['expires_at'] <= 253402300799
                    or type(reply['checked_at']) not in (int,float)
                    or not 0 <= now-reply['checked_at'] <= 1 or now<before
                    or not 0 <= _clock(self._monotonic)-started <= 1.5):return False
            # Evaluate expiry after the response arrives, not just on the server.
            return reply['allowed'] is True and now < reply['expires_at']
        except Exception:return False
