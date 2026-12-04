from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from direct_tunnel import DirectRoute, prepare_routes


class DirectTunnelTests(unittest.TestCase):
    def route(self, suffix='a', port=3001):
        return DirectRoute('person-' + suffix, 'tunnel_' + suffix * 32,
                           'runtime-' + suffix * 32,
                           f'https://192.0.2.1:{port}/mcp',
                           'bearer-' + suffix * 32, f'/run/credentials/{suffix}.pem')

    def test_account_credentials_never_cross_processes_or_enter_argv(self):
        a, b = self.route(), self.route('b', 3002)
        specs = prepare_routes([a, b])
        for route, other, spec in ((a, b, specs[0]), (b, a, specs[1])):
            self.assertEqual(spec.env['MCP_UPSTREAM_AUTHORIZATION'], 'Bearer ' + route.bearer_token)
            self.assertEqual(spec.env['CONTROL_PLANE_API_KEY'], route.runtime_key)
            self.assertNotIn(other.bearer_token, str(spec.env))
            for secret in (route.bearer_token, route.runtime_key):
                self.assertNotIn(secret, repr(spec))
                self.assertNotIn(secret, repr(route))
                self.assertNotIn(secret, ' '.join(spec.argv))
            self.assertEqual(set(spec.env), {'MCP_UPSTREAM_AUTHORIZATION', 'CONTROL_PLANE_API_KEY'})

    def test_rejects_duplicate_accounts_tunnels_endpoints_and_credentials(self):
        a, b = self.route(), self.route('b', 3002)
        for key in ('account', 'tunnel_id', 'upstream_url', 'bearer_token'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare_routes([a, replace(b, **{key: getattr(a, key)})])

    def test_rejects_insecure_or_ambiguous_routes_without_echoing_secrets(self):
        a = self.route()
        for url in ('http://192.0.2.1:3001/mcp', 'https://host:3001/mcp',
                    'https://192.0.2.1/mcp', 'https://192.0.2.1:3001/other',
                    'https://192.0.2.1:3001/mcp?token=SECRET',
                    'https://SECRET@192.0.2.1:3001/mcp'):
            with self.subTest(url=url), self.assertRaises(ValueError) as error:
                prepare_routes([replace(a, upstream_url=url)])
            self.assertNotIn('SECRET', str(error.exception))
        for change in ({'bearer_token': 'SECRET\r\nInjected: yes'},
                       {'ca_file': '/run/../tmp/a.pem'}, {'runtime_key': ''}):
            with self.assertRaises(ValueError):
                prepare_routes([replace(a, **change)])

    def test_additional_accounts_use_same_transport_without_new_tools(self):
        routes = [self.route(c, 3001 + i) for i, c in enumerate('abcde')]
        self.assertEqual([s.account for s in prepare_routes(routes)],
                         ['person-' + c for c in 'abcde'])

    def test_empty_configuration_fails_closed(self):
        with self.assertRaises(ValueError):
            prepare_routes([])

    def test_dedicated_cloud_endpoint_is_supported(self):
        route = replace(self.route(), upstream_url='https://192.0.2.1:3001/cloud/mcp')
        spec, = prepare_routes([route])
        self.assertIn(route.upstream_url, spec.argv)


if __name__ == '__main__':
    unittest.main()
