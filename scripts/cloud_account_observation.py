"""Separate read-only account-observation protocol; no listener/runtime activation.

A trusted account process binds its reader and profile. Transport authentication,
private deployment and reader completeness remain independent requirements.
This interface never grants a live barrier, snapshot completeness or execution.
"""
import hmac
import json
import math
import re
import secrets
import time

ROLES=('person-a','person-b','gateway')


class AccountObservationError(ValueError):
    pass


def _hex(value,length):
    return type(value) is str and re.fullmatch('[a-f0-9]{'+str(length)+'}',value) is not None


def _token(value):
    return type(value) is str and re.fullmatch(r'[\x21-\x7e]{32,256}',value) is not None


def _pairs(items):
    result={}
    for key,value in items:
        if key in result:raise ValueError()
        result[key]=value
    return result


def _decode(raw):
    if type(raw) is not bytes or not 0<len(raw)<=16384:raise ValueError()
    return json.loads(raw.decode('utf-8'),object_pairs_hook=_pairs,
        parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))


def _maintenance(state):
    if type(state) is not dict or set(state)!={'phase','active','supervision_active','unknown','completed'}:raise ValueError()
    if state['phase'] not in ('open','draining','held'):raise ValueError()
    if any(type(state[k]) is not int or not 0<=state[k]<=1000000 for k in ('active','supervision_active','unknown','completed')):raise ValueError()
    if not 0<=state['supervision_active']<=min(state['active'],1):raise ValueError()
    # Supervision tickets may exist while admission is held. Preserve counters;
    # phase alone is never proof of quiescence or a verified barrier.
    return dict(state)


def _facts(value):
    if (type(value) is not dict or set(value)!={'protected_state_digest','inventory_digest','maintenance_cycle_digest','maintenance'}
            or not _hex(value['protected_state_digest'],64) or not _hex(value['inventory_digest'],64)
            or not _hex(value['maintenance_cycle_digest'],64)):raise ValueError()
    return dict(protected_state_digest=value['protected_state_digest'],inventory_digest=value['inventory_digest'],maintenance_cycle_digest=value['maintenance_cycle_digest'],maintenance=_maintenance(value['maintenance']))


def _time(clock):
    value=clock()
    if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=253402300799:raise ValueError()
    return value


class AccountObservationRPC:
    def __init__(self, account, profile_digest, token, reader, *, clock=time.time, monotonic=time.monotonic):
        if account not in ROLES or not _hex(profile_digest,64) or not _token(token) or not callable(reader):
            raise AccountObservationError('Invalid observation provider binding')
        self._account,self._profile,self._token,self._reader=account,profile_digest,token,reader
        self._clock,self._monotonic=clock,monotonic

    def call(self, token, raw):
        try:
            if not _token(token) or not hmac.compare_digest(token,self._token):raise ValueError()
            request=_decode(raw)
            if (type(request) is not dict or set(request)!={'operation','nonce'}
                    or request['operation']!='observe' or not _hex(request['nonce'],32)):raise ValueError()
            before,tick=_time(self._clock),_time(self._monotonic)
            facts=_facts(self._reader())
            after,elapsed=_time(self._clock),_time(self._monotonic)-tick
            if not 0<=after-before<=5 or not 0<=elapsed<=5:raise ValueError()
            result=dict(protocol=5,account=self._account,profile_digest=self._profile,
                nonce=request['nonce'],observed_at=int(after),**facts,snapshot_complete=False,
                live_barrier_verified=False,execution_authorized=False)
            return json.dumps(result,sort_keys=True,separators=(',',':')).encode()
        except Exception:
            raise AccountObservationError('Account observation unavailable or denied') from None


class AccountObservationClient:
    """Binds one response to one random request; injected transport never retries.

    `request(token, body)` must use a separately authorized bounded channel. It
    receives only observe+nonce, never a caller-selected account, file or action.
    """
    def __init__(self,account,profile_digest,token,request,*,clock=time.time,monotonic=time.monotonic):
        if account not in ROLES or not _hex(profile_digest,64) or not _token(token) or not callable(request):
            raise AccountObservationError('Invalid observation client binding')
        self._account,self._profile,self._token,self._request=account,profile_digest,token,request
        self._clock,self._monotonic=clock,monotonic

    @property
    def account(self):
        return self._account

    @property
    def profile_digest(self):
        return self._profile

    def observe(self):
        try:
            nonce=secrets.token_hex(16)
            before,tick=_time(self._clock),_time(self._monotonic)
            raw=self._request(self._token,json.dumps(dict(operation='observe',nonce=nonce)).encode())
            after,elapsed=_time(self._clock),_time(self._monotonic)-tick
            if not 0<=after-before<=5 or not 0<=elapsed<=5:raise ValueError()
            result=_decode(raw)
            fields={'protocol','account','profile_digest','nonce','observed_at','protected_state_digest','inventory_digest',
                    'maintenance','maintenance_cycle_digest','snapshot_complete','live_barrier_verified','execution_authorized'}
            if (type(result) is not dict or set(result)!=fields or type(result['protocol']) is not int
                    or result['protocol']!=5 or result['account']!=self._account
                    or result['profile_digest']!=self._profile or result['nonce']!=nonce
                    or type(result['observed_at']) is not int or not int(before)<=result['observed_at']<=int(after)
                    or any(result[k] is not False for k in ('snapshot_complete','live_barrier_verified','execution_authorized'))):raise ValueError()
            facts=_facts({k:result[k] for k in ('protected_state_digest','inventory_digest','maintenance_cycle_digest','maintenance')})
            return dict(result,**facts)
        except Exception:
            raise AccountObservationError('Bound account observation unavailable; do not infer readiness') from None
