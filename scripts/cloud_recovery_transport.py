"""Explicit private recovery transport/client; no provisioning or automatic retries."""
from cloud_directory_metadata import directory_facts, verify_file_parents

import ipaddress
import json
import secrets
import time
from urllib.parse import urlsplit

from cloud_account_observation import ROLES, _decode, _hex, _token
from cloud_observation_transport import ObservationTransport
from cloud_observation_server import ObservationServer
from cloud_recovery_inventory import recovery_inventory
from cloud_recovery_rpc import RecoveryRPC, RecoveryRPCError, recovery_request


class RecoveryTransport(ObservationTransport):
    PATH = '/internal/recovery-collections'

    def __init__(self, url, ca_pem, *, timeout=4):
        try:
            ip = ipaddress.ip_address(urlsplit(url).hostname)
            if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast:
                raise ValueError()
            super().__init__(url, ca_pem, timeout=timeout)
        except Exception:
            raise RecoveryRPCError('Invalid private recovery transport binding') from None

    def _validate_request(self, body):
        recovery_request(body)

    def __call__(self, token, body):
        try:
            return super().__call__(token, body)
        except Exception:
            raise RecoveryRPCError('Recovery transport unavailable; reconcile the existing request') from None


class RecoveryServer(ObservationServer):
    RPC_TYPE = RecoveryRPC
    PATH = RecoveryTransport.PATH

    def close(self):
        # Stop admission/listener first; retain the owner if cancellation cannot
        # join its worker yet. A subsequent close retries owner cleanup.
        super().close()
        self._server.rpc.close()


class RecoveryClient:
    def __init__(self, account, features, artifact_digest, profile_digest, token, transport):
        try:
            catalog = recovery_inventory(account, features, artifact_digest, root_owner=0)
            if (account not in ROLES or catalog['profile_digest'] != profile_digest
                    or not _token(token) or not callable(transport)):
                raise ValueError()
            self.account, self.profile = account, profile_digest
            self._inventory = catalog['inventory']
            self._inventory_digest = catalog['inventory_digest']
            self._sqlite_paths = list(catalog['sqlite_paths'])
            self._token, self._transport = token, transport
        except Exception:
            raise RecoveryRPCError('Invalid recovery client binding') from None

    def _manifest(self, value, cycle, now):
        fields = {'account', 'profile_digest', 'maintenance_cycle_digest', 'observed_at',
                  'required_files', 'required_directories', 'regular_file_coverage_verified','inventory_digest', 'stable_across_reads', 'inventory_complete',
                  'recovery_verified', 'execution_authorized'}
        if (type(value) is not dict or set(value) != fields
                or value['account'] != self.account or value['profile_digest'] != self.profile
                or value.get('regular_file_coverage_verified') is not True
                or value['inventory_digest'] != self._inventory_digest
                or value['maintenance_cycle_digest'] != cycle
                or type(value['observed_at']) is not int or not now-300 <= value['observed_at'] <= now
                or value['stable_across_reads'] is not True
                or any(value[k] is not False for k in ('inventory_complete', 'recovery_verified', 'execution_authorized'))):
            raise ValueError()
        facts = value['required_files']
        if type(facts) is not dict or set(facts) != {'data/'+p for p in self._inventory}:
            raise ValueError()
        directories=directory_facts(value['required_directories'])
        verify_file_parents(facts,directories)
        total = 0
        for path, fact in facts.items():
            if type(fact) is not dict:
                raise ValueError()
            if set(fact) == {'absent'}:
                if fact['absent'] is not True or self._inventory[path[5:]]['optional'] is not True:
                    raise ValueError()
            else:
                if (set(fact) != {'size', 'sha256'} or type(fact['size']) is not int
                        or not 0 <= fact['size'] <= 4_000_000_000 or not _hex(fact['sha256'], 64)):
                    raise ValueError()
                total += fact['size']
        if total > 4_000_000_000:
            raise ValueError()

    def _call(self, operation, *, cycle=None, **arguments):
        try:
            if operation == 'result' and not _hex(cycle, 64):
                raise ValueError()
            request = dict(operation=operation, account=self.account, profile_digest=self.profile,
                           nonce=secrets.token_hex(16), **arguments)
            raw = json.dumps(request, separators=(',', ':')).encode()
            recovery_request(raw)
            started = time.monotonic()
            reply = _decode(self._transport(self._token, raw))
            if not 0 <= time.monotonic()-started <= 5:
                raise ValueError()
            if (type(reply) is not dict or set(reply) != {'protocol', 'account', 'profile_digest',
                    'nonce', 'operation', 'data', 'recovery_verified', 'execution_authorized'}
                    or type(reply['protocol']) is not int or reply['protocol'] != 1
                    or any(reply[k] != request[k] for k in ('account', 'profile_digest', 'nonce', 'operation'))
                    or reply['recovery_verified'] is not False or reply['execution_authorized'] is not False):
                raise ValueError()
            data = reply['data']
            expected = {'job_id', 'state'} | ({'manifest'} if operation == 'result' else set())
            if (type(data) is not dict or set(data) != expected or not _hex(data['job_id'], 32)
                    or data['state'] not in ('running', 'ready', 'failed', 'released')
                    or (operation != 'begin' and data['job_id'] != request['job_id'])):
                raise ValueError()
            if operation == 'release' and data['state'] != 'released':
                raise ValueError()
            if operation == 'result':
                if data['state'] != 'ready':
                    raise ValueError()
                self._manifest(data['manifest'], cycle, time.time())
            return data
        except Exception:
            raise RecoveryRPCError('Bound recovery response unavailable; do not infer readiness') from None

    def begin(self, request_key, maintenance_cycle_digest):
        return self._call('begin', request_key=request_key, maintenance_cycle_digest=maintenance_cycle_digest)

    def status(self, job_id):
        return self._call('status', job_id=job_id)

    def result(self, job_id, maintenance_cycle_digest):
        return self._call('result', job_id=job_id, cycle=maintenance_cycle_digest)

    def release(self, job_id):
        return self._call('release', job_id=job_id)
