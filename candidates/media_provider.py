"""Account-local streaming client; private Unix socket, no URL/file staging.

Provider HTTP failures after dispatch are ambiguous. The controller records them
as unknown_outcome and never automatically repeats a send.
"""
import base64
from dataclasses import asdict
import hashlib
import hmac
import http.client
import json
import os
import re
from pathlib import Path
import socket
import stat
import time

from media_ledger import TransferError, identifier
from media_controller import StandingMediaGrant
from media_dispatch_identity import planned_message_id
from media_payload import PayloadPool


class _UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__('media.local', timeout=timeout)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class LocalWhatsAppProvider:
    ROUTE_PREFIX = ''
    def __init__(self, path, clock=time.time):
        self.path, self.clock = Path(path), clock
        if not self.path.is_absolute():
            raise TransferError('Invalid provider socket')
        self._validate_socket()

    def _validate_socket(self):
        for path in (self.path.parent, self.path):
            info = path.lstat()
            expected = 0o600 if path == self.path else 0o700
            correct_type = stat.S_ISSOCK(info.st_mode) if path == self.path else stat.S_ISDIR(info.st_mode)
            if not correct_type or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != expected:
                raise TransferError('Invalid provider socket')

    def _connection(self, grant, maximum):
        self._validate_socket()
        remaining = grant.expires - self.clock()
        if self.clock() < grant.starts or remaining <= 0:
            raise TransferError('Provider grant inactive')
        return _UnixHTTP(self.path, min(maximum, remaining))

    def _result(self, connection):
        response = connection.getresponse()
        raw = response.read(4097)
        if response.status != 200 or len(raw) > 4096:
            raise TransferError('Provider request failed')
        value = json.loads(raw)
        if type(value) is not dict:
            raise TransferError('Invalid provider response')
        return value

    def _headers(self, grant):
        return {'X-Media-Grant': grant.fingerprint(), 'Content-Type': 'application/octet-stream'}

    def preflight(self, grant):
        connection = self._connection(grant, 5)
        try:
            connection.request('POST', self.ROUTE_PREFIX+'/preflight', body=b'', headers=self._headers(grant))
            return self._result(connection) == {'allowed': True}
        finally:
            connection.close()

    def send(self, grant, read_chunk):
        deadline = min(grant.expires, self.clock() + 3600)
        connection = self._connection(grant, 3600)
        try:
            headers = self._headers(grant)
            connection.putrequest('POST', self.ROUTE_PREFIX+'/send')
            for name, value in headers.items():
                connection.putheader(name, value)
            connection.putheader('Content-Length', str(grant.size))
            connection.endheaders()
            offset = 0; digest = hashlib.sha256()
            while offset < grant.size:
                # Enforce an absolute deadline, not a fresh hour on every chunk.
                remaining = deadline - self.clock()
                if remaining <= 0:
                    raise TransferError('Provider transfer expired')
                connection.sock.settimeout(min(3600, remaining))
                chunk = read_chunk(offset, min(PayloadPool.MAX_CHUNK, grant.size - offset))
                data = chunk['data']
                if (not isinstance(data, bytes) or not 0 < len(data) <= min(PayloadPool.MAX_CHUNK, grant.size-offset)
                        or chunk['next_offset'] != offset + len(data)
                        or chunk['sha256'] != hashlib.sha256(data).hexdigest()
                        or type(chunk['eof']) is not bool
                        or chunk['eof'] != (offset + len(data) == grant.size)):
                    raise TransferError('Invalid provider source chunk')
                digest.update(data)
                if offset + len(data) == grant.size and digest.hexdigest() != grant.sha256:
                    raise TransferError('Invalid provider source hash')
                connection.send(data)
                offset += len(data)
            remaining = deadline - self.clock()
            if remaining <= 0:
                raise TransferError('Provider transfer expired')
            connection.sock.settimeout(min(3600, remaining))
            result = self._result(connection)
            if set(result) != {'receipt'}:
                raise TransferError('Invalid provider receipt')
            identifier(result['receipt'])
            return result['receipt']
        finally:
            connection.close()


class AdmissionWhatsAppProvider(LocalWhatsAppProvider):
    """Opt-in v2 client. No fallback to the single-file provider protocol."""
    ROUTE_PREFIX = '/v2'
    requires_dispatch_identity = True

    def preflight(self, grant):
        connection = self._connection(grant, 5)
        try:
            connection.request('POST', self.ROUTE_PREFIX+'/preflight', body=b'', headers=self._headers(grant))
            return self._result(connection) == {
                'allowed': True, 'dispatch_id': planned_message_id(grant.fingerprint())}
        finally:
            connection.close()

    def send(self, grant, read_chunk):
        receipt = super().send(grant, read_chunk)
        if receipt != planned_message_id(grant.fingerprint()):
            raise TransferError('Provider dispatch receipt mismatch')
        return receipt

    def __init__(self, path, policy, clock=time.time):
        self.policy = policy
        self.policy_fingerprint = policy.fingerprint()
        key = os.environ.get('HA_STANDING_MEDIA_KEY', '')
        self._standing_key = bytes.fromhex(key) if re.fullmatch('[0-9a-f]{64}', key) else None
        super().__init__(path, clock)

    def _headers(self, grant):
        if grant.account != self.policy.account:
            raise TransferError('Provider account mismatch')
        raw = json.dumps(asdict(grant), sort_keys=True, separators=(',', ':')).encode('ascii')
        if len(raw) > 16384:
            raise TransferError('Provider declaration too large')
        headers = dict(super()._headers(grant), **{
            'X-Media-Policy': self.policy_fingerprint,
            'X-Media-Dispatch-ID': planned_message_id(grant.fingerprint()),
            'X-Media-Declaration': base64.b64encode(raw).decode('ascii'),
        })
        if isinstance(grant, StandingMediaGrant):
            if not self._standing_key:
                raise TransferError('Standing provider unavailable')
            binding = f'standing-document-v1\n{self.policy_fingerprint}\n{grant.fingerprint()}'
            headers['X-Media-Standing'] = hmac.digest(self._standing_key, binding.encode('ascii'), 'sha256').hex()
        return headers
