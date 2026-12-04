"""Offline gateway route selection; preserves identities and defaults to pilot."""
from pathlib import Path
import ssl
from urllib.parse import urlsplit

from direct_tunnel import DirectRoute, ProcessSpec, prepare_routes


def gateway_routes(options, accounts, certificate_directory):
    """accounts is the existing supervisor's validated (account,tunnel,key) list.

    certificate_directory must be a fresh private temporary directory owned by
    the supervisor and retained until all children stop. Only public CA material
    is written there; bearer and tunnel credentials go into separate child envs.
    """
    selected, direct = {}, []
    directory = Path(certificate_directory)
    for account, tunnel, key in accounts:
        prefix = 'person_' + account
        mode = options.get(prefix + '_route_mode', 'pilot')
        if mode == 'pilot':
            selected[account] = ProcessSpec('person-' + account, (
                '/usr/local/bin/tunnel-client', 'run', '--control-plane.tunnel-id', tunnel,
                '--mcp.server-url', 'http://127.0.0.1:8090/person-' + account + '/mcp',
                '--mcp.oauth-discovery=disabled', '--control-plane.poll-channel=main',
                '--health.listen-addr', '127.0.0.1:0'), {'CONTROL_PLANE_API_KEY': key})
            continue
        if mode != 'direct':
            raise ValueError('Invalid cloud route mode')
        # Switching routes must not leave an inaccessible pilot worker dispatching
        # old queued writes. Its durable ledger is retained, never reset here.
        if options.get(prefix + '_write_enabled', False) is not False:
            raise ValueError('Disable the account pilot write grant before switching routes')
        url = options.get(prefix + '_cloud_upstream_url', '')
        token = options.get(prefix + '_cloud_token', '')
        ca = options.get(prefix + '_cloud_ca_pem', '')
        if not isinstance(url, str) or urlsplit(url).path != '/cloud/mcp':
            raise ValueError('Direct mode requires the separate cloud endpoint')
        try:
            if not isinstance(ca, str) or len(ca.encode()) > 65536:
                raise ValueError()
            ssl.create_default_context(cadata=ca)
        except (ValueError, ssl.SSLError, TypeError):
            raise ValueError('Invalid cloud upstream certificate') from None
        path = directory / ('person-' + account + '.pem')
        direct.append(DirectRoute('person-' + account, tunnel, key, url, token, str(path)))
    # Validate all direct account bindings before writing any CA file or launching.
    specs = prepare_routes(direct) if direct else ()
    for route, spec in zip(direct, specs):
        account = route.account.removeprefix('person-')
        path = Path(route.ca_file)
        with path.open('x', encoding='utf-8') as output:
            path.chmod(0o600)
            output.write(options['person_' + account + '_cloud_ca_pem'])
        selected[account] = spec
    return tuple(selected[account] for account, _, _ in accounts)
