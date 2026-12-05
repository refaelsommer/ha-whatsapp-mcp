"""Explicit private connection health client; no MCP call or admission change."""
import ipaddress
import json
import secrets
from urllib.parse import urlsplit

from cloud_account_observation import AccountObservationError, _decode, _hex, _token
from cloud_observation_transport import ObservationTransport


class _HealthTransport(ObservationTransport):
    PATH = '/internal/operator-health'
    MAX_RESPONSE = 2048

    def _validate_request(self, body):
        value = _decode(body)
        if type(value) is not dict or set(value) != {'nonce'} or not _hex(value['nonce'],32):
            raise ValueError()

    def _wire_request(self, token, body):
        return 'GET', None, {'Authorization':'Bearer '+token,
            'X-Request-Nonce':_decode(body)['nonce'], 'Accept':'application/json',
            'Accept-Encoding':'identity', 'Connection':'close'}


class OperatorHealthClient:
    """Trusted startup supplies a separate credential and exact private TLS peer.

    Construction performs no network I/O. Every probe uses a new nonce, no retry,
    the inherited whole-request deadline and an exact account/response schema.
    Health is not permission, a held barrier, or a production acceptance result.
    """
    def __init__(self, account, url, ca_pem, token, *, timeout=4):
        try:
            if account not in ('person-a','person-b') or not _token(token):raise ValueError()
            ip=ipaddress.ip_address(urlsplit(url).hostname)
            if not (ip.is_private or ip.is_loopback) or ip.is_unspecified or ip.is_multicast:
                raise ValueError()
            self._transport=_HealthTransport(url,ca_pem,timeout=timeout)
            self._account,self._token=account,token
        except Exception:
            raise AccountObservationError('Invalid private health client binding') from None

    def connection_status(self):
        try:
            nonce=secrets.token_hex(16)
            value=_decode(self._transport(self._token,json.dumps({'nonce':nonce}).encode()))
            fields={'protocol','account','nonce','connected','logged_in','pairing'}
            if (type(value) is not dict or set(value)!=fields or type(value['protocol']) is not int
                    or value['protocol']!=1 or value['account']!=self._account or value['nonce']!=nonce
                    or any(type(value[key]) is not bool for key in ('connected','logged_in','pairing'))):
                raise ValueError()
            return {key:value[key] for key in ('connected','logged_in','pairing')}
        except Exception:
            raise AccountObservationError('Private connection health unavailable') from None
