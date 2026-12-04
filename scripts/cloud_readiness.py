"""Offline, disclosure-limited configuration review for the three-app setup.

Read a private JSON snapshot from stdin. Never contacts HA or WhatsApp or changes
configuration. A pass means only the listed static checks passed, not readiness
for live access. Do not paste snapshot contents into chat or source control.
"""
import json
import re
import sys
from urllib.parse import urlsplit


def present(value):
    return isinstance(value, str) and bool(value.strip())


def review(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError('invalid snapshot')
    rows = []

    def check(component, name, ok, action):
        rows.append(dict(component=component, check=name,
                         result='pass' if ok else 'needs_attention',
                         action=None if ok else action))

    def component(name, value):
        installed = isinstance(value, dict)
        check(name, 'installed', installed, 'Install the reviewed app through Home Assistant.')
        value = value if installed else {}
        check(name, 'started', value.get('state') == 'started',
              'Review app state and logs privately; do not restart during an active transfer.')
        options = value.get('options', {})
        return options if isinstance(options, dict) else {}

    gateway = component('gateway', snapshot.get('gateway'))
    accounts = snapshot.get('accounts', {})
    if not isinstance(accounts, dict):
        accounts = {}
    configured = {}
    for account, prefix in [('person-a', 'person_a'), ('person-b', 'person_b')]:
        options = component(account, accounts.get(account))
        configured[account] = options
        check(account, 'direct_route', gateway.get(prefix+'_route_mode') == 'direct',
              'Prepare an owner-approved direct-route cutover; do not replace a working pilot automatically.')
        check(account, 'cloud_endpoint_enabled', options.get('cloud_endpoint_enabled') is True,
              'Configure the reviewed cloud endpoint only after scope approval.')
        token = options.get('cloud_endpoint_token')
        check(account, 'gateway_account_token_match', present(token) and token == gateway.get(prefix+'_cloud_token'),
              'Reconcile this account cloud credential privately in gateway and account settings.')
        check(account, 'cloud_credential_separate_from_legacy', present(token) and present(options.get('mcp_token')) and token != options['mcp_token'],
              'Use a separate cloud credential; preserve the existing legacy credential.')
        check(account, 'cloud_policy_present', present(options.get('cloud_endpoint_policy')),
              'Prepare and validate an explicitly approved account/build/catalog-bound policy.')
        try:
            url = urlsplit(gateway.get(prefix+'_cloud_upstream_url', ''))
            valid_url = url.scheme == 'https' and bool(url.hostname) and not url.username and not url.password and not url.query and not url.fragment and url.path == '/cloud/mcp'
        except (ValueError, TypeError, AttributeError):
            valid_url = False
        check(account, 'private_https_route_shape', bool(valid_url),
              'Set the verified HTTPS account endpoint ending /cloud/mcp; no embedded credentials or query.')
        check(account, 'trust_material_present', present(gateway.get(prefix+'_cloud_ca_pem')),
              'Provide this account verified trust material; never disable TLS verification.')
        tunnel = gateway.get(prefix+'_tunnel_id', '')
        check(account, 'tunnel_identity_present', isinstance(tunnel, str) and bool(re.fullmatch(r'tunnel_[a-f0-9]{32}', tunnel)),
              'Select the existing account tunnel identity; do not recreate it automatically.')
        check(account, 'runtime_credential_present', present(gateway.get(prefix+'_runtime_key')),
              'Configure the authorized tunnel runtime credential privately.')
        check(account, 'pilot_write_worker_disabled', gateway.get(prefix+'_write_enabled', False) is False,
              'Reconcile old pilot jobs before an approved direct-route cutover.')
    check('gateway', 'separate_tunnel_identities',
          present(gateway.get('person_a_tunnel_id')) and present(gateway.get('person_b_tunnel_id')) and gateway['person_a_tunnel_id'] != gateway['person_b_tunnel_id'],
          'Preserve separate approved A/B identities in this architecture.')
    a, b = configured['person-a'].get('cloud_endpoint_token'), configured['person-b'].get('cloud_endpoint_token')
    check('gateway', 'separate_account_credentials', present(a) and present(b) and a != b,
          'Use independently provisioned cloud credentials for each account.')
    return dict(scope='offline_configuration_snapshot',
                result='static_checks_pass' if all(r['result'] == 'pass' for r in rows) else 'needs_attention',
                live_access_verified=False, policy_authorization_verified=False,
                version_compatibility_verified=False, checks=rows,
                remaining_checks=['Validate policy account/build/catalog and expiry with the production parser.',
                                  'Review read sources and recipient permissions without changing them.',
                                  'Verify TLS identity and backend identity under approved scope.',
                                  'Obtain independent Dot acceptance for both accounts.'])


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


if __name__ == '__main__':
    try:
        raw = sys.stdin.buffer.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('oversized snapshot')
        report = review(json.loads(raw, object_pairs_hook=unique_pairs))
    except (ValueError, TypeError, RecursionError):
        print('{"result":"invalid_snapshot","live_access_verified":false}')
        raise SystemExit(2)
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report['result'] == 'static_checks_pass' else 2)
