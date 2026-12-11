"""Connect a shared catalog to an existing account's permission-enforcing endpoint."""
import base64
import binascii
import hashlib
import http.client
from ipaddress import ip_address
import json
import re
import ssl
import time
from urllib.parse import urlsplit

from cloud_catalog import AccountEndpoint
from worker_http import WorkerConnection
from accounts import SLOTS
from runtime_config import worker_port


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
        return http.client.HTTPSConnection(self.host, self.port, context=self.context, timeout=30)

    def _exchange(self, method, body, session=None):
        headers = {'Authorization': 'Bearer ' + self.token, 'Content-Type':'application/json',
                   'Accept':'application/json, text/event-stream','MCP-Protocol-Version':'2025-03-26'}
        if session:
            headers['Mcp-Session-Id'] = session
        conn = self.connection()
        try:
            conn.request(method, self.path, json.dumps(body).encode() if body else None, headers)
            response = conn.getresponse()
            if response.status not in (200, 202, 204):
                raise RuntimeError('Scoped account endpoint rejected request')
            raw = response.read(2**21 + 1)
            if len(raw) > 2**21:
                raise RuntimeError('Scoped result too large')
            session = response.getheader('Mcp-Session-Id', session)
            if session is not None and not re.fullmatch(r'[!-~]{1,256}', session):
                raise RuntimeError('Invalid account session')
            if not body or 'id' not in body:
                return None, session
            if response.getheader('Content-Type','').split(';')[0].strip() == 'text/event-stream':
                items = []
                for event in raw.decode().replace('\r\n','\n').split('\n\n'):
                    lines = [line[5:].lstrip(' ') for line in event.splitlines() if line.startswith('data:')]
                    if lines:
                        items.append(json.loads('\n'.join(lines)))
            else:
                items = [json.loads(raw)]
            matches = [item for item in items if isinstance(item, dict) and item.get('jsonrpc') == '2.0'
                       and type(item.get('id')) is int and item['id'] == body['id']]
            if len(matches) != 1 or not isinstance(matches[0].get('result'),dict):
                raise RuntimeError('Scoped account response unavailable')
            return matches[0]['result'], session
        finally:
            conn.close()

    def request(self, method, params):
        session = None
        timings = []
        started = time.monotonic_ns()
        def exchange(stage, *args):
            before = time.monotonic_ns()
            try:
                return self._exchange(*args)
            finally:
                timings.append((stage, (time.monotonic_ns() - before) // 1_000_000))
        try:
            _, session = exchange('initialize', 'POST', {'jsonrpc':'2.0', 'method':'initialize','id':1,
                'params':{'protocolVersion':'2025-03-26','capabilities':{},
                          'clientInfo':{'name':'whatsapp-account-gateway','version':'1'}}})
            exchange('initialized', 'POST', {'jsonrpc':'2.0','method':'notifications/initialized'}, session)
            result, _ = exchange('operation', 'POST', {'jsonrpc':'2.0','method':method,'params':params,'id':2}, session)
            return result
        finally:
            if session:
                try:
                    exchange('close', 'DELETE', None, session)
                except (OSError, RuntimeError, http.client.HTTPException):
                    pass
            if method == 'tools/call':
                print(json.dumps({'event': 'scoped_call_timing', 'unix_ms': time.time_ns() // 1_000_000,
                                  'tool': params['name'], 'stages_ms': dict(timings),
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
                        'description': 'Use base64 for a small recording when the agent cannot accept audio input.'}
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
                    if len(encoded) > 87384:
                        raise ValueError('Base64 audio exceeds 64 KiB')
                    data = base64.b64decode(encoded, validate=True)
                    if len(data) > 65536:
                        raise ValueError('Base64 audio exceeds 64 KiB')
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
        return WorkerConnection(self.ref, timeout=30)


def configured_catalog(routes, profiles=None, approvals=None, library=None, signal_lists=None, source_handlers=None, workers=None):
    from cloud_catalog import CloudCatalog
    if not isinstance(routes, list) or not 1 <= len(routes) <= 10:
        raise ValueError('Expected one to ten scoped routes')
    endpoints = []
    providers = {}
    addresses = set()
    tokens = set()
    for route in routes:
        if not isinstance(route, dict) or set(route) not in (
                {'ref','url','token','ca_pem','tools'}, {'ref','tools'}):
            raise ValueError('Invalid scoped route')
        permitted = route['tools']
        if not isinstance(permitted, list) or not permitted or not all(isinstance(t,str) for t in permitted):
            raise ValueError('Explicit tool grants required')
        if {'edit_transfer_notice', 'set_invocation_reaction'}.intersection(permitted):
            raise ValueError('Internal job-bound operation cannot be published')
        if 'url' in route:
            client = ScopedClient(route['url'], route['token'], route['ca_pem'])
            address = client.host, client.port
        else:
            ref = route['ref']
            if ref not in SLOTS or ref not in (profiles or {}):
                raise ValueError('Native route requires an account policy')
            client = NativeScopedClient(ref, profiles[ref]['token'])
            address = '127.0.0.1', worker_port(ref)
        if address in addresses or client.token in tokens:
            raise ValueError('Overlapping account bindings')
        addresses.add(address)
        tokens.add(client.token)
        endpoint = client.endpoint(route['ref'], permitted)
        if approvals is not None and 'url' not in route:
            from legacy_permissions import guard
            bindings = getattr(approvals,'write_bindings',{}).get(endpoint.ref,{})
            def guarded(name,args,e=endpoint,bindings=bindings):
                if name in ('message_context','group_info','send_message','typing','check_text_send','set_invocation_reaction'):
                    field = {'send_message':'recipient','check_text_send':'canonical_jid'}.get(name,'chat_jid')
                    target = args.get(field)
                    if isinstance(target,str) and target in bindings:
                        from chat_permissions import account_role, state
                        from contextlib import closing
                        with closing(approvals.accounts.connect()) as db:
                            binding = bindings[target]
                            if (approvals.accounts.generation(e.ref)!=binding[1] or e.ref in approvals.accounts.deleting()
                                    or (account_role(db,*binding[:2])!='write' and state(db,binding,'write')!='approved')):
                                raise ValueError('Shared Write permission required')
                if name == 'check_text_send':
                    guard(approvals.accounts,e.ref,'send_message',{'recipient':args.get('canonical_jid')})
                guard(approvals.accounts,e.ref,name,args)
                return e.call_tool(name,args)
            endpoint = AccountEndpoint(endpoint.ref,endpoint.allowed_tools,endpoint.list_tools,guarded)
        if 'approve_invoked_chat' in permitted:
            if approvals is None or 'url' in route:
                raise ValueError('Invoked approvals require an account-local worker')
            tool = {'name': 'approve_invoked_chat',
                    'description': 'Record an owner-authorized invocation chat for bounded reads and text replies. Applies at worker startup.',
                    'inputSchema': {'type': 'object', 'additionalProperties': False,
                                    'required': ['alias', 'approval_ref'], 'properties': {
                                        'alias': {'type': 'string', 'pattern': '^AUTO_[0-9A-F]{24}$'},
                                        'approval_ref': {'type': 'string'}}}}
            upstream = endpoint
            endpoint = AccountEndpoint(upstream.ref, upstream.allowed_tools,
                lambda e=upstream, tool=tool: [*e.list_tools(), tool],
                lambda name, args, e=upstream: approvals.activate(e.ref, args)
                    if name == 'approve_invoked_chat' else e.call_tool(name, args))
        if 'drive_report_upload' in permitted:
            if approvals is None or 'url' in route:
                raise ValueError('Upload reporting requires a native account')
            from upload_progress import UploadProgress
            endpoint = UploadProgress(approvals.accounts).bind(endpoint)
        if 'drive_begin_with_progress' in permitted:
            if approvals is None or 'url' in route:
                raise ValueError('Progress notices require a native account')
            from scoped_progress import bind as bind_progress
            endpoint = bind_progress(endpoint, approvals.accounts, profiles[endpoint.ref].get('notice_edit_key'),
                                     profiles[endpoint.ref].get('notice_fixture'))
        if {'resolve_chat_by_name', 'list_chats', 'search_contacts'}.intersection(permitted):
            if approvals is None or 'url' in route:
                raise ValueError('Named lookup requires an account-local archive')
            from named_chats import bind
            endpoint = bind(endpoint, approvals.profile(endpoint.ref) if getattr(approvals,"write_bindings",{}).get(endpoint.ref) else profiles[endpoint.ref], approvals, workers)
        if {'invocation_start', 'invocation_finish', 'account_permissions', 'manage_invocation_permission'}.intersection(permitted):
            if library is None or approvals is None or 'url' in route:
                raise ValueError('Invocation tools require native worker and automation library')
            from scoped_invocation import bind as bind_invocation
            endpoint = bind_invocation(endpoint, approvals.profile(endpoint.ref), approvals, library, source_handlers, providers)
        if 'list_invocation_names' in permitted:
            if signal_lists is None or 'url' in route:
                raise ValueError('Invocation name discovery requires a native account')
            endpoint = signal_lists.bind_discovery(endpoint, profiles[endpoint.ref].get('signal'))
        if 'url' not in route and approvals is not None:
            import drive_admin
            if drive_admin.REQUIRED <= endpoint.allowed_tools:
                endpoint = drive_admin.bind(endpoint, approvals.accounts)
        endpoints.append(endpoint)
    catalog = CloudCatalog(endpoints, approvals.accounts if approvals else None,
                        [r['ref'] for r in routes if 'url' not in r])
    catalog.invocation_providers = providers
    return catalog
