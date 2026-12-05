"""Explicit private HTTPS observation listener, not wired to app startup.

One request at a time bounds concurrency. Network I/O is limited to two seconds;
trusted reader work must itself be bounded. Stop failure retains ownership for a
later retry and never reports a blocked reader as stopped.
"""
import http.server
import ipaddress
import socket
import socketserver
import ssl
import threading

from cloud_account_observation import AccountObservationRPC, AccountObservationError
from cloud_observation_transport import ObservationTransport

_DENIED = b'{"error":"Account observation unavailable or denied"}'


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.respond(400, _DENIED)

    def respond(self, code, body):
        self.close_connection = True
        self.send_response_only(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            def values(name):
                return self.headers.get_all(name, [])
            lengths, auth = values('Content-Length'), values('Authorization')
            if (self.path != self.server.route or len(lengths) != 1
                    or not lengths[0].isascii() or not lengths[0].isdecimal()
                    or not 0 < int(lengths[0]) <= 16384
                    or len(auth) != 1 or not auth[0].startswith('Bearer ')
                    or values('Content-Type') != ['application/json']
                    or values('Transfer-Encoding') or values('Content-Encoding')
                    or values('Expect')):
                raise ValueError()
            raw = self.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]) or self.server.stopping.is_set():
                raise ValueError()
            result = self.server.rpc.call(auth[0][7:], raw)
            if self.server.stopping.is_set():
                raise ValueError()
            self.respond(200, result)
        except Exception:
            self.respond(403, _DENIED)


class _Server(http.server.HTTPServer):
    # Allow a replacement after TIME_WAIT; never enable SO_REUSEPORT.
    allow_reuse_address = True
    request_queue_size = 4
    timeout = .05

    def server_bind(self):
        # HTTPServer normally performs reverse DNS for its display name. This
        # private IP-bound listener needs no resolver dependency at startup.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, *args):
        pass

    def get_request(self):
        raw, address = self.socket.accept()
        timer = None
        try:
            with self.current_lock:
                if self.stopping.is_set():
                    raise OSError()
                raw.settimeout(2)
                self.current = raw
                # Register TLS socket before handshake so shutdown/deadline can
                # interrupt it even when no TLS peer data arrives.
                tls = self.context.wrap_socket(raw, server_side=True, do_handshake_on_connect=False)
                self.current = tls
                timer = threading.Timer(2, self.abort_socket, args=(tls,))
                timer.daemon = True
                self.current_timer = timer
                timer.start()
            tls.do_handshake()
            return tls, address
        except Exception:
            if timer is not None:
                timer.cancel()
            self.abort_current()
            with self.current_lock:
                if self.current is not None:
                    self.current.close()
                self.current = None
                self.current_timer = None
            raw.close()
            raise OSError('Private observation connection unavailable') from None

    @staticmethod
    def abort_socket(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def abort_current(self):
        with self.current_lock:
            if self.current is not None:
                self.abort_socket(self.current)

    def shutdown_request(self, request):
        with self.current_lock:
            if self.current_timer is not None:
                self.current_timer.cancel()
            self.current_timer = None
            self.current = None
        super().shutdown_request(request)


class ObservationServer:
    # Fixed by the concrete protocol class, never by a network request.
    RPC_TYPE = AccountObservationRPC
    PATH = ObservationTransport.PATH

    def __init__(self, host, port, context, rpc):
        try:
            ip = ipaddress.ip_address(host)
            if (not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast
                    or type(port) is not int or not 0 <= port <= 65535
                    or type(context) is not ssl.SSLContext or context.protocol != ssl.PROTOCOL_TLS_SERVER
                    or context.minimum_version < ssl.TLSVersion.TLSv1_2
                    or type(rpc) is not self.RPC_TYPE):
                raise ValueError()
            family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
            server_type = type('_BoundServer', (_Server,), {'address_family': family})
            server = server_type((str(ip), port), _Handler, bind_and_activate=False)
            server.context, server.rpc = context, rpc
            server.route = self.PATH
            server.stopping = threading.Event()
            server.current_lock = threading.Lock()
            server.current = server.current_timer = None
            self._server, self._thread = server, None
            self._closed = False
            self._lock = threading.Lock()
        except Exception:
            raise AccountObservationError('Invalid observation listener binding') from None

    @property
    def address(self):
        return self._server.server_address

    def start(self):
        with self._lock:
            if self._closed or self._thread is not None:
                raise AccountObservationError('Observation listener cannot start')
            try:
                self._server.server_bind()
                self._server.server_activate()
                def serve():
                    try:
                        while not self._server.stopping.is_set():
                            self._server.handle_request()
                    except Exception:
                        # A supervisor receives only a generic lifecycle failure;
                        # private reader/transport exceptions must not reach stderr.
                        pass
                    finally:
                        self._server.stopping.set()
                self._thread = threading.Thread(target=serve, daemon=True)
                self._thread.start()
            except Exception:
                self._server.server_close()
                self._closed = True
                raise AccountObservationError('Observation listener unavailable') from None

    def check(self):
        """Check listener ownership only; not source health or authorization."""
        with self._lock:
            if (self._closed or self._thread is None or not self._thread.is_alive()
                    or self._server.stopping.is_set()):
                raise AccountObservationError('Observation listener unavailable')

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._server.stopping.set()
            self._server.abort_current()
            if self._thread is not None:
                self._thread.join(timeout=2)
                if self._thread.is_alive():
                    raise AccountObservationError('Observation reader still running; ownership retained')
            self._server.server_close()
            self._closed = True
