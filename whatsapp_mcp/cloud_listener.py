"""Loopback MCP endpoint for one explicitly configured tunnel principal."""
from base64 import b64encode
from datetime import datetime, timezone
from uuid import uuid4
from assignments import Standby
from pathlib import Path
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import time


from tool_failures import START_ERRORS, FINISH_VALIDATION_ERRORS, failure, classify
from cloud_catalog import CHAT_READS
from translation import translate
import voice_outcome
import voice_audio
import audio_transfer
import video_upload
from responder_context import request_trace

NORMAL_REQUEST_BYTES = 1024 * 1024
UPLOAD_SLOT_SECONDS = 5


def read_failure_hint(params, detail=None):
    """Read tools may also be called outside an invocation. Never grant a send here."""
    name = params.get('name')
    if not isinstance(name, str):
        return ''
    account, _, operation = name.partition('__')
    if name != 'context_db_search' and not (
            (account == 'paired_phone' or re.fullmatch(r'person_[a-j]', account)) and (operation in CHAT_READS or operation in ("transcribe_invocation_audio", "get_invocation_audio"))):
        return ''
    args = params.get('arguments')
    locale = 'he' if isinstance(args, dict) and args.get('language') == 'he' else 'en'
    hint = translate('responder.read_failure', locale)
    code = detail.get('error_code') if isinstance(detail, dict) else None
    if code in ('VIDEO_PREPARING', 'TRANSCRIPTION_PREPARING', 'AUDIO_PREPARING'):
        return ''
    if code in ('VIDEO_TOO_LARGE','MEDIA_INLINE_TOO_LARGE') and detail.get('next_step') and detail.get('limit_scope'):
        return ''
    if code == 'VIDEO_TOO_LARGE':
        return hint + ' ' + translate('responder.video_size', locale)
    if code == 'MEDIA_INLINE_TOO_LARGE':
        return hint + ' ' + translate('responder.inline_size', locale)
    if code == 'VIDEO_SOURCE_UNAVAILABLE':
        return hint + ' ' + translate('responder.video_source', locale)
    if code == 'AUDIO_SOURCE_UNAVAILABLE':
        return hint + ' ' + translate('responder.audio_binding', locale)
    return hint


class CloudServer(ThreadingHTTPServer):
    def __init__(self, port, token, catalog, requester_credentials=None, *, host="127.0.0.1", dot=False):
        self.dot = dot
        if not isinstance(token, str) or not token.isascii() or len(token) < 32 or any(c.isspace() for c in token):
            raise ValueError('A private tunnel credential is required')
        self.authorization = ('Bearer ' + token).encode()
        self.extra_principal = None
        from runtime_config import installed_version
        self.release = installed_version()
        self.catalog = catalog
        from cloud_catalog import RequestingAccountCatalog
        self.principals = {self.authorization:catalog}
        if requester_credentials is not None and not isinstance(requester_credentials,dict):
            raise ValueError('Invalid requesting account credentials')
        for ref, binding in (requester_credentials or {}).items():
            if not isinstance(binding,dict) or set(binding) != {'token','generation'}:
                raise ValueError('Invalid requesting account binding')
            secret = binding['token']
            if not isinstance(secret,str) or not secret.isascii() or not secret.isprintable() or len(secret)<32 or any(c.isspace() for c in secret):
                raise ValueError('Invalid requesting account credential')
            bearer = ('Bearer ' + secret).encode()
            if bearer in self.principals:
                raise ValueError('Duplicate requesting account credential')
            self.principals[bearer] = RequestingAccountCatalog(catalog,ref,binding['generation'])
        icon = Path(__file__).with_name('icon.png').read_bytes()
        self.icon = {'src': 'data:image/png;base64,' + b64encode(icon).decode('ascii'), 'mimeType': 'image/png'}
        super().__init__((host, port), Handler)


