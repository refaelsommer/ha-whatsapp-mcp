"""Unregistered parent-local resume handler; no listener or worker startup.

Trusted owning parent supplies fresh held identity, authenticated authorization
and its private controller reservation. A parent restart needs a new runtime
binding; process-local receipts cannot reconcile a lost parent by themselves.
"""
import hmac
import threading
import time

from cloud_account_observation import ROLES,_decode,_hex,_time,_token
from cloud_standby_request import _identifier as identifier

FIELDS={'approval_id','account','plan_fingerprint','profile_digest','runtime_id',
        'maintenance_id','evidence_digest','request_id'}


class ParentResumeRequests:
    def __init__(self,account,profile,runtime,control_token,observation_token,
                 held_target,authorize,reserve,*,monotonic=time.monotonic):
        if (account not in ROLES or not _hex(profile,64) or not _hex(runtime,64)
                or not _token(control_token) or not _token(observation_token)
                or hmac.compare_digest(control_token,observation_token)
                or not all(callable(f) for f in (held_target,authorize,reserve,monotonic))):
            raise ValueError('Invalid parent resume binding')
        self.account,self.profile,self.runtime=account,profile,runtime
        self._token,self._held,self._authorize,self._reserve=control_token,held_target,authorize,reserve
        self._monotonic=monotonic;self._lock=threading.RLock()
        self._request=None;self._phase=None;self._closed=False

    def close(self):
        with self._lock:self._closed=True

    def _target(self,document):
        target=self._held()
        expected=dict(account=self.account,profile_digest=self.profile,runtime_id=self.runtime,
            maintenance_id=document['maintenance_id'],phase='held')
        if type(target) is not dict or target!=expected:raise ValueError()

    def call(self,token,raw):
        try:
            if not _token(token) or not hmac.compare_digest(token,self._token):raise ValueError()
            value=_decode(raw)
            if (type(value) is not dict or set(value)!=FIELDS|{'operation','nonce'}
                    or value['operation'] not in ('resume','status') or not _hex(value['nonce'],32)
                    or value['account']!=self.account or value['profile_digest']!=self.profile
                    or value['runtime_id']!=self.runtime
                    or any(not identifier(value[k]) for k in ('approval_id','maintenance_id','request_id'))
                    or any(not _hex(value[k],64) for k in ('plan_fingerprint','evidence_digest'))):raise ValueError()
            document={key:value[key] for key in FIELDS}
            with self._lock:
                if self._closed:raise ValueError()
                if self._request is not None:
                    if self._request!=document:raise ValueError()
                elif value['operation']=='status':raise ValueError()
                else:
                    started=last=_time(self._monotonic)
                    def check():
                        nonlocal last
                        now=_time(self._monotonic)
                        if self._closed or not last<=now<=started+5:raise ValueError()
                        last=now
                    self._target(document);check()
                    if self._authorize(dict(document)) is not True:raise ValueError()
                    check();self._target(document);check()
                    if self._request is not None:raise ValueError()
                    # Retain uncertainty before any controller write. Repeated
                    # requests can observe this state, never execute it again.
                    self._request=dict(document);self._phase='unknown'
                    try:
                        if self._reserve(document['maintenance_id'],document['evidence_digest']) is not None:raise ValueError()
                        check();self._phase='reserved'
                    except Exception:
                        self._phase='unknown'
                return dict(self._request,protocol=1,nonce=value['nonce'],phase=self._phase,
                    workers_started=False,cloud_acceptance_verified=False)
        except Exception:
            raise ValueError('Parent resume request denied or unavailable') from None
