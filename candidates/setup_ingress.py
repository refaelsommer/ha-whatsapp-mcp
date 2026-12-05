"""Read-only presentation boundary for a future HA gateway ingress panel.

Caller supplies an already redacted, trusted HTML view. No file loading, options,
credentials, proxying, template evaluation or mutation lives in this server.
Not connected to gateway startup or installed HA metadata yet.
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import socket
from socketserver import TCPServer
import threading

SUPERVISOR_PEER = '172.30.32.2'
MAX_PAGE_BYTES = 256 * 1024


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass  # Do not log paths, user headers or private ingress URLs.

    def _reply(self, status, body=b'', content_type='text/plain; charset=utf-8', *, head=False):
        self.send_response_only(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        if not head:
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        # Base parsing errors otherwise reflect client-provided request text.
        self._reply(code, b'Request unavailable', head=getattr(self, 'command', None)=='HEAD')

    def _read(self, *, head=False):
        if self.path != '/':
            self._reply(404, b'Not found', head=head)
            return
        # No request body is accepted, even on a GET. Do not parse or drain it.
        lengths = self.headers.get_all('Content-Length', [])
        if self.headers.get_all('Transfer-Encoding') or lengths not in ([], ['0']):
            self._reply(400, b'Request unavailable', head=head)
            return
        self._reply(200, self.server.page, 'text/html; charset=utf-8', head=head)

    def do_GET(self): self._read()
    def do_HEAD(self): self._read(head=True)

    def _deny_write(self): self._reply(405, b'Read-only setup view')
    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_TRACE = do_CONNECT = _deny_write


class SetupIngressServer(HTTPServer):
    """A bounded immutable view, gated by the actual TCP peer before parsing.

    Source restrictions rely on the HA internal network boundary. Forwarded/user
    headers never grant access. Ingress login does not imply rollout approval.
    """
    allow_reuse_address = False
    request_queue_size = 8

    def __init__(self, address, page):
        if type(page) is not bytes or not 0 < len(page) <= MAX_PAGE_BYTES:
            raise ValueError('Invalid setup page')
        page.decode('utf-8')
        self.page = page
        super().__init__(address, _Handler)

    def server_bind(self):
        # HTTPServer resolves a display hostname here. The panel neither uses
        # that name for routing nor authenticates it; DNS must not delay READY.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def verify_request(self, request, client_address):
        if client_address[0] != SUPERVISOR_PEER:
            return False
        request.settimeout(2)
        return True

    def process_request(self, request, client_address):
        # A socket inactivity timeout alone permits indefinitely dripped headers.
        # Bound the whole accepted request, including response transmission.
        def abort():
            try: request.shutdown(socket.SHUT_RDWR)
            except OSError: pass
        timer=threading.Timer(2,abort);timer.daemon=True;timer.start()
        try:super().process_request(request,client_address)
        finally:timer.cancel()

    def handle_error(self, request, client_address):
        pass  # Connection races must not emit request content or tracebacks.
