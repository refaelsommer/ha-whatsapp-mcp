"""Opt-in private HTTPS observation transport. No listener or credential loading."""
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from cloud_account_observation import AccountObservationError, _decode, _hex, _token


class ObservationTransport:
    PATH = '/internal/account-observation'
    MAX_RESPONSE = 16384

    def __init__(self, url, ca_pem, *, timeout=4):
        try:
            parsed = urlsplit(url)
            if (type(url) is not str or parsed.scheme != 'https' or parsed.path != self.PATH
                    or parsed.query or parsed.fragment or parsed.username or parsed.password
                    or any(c.isspace() for c in url)):
                raise ValueError()
            ipaddress.ip_address(parsed.hostname)
            if type(timeout) not in (int, float) or not 0 < timeout <= 4:
                raise ValueError()
            # Trust only the explicitly supplied account CA; no system roots.
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_verify_locations(cadata=ca_pem)
            self._host, self._port = parsed.hostname, parsed.port or 443
            self._context, self._timeout = context, timeout
        except Exception:
            raise AccountObservationError('Invalid private observation transport binding') from None

    def _validate_request(self, body):
        value = _decode(body)
        if (type(value) is not dict or set(value) != {'operation', 'nonce'}
                or value['operation'] != 'observe' or not _hex(value['nonce'], 32)):
            raise ValueError()

    def _wire_request(self, token, body):
        return 'POST', body, {'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json', 'Accept': 'application/json',
            'Accept-Encoding': 'identity', 'Connection': 'close'}

    def __call__(self, token, body):
        try:
            if not _token(token):raise ValueError()
            self._validate_request(body)
        except Exception:
            raise AccountObservationError('Invalid private observation request') from None
        deadline = time.monotonic() + self._timeout
        conn = http.client.HTTPSConnection(self._host, self._port,
            context=self._context, timeout=self._timeout)
        expired = threading.Event()
        sockets = []

        def abort():
            expired.set()
            # Retain the socket even if HTTPConnection detaches it on close.
            for sock in sockets + ([conn.sock] if conn.sock is not None else []):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        timer = threading.Timer(self._timeout, abort)
        timer.daemon = True
        timer.start()
        try:
            # Keep both TCP and TLS phases inside the same deadline. Register
            # the TLS socket before its handshake so the timer can interrupt it.
            conn.sock = socket.create_connection((self._host, self._port), timeout=self._timeout)
            sockets.append(conn.sock)
            remaining = deadline - time.monotonic()
            if expired.is_set() or remaining <= 0:
                raise ValueError()
            conn.sock = self._context.wrap_socket(conn.sock, server_hostname=self._host,
                do_handshake_on_connect=False)
            sockets.append(conn.sock)
            conn.sock.settimeout(remaining)
            conn.sock.do_handshake()
            if expired.is_set() or time.monotonic() >= deadline:
                raise ValueError()
            method, payload, request_headers = self._wire_request(token, body)
            conn.request(method, self.PATH, payload, request_headers)
            response = conn.getresponse()
            headers = response.getheaders()
            def values(name):
                return [v for k, v in headers if k.lower() == name]
            lengths = values('content-length')
            if (response.status != 200 or len(lengths) != 1
                    or not lengths[0].isascii() or not lengths[0].isdecimal()
                    or not 0 < int(lengths[0]) <= self.MAX_RESPONSE
                    or values('content-type') != ['application/json']
                    or values('content-encoding') not in ([], ['identity'])
                    or values('transfer-encoding') or values('content-range')):
                raise ValueError()
            raw = bytearray()
            while len(raw) < int(lengths[0]):
                if expired.is_set() or time.monotonic() >= deadline:
                    raise ValueError()
                chunk = response.read1(min(4096, int(lengths[0]) - len(raw)))
                if not chunk:
                    raise ValueError()
                raw.extend(chunk)
            if expired.is_set() or time.monotonic() >= deadline:
                raise ValueError()
            return bytes(raw)
        except Exception:
            raise AccountObservationError('Private account observation transport unavailable') from None
        finally:
            timer.cancel()
            conn.close()
            for sock in sockets:
                sock.close()
