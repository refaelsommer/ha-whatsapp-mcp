from pathlib import Path
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from gateway_routes import gateway_routes
from prepare_cloud_gateway_candidate import prepare_gateway


class GatewayRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        if os.environ.get('WA_TEST_TLS_DIRECTORY'):
            cls.ca = (Path(os.environ['WA_TEST_TLS_DIRECTORY']) / 'cert.pem').read_text()
            return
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

    def test_assembled_supervisor_uses_isolated_env_and_cleans_certificates(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'gateway'
            prepare_gateway(Path(__file__).parents[1], output)
            spec = importlib.util.spec_from_file_location('candidate_supervisor_test', output / 'run.py')
            supervisor = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(supervisor)
            options = self.options('a', 3001)
            options.update(self.options('b', 3002))
            for account, tunnel, key in self.accounts():
                options['person_' + account + '_tunnel_id'] = tunnel
                options['person_' + account + '_runtime_key'] = key
            launched, certificate_paths = [], []

            class Child:
                def __init__(self, code=None): self.code = code
                def poll(self): return self.code
                def terminate(self): self.code = 0
                def wait(self, timeout=None): return self.code

            def launch(argv, env=None):
                if argv[0].endswith('tunnel-client'):
                    certificate = Path(argv[argv.index('--ca-bundle') + 1])
                    self.assertTrue(certificate.is_file())
                    certificate_paths.append(certificate)
                    self.assertEqual(set(env), {'CONTROL_PLANE_API_KEY', 'MCP_UPSTREAM_AUTHORIZATION'})
                    child = Child()
                else:
                    # Simulate pilot exit after all children have been started.
                    child = Child(1)
                launched.append((argv, env, child))
                return child

            with patch.object(supervisor, 'load_startup_binding', return_value=None) as startup, \
                    patch.object(supervisor.Path, 'read_text', return_value=json.dumps(options)), \
                    patch.object(supervisor, 'wait_for_server'), \
                    patch.object(supervisor.signal, 'signal'), \
                    patch.object(supervisor.subprocess, 'Popen', side_effect=launch), \
                    patch.dict(os.environ, {'MCP_EXTRA_HEADERS': 'ambient-value-must-not-cross'}):
                self.assertEqual(supervisor.main(), 1)
            startup.assert_called_once_with(Path('/data'),'gateway',{})
            self.assertEqual(len(launched), 3)
            self.assertEqual([child.code for _, _, child in launched[1:]], [0, 0])
            self.assertTrue(all(not path.exists() and not path.parent.exists() for path in certificate_paths))
            self.assertIn('tunnel_' + 'a' * 32, launched[1][0])
            self.assertIn('tunnel_' + 'b' * 32, launched[2][0])
            self.assertEqual(launched[1][1]['MCP_UPSTREAM_AUTHORIZATION'], 'Bearer bearer-' + 'a' * 32)
            self.assertEqual(launched[2][1]['MCP_UPSTREAM_AUTHORIZATION'], 'Bearer bearer-' + 'b' * 32)
            options['person_a_write_enabled'] = True
            with patch.object(supervisor, 'load_startup_binding', return_value=None) as startup, \
                    patch.object(supervisor.Path, 'read_text', return_value=json.dumps(options)), \
                    patch.object(supervisor.subprocess, 'Popen') as popen, \
                    contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(supervisor.main(), 1)
                startup.assert_called_once_with(Path('/data'),'gateway',{})
                popen.assert_not_called()
                self.assertNotIn('bearer-', log.getvalue())


if __name__ == '__main__':
    unittest.main()
