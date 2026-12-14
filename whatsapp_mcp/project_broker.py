"""Send one authorized source question to the project's configured destination.

The companion checks its configured project after verify_request and reserves
the correlation before dispatch. A valid MAC is not a replay journal. Neither
side should log request bodies, answers, credentials or signature headers.
"""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import hmac
from http.client import HTTPSConnection
from ipaddress import IPv6Address
import json
import re
import secrets
from time import time
from types import MappingProxyType
from urllib.parse import urlsplit

from config_json import unique_fields
from http_response import read_bounded_body
from member_contract import MAX_ANSWER_CHARS


SIGNATURE_HEADER = 'X-Project-Signature'
MAX_QUESTION_CHARS = 8192
MAX_REQUEST_BYTES = MAX_RESPONSE_BYTES = 64 * 1024
MAX_SKEW_SECONDS = 60
TIMEOUT_SECONDS = 45
_PROJECT = re.compile(r'[a-z][a-z0-9_-]{0,63}')
_REFERENCE = re.compile(r'[a-f0-9]{32}')
_BINDINGS = ('project', 'correlation', 'language', 'nonce')
_REQUEST = frozenset((*_BINDINGS, 'timestamp', 'question'))
_RESPONSE = frozenset((*_BINDINGS, 'timestamp', 'question_sha256', 'state', 'answer'))
_REQUEST_DOMAIN = b'project-broker-v1:request\n'
_RESPONSE_DOMAIN = b'project-broker-v1:response\n'


def _require(valid):
    if not valid:
        raise ValueError('Invalid project broker data')


def _key(secret):
    _require(type(secret) is str and re.fullmatch(r'[!-~]{32,}', secret))
    return secret.encode('ascii')


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def _mac(domain, raw, secret):
    return hmac.digest(_key(secret), domain + raw, 'sha256').hex()


def _open(raw, signature, secret, domain, limit):
    _require(type(raw) is bytes and 0 < len(raw) <= limit)
    _require(type(signature) is str and re.fullmatch('[0-9a-f]{64}', signature)
             and hmac.compare_digest(_mac(domain, raw, secret), signature))
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        raise ValueError('Invalid project broker data') from None


def _validate(value, fields):
    _require(type(value) is dict and value.keys() == fields)
    _require(all(type(value[k]) is str for k in _BINDINGS))
    _require(_PROJECT.fullmatch(value['project']) and _REFERENCE.fullmatch(value['correlation'])
             and _REFERENCE.fullmatch(value['nonce'])
             and value['language'] in ('en','he') and type(value['timestamp']) is int
             and abs(int(time()) - value['timestamp']) <= MAX_SKEW_SECONDS)


def _request_digest(request):
    """Hash the source itself, preserving whitespace, case and Unicode normalization."""
    _validate(request, _REQUEST)
    text = request['question']
    _require(type(text) is str and 0 < len(text) <= MAX_QUESTION_CHARS and text.strip()
             and not re.search(r'[\ud800-\udfff]', text))
    return sha256(text.encode('utf-8')).hexdigest()


def _answer(text):
    _require(type(text) is str and 0 < len(text) <= MAX_ANSWER_CHARS and text.strip() == text
             and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]', text))
    return text


def verify_request(raw, signature, secret):
    """Verify the MAC on original bytes before parsing a fresh, closed envelope."""
    value = _open(raw, signature, secret, _REQUEST_DOMAIN, MAX_REQUEST_BYTES)
    _request_digest(value)
    return value


def sign_response(request, answer, secret):
    """Return UTF-8 bytes and a direction-specific MAC for a verified final only."""
    digest = _request_digest(request)
    reply = {key: request[key] for key in _BINDINGS}
    raw = _encode(dict(reply, timestamp=int(time()), question_sha256=digest,
                       state='final', answer=_answer(answer)))
    _require(len(raw) <= MAX_RESPONSE_BYTES)
    return raw, _mac(_RESPONSE_DOMAIN, raw, secret)


@dataclass(frozen=True, repr=False)
class _Route:
    host: str
    port: int
    path: str
    secret: str


def _route(project, settings):
    _require(type(project) is str and _PROJECT.fullmatch(project))
    _require(type(settings) is dict and settings.keys() == {'url', 'secret'})
    url, secret = settings['url'], settings['secret']
    _key(secret)
    _require(type(url) is str and secret not in url and re.fullmatch(r'https://[!-~]{1,2048}', url)
             and not any(ch in url for ch in ('?', '#', '@', '%', '\\')))
    parsed = urlsplit(url)
    host = parsed.hostname or ''
    authority = f'[{host}]' if ':' in host else host
    if parsed.port is not None:
        authority += f':{parsed.port}'
    _require(host and parsed.netloc.lower() == authority and parsed.port != 0)
    # urlsplit validates IPv6 literals. Require simple DNS labels elsewhere.
    _require(':' in host or (len(host) <= 253 and all(
        re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in host.split('.'))))
    path = parsed.path or '/'
    _require(re.fullmatch(r'/[A-Za-z0-9._~/-]*', path) and '//' not in path
             and not {'.', '..'}.intersection(path.split('/')))
    return _Route(host, parsed.port or 443, path, secret)


class ProjectBroker:
    """Immutable destination snapshot. HTTP redirects and retries are never followed."""
    def __init__(self, routes):
        try:
            _require(type(routes) is dict and routes)
            self._routes = MappingProxyType({key: _route(key, cfg) for key, cfg in routes.items()})
            _require(len({r.secret for r in self._routes.values()}) == len(routes))
            # Host case, implicit HTTPS port and empty path are normalized in
            # _route. Compare IPv6 literals by address without resolving DNS.
            destinations = {(IPv6Address(r.host) if ':' in r.host else r.host, r.port, r.path)
                            for r in self._routes.values()}
            _require(len(destinations) == len(routes))
            self.endpoint_digest = sha256(_encode(routes)).hexdigest()
        except ValueError:
            raise ValueError('Invalid project broker configuration') from None

    def __call__(self, project, correlation, question, language):
        request = dict(project=project, correlation=correlation, question=question, language=language,
                       timestamp=int(time()), nonce=secrets.token_hex(16))
        digest = _request_digest(request)
        route = self._routes.get(project)
        _require(route is not None)
        body = _encode(request)
        _require(len(body) <= MAX_REQUEST_BYTES)
        headers = {'Content-Type':'application/json', 'Accept':'application/json',
                   SIGNATURE_HEADER:_mac(_REQUEST_DOMAIN, body, route.secret)}
        try:
            # A dedicated HTTPS connection uses normal CA and hostname verification.
            with closing(HTTPSConnection(route.host, route.port, timeout=TIMEOUT_SECONDS)) as conn:
                conn.request('POST', route.path, body, headers)
                with closing(conn.getresponse()) as response:
                    _require(response.status == 200 and
                             response.getheader('Content-Type', '').partition(';')[0].strip().lower() == 'application/json')
                    signature = response.getheader(SIGNATURE_HEADER)
                    raw = read_bounded_body(response, MAX_RESPONSE_BYTES)
            result = _open(raw, signature, route.secret, _RESPONSE_DOMAIN, MAX_RESPONSE_BYTES)
            _validate(request, _REQUEST)
            _validate(result, _RESPONSE)
            _require(result['state'] == 'final' and type(result['question_sha256']) is str
                     and hmac.compare_digest(result['question_sha256'], digest)
                     and all(hmac.compare_digest(request[k], result[k]) for k in _BINDINGS))
            return _answer(result['answer'])
        except Exception:
            # Errors can contain URLs, provider data or raw header values.
            raise RuntimeError('Project broker answer unavailable') from None
