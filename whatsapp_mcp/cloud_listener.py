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


from automation_schema import DefinitionError
from cloud_catalog import CHAT_READS
from translation import translate
import voice_outcome
import voice_audio


def read_failure_hint(params, detail=None):
    """Read tools may also be called outside an invocation. Never grant a send here."""
    name = params.get('name')
    if not isinstance(name, str):
        return ''
    account, _, operation = name.partition('__')
    if name != 'context_db_search' and not (
            account in ('person_a', 'person_b', 'paired_phone') and (operation in CHAT_READS or operation in ("transcribe_invocation_audio", "get_invocation_audio"))):
        return ''
    args = params.get('arguments')
    locale = 'he' if isinstance(args, dict) and args.get('language') == 'he' else 'en'
    hint = translate('responder.read_failure', locale)
    code = detail.get('error_code') if isinstance(detail, dict) else None
    if code in ('VIDEO_PREPARING', 'TRANSCRIPTION_PREPARING'):
        return ''
    if code == 'VIDEO_TOO_LARGE':
        return hint + ' ' + translate('responder.video_size', locale)
    if code == 'MEDIA_INLINE_TOO_LARGE':
        return hint + ' ' + translate('responder.inline_size', locale)
    if code == 'VIDEO_SOURCE_UNAVAILABLE':
        return hint + ' ' + translate('responder.video_source', locale)
    return hint


# These messages contain no request values and identify pre-dispatch corrections.
FINISH_VALIDATION_ERRORS = frozenset({
    'Use checkpoint_revision returned by invocation_start',
    'Expected AI-identified final response',
    'Choose one final response or cancellation',
})

START_ERRORS = frozenset({
    'Invocation cleared from queue',
    'Previous responder execution outstanding', 'Invocation already journaled',
    'Unavailable invocation account', 'Unavailable automation', 'Choose one invocation source',
    'Exact invocation source required', 'Existing executor token required',
    'Use a unique invocation executor', 'Invalid executor', 'Invocation operation unavailable',
    'Owner request unavailable in this group', 'Account unavailable', 'Invalid invocation source',
    'Earlier invocation queued', 'Lease unavailable', 'Reconcile outstanding action first',
})


