"""Account-local streaming client; private Unix socket, no URL/file staging.

Provider HTTP failures after dispatch are ambiguous. The controller records them
as unknown_outcome and never automatically repeats a send.
"""
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import stat
import time

from media_ledger import TransferError, identifier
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

    def preflight(self, grant):
        connection = self._connection(grant, 5)
        try:
            connection.request('POST', '/preflight', body=b'', headers={
                'X-Media-Grant': grant.fingerprint(), 'Content-Type': 'application/octet-stream'})
            return self._result(connection) == {'allowed': True}
        finally:
            connection.close()

    def send(self, grant, read_chunk):
        connection = self._connection(grant, 3600)
        try:
            connection.putrequest('POST', '/send')
            connection.putheader('X-Media-Grant', grant.fingerprint())
            connection.putheader('Content-Type', 'application/octet-stream')
            connection.putheader('Content-Length', str(grant.size))
            connection.endheaders()
            offset = 0; digest = hashlib.sha256()
            while offset < grant.size:
                # Enforce an absolute deadline, not a fresh hour on every chunk.
                remaining = grant.expires - self.clock()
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
            remaining = grant.expires - self.clock()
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