class Handler(BaseHTTPRequestHandler):
    def reject_envelope(self, length):
        # An unrecognized or oversized body has no trustworthy RPC id or tool.
        # Do not parse unbounded JSON, reflect input or imply a write was attempted.
        self.close_connection = True
        return self.respond(413, dict(
            error_code='REQUEST_SIZE_LIMIT', dispatched=False, automatic_retry=False,
            limit_scope='json_rpc_request', limit_bytes=NORMAL_REQUEST_BYTES, request_bytes=length,
            max_chunk_bytes=video_upload.PAGE_BYTES, max_chunk_request_bytes=video_upload.MAX_REQUEST,
            reason='The request exceeds the normal JSON limit and is not an accepted direct upload page.',
            next_step=('Reduce the serialized request. For image replies keep the original finish, resize the PNG '
                       'and preserve the full checkpoint. Never send separately. Only direct document chunk and probe requests '
                       'may exceed this limit. For a new document only: ' + video_upload.INLINE_UPLOAD_HINT
                       + ' For an existing upload: ' + video_upload.CHUNK_UPLOAD_HINT)))

    def log_message(self, *args):
        pass

    def handle_one_request(self):
        self.begin_trace()
        self.trace('awaiting_headers')
        try:
            super().handle_one_request()
        finally:
            if not self.response_attempted and not getattr(self, 'stream_started', False):
                self.trace('ended_without_response')

    def begin_trace(self):
        self.response_attempted = False
        self.trace_id = uuid4().hex
        self.trace_started = time.monotonic_ns()
        self.trace_auth = 'unchecked'
        self.trace_operation = 'unknown'

    def trace(self, stage, **fields):
        try:
            self._emit_trace(stage, **fields)
        except OSError:
            # A failed diagnostic sink must not change a send outcome.
            pass

    def _emit_trace(self, stage, **fields):
        print(json.dumps(dict(event='mcp_request', utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                              request_id=self.trace_id, port=self.server.server_port, stage=stage,
                              authentication=self.trace_auth, operation=self.trace_operation,
                              duration_ms=(time.monotonic_ns()-self.trace_started)//1_000_000,
                              **fields)), flush=True)

    def respond(self, status, body=None):
        try:
            data = json.dumps(body, allow_nan=False).encode() if body is not None else b''
        except (TypeError, ValueError, RecursionError):
            # Still before headers. Never write a second response on a transport failure.
            if not isinstance(body, dict) or 'result' not in body:
                raise
            body = dict(body, result=failure('INVALID_TOOL_RESPONSE',
                        'The response could not be encoded. Verify the original operation before any retry.'))
            data = json.dumps(body).encode()
        details = {}
        if isinstance(body,dict) and 'error' in body:
            details['rpc_code'] = body['error']['code']
            reason = body['error']['message']
            if reason in START_ERRORS or reason in FINISH_VALIDATION_ERRORS or reason in {'Expired or stale executor','Checkpoint changed','Unverified invocation',
                          'Invocation outside approved route','Unknown or unauthorized account operation',
                          'Invocation unavailable or requires reconciliation','Shared Write permission required',
                          'Invocation send scope unverified','Fresh invocation unavailable'}:
                details['reason'] = reason
        if isinstance(body,dict) and isinstance(body.get('result'),dict) and body['result'].get('isError'):
            details['tool_error'] = True
            reason = body['result'].get('structuredContent', {}).get('reason')
            category = body['result'].get('structuredContent', {}).get('error_code')
            if category in ('INVOCATION_SOURCE_UNVERIFIED','INVOCATION_ROUTE_UNAVAILABLE','INVALID_ARGUMENT','WRITE_NOT_GRANTED','SCOPE_OR_INPUT_REJECTED','FINISH_INPUT_INVALID','FINISH_RECONCILIATION_REQUIRED','REQUEST_DENIED','ACCOUNT_SERVICE_UNAVAILABLE','CHAT_ALIAS_UNRESOLVED','READ_NOT_GRANTED','ATTACHMENT_UNAVAILABLE',
                            'INTERNAL_TOOL_ERROR','INVALID_TOOL_RESPONSE','WORKER_READ_UNAVAILABLE'):
                details['category'] = category
            if isinstance(reason, str) and reason in FINISH_VALIDATION_ERRORS:
                details['reason'] = reason
        if self.trace_operation in ('checkpoint_get', 'automation_get', 'automation_revision') and isinstance(body, dict):
            result = body.get('result') or {}
            if (result.get('structuredContent') or {}).get('found') is False:
                details['category'] = 'NOT_FOUND'
        self.response_attempted = True
        self.trace('response',http_status=status,**details)
        try:
            self._write_response(status, data)
        except OSError:
            self.trace('response_write_failed', http_status=status)
            raise
        self.trace('response_written', http_status=status)

    def _write_response(self, status, data):
        self.send_response(status)
        self.send_header('X-MCP-Request-ID',self.trace_id)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def transfer(self):
        self.close_connection = True
        sync = getattr(self.server.catalog,'context_sync',None)
        if not sync and self.server.extra_principal:
            sync = getattr(getattr(self.server.extra_principal[1],'catalog',None),'context_sync',None)
        if not sync or self.path != '/context-db':
            return self.respond(404)
        try:
            sync.stream(self)
        except (ValueError, OSError, TypeError):
            if not getattr(self,'stream_started',False):
                self.respond(403)

    def do_PUT(self):
        self.transfer()

    def do_GET(self):
        if self.path=='/context-db':
            return self.transfer()
        self.respond(405)

    def do_POST(self):
        received_ms = time.time_ns() // 1_000_000
        if self.path != '/mcp':
            return self.respond(404)
        if self.headers.get('Origin') is not None:
            return self.respond(403)
        auth = self.headers.get('Authorization', '').encode()
        catalog = next((view for key,view in self.server.principals.items() if hmac.compare_digest(auth,key)), None)
        if catalog is None and self.server.extra_principal:
            digest, trial = self.server.extra_principal
            if hmac.compare_digest(hashlib.sha256(auth).hexdigest(),digest):
                catalog = trial
        if catalog is None:
            self.trace_auth = 'invalid' if auth else 'missing'
            return self.respond(401)
        self.trace_auth = 'accepted'
        correlation = {}
        for header, key in (('X-Request-ID', 'edge_id_hash'), ('CF-Ray', 'ray_hash')):
            value = self.headers.get(header)
            if value and re.fullmatch(r'[A-Za-z0-9._:-]{8,128}', value):
                correlation[key] = hashlib.sha256(value.encode('ascii')).hexdigest()[:24]
        self.trace('headers_received', **correlation)
        if self.headers.get_content_type() != 'application/json':
            return self.respond(415)
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.respond(400)
        if len(self.headers.get_all('Content-Length', [])) != 1 or 'Transfer-Encoding' in self.headers:
            return self.respond(400)
        if length <= 0:
            return self.respond(400)
        if length > video_upload.MAX_REQUEST:
            return self.reject_envelope(length)
        large = length > NORMAL_REQUEST_BYTES
        if large and not video_upload.LARGE_SLOT.acquire(timeout=UPLOAD_SLOT_SECONDS):
            return self.respond(429, dict(error_code='UPLOAD_SLOT_BUSY', dispatched=False,
                automatic_retry=False, reason='The large request slot is in use.',
                next_step='Preserve the current job. Check its status and offset. Never replay a send.'))
        try:
            try:
                self.connection.settimeout(15)
                body = self.rfile.read(length)
                if len(body) != length:
                    return self.respond(400)
                req = video_upload.parse_large(body) if large else json.loads(body)
                del body
            except video_upload.InlineEnvelopeTooLarge as exc:
                result = failure('INLINE_UPLOAD_TOO_LARGE', 'The encoded document exceeds the inline request limit.',
                    limit_scope='inline_request', limit_bytes=NORMAL_REQUEST_BYTES, request_bytes=length,
                    max_file_bytes=video_upload.MAX_DOCUMENT_BYTES, max_chunk_bytes=video_upload.PAGE_BYTES,
                    dispatched=False, automatic_retry=False, next_step=video_upload.INLINE_UPLOAD_HINT)
                return self.respond(200, dict(jsonrpc='2.0', id=exc.args[0], result=result))
            except (ValueError, OSError, RecursionError):
                return self.reject_envelope(length) if large else self.respond(400)
            self.trace('body_parsed')
            token = request_trace.set((self.trace_id, self.trace))
            try:
                return self.dispatch_request(req, catalog, received_ms)
            finally:
                request_trace.reset(token)
        finally:
            if large:
                video_upload.LARGE_SLOT.release()

    def dispatch_request(self, req, catalog, received_ms):
        if not isinstance(req, dict) or req.get('jsonrpc') != '2.0' or not isinstance(req.get('method'), str):
            return self.respond(400)
        if 'id' not in req:
            return self.respond(202)
        identifier = req['id']
        method = req['method']
        params = req.get('params', {})
        def error(code, message):
            return self.respond(200, {'jsonrpc':'2.0', 'id':identifier, 'error':{'code':code, 'message':message}})
        def tool_result(result):
            return self.respond(200, {'jsonrpc':'2.0', 'id':identifier, 'result':result})

        if method == 'tools/call' and (not isinstance(params, dict)
                or not isinstance(params.get('name'), str) or not params['name']
                or not isinstance(params.get('arguments', {}), dict)):
            return tool_result(failure('INVALID_ARGUMENT', 'Supply a tool name and an arguments object.'))
        if not isinstance(params, dict):
            return error(-32602, 'Invalid parameters')
        can_probe = catalog is self.server.catalog and audio_transfer.supports_probe(catalog)
        if method in ('initialize','ping','tools/list'):
            self.trace_operation = method
        elif method == 'tools/call':
            self.trace_operation = 'tools/call'
            for prefix in ('person_a__','person_b__','paired_phone__'):
                for name in ('invocation_start','invocation_finish','account_permissions','send_approved_chat_text','send_message','send_media','write_approved_chat','invocation_finish_status',
                             'list_active_chats','search_history','group_info','list_messages','get_approved_chat_media'):
                    if params.get('name') == prefix + name:
                        self.trace_operation = prefix + name
            if isinstance(params.get('name'), str) and params['name'] in voice_outcome.INVOCATION_TOOLS:
                self.trace_operation = params['name']
            if params.get('name') in ('automation_action','automation_lease','context_db_search',
                                      'automation_get','automation_save','automation_revision','automation_list','checkpoint_get'):
                self.trace_operation = params['name']
            self.trace('dispatch')
        try:
            if method == 'initialize':
                versions = ('2025-03-26', '2025-06-18', '2025-11-25')
                requested = params.get('protocolVersion')
                result = {'protocolVersion':requested if requested in versions else versions[-1],
                          'capabilities':{'tools':{}}, 'serverInfo':{'name':'whatsapp-mcp','version':self.server.release}}
                if result['protocolVersion'] == '2025-11-25':
                    result['serverInfo'].update(title='WhatsApp MCP Connectivity', icons=[self.server.icon])
            elif method == 'ping':
                result = {}
            elif method == 'tools/list':
                result = {'tools': [t for t in catalog.list_tools() if voice_outcome.allowed(t['name'], self.server.dot)]}
                if self.server.dot and catalog is self.server.catalog:
                    result['tools'].append(voice_audio.CHECK)
                if can_probe:
                    result['tools'].append(audio_transfer.PROBE)
            elif method == 'tools/call' and can_probe and params.get('name') == audio_transfer.PROBE['name']:
                result = audio_transfer.probe(params.get('arguments'))
            elif (method == 'tools/call' and self.server.dot and catalog is self.server.catalog
                  and params.get('name') == voice_audio.CHECK['name']):
                result = voice_audio.sample(params.get('arguments', {}))
            elif method == 'tools/call':
                if not voice_outcome.allowed(params.get('name'), self.server.dot):
                    return tool_result(failure('REQUEST_DENIED', 'Unsupported audio operation on this connection.'))
                # The shared listener has other principals. Only the authenticated
                # primary Dot catalog is Dot. GrokRuntime binds its own identity.
                from responder_context import caller
                identity = caller.set('dot') if self.server.dot and catalog is self.server.catalog else None
                try:
                    result = catalog.call_tool(params.get('name'), params.get('arguments', {}))
                    self.trace('catalog_returned', tool_error=isinstance(result, dict) and bool(result.get('isError')))
                finally:
                    if identity is not None:
                        caller.reset(identity)
                if (not isinstance(result, dict) or not isinstance(result.get('content', []), list)
                        or not isinstance(result.get('structuredContent', {}), dict)):
                    return tool_result(failure('INVALID_TOOL_RESPONSE',
                        'Invalid service response. Verify the original operation before any retry.'))
                if self.trace_operation in voice_outcome.INVOCATION_TOOLS:
                    detail = result.get('structuredContent') or {}
                    if detail.get('error_code') or result.get('isError'):
                        safe = voice_outcome.outcome(detail)
                        self.trace('voice_result', category=safe['error_code'], state=safe['state'])
                        if safe['state'] == 'failed':
                            # The call returned a terminal application result. No transcript and no retry.
                            result = dict(isError=False, structuredContent=safe, content=[
                                dict(type='text', text=json.dumps(safe)),
                                dict(type='text', text=read_failure_hint(params, safe))])
                    elif self.trace_operation in voice_outcome.DIRECT and detail.get('state') == 'authorized':
                        self.trace('voice_result', state='authorized')
                    elif self.trace_operation in voice_outcome.DIRECT and detail.get('state') == 'reported':
                        self.trace('voice_result', state='reported')
                    elif self.trace_operation in voice_outcome.DIRECT and 'audio_base64' in detail:
                        self.trace('voice_result', state='part_ready' if detail.get('part_complete') is True else 'page')
                    elif detail.get('state') == 'preflight':
                        self.trace('voice_result', state='preflight', notice_confirmed=detail.get('notice_confirmed') is True)
                    else:
                        self.trace('voice_result', state='page' if 'next_offset' in detail or 'next_part' in detail or 'next_byte_offset' in detail else 'ready')
                if self.trace_operation=='context_db_search' and not result.get('isError'):
                    page = result.get('structuredContent',{})
                    args = params.get('arguments',{})
                    self.trace('history_page',filtered=bool(args.get('query')),continued=bool(args.get('offset')),
                               more=page.get('next_offset') is not None)
                if str(params.get('name','')).endswith('__invocation_start'):
                    value = result.get('structuredContent', {})
                    if 'timings' in value:
                        history = getattr(getattr(catalog,'context_sync',None),'service',None)
                        if history is not None and not result.get('isError'):
                            history.attach_owner_context(catalog,params['name'],value)
                        value['timings']['ha_listener_received_utc_ms'] = received_ms
                        result['content'] = [{'type':'text','text':json.dumps(value)}]
            else:
                return error(-32601, 'Method not found')
        except Standby as exc:
            return tool_result(failure('AUTOMATION_STANDBY', 'Another executor owns this routine. Stop.',
                                       owner=exc.row['owner'], execution_key=exc.row['execution_key']))
        except Exception as exc:
            if method != 'tools/call':
                return error(-32603, 'Service unavailable.')
            result = classify(params['name'], exc)
        if method == 'tools/call' and result.get('isError') is True:
            hint = read_failure_hint(params, result.get('structuredContent'))
            if hint:
                result = {**result, 'content': [*result.get('content', []), {'type':'text', 'text':hint}]}
        return tool_result(result)
