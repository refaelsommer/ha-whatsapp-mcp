"""Offline direct-route candidate; not imported or shipped by the HA app.

This prepares a process specification, not an authorization decision. Activation
requires a separately approved backend scope. No subprocess or network I/O occurs.
"""
from dataclasses import dataclass, field
import ipaddress
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit


@dataclass(frozen=True, repr=False)
class DirectRoute:
    account: str
    tunnel_id: str
    runtime_key: str
    upstream_url: str
    bearer_token: str
    ca_file: str


@dataclass(frozen=True)
class ProcessSpec:
    account: str
    argv: tuple[str, ...]
    # Do not expose credentials through an incidental repr/log of this object.
    env: dict[str, str] = field(repr=False)


def prepare_routes(routes):
    """Prepare independent tunnel processes with no inherited credential env.

    Restrict this candidate to IP-address HTTPS /mcp or /cloud/mcp endpoints. Arbitrary
    caller-controlled routes and additional headers are deliberately unsupported.
    The CA file must be provisioned by the future supervisor before launch.
    """
    routes = tuple(routes)
    seen = {name: set() for name in ('account', 'tunnel_id', 'upstream_url', 'bearer_token')}
    prepared = []
    for route in routes:
        try:
            if not re.fullmatch(r'person-[a-z][a-z0-9-]*', route.account):
                raise ValueError()
            if not re.fullmatch(r'tunnel_[a-z0-9]{32}', route.tunnel_id):
                raise ValueError()
            for secret in (route.runtime_key, route.bearer_token):
                if not isinstance(secret, str) or not 32 <= len(secret) <= 512:
                    raise ValueError()
                if any(ord(c) < 33 or ord(c) > 126 for c in secret):
                    raise ValueError()
            parsed = urlsplit(route.upstream_url)
            ipaddress.ip_address(parsed.hostname)
            if (parsed.scheme != 'https' or parsed.path not in ('/mcp', '/cloud/mcp') or
                    parsed.username is not None or parsed.password is not None or
                    parsed.query or parsed.fragment or not parsed.port):
                raise ValueError()
            ca = PurePosixPath(route.ca_file)
            if not ca.is_absolute() or '..' in ca.parts or not route.ca_file.endswith('.pem'):
                raise ValueError()
            for name, values in seen.items():
                value = getattr(route, name)
                # Normalize equivalent endpoint spellings before isolation checks.
                if name == 'upstream_url':
                    value = (str(ipaddress.ip_address(parsed.hostname)), parsed.port)
                if value in values:
                    raise ValueError()
                values.add(value)
        except (ValueError, TypeError, AttributeError):
            raise ValueError('Invalid or overlapping direct tunnel route configuration') from None
        prepared.append(ProcessSpec(route.account, (
            '/usr/local/bin/tunnel-client', 'run',
            '--control-plane.tunnel-id', route.tunnel_id,
            '--mcp.server-url', route.upstream_url,
            '--mcp.extra-headers', 'Authorization: env:MCP_UPSTREAM_AUTHORIZATION',
            '--ca-bundle', route.ca_file,
            '--mcp.oauth-discovery=disabled',
            '--control-plane.poll-channel=main',
            '--health.listen-addr', '127.0.0.1:0',
        ), {
            'CONTROL_PLANE_API_KEY': route.runtime_key,
            'MCP_UPSTREAM_AUTHORIZATION': 'Bearer ' + route.bearer_token,
        }))
    if not prepared:
        raise ValueError('At least one direct tunnel route is required')
    return tuple(prepared)
