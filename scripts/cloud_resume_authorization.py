"""Explicit private resume-consent callback; no listener starts automatically."""
import hashlib
import hmac
import json
import secrets
import threading
import time

from cloud_account_observation import ROLES,_decode,_hex,_token,_time as _clock
from cloud_parent_resume import FIELDS
from cloud_standby_request import _identifier
from cloud_standby_transport import StandbyTransport
from cloud_observation_server import ObservationServer


def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'))


def _request(value):
    if (type(value) is not dict or set(value)!=FIELDS or value['account'] not in ROLES
            or any(not _hex(value[k],64) for k in ('profile_digest','runtime_id','plan_fingerprint','evidence_digest'))
            or any(not _identifier(value[k]) for k in ('request_id','approval_id','maintenance_id'))):raise ValueError()
    return canonical(value)


def _packet(raw):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!={'operation','nonce','request'}
            or value['operation']!='check' or not _hex(value['nonce'],32)):raise ValueError()
    _request(value['request']);return value


class ResumeAuthorizationRPC:
    def __init__(self,reader,callback_token,parent_control_token,observation_token,*,clock=time.time,monotonic=time.monotonic):
        from cloud_resume_reader import ResumeConsentReader
        if (type(reader) is not ResumeConsentReader or not callable(clock) or not callable(monotonic)
                or any(not _token(t) for t in (callback_token,parent_control_token,observation_token))
                or len({callback_token,parent_control_token,observation_token})!=3):raise ValueError('Invalid resume callback binding')
        self._reader,self._token,self._clock,self._monotonic=reader,callback_token,clock,monotonic
        self._closed=threading.Event()

    def close(self):self._closed.set()

    def call(self,token,raw):
        try:
            if self._closed.is_set() or not _token(token) or not hmac.compare_digest(token,self._token):raise ValueError()
            packet=_packet(raw);request=packet['request'];approval=self._reader._approval
            if any(request[k]!=getattr(approval,k) for k in FIELDS-{'request_id'}):raise ValueError()
            started=_clock(self._monotonic);before=_clock(self._clock)
            allowed=self._reader(request) is True;now=_clock(self._clock)
            if self._closed.is_set() or not 0<=_clock(self._monotonic)-started<=1 or now<before:raise ValueError()
            allowed=allowed and approval.starts<=now<approval.expires
            return canonical(dict(protocol=1,nonce=packet['nonce'],request_digest=hashlib.sha256(_request(request).encode()).hexdigest(),
                allowed=allowed,checked_at=now,expires_at=approval.expires)).encode()
        except Exception:raise ValueError('Resume authorization unavailable or denied') from None


class ResumeAuthorizationTransport(StandbyTransport):
    PATH='/internal/resume-consent'

    def __init__(self,url,ca_pem,*,timeout=1):
        if type(timeout) not in (int,float) or not 0<timeout<=1:raise ValueError('Invalid resume callback timeout')
        super().__init__(url,ca_pem,timeout=timeout)

    def _validate_request(self,body):_packet(body)


class ResumeAuthorizationServer(ObservationServer):
    PATH=ResumeAuthorizationTransport.PATH
    RPC_TYPE=ResumeAuthorizationRPC

    def close(self):
        self._server.rpc.close();super().close()


class ResumeAuthorizationClient:
    def __init__(self,account,profile,token,transport,*,clock=time.time,monotonic=time.monotonic):
        if (account not in ROLES or not _hex(profile,64) or not _token(token)
                or not all(callable(f) for f in (transport,clock,monotonic))):raise ValueError('Invalid resume callback client')
        self._account,self._profile,self._token=account,profile,token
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
                    or not 0<=reply['expires_at']<=253402300799 or type(reply['checked_at']) not in (int,float)
                    or not 0<=now-reply['checked_at']<=1 or now<before
                    or not 0<=_clock(self._monotonic)-started<=1.5):return False
            return reply['allowed'] is True and now<reply['expires_at']
        except Exception:return False
