"""Transport for account-qualified MCP calls over verified loopback or pinned HTTPS."""
import base64
import binascii
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import http.client
from ipaddress import ip_address
import json
import re
import ssl
import time
from urllib.parse import urlsplit

from cloud_catalog import AccountEndpoint
from chat_payloads import NATIVE_READS
from config_json import unique_fields
from http_response import ResponseBodyError, ResponseTooLarge, read_bounded_body
from worker_http import WorkerConnection
from responder_context import request_trace, trace_stage


REQUEST_TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
PROTOCOL_VERSION = '2025-03-26'
MAX_INLINE_AUDIO_BYTES = 192 * 1024
MAX_ENCODED_AUDIO_CHARS = 4 * ((MAX_INLINE_AUDIO_BYTES + 2) // 3)

# Scoped wrappers may perform other RPCs on the way to the authorized write.
_worker_handoff = ContextVar('worker_write_handoff', default=None)


@contextmanager
def after_worker_write(ref, operation, arguments, callback):
    """Notify the caller once the exact native operation POST is fully written."""
    token = _worker_handoff.set((ref, {'name': operation, 'arguments': arguments}, callback))
    try:
        yield
    finally:
        _worker_handoff.reset(token)


def audio_document_response(result):
    """Present an Ogg Opus WhatsApp document as playable MCP audio."""
    if result.get('isError') or not isinstance(result.get('content'), list):
        return result
    content = []
    for block in result['content']:
        resource = block.get('resource') if isinstance(block, dict) and block.get('type') == 'resource' else None
        if isinstance(resource, dict) and isinstance(resource.get('mimeType'), str):
            mime = resource['mimeType'].partition(';')[0].strip().lower()
            blob = resource.get('blob')
            if mime == 'audio/ogg' and isinstance(blob, str):
                try:
                    header = base64.b64decode(blob, validate=True)
                except (ValueError, binascii.Error):
                    header = b''
                if header.startswith(b'OggS\x00') and len(header) >= 28:
                    start = 27 + header[26]
                    if header[start:start + 8] == b'OpusHead':
                        content.append({'type': 'audio', 'mimeType': 'audio/ogg', 'data': blob})
                        continue
        content.append(block)
    return {**result, 'content': content}


def _rpc_result(raw, mime, request_id):
    try:
        if mime == 'text/event-stream':
            items = []
            for event in raw.decode().replace('\r\n', '\n').split('\n\n'):
                lines = [line[5:].lstrip(' ') for line in event.splitlines() if line.startswith('data:')]
                if lines:
                    items.append(json.loads('\n'.join(lines), object_pairs_hook=unique_fields))
        else:
            items = [json.loads(raw, object_pairs_hook=unique_fields)]
    except (ValueError, RecursionError):
        # Upstream bytes are neither caller input nor proof of delivery.
        raise RuntimeError('Scoped account response unavailable') from None
    matches = [item for item in items if isinstance(item, dict) and item.get('jsonrpc') == '2.0'
               and type(item.get('id')) is int and item['id'] == request_id]
    if len(matches) != 1 or 'error' in matches[0] or not isinstance(matches[0].get('result'), dict):
        raise RuntimeError('Scoped account response unavailable')
    return matches[0]['result']


class ReadInitializationError(RuntimeError):
    """No tool operation was sent. Only a refused loopback connection is retryable."""
    def __init__(self, reason):
        super().__init__('Worker read initialization failed')
        self.reason = reason


class WorkerResponseTooLarge(RuntimeError):
    """The worker envelope exceeded the transport cap. Execution may already have occurred."""


class InlineMediaTooLarge(WorkerResponseTooLarge):
    """Attachment bytes cannot be returned through this inline channel."""


class ScopedClient:
    path = "/cloud/mcp"
    def __init__(self, url, token, ca_pem):
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.path != '/cloud/mcp' or parsed.query or
                parsed.fragment or parsed.username is not None or parsed.password is not None):
            raise ValueError('A scoped HTTPS account endpoint is required')
        self.host = str(ip_address(parsed.hostname))
        self.port = parsed.port or 443
        if not re.fullmatch(r'[!-~]{32,512}', token):
            raise ValueError('Invalid endpoint credential')
        self.token = token
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.load_verify_locations(cadata=ca_pem)

    def connection(self):
        return http.client.HTTPSConnection(self.host, self.port, context=self.context, timeout=REQUEST_TIMEOUT_SECONDS)

    def _call_headers(self, params):
        return {}

    def _exchange(self, method, body, session=None):
        headers = {'Authorization': 'Bearer ' + self.token, 'Content-Type':'application/json',
                   'Accept':'application/json, text/event-stream','MCP-Protocol-Version':PROTOCOL_VERSION}
        if method == 'POST' and body and body.get('method') == 'tools/call':
            headers.update(self._call_headers(body['params']))
        if session:
            headers['Mcp-Session-Id'] = session
        conn = self.connection()
        try:
            conn.request(method, self.path, json.dumps(body).encode() if body else None, headers)
            if body and body.get('method') == 'tools/call':
                trace_stage('worker_request_written')
            handoff = _worker_handoff.get()
            if (handoff and isinstance(self, NativeScopedClient) and self.ref == handoff[0]
                    and method == 'POST' and body.get('method') == 'tools/call' and body['params'] == handoff[1]):
                _worker_handoff.set(None)
                handoff[2]()
            with conn.getresponse() as response:
                if response.status not in (200, 202, 204):
                    raise RuntimeError('Scoped account endpoint rejected request')
                raw = read_bounded_body(response, MAX_RESPONSE_BYTES)
                session = response.getheader('Mcp-Session-Id', session)
                if session is not None and not re.fullmatch(r'[!-~]{1,256}', session):
                    raise RuntimeError('Invalid account session')
                if not body or 'id' not in body:
                    return None, session
                mime = response.getheader('Content-Type', '').partition(';')[0].strip().lower()
                return _rpc_result(raw, mime, body['id']), session
        except ResponseTooLarge:
            if body and body.get('method') == 'tools/call' and body['params'].get('name') == 'get_media':
                raise InlineMediaTooLarge('Scoped account response unavailable') from None
            raise WorkerResponseTooLarge('Scoped account response unavailable') from None
        except (http.client.HTTPException, ResponseBodyError):
            raise RuntimeError('Scoped account response unavailable') from None
        finally:
            conn.close()

    def request(self, method, params):
        session = None
        timings = []
        failure = {}
        started = time.monotonic_ns()
        def exchange(stage, *args):
            before = time.monotonic_ns()
            try:
                trace_stage('worker_dispatch', phase=stage)
                reply = self._exchange(*args)
                trace_stage('worker_returned', phase=stage)
                return reply
            except (OSError, RuntimeError) as exc:
                reason = ('refused' if isinstance(exc, ConnectionRefusedError) else
                          'timeout' if isinstance(exc, TimeoutError) else
                          'connection' if isinstance(exc, OSError) else 'protocol')
                trace_stage('worker_failed', phase=stage, failure_category=reason)
                if stage != 'close':
                    failure.update(failed_stage=stage, failure_category=reason)
                if (stage == 'initialize' and isinstance(self, NativeScopedClient)
                        and method == 'tools/call' and params.get('name') in NATIVE_READS):
                    raise ReadInitializationError(reason) from None
                raise
            finally:
                timings.append((stage, (time.monotonic_ns() - before) // 1_000_000))
        try:
            _, session = exchange('initialize', 'POST', {'jsonrpc':'2.0', 'method':'initialize','id':1,
                'params':{'protocolVersion':PROTOCOL_VERSION,'capabilities':{},
                          'clientInfo':{'name':'whatsapp-account-gateway','version':'1'}}})
            exchange('initialized', 'POST', {'jsonrpc':'2.0','method':'notifications/initialized'}, session)
            result, _ = exchange('operation', 'POST', {'jsonrpc':'2.0','method':method,'params':params,'id':2}, session)
            if (method == 'tools/call' and params.get('name') == 'drive_begin'
                    and (result.get('structuredContent') or {}).get('error_code') == 'DRIVE_REAUTH_REQUIRED'):
                result['isError'] = True
            if (request_trace.get() and method == 'tools/call'
                    and params.get('name') in ('send_message', 'send_media')):
                detail = result.get('structuredContent') if isinstance(result, dict) else None
                args = params.get('arguments')
                matched = False
                if (isinstance(detail, dict) and not result.get('isError')
                        and isinstance(args, dict) and args.get('recipient')):
                    from invocation_provider import InvocationProvider
                    try:
                        InvocationProvider._receipt(args['recipient'], detail)
                        matched = True
                    except RuntimeError:
                        pass
                trace_stage('worker_receipt', matched=matched)
            return result
        finally:
            if session:
                try:
                    exchange('close', 'DELETE', None, session)
                except (OSError, RuntimeError, http.client.HTTPException):
                    pass
            if method == 'tools/call':
                active = request_trace.get()
                print(json.dumps({'event': 'scoped_call_timing', **({'request_id': active[0]} if active else {}), 'unix_ms': time.time_ns() // 1_000_000,
                                  'tool': params['name'], 'stages_ms': dict(timings), **failure,
                                  'elapsed_ms': (time.monotonic_ns() - started) // 1_000_000}), flush=True)

    def endpoint(self, ref, permitted):
        def discover():
            result = self.request('tools/list', {})
            if result.get('nextCursor') or not isinstance(result.get('tools'),list):
                raise RuntimeError('Incomplete account catalog')
            for tool in result['tools']:
                if tool['name'] == 'get_media':
                    tool['inputSchema']['properties']['audio_output'] = {
                        'type': 'string', 'enum': ['native', 'base64'],
                        'description': 'Use base64 up to 192 KiB. For larger recordings use approved chat media with a verified alias.'}
            return result['tools']
        def call(name, args):
            if name != 'get_media':
                return self.request('tools/call', {'name':name,'arguments':args})
            args = dict(args)
            output = args.pop('audio_output', 'native')
            if output not in ('native', 'base64'):
                raise ValueError('Unsupported audio output')
            result = audio_document_response(self.request('tools/call', {'name':name,'arguments':args}))
            if output == 'native' or result.get('isError'):
                return result
            for block in result.get('content', []):
                if block.get('type') == 'audio':
                    encoded = block['data']
                    if len(encoded) > MAX_ENCODED_AUDIO_CHARS:
                        raise ValueError('Base64 audio exceeds 192 KiB')
                    data = base64.b64decode(encoded, validate=True)
                    if len(data) > MAX_INLINE_AUDIO_BYTES:
                        raise ValueError('Base64 audio exceeds 192 KiB')
                    payload = {'mime_type': block['mimeType'], 'bytes': len(data),
                               'sha256': hashlib.sha256(data).hexdigest(), 'base64': encoded}
                    return {'content': [{'type': 'text', 'text': json.dumps(payload)}]}
            raise ValueError('Requested attachment has no supported audio block')
        return AccountEndpoint(ref, frozenset(permitted), discover, call)


class NativeScopedClient(ScopedClient):
    def __init__(self, ref, token):
        self.ref = ref
        self.token = token

    def connection(self):
        return WorkerConnection(self.ref, timeout=REQUEST_TIMEOUT_SECONDS)
