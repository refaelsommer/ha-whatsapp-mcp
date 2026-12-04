import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT = Path(__file__).parents[1] / 'scripts/cloud_readiness.py'
spec = importlib.util.spec_from_file_location('cloud_readiness', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def fixture():
    gateway = {}
    accounts = {}
    for letter in ('a', 'b'):
        prefix = 'person_' + letter
        token = 'PRIVATE-CLOUD-' + letter
        accounts['person-'+letter] = dict(state='started', options={
            'cloud_endpoint_enabled': True, 'cloud_endpoint_token': token,
            'mcp_token': 'PRIVATE-LEGACY-'+letter, 'cloud_endpoint_policy': 'PRIVATE-POLICY',
            'allowed_recipients': 'PRIVATE-RECIPIENT'})
        gateway.update({prefix+'_route_mode': 'direct', prefix+'_cloud_token': token,
                        prefix+'_cloud_upstream_url': 'https://private-host/cloud/mcp',
                        prefix+'_cloud_ca_pem': 'PRIVATE-CA',
                        prefix+'_tunnel_id': 'tunnel_'+letter*32,
                        prefix+'_runtime_key': 'PRIVATE-RUNTIME'})
    return dict(gateway=dict(state='started', options=gateway), accounts=accounts)


class ReadinessTests(unittest.TestCase):
    def test_static_pass_is_not_access_or_compatibility_claim(self):
        result = module.review(fixture())
        self.assertEqual(result['result'], 'static_checks_pass')
        for key in ('live_access_verified', 'policy_authorization_verified', 'version_compatibility_verified'):
            self.assertFalse(result[key])
        self.assertNotIn('PRIVATE', json.dumps(result))
        self.assertNotIn('private-host', json.dumps(result))

    def test_missing_components_and_malformed_options(self):
        for value in ({}, {'accounts': []}, {'gateway': {'options': []}}):
            self.assertEqual(module.review(value)['result'], 'needs_attention')

    def test_account_mismatch_and_reused_credentials(self):
        original = fixture()
        for field, value in [('person_b_cloud_token', 'WRONG'),
                             ('person_b_tunnel_id', original['gateway']['options']['person_a_tunnel_id']),
                             ('person_a_write_enabled', True)]:
            changed = copy.deepcopy(original)
            changed['gateway']['options'][field] = value
            self.assertEqual(module.review(changed)['result'], 'needs_attention')
        changed = copy.deepcopy(original)
        changed['accounts']['person-a']['options']['cloud_endpoint_token'] = changed['accounts']['person-a']['options']['mcp_token']
        self.assertEqual(module.review(changed)['result'], 'needs_attention')

    def test_unsafe_url_shapes_and_non_boolean_activation(self):
        for url in ('http://private-host/cloud/mcp', 'https://user:PRIVATE@host/cloud/mcp',
                    'https://host/cloud/mcp?token=PRIVATE', 'https://host/legacy', [], 'https://['):
            changed = fixture()
            changed['gateway']['options']['person_a_cloud_upstream_url'] = url
            result = module.review(changed)
            self.assertEqual(result['result'], 'needs_attention')
            self.assertNotIn('PRIVATE', json.dumps(result))
        changed = fixture()
        changed['accounts']['person-a']['options']['cloud_endpoint_enabled'] = 'true'
        self.assertEqual(module.review(changed)['result'], 'needs_attention')

    def test_cli_invalid_input_never_echoes_secrets_or_traceback(self):
        for data in ('{"PRIVATE":', '{"gateway":{},"gateway":{"secret":"PRIVATE"}}', '['*2000):
            result = subprocess.run([sys.executable, str(SCRIPT)], input=data, text=True, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)['result'], 'invalid_snapshot')
            self.assertEqual(result.stderr, '')
            self.assertNotIn('PRIVATE', result.stdout)
