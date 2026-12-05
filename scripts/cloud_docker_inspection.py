"""Operator-only exact-object Unix Docker reads; never exposed through MCP.

Socket ownership checks are local checks, not a complete trusted HA binding or
restart barrier. Callers must provision the execution boundary independently.
"""
import http.client
import math
import os
from pathlib import Path
import re
import socket
import stat
import threading

from cloud_artifact_check import COMPONENTS
from cloud_image_observation import _document


class DockerInspectionError(ValueError):
    pass


class DockerInspectionTransport:
    MAX_RESPONSE = 1024 * 1024
    CONTAINER_KEY = 'container_id'
    CONTAINER_PATTERN = r'[a-f0-9]{64}'

    def __init__(self, socket_path, bindings, *, owner_uid, api_version, timeout=10):
        try:
            path = Path(socket_path)
            if (not path.is_absolute() or str(path.resolve(strict=True)) != str(path)
                    or type(owner_uid) is not int or owner_uid < 0
                    or type(api_version) is not str
                    or re.fullmatch(r'v1\.[0-9]{2,3}', api_version) is None
                    or type(timeout) not in (int, float) or not math.isfinite(timeout)
                    or not 0 < timeout <= 30
                    or type(bindings) is not dict or set(bindings) != set(COMPONENTS)):
                raise ValueError()
            self._bindings = {}
            for role, binding in bindings.items():
                if (type(binding) is not dict or set(binding) != {self.CONTAINER_KEY, 'image_id'}
                        or type(binding[self.CONTAINER_KEY]) is not str
                        or re.fullmatch(self.CONTAINER_PATTERN, binding[self.CONTAINER_KEY]) is None
                        or type(binding['image_id']) is not str
                        or re.fullmatch(r'sha256:[a-f0-9]{64}', binding['image_id']) is None):
                    raise ValueError()
                self._bindings[role] = dict(binding)
            if len({b[self.CONTAINER_KEY] for b in self._bindings.values()}) != len(COMPONENTS):
                raise ValueError()
            self._path, self._uid = str(path), owner_uid
            self._version, self._timeout = api_version, timeout
            self._identity = self._socket_identity()
        except Exception:
            raise DockerInspectionError('Invalid Docker inspection configuration') from None

    def _socket_identity(self):
        value = os.lstat(self._path)
        if (not stat.S_ISSOCK(value.st_mode) or value.st_uid != self._uid
                or value.st_mode & stat.S_IWOTH or value.st_nlink != 1):
            raise ValueError()
        return value.st_dev, value.st_ino, value.st_uid, value.st_gid, value.st_mode

    def inspect_container(self, component):
        return self._inspect(component, self.CONTAINER_KEY, 'containers')

    def inspect_image(self, component):
        return self._inspect(component, 'image_id', 'images')

    def _inspect(self, component, key, collection):
        sock = None
        timer = None
        response = None
        try:
            identifier = self._bindings[component][key]
            if self._socket_identity() != self._identity: raise ValueError()
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(self._timeout)
            expired = threading.Event()
            def abort():
                expired.set()
                try: sock.shutdown(socket.SHUT_RDWR)
                except OSError: pass
            timer = threading.Timer(self._timeout, abort)
            timer.daemon = True
            timer.start()
            sock.connect(self._path)
            if self._socket_identity() != self._identity or expired.is_set(): raise ValueError()
            object_path = identifier[1:] if key == 'container_name' else identifier
            route = f'/{self._version}/{collection}/{object_path}/json'
            sock.sendall((f'GET {route} HTTP/1.1\r\nHost: docker\r\n'
                          'Accept: application/json\r\nAccept-Encoding: identity\r\n'
                          'Connection: close\r\n\r\n').encode('ascii'))
            response = http.client.HTTPResponse(sock)
            response.begin()
            if response.status != 200: raise ValueError()
            def values(name): return response.headers.get_all(name, [])
            lengths = values('Content-Length')
            transfers = values('Transfer-Encoding')
            if (len(lengths) > 1 or (lengths and (not lengths[0].isascii()
                    or not lengths[0].isdecimal() or int(lengths[0]) > self.MAX_RESPONSE))
                    or (transfers and (lengths or transfers != ['chunked']))
                    or values('Content-Encoding') not in ([], ['identity'])
                    or len(values('Content-Type')) != 1
                    or values('Content-Type')[0].split(';')[0].strip() != 'application/json'):
                raise ValueError()
            raw = bytearray()
            while True:
                if expired.is_set(): raise ValueError()
                chunk = response.read1(min(8192, self.MAX_RESPONSE + 1 - len(raw)))
                if not chunk: break
                raw.extend(chunk)
                if len(raw) > self.MAX_RESPONSE: raise ValueError()
            if (expired.is_set() or (lengths and len(raw) != int(lengths[0]))
                    or self._socket_identity() != self._identity): raise ValueError()
            result = bytes(raw)
            document = _document(result)
            if document.get('Name' if key == 'container_name' else 'Id') != identifier: raise ValueError()
            if key == 'container_name' and (type(document.get('Id')) is not str
                    or not re.fullmatch(r'[a-f0-9]{64}', document['Id'])): raise ValueError()
            return result  # Private collector input, never a public tool result.
        except Exception:
            raise DockerInspectionError('Bound Docker inspection unavailable or mismatched') from None
        finally:
            if timer is not None: timer.cancel()
            if response is not None: response.close()
            if sock is not None: sock.close()


class NamedDockerInspectionTransport(DockerInspectionTransport):
    """Explicit exact-name acquisition; never a fallback from a missing old ID.

    Bindings contain container_name (leading slash) and the reviewed image_id.
    Only those three name routes and exact image IDs can be read. Full image,
    state and restart verification belongs to bind_running_images. Callers must
    independently bind the names to HA apps and authenticate the Docker boundary.
    """
    CONTAINER_KEY = 'container_name'
    CONTAINER_PATTERN = r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}'
