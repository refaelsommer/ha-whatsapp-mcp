from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from gateway_routes import gateway_routes
from prepare_cloud_gateway_candidate import prepare_gateway


class GatewayRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-keyout', str(root / 'key'), '-out', str(root / 'cert'),
                        '-subj', '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1'],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.ca = (root / 'cert').read_text()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def accounts(self):
        return [(a, 'tunnel_' + a * 32, 'runtime-' + a * 32) for a in ('a', 'b')]

    def options(self, account, port):
        return {'person_' + account + key: value for key, value in {
            '_route_mode': 'direct', '_cloud_upstream_url': f'https://127.0.0.1:{port}/cloud/mcp',
            '_cloud_token': 'bearer-' + account * 32, '_cloud_ca_pem': self.ca}.items()}

    def test_default_pilot_preserves_tunnels_without_certificate_files(self):
        with tempfile.TemporaryDirectory() as directory:
            specs = gateway_routes({}, self.accounts(), directory)
            self.assertEqual(list(Path(directory).iterdir()), [])
            for spec, (account, tunnel, key) in zip(specs, self.accounts()):
                self.assertIn(tunnel, spec.argv)
                self.assertIn('http://127.0.0.1:8090/person-' + account + '/mcp', spec.argv)
                self.assertEqual(spec.env, {'CONTROL_PLANE_API_KEY': key})

    def test_independent_cutover_and_both_direct(self):
        for both in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                options = self.options('a', 3001)
                if both:
                    options.update(self.options('b', 3002))
                specs = gateway_routes(options, self.accounts(), directory)
                self.assertIn('https://127.0.0.1:3001/cloud/mcp', specs[0].argv)
                self.assertEqual(specs[0].env['MCP_UPSTREAM_AUTHORIZATION'], 'Bearer bearer-' + 'a' * 32)
                self.assertEqual((Path(directory) / 'person-a.pem').stat().st_mode & 0o777, 0o600)
                self.assertNotIn('bearer-' + 'a' * 32, str(specs))
                self.assertEqual('MCP_UPSTREAM_AUTHORIZATION' in specs[1].env, both)

    def test_no_legacy_fallback_or_queued_write_overlap(self):
        changes = [{'_write_enabled': True}, {'_cloud_upstream_url': 'https://127.0.0.1:3001/mcp'},
                   {'_cloud_ca_pem': 'PRIVATE_BAD_CERT'}, {'_route_mode': 'unknown'}]
        for change in changes:
            with tempfile.TemporaryDirectory() as directory:
                options = self.options('a', 3001)
                options.update({'person_a' + k: v for k, v in change.items()})
                with self.assertRaises(ValueError) as error:
                    gateway_routes(options, self.accounts(), directory)
                self.assertNotIn('PRIVATE_BAD_CERT', str(error.exception))
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_candidate_supervisor_assembly_keeps_pilot_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'gateway'
            prepare_gateway(Path(__file__).parents[1], output)
            compile((output / 'run.py').read_text(), 'gateway-run.py', 'exec')
            self.assertIn('person_a_route_mode: pilot', (output / 'config.yaml').read_text())
            self.assertIn('person_b_route_mode: pilot', (output / 'config.yaml').read_text())
            self.assertIn('certificates.cleanup()', (output / 'run.py').read_text())
            with self.assertRaises(ValueError):
                prepare_gateway(Path(__file__).parents[1], output)


if __name__ == '__main__':
    unittest.main()
