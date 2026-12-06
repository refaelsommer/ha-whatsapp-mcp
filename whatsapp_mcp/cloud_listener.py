"""Loopback MCP endpoint for one explicitly configured tunnel principal."""
from base64 import b64encode
from pathlib import Path
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


from automation_library import DefinitionError


class CloudServer(ThreadingHTTPServer):
    def __init__(self, port, token, catalog, requester_credentials=None, dot_tokens=None):
        if not isinstance(token, str) or not token.isascii() or len(token) < 32 or any(c.isspace() for c in token):
            raise ValueError('A private tunnel credential is required')
        self.authorization = ('Bearer ' + token).encode()
        self.catalog = catalog
        self.dot_tokens = dot_tokens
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
        super().__init__(('127.0.0.1', port), Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, body=None):
        data = json.dumps(body).encode() if body is not None else b''
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.respond(405)

    def do_POST(self):
        if self.path != '/mcp':
            return self.respond(404)
        if self.headers.get('Origin') is not None:
            return self.respond(403)
        auth = self.headers.get('Authorization', '').encode()
        catalog = next((view for key,view in self.server.principals.items() if hmac.compare_digest(auth,key)), None)
        label = self.server.dot_tokens.identity(auth) if catalog is None and self.server.dot_tokens else None
        if label is not None:
            catalog = self.server.catalog
        if catalog is None:
            return self.respond(401)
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
        try:
            if method == 'initialize':
                versions = ('2025-03-26', '2025-06-18', '2025-11-25')
                requested = params.get('protocolVersion')
                result = {'protocolVersion':requested if requested in versions else versions[-1],
                          'capabilities':{'tools':{}}, 'serverInfo':{'name':'whatsapp-mcp','version':'0.0.1'}}
                if result['protocolVersion'] == '2025-11-25':
                    result['serverInfo'].update(title='WhatsApp MCP Connectivity', icons=[self.server.icon])
            elif method == 'ping':
                result = {}
            elif method == 'tools/list':
                result = {'tools': list(catalog.list_tools())}
                if self.server.dot_tokens:
                    result['tools'].append({'name':'connection_identity','description':'Report how HA authenticated this request and the name of the active API token, when present.', 'inputSchema':{'type':'object','properties':{},'additionalProperties':False}, 'annotations':{'readOnlyHint':True}})
            elif method == 'tools/call':
                if self.server.dot_tokens and params.get('name') == 'connection_identity':
                    if params.get('arguments', {}) != {}:
                        return error(-32602, 'No arguments expected')
                    identity = {'authentication':'named_token','label':label} if label is not None else {'authentication':'configured_credential'}
                    result = {'content':[{'type':'text','text':json.dumps(identity)}]}
                else:
                    result = catalog.call_tool(params.get('name'), params.get('arguments', {}))
            else:
                return error(-32601, 'Method not found')
        except DefinitionError as exc:
            return error(-32602, str(exc))
        except ValueError as exc:
            if (method == 'tools/call' and isinstance(params.get('name'), str)
                    and params['name'].endswith(('__invocation_start', '__invocation_finish'))
                    and str(exc) in {'Fresh invocation unavailable', 'Fresh invocation source unavailable',
                                     'Invocation archive unavailable', 'Unverified invocation',
                                     'Invocation send scope unverified', 'Expired or stale executor',
                                     'Reconcile outstanding action first', 'Checkpoint changed',
                                     'Invocation unavailable or requires reconciliation'}):
                return error(-32602, str(exc))
            if params.get('name') == 'automation_save' and str(exc) in {
                'Invalid account binding','Route outside declared accounts','Invalid automation definition',
                'Invalid automation key','Invalid automation arguments','Record too large','Use a private HA credential binding',
                'Account binding is immutable; use a new key','Revision conflict or library full','Unavailable automation'
            }:
                return error(-32602, str(exc))
            return error(-32602, 'Unknown or unauthorized account operation')
        except (OSError, RuntimeError):
            return error(-32603, 'Account service unavailable. Check status before retrying a write.')
        self.respond(200, {'jsonrpc':'2.0', 'id':identifier, 'result':result})