class CloudServer(ThreadingHTTPServer):
    def __init__(self, port, token, catalog, requester_credentials=None, *, host="127.0.0.1", dot=False):
        self.dot = dot
        if not isinstance(token, str) or not token.isascii() or len(token) < 32 or any(c.isspace() for c in token):
            raise ValueError('A private tunnel credential is required')
        self.authorization = ('Bearer ' + token).encode()
        self.extra_principal = None
        manifest = Path(__file__).with_name("config.yaml").read_text()
        self.release = re.search(r'^version: "(\d+\.\d+\.\d+)"$', manifest, re.MULTILINE).group(1)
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
    def log_message(self, *args):
        pass

    def begin_trace(self):
        self.trace_id = uuid4().hex
        self.trace_started = time.monotonic_ns()
        self.trace_auth = 'unchecked'
        self.trace_operation = 'unknown'
        self.trace_preflight = False

    def trace(self, stage, **fields):
        print(json.dumps(dict(event='mcp_request', utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                              request_id=self.trace_id, port=self.server.server_port, stage=stage,
                              authentication=self.trace_auth, operation=self.trace_operation,
                              duration_ms=(time.monotonic_ns()-self.trace_started)//1_000_000,
                              **fields)), flush=True)

    def respond(self, status, body=None):
        data = json.dumps(body).encode() if body is not None else b''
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
            if category in ('INVOCATION_ROUTE_UNAVAILABLE','INVALID_ARGUMENT','WRITE_NOT_GRANTED','SCOPE_OR_INPUT_REJECTED','FINISH_INPUT_INVALID','REQUEST_DENIED','ACCOUNT_SERVICE_UNAVAILABLE'):
                details['category'] = category
            if isinstance(reason, str) and reason in FINISH_VALIDATION_ERRORS:
                details['reason'] = reason
        self.trace('response',http_status=status,**details)
        try:
            self.write_response(status, data)
        except OSError:
            if self.trace_preflight or self.trace_operation.endswith('__invocation_start'):
                self.trace('write_failed')
            raise
        if self.trace_preflight or self.trace_operation.endswith('__invocation_start'):
            self.trace('write_returned')

    def write_response(self, status, data):
        self.send_response(status)
        self.send_header('X-MCP-Request-ID',self.trace_id)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def transfer(self):
        self.begin_trace()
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
        self.begin_trace()
        self.respond(405)

    def do_POST(self):
        self.begin_trace()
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
        if self.headers.get_content_type() != 'application/json':
            return self.respond(415)
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 1024 * 1024:
                return self.respond(413)
            self.connection.settimeout(15)
            req = json.loads(self.rfile.read(length))
        except (ValueError, OSError, RecursionError):
            return self.respond(400)
        if not isinstance(req, dict) or req.get('jsonrpc') != '2.0' or not isinstance(req.get('method'), str):
            return self.respond(400)
        if 'id' not in req:
            return self.respond(202)
        identifier = req['id']
        method = req['method']
        params = req.get('params', {})
        def error(code, message):
            return self.respond(200, {'jsonrpc':'2.0', 'id':identifier, 'error':{'code':code, 'message':message}})
        if not isinstance(params, dict):
            return error(-32602, 'Invalid parameters')
        if method in ('initialize','ping','tools/list'):
            self.trace_operation = method
        elif method == 'tools/call':
            self.trace_operation = 'tools/call'
            for prefix in ('person_a__','person_b__','paired_phone__'):
                for name in ('invocation_start','invocation_finish','account_permissions','write_approved_chat','invocation_finish_status'):
                    if params.get('name') == prefix + name:
                        self.trace_operation = prefix + name
            if isinstance(params.get('name'), str) and params['name'] in voice_outcome.INVOCATION_TOOLS:
                self.trace_operation = params['name']
            if params.get('name') in ('automation_action','automation_lease','context_db_search'):
                self.trace_operation = params['name']
            args = params.get('arguments')
            self.trace_preflight = (self.trace_operation in voice_outcome.DIRECT and
                                    isinstance(args, dict) and args.get('progress_action') == 'preflight')
            if self.trace_preflight:
                self.trace('dispatch', voice_action='preflight')
            elif self.trace_operation.endswith(('__invocation_start','__invocation_finish')):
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
            elif (method == 'tools/call' and self.server.dot and catalog is self.server.catalog
                  and params.get('name') == voice_audio.CHECK['name']):
                self.trace_operation = voice_audio.CHECK['name']
                result = voice_audio.sample(params.get('arguments', {}))
                # Synthetic transport only. Receiving all pages says nothing about
                # private worker admission, local recognition or a specific lease.
                self.trace('voice_fixture', state='last_page' if
                           result['structuredContent']['part_complete'] else 'page')
            elif method == 'tools/call':
                if not voice_outcome.allowed(params.get('name'), self.server.dot):
                    return error(-32602, 'Unsupported audio operation')
                result = catalog.call_tool(params.get('name'), params.get('arguments', {}))
                if self.trace_preflight or self.trace_operation.endswith('__invocation_start'):
                    self.trace('catalog_returned')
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
                    elif self.trace_operation == 'person_a__get_invocation_audio' and detail.get('state') in (
                            'note_accepted', 'note_cancelled'):
                        self.trace('voice_result', state=detail['state'])
                    elif self.trace_operation in voice_outcome.DIRECT and detail.get('state') == 'reported':
                        self.trace('voice_result', state='reported',
                                   report_kind=voice_outcome.report_kind(params.get('arguments') or {}, detail))
                    elif self.trace_operation in voice_outcome.DIRECT and 'audio_base64' in detail:
                        self.trace('voice_result', state='part_ready' if detail.get('part_complete') is True else 'page')
                    elif detail.get('state') == 'preflight':
                        self.trace('voice_result', state='preflight', notice_confirmed=detail.get('notice_confirmed') is True)
                    else:
                        self.trace('voice_result', state='page' if 'next_offset' in detail or 'next_part' in detail or 'next_byte_offset' in detail else 'ready')
                if result.get('isError') is True:
                    hint = read_failure_hint(params, result.get('structuredContent'))
                    if hint:
                        result = {**result, 'content': [*result.get('content', []), {'type':'text', 'text':hint}]}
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
            value = dict(error_code='AUTOMATION_STANDBY',owner=exc.row['owner'],execution_key=exc.row['execution_key'])
            return self.respond(200,{'jsonrpc':'2.0','id':identifier,'result':{'isError':True,'structuredContent':value,
                'content':[{'type':'text','text':json.dumps(value)}]}})
        except DefinitionError as exc:
            return error(-32602, str(exc))
        except ValueError as exc:
            if self.trace_operation.endswith('__invocation_start') and str(exc) in START_ERRORS:
                return error(-32602, str(exc))
            if method == 'tools/call' and self.trace_operation.endswith('__invocation_finish') and str(exc) in FINISH_VALIDATION_ERRORS:
                reason = str(exc)
                result = {'isError': True, 'content': [{'type': 'text', 'text': reason}],
                          'structuredContent': {'error_code': 'FINISH_INPUT_INVALID', 'reason': reason}}
                return self.respond(200, {'jsonrpc': '2.0', 'id': identifier, 'result': result})
            if (method == 'tools/call' and isinstance(params.get('name'), str)
                    and params['name'].endswith(('__invocation_start', '__invocation_finish'))
                    and str(exc) in {'Fresh invocation unavailable', 'Fresh invocation source unavailable',
                                     'Invocation archive unavailable', 'Unverified invocation',
                                     'Invocation send scope unverified', 'Expired or stale executor',
                                     'Invocation outside approved route', 'Shared Write permission required', 'Earlier invocation queued', 'Lease unavailable', 'Reconcile outstanding action first', 'Checkpoint changed',
                                     'Invocation unavailable or requires reconciliation'}):
                return error(-32602, str(exc))
            if params.get('name') == 'scheduled_post_update' and str(exc) in {
                'Scheduled post binding unavailable', 'Scheduled post route unavailable',
                'Scheduled post binding changed', 'Expired or stale executor', 'Scheduled occurrence expired',
                'Scheduled source unverified', 'Scheduled source date mismatch', 'Scheduled change already bound',
                'Reconcile outstanding action first'
            }:
                return error(-32602, str(exc))
            if params.get('name') == 'automation_action' and str(exc) in {
                'Reconcile outstanding action first','Active invocation required','Expired or stale executor',
                'Invalid action key','Invalid automation arguments','Invocation action managed by finish'
            }:
                return error(-32602, str(exc))
            if params.get('name') == 'automation_save' and str(exc) in {
                'Invalid account binding','Route outside declared accounts','Invalid automation definition',
                'Invalid automation key','Invalid automation arguments','Record too large','Use a private HA credential binding',
                'Account binding is immutable; use a new key','Revision conflict or library full','Unavailable automation'
            }:
                return error(-32602, str(exc))
            if self.trace_operation.endswith(('__write_approved_chat','__invocation_finish')) or self.trace_operation == 'automation_action':
                value = dict(error_code='SCOPE_OR_INPUT_REJECTED',reason='The authenticated request failed operation, scope or input validation.')
                return self.respond(200, {'jsonrpc':'2.0','id':identifier,'result':{'isError':True,
                    'structuredContent':value,'content':[{'type':'text','text':json.dumps(value)}]}})
            hint = read_failure_hint(params) if method == 'tools/call' else ''
            return error(-32602, 'Unknown or unauthorized account operation' + ('. ' + hint if hint else ''))
        except (OSError, RuntimeError):
            hint = read_failure_hint(params) if method == 'tools/call' else ''
            if hint:
                return error(-32603, 'Account service unavailable. ' + hint)
            return error(-32603, 'Account service unavailable. Check status before retrying a write.')
        self.respond(200, {'jsonrpc':'2.0', 'id':identifier, 'result':result})
