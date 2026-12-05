"""Explicit private parent resume HTTPS; no discovery, registration or retries."""
import json
import time

from cloud_account_observation import ROLES,_decode,_hex,_token,_time
from cloud_parent_resume import FIELDS,ParentResumeRequests
from cloud_resume_authorization import _request
from cloud_standby_transport import StandbyTransport
from cloud_observation_server import ObservationServer


def _packet(raw):
    value=_decode(raw)
    if (type(value) is not dict or set(value)!=FIELDS|{'operation','nonce'}
            or value['operation'] not in ('resume','status') or not _hex(value['nonce'],32)):raise ValueError()
    _request({k:value[k] for k in FIELDS})
    return value


class ParentResumeRPC:
    def __init__(self,parent):
        if type(parent) is not ParentResumeRequests:raise ValueError('Invalid parent resume handler')
        self._parent=parent

    def call(self,token,raw):
        return json.dumps(self._parent.call(token,raw),sort_keys=True,separators=(',',':')).encode()

    def close(self):self._parent.close()


class ResumeTransport(StandbyTransport):
    PATH='/internal/parent-resume'

    def _validate_request(self,body):_packet(body)


class ResumeServer(ObservationServer):
    PATH=ResumeTransport.PATH
    RPC_TYPE=ParentResumeRPC

    def verify_binding(self,binding):
        parent=self._server.rpc._parent
        expected=dict(account=parent.account,profile_digest=parent.profile,runtime_id=parent.runtime)
        if type(binding) is not dict or binding!=expected:raise ValueError('Resume parent binding mismatch')

    def close(self):
        self._server.rpc.close();super().close()


class ResumeClient:
    """Runtime-pinned request callable; identity must be verified separately."""
    def __init__(self,account,profile,runtime,token,transport,*,monotonic=time.monotonic):
        if (account not in ROLES or not _hex(profile,64) or not _hex(runtime,64) or not _token(token)
                or not callable(transport) or not callable(monotonic)):raise ValueError('Invalid resume client binding')
        self.account,self.profile,self.runtime=account,profile,runtime
        self._token,self._transport,self._monotonic=token,transport,monotonic

    def request(self,body):
        try:
            raw=json.dumps(body,sort_keys=True,separators=(',',':')).encode();value=_packet(raw)
            if value['account']!=self.account or value['profile_digest']!=self.profile or value['runtime_id']!=self.runtime:raise ValueError()
            expected={k:v for k,v in value.items() if k!='operation'}
            tick=_time(self._monotonic);reply=_decode(self._transport(self._token,raw))
            if (not 0<=_time(self._monotonic)-tick<=5 or type(reply) is not dict
                    or set(reply)!=set(expected)|{'protocol','phase','workers_started','cloud_acceptance_verified'}
                    or any(reply[k]!=v for k,v in expected.items())
                    or type(reply['protocol']) is not int or reply['protocol']!=1
                    or reply['phase'] not in ('reserved','unknown','failed')
                    or reply['workers_started'] is not False or reply['cloud_acceptance_verified'] is not False):raise ValueError()
            return reply
        except Exception:raise ValueError('Private resume transport unavailable; reconcile before retry') from None
