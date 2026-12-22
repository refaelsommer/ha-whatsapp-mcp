"""Account-local media coordinator boundary; not installed or externally exposed.

The Go MCP bridge will call this Unix socket after cloud authorization. The
controller additionally binds every operation to one immutable account/grant.
Only short upload/control operations run here; provider sends run on workers.
"""
import base64
import binascii
import http.server
import json
import os
from pathlib import Path
import socket
import socketserver
import stat
import struct
import threading

from media_ledger import TransferError
from media_payload import PayloadPool

MAX_BODY = 384 * 1024
REQUEST_TIMEOUT_SECONDS = 2
LISTENER_POLL_SECONDS = 0.05


def _trusted_peer(conn):
    """Only the app registry runs as root. Workers cannot supply this identity."""
    try:
        creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('iII'))
        pid, uid, _ = struct.unpack('iII', creds)
        return pid > 0 and uid == 0
    except (AttributeError, OSError, struct.error):
        return False


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate field')
        result[key] = value
    return result


class MediaRPC:
    PATH = '/call'
    FIELDS = {
        'media_begin': {'request_key'},
        'media_upload_chunk': {'job', 'offset', 'data_base64', 'sha256'},
        'media_commit': {'job'},
        'media_status': {'job'},
        'media_cancel': {'job'},
    }

    def __init__(self, controller):
        self.controller = controller

    def begin(self, args):
        return self.controller.begin(args['request_key'])

    def call(self, envelope):
        if type(envelope) is not dict or set(envelope) != {'tool', 'arguments'}:
            raise TransferError('Invalid media request')
        tool, args = envelope['tool'], envelope['arguments']
        if (not isinstance(tool, str) or tool not in self.FIELDS
                or type(args) is not dict or set(args) != self.FIELDS[tool]):
            raise TransferError('Invalid media request')
        if tool == 'media_begin':
            return self.begin(args)
        job = args['job']
        if not isinstance(job, str) or not 1 <= len(job) <= 128:
            raise TransferError('Invalid media request')
        if tool == 'media_upload_chunk':
            encoded = args['data_base64']
            if (not isinstance(encoded, str) or not encoded
                    or len(encoded) > 4 * ((PayloadPool.MAX_CHUNK + 2) // 3)
                    or type(args['offset']) is not int or args['offset'] < 0):
                raise TransferError('Invalid media chunk')
            try:
                data = base64.b64decode(encoded, validate=True)
            except (ValueError, binascii.Error):
                raise TransferError('Invalid media chunk') from None
            # Reject noncanonical encodings, including nonzero padding bits.
            if base64.b64encode(data).decode('ascii') != encoded:
                raise TransferError('Invalid media chunk')
            return self.controller.upload(job, args['offset'], data, args['sha256'])
        return getattr(self.controller, tool.removeprefix('media_'))(job)


class MediaAdmissionRPC(MediaRPC):
    """Explicit v2 boundary; no automatic upgrade of exact-file pilot sockets.

    The manager checks the declared recipient against trusted account policy.
    Caller input never selects an account, policy, path, URL or deadline.
    """
    PATH = '/v2/call'
    FIELDS = dict(MediaRPC.FIELDS, media_begin={
        'request_key', 'recipient', 'filename', 'mime_type', 'caption', 'size', 'sha256'})

    def call(self, envelope, *, trusted=False):
        if type(envelope) is dict and set(envelope) == {'tool','arguments'}:
            tool, args = envelope['tool'], envelope['arguments']
            if type(args) is dict:
                if tool == 'approved_media_begin':
                    if not trusted or set(args) != self.FIELDS['media_begin']:
                        raise TransferError('Invalid approved media request')
                    return self.controller.begin(args, standing=True)
                # A job identifier is never sufficient for the account worker to
                # upload, dispatch, inspect or cancel a registry-authorized job.
                job = args.get('job')
                if not trusted and isinstance(job, str) and self.controller.ledger.standing_job(job):
                    raise TransferError('Invalid approved media request')
                if getattr(self, 'drive', None):
                    if tool == 'drive_begin' and set(args) == self.FIELDS['media_begin']:
                        return self.drive.begin(args)
                    if tool in ('drive_commit','drive_status','drive_cancel') and set(args) == {'job'}:
                        return getattr(self.drive, tool.removeprefix('drive_'))(job)
        return super().call(envelope)

    def begin(self, args):
        return self.controller.begin(args)


class _Server(socketserver.UnixStreamServer):
    allow_reuse_address = False

    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(REQUEST_TIMEOUT_SECONDS)
        return conn, address

    def handle_error(self, request, client_address):
        # Never print request bytes, payloads or exception details.
        pass


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, format, *args):
        pass

    def do_POST(self):
        try:
            lengths = self.headers.get_all('Content-Length', [])
            if (len(lengths) != 1
                    or not lengths[0].isascii() or not lengths[0].isdigit()
                    or self.headers.get('Transfer-Encoding') is not None
                    or self.headers.get('Content-Type') != 'application/json'):
                return self.respond(400, {'error': 'Invalid media request'})
            size = int(lengths[0])
            if not 0 < size <= MAX_BODY:
                return self.respond(413, {'error': 'Media request too large'})
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError()
            # Consume the bounded body before denying a protocol mismatch, so
            # a normal HTTP client can receive the rejection instead of racing
            # a closed socket while writing its separately sent request body.
            if self.path != self.server.rpc.PATH:
                return self.respond(400, {'error': 'Invalid media request'})
            value = json.loads(raw, object_pairs_hook=unique_object,
                               parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            rpc = self.server.rpc
            if isinstance(rpc, MediaAdmissionRPC):
                result = rpc.call(value, trusted=_trusted_peer(self.connection))
            else:
                result = rpc.call(value)
            self.respond(200, {'result': result})
        except (ValueError, TypeError, RecursionError):
            self.respond(400, {'error': 'Media request denied'})
        except Exception:
            self.respond(503, {'error': 'Media coordinator unavailable'})

    def respond(self, status, value):
        data = json.dumps(value, separators=(',', ':'), allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)


class MediaSocket:
    """Single short-request listener. Private parent must be provisioned by owner.

    Refuse existing sockets rather than unlinking a potentially live listener.
    Crash recovery/removal must be done by the supervisor after ownership checks.
    """
    def __init__(self, path, controller, *, protocol='v1'):
        rpc_type = {'v1': MediaRPC, 'v2': MediaAdmissionRPC}.get(protocol)
        if rpc_type is None:
            raise TransferError('Unsupported media socket protocol')
        self.path = Path(path)
        parent = self.path.parent.lstat()
        if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid()
                or stat.S_IMODE(parent.st_mode) != 0o700):
            raise TransferError('Private media socket directory required')
        self.server = _Server(str(self.path), _Handler, bind_and_activate=False)
        self.inode = None
        self.thread = None
        try:
            self.server.server_bind()
            self.inode = self.path.lstat().st_ino
            os.chmod(self.path, 0o600)
            self.server.rpc = rpc_type(controller)
            self.server.server_activate()
        except Exception:
            self.close()
            raise

    def start(self):
        if self.thread is not None:
            raise TransferError('Media listener already started')
        thread = threading.Thread(target=self.server.serve_forever,
                                  kwargs={'poll_interval': LISTENER_POLL_SECONDS}, daemon=True)
        thread.start()
        self.thread = thread

    def close(self):
        if self.thread is not None:
            self.server.shutdown()
            self.thread.join()
        self.server.server_close()
        if self.inode is None:
            return
        # Only remove our own socket; never a replacement made by another owner.
        try:
            entry = self.path.lstat()
            if stat.S_ISSOCK(entry.st_mode) and entry.st_ino == self.inode:
                self.path.unlink()
        except FileNotFoundError:
            pass
        self.inode = None
