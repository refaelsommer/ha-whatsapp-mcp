"""Explicit operator ownership of three private consent callback listeners.

Construction validates trusted bindings without starting services or discovering
parents. Start is explicit; any partial startup remains owned until close succeeds.
"""
import ipaddress
import ssl
import time

from cloud_account_observation import ROLES, _hex, _token
from cloud_rollout_executor import MaintenanceApproval
from cloud_standby_consent import StandbyConsentReader
from cloud_standby_authorization import StandbyAuthorizationRPC, StandbyAuthorizationServer


class StandbyCallbacks:
    def __init__(self,directory,approval,parent_bindings,callback_bindings,*,clock=time.time):
        try:
            if (type(approval) is not MaintenanceApproval or not callable(clock)
                    or type(parent_bindings) is not dict or set(parent_bindings)!=set(ROLES)
                    or type(callback_bindings) is not dict or set(callback_bindings)!=set(ROLES)):
                raise ValueError()
            self._parents={};self._bindings={}
            for role in ROLES:
                parent=parent_bindings[role];value=callback_bindings[role]
                if (type(parent) is not dict or set(parent)!={'profile_digest','runtime_id','request'}
                        or not _hex(parent['profile_digest'],64) or not _hex(parent['runtime_id'],64)
                        or not callable(parent['request']) or type(value) is not dict
                        or set(value)!={'host','port','tls_context','callback_token','parent_control_token','observation_token'}):
                    raise ValueError()
                ip=ipaddress.ip_address(value['host'])
                if (type(value['host']) is not str or not (ip.is_private or ip.is_loopback)
                        or ip.is_unspecified or ip.is_multicast or type(value['port']) is not int
                        or not 0 <= value['port'] <= 65535 or type(value['tls_context']) is not ssl.SSLContext
                        or value['tls_context'].protocol!=ssl.PROTOCOL_TLS_SERVER
                        or value['tls_context'].minimum_version<ssl.TLSVersion.TLSv1_2):raise ValueError()
                tokens=[value[k] for k in ('callback_token','parent_control_token','observation_token')]
                if any(not _token(token) for token in tokens) or len(set(tokens))!=3:raise ValueError()
                self._parents[role]=dict(parent);self._bindings[role]=dict(value)
            if len({v['callback_token'] for v in self._bindings.values()})!=len(ROLES):raise ValueError()
            self._directory,self._approval,self._clock=directory,approval,clock
            self._servers=[];self._phase='new'
        except Exception:
            raise ValueError('Invalid private callback group binding') from None

    def start(self):
        if self._phase!='new':raise ValueError('Callback group cannot start')
        self._phase='starting'
        try:
            for role in ROLES:
                parent=self._parents[role];value=self._bindings[role]
                reader=StandbyConsentReader(self._directory,self._approval,role,parent['profile_digest'],parent['runtime_id'],clock=self._clock)
                rpc=StandbyAuthorizationRPC(reader,value['callback_token'],value['parent_control_token'],value['observation_token'],clock=self._clock)
                server=StandbyAuthorizationServer(value['host'],value['port'],value['tls_context'],rpc)
                self._servers.append((role,rpc,server))
                server.start()
            self._phase='running';self.check()
        except Exception:
            self._phase='failed'
            raise ValueError('Private callback startup unavailable; cleanup required') from None

    def check(self):
        if self._phase!='running' or len(self._servers)!=len(ROLES):raise ValueError('Private callbacks unavailable')
        for _,_,server in self._servers:server.check()

    def replace_parent(self, client, *, previous_runtime):
        """Trusted identity handoff; no listener restart or approval creation.

        Caller must first verify the replacement against the approved rollout.
        A committed intent and active consent are still required on every check.
        """
        from cloud_standby_transport import StandbyClient
        try:
            self.check()
            if type(client) is not StandbyClient:raise ValueError()
            role=client.account;old=self._parents[role]
            original=getattr(old['request'],'__self__',None)
            if (type(original) is not StandbyClient or old['runtime_id']!=previous_runtime
                    or not _hex(client._runtime,64) or client._runtime==previous_runtime
                    or client._transport is not original._transport
                    or client._token!=original._token):raise ValueError()
            reader=StandbyConsentReader(self._directory,self._approval,role,
                client.profile,client._runtime,clock=self._clock)
            rpc=next(rpc for account,rpc,_ in self._servers if account==role)
            rpc.replace_reader(previous_runtime,reader)
            self._parents[role]=dict(profile_digest=client.profile,runtime_id=client._runtime,request=client.request)
        except Exception:
            raise ValueError('Private callback parent handoff unavailable') from None

    def close(self):
        if self._phase=='closed':return
        self._phase='closing'
        for _,rpc,_ in self._servers:rpc.close()
        failed=False
        for _,_,server in reversed(self._servers):
            try:server.close()
            except Exception:failed=True
        if failed:
            self._phase='failed'
            raise ValueError('Private callback cleanup incomplete; ownership retained')
        self._phase='closed'
