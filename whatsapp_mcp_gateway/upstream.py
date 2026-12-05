"""Bounded HTTPS MCP transport for the future read adapter; not startup-wired."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit


class UpstreamError(ValueError):
    pass


def _decode_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate response field')
            result[key] = value
        return result
    def constant(_):
        raise ValueError('Invalid response number')
    # MCP JSON is UTF-8. Reject duplicate keys at every nesting level and the
    # non-standard NaN/Infinity values accepted by Python's default decoder.
    text = raw if type(raw) is str else raw.decode('utf-8')
    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


class ReadTransport:
    MAX_RESPONSE = 65536
    MAX_REQUEST = 4096
    ARGUMENTS = {'resolve_chat_reference': {'chat_ref'},
                 'recent_messages': {'chat_jid','since','until','limit','include_from_me'}}
    TOOLS = frozenset(ARGUMENTS)

    def __init__(self, url, token, ca_pem, timeout=15):
        try:
            parsed = urlsplit(url)
            if (parsed.scheme != 'https' or parsed.path != '/mcp' or parsed.query
                    or parsed.fragment or parsed.username or parsed.password):
                raise ValueError()
            # Existing HA TLS configuration uses a verified IP SAN. Avoid DNS
            # redirects/rebinding and environment-configured HTTP proxies.
            ipaddress.ip_address(parsed.hostname)
            if not isinstance(token, str) or not re.fullmatch(r'[\x21-\x7e]{32,512}', token):
                raise ValueError()
            if type(timeout) not in (int, float) or not 0 < timeout <= 30:
                raise ValueError()
            context = ssl.create_default_context(cadata=ca_pem)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            self._host, self._port = parsed.hostname, parsed.port or 443
            self._token, self._context, self._timeout = token, context, timeout
        except Exception:
            raise UpstreamError('Invalid upstream configuration') from None

    def _post(self, body, deadline, session=None, method='POST'):
        data = json.dumps(body, separators=(',', ':')).encode()
        if len(data) > self.MAX_REQUEST:
            raise UpstreamError('Upstream request too large')
        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise UpstreamError('Upstream deadline exceeded')
        conn = http.client.HTTPSConnection(self._host, self._port, timeout=remaining, context=self._context)
        expired = threading.Event()
        def abort():
            expired.set()
            if conn.sock:
                try: conn.sock.shutdown(socket.SHUT_RDWR)
                except OSError: pass
        timer = threading.Timer(remaining, abort)
        timer.daemon = True
        timer.start()
        try:
            headers = {'Authorization':'Bearer '+self._token, 'Content-Type':'application/json',
                       'Accept':'application/json, text/event-stream', 'MCP-Protocol-Version':'2025-03-26'}
            if session is not None: headers['Mcp-Session-Id'] = session
            conn.request(method, '/mcp', data, headers)
            response = conn.getresponse()
            if response.status not in (200, 202, 204):
                # Never follow redirects, repeat requests or expose error bodies.
                raise UpstreamError('Upstream request rejected')
            received_session = response.getheader('Mcp-Session-Id')
            if received_session is not None and not re.fullmatch(r'[\x21-\x7e]{1,256}', received_session):
                raise UpstreamError('Invalid upstream session')
            declared = response.getheader('Content-Length')
            if declared is not None and (not declared.isdecimal() or int(declared) > self.MAX_RESPONSE):
                raise UpstreamError('Upstream response too large')
            if response.getheader('Content-Encoding', 'identity') != 'identity':
                raise UpstreamError('Unsupported upstream encoding')
            raw = bytearray()
            while True:
                if expired.is_set() or time.monotonic() >= deadline:
                    raise UpstreamError('Upstream deadline exceeded')
                chunk = response.read1(min(4096, self.MAX_RESPONSE+1-len(raw)))
                if not chunk: break
                raw.extend(chunk)
                if len(raw) > self.MAX_RESPONSE: raise UpstreamError('Upstream response too large')
            if 'id' not in body:
                return None, received_session
            content_type = response.getheader('Content-Type','').split(';')[0].strip()
            if content_type == 'application/json':
                decoded = _decode_json(raw)
            elif content_type == 'text/event-stream':
                candidates = []
                for event in raw.decode('utf-8').replace('\r\n','\n').split('\n\n'):
                    lines = [line[5:].lstrip(' ') for line in event.split('\n') if line.startswith('data:')]
                    if lines:
                        value = _decode_json('\n'.join(lines))
                        if (type(value) is dict and type(value.get('id')) is type(body['id'])
                                and value.get('id') == body['id']): candidates.append(value)
                if len(candidates) != 1: raise UpstreamError('Invalid upstream response')
                decoded = candidates[0]
            else:
                raise UpstreamError('Unsupported upstream response')
            if (not isinstance(decoded,dict) or decoded.get('jsonrpc') != '2.0'
                    or type(decoded.get('id')) is not type(body['id'])
                    or decoded.get('id') != body['id'] or 'error' in decoded
                    or not isinstance(decoded.get('result'),dict)):
                raise UpstreamError('Invalid upstream response')
            return decoded['result'], received_session
        except UpstreamError:
            raise
        except Exception:
            raise UpstreamError('Upstream transport failed') from None
        finally:
            timer.cancel()
            conn.close()

    def call(self, tool, arguments):
        if not isinstance(tool, str) or tool not in self.TOOLS or not isinstance(arguments, dict):
            raise UpstreamError('Upstream tool unavailable')
        # Subclasses define their own closed tool/argument contracts.
        required = self.ARGUMENTS[tool]
        if set(arguments) != required:
            raise UpstreamError('Invalid upstream arguments')
        deadline = time.monotonic()+self._timeout
        session = None
        try:
            initialized, session = self._post({'jsonrpc':'2.0','id':1,'method':'initialize',
                'params':{'protocolVersion':'2025-03-26','capabilities':{},
                          'clientInfo':{'name':'ha-read-gateway','version':'unreleased'}}}, deadline)
            if initialized.get('protocolVersion') != '2025-03-26':
                raise UpstreamError('Unsupported upstream protocol')
            self._post({'jsonrpc':'2.0','method':'notifications/initialized'}, deadline, session)
            result, _ = self._post({'jsonrpc':'2.0','id':2,'method':'tools/call',
                'params':{'name':tool,'arguments':arguments}}, deadline, session)
            if result.get('isError', False) is not False or not isinstance(result.get('structuredContent'),dict):
                raise UpstreamError('Upstream operation failed')
            return result['structuredContent']
        finally:
            if session is not None and time.monotonic() < deadline:
                try: self._post({}, deadline, session, method='DELETE')
                except UpstreamError: pass

    def resolve(self, chat_ref):
        return self.call('resolve_chat_reference', {'chat_ref':chat_ref})

    def recent(self, **query):
        return self.call('recent_messages', query)


class WriteTransport(ReadTransport):
    """Private worker adapter; never expose this raw tool dispatcher to clients."""
    MAX_REQUEST = 16384
    ARGUMENTS = {'check_text_send': {'chat_ref','canonical_jid','reply_to'},
                 'send_message': {'recipient','text','reply_to'}}
    TOOLS = frozenset(ARGUMENTS)

    def preflight(self, **query):
        return self.call('check_text_send', query)

    def send_text(self, **query):
        result = self.call('send_message', query)
        # A response is evidence only for the exact dispatched destination/body.
        # Anything else is ambiguous to the worker, which will not resend it.
        if (result.get('chat_jid') != query['recipient'] or
                result.get('from_me') is not True or result.get('text') != query['text'] or
                not isinstance(result.get('id'), str) or
                not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', result['id'])):
            raise UpstreamError('Invalid upstream send receipt')
        return {'message_id': result['id']}


class AccountHealthTransport(ReadTransport):
    """Opt-in operator probe; no registration, credential discovery or grants.

    A trusted operator must bind the URL/certificate/credential to the intended
    account. Success proves that endpoint's connection metadata at call time,
    not cloud tunnel availability, recipient authorization or media health.
    """
    ARGUMENTS = {'connection_status': set()}
    TOOLS = frozenset(ARGUMENTS)

    def connection_status(self):
        result = self.call('connection_status', {})
        fields = ('connected', 'logged_in', 'pairing')
        if any(type(result.get(key)) is not bool for key in fields):
            raise UpstreamError('Invalid account health response')
        # Discard upstream identifiers and unrelated metadata. False states are
        # valid observations, never transformed into transport success/health.
        return {key: result[key] for key in fields}
