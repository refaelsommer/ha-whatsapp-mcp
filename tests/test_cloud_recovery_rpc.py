from recovery_directory_fixture import directories as fixture_directories
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_account_recovery import AccountRecoverySource
from cloud_protected_inventory import FEATURES
from cloud_recovery_inventory import recovery_inventory
from cloud_recovery_jobs import RecoveryJobs
from cloud_recovery_rpc import RecoveryRPC, RecoveryRPCError


class RecoveryRPCTests(unittest.TestCase):
    def setUp(self):
        features = dict.fromkeys(FEATURES, False)
        self.profile = recovery_inventory('person-a', features, 'a'*64)['profile_digest']
        source = AccountRecoverySource('/private', 'person-a', features, 'a'*64,
                                       self.profile, b'k'*32, 's'*32)
        self.owner = RecoveryJobs(source)
        self.addCleanup(self.owner.close)
        self.rpc = RecoveryRPC(self.owner, 'r'*32, other_tokens=['t'*32])

    def request(self, operation='begin', **changes):
        value = dict(operation=operation, nonce='a'*32, account='person-a', profile_digest=self.profile)
        if operation == 'begin':
            value.update(request_key='b'*32, maintenance_cycle_digest='c'*64)
        else:
            value['job_id'] = 'd'*32
        value.update(changes)
        return json.dumps(value).encode()

    def test_auth_binding_and_shape_rejected_before_collection(self):
        cases = [(self.request(), 'x'*32),
                 (self.request(account='person-b'), 'r'*32),
                 (self.request(profile_digest='f'*64), 'r'*32),
                 (self.request(path='/secret'), 'r'*32),
                 (self.request(operation='send'), 'r'*32),
                 (b'{"operation":"begin","operation":"status"}', 'r'*32)]
        with patch.object(self.owner, 'begin') as begin:
            for raw, token in cases:
                with self.assertRaisesRegex(RecoveryRPCError, '^Private recovery request unavailable or denied$'):
                    self.rpc.call(token, raw)
            begin.assert_not_called()

    def test_dedicated_token_required(self):
        for token in ('s'*32, 't'*32):
            with self.assertRaises(RecoveryRPCError):
                RecoveryRPC(self.owner, token, other_tokens=['t'*32])

    def test_round_trip_retry_release_and_no_authority(self):
        def collect(source, **kwargs):
            return dict(account=source._account, profile_digest=self.profile,
                        inventory_digest=source._catalog['inventory_digest'],required_directories=fixture_directories(source._catalog),
                        maintenance_cycle_digest='c'*64, observed_at=int(time.time()),
                        required_files={'data/'+p: ({'absent': True} if v['optional'] else
                            dict(size=0, sha256='e'*64)) for p,v in source._catalog['inventory'].items()},
                        stable_across_reads=True, regular_file_coverage_verified=True, inventory_complete=False,
                        recovery_verified=False, execution_authorized=False)
        def call(raw):
            result = json.loads(self.rpc.call('r'*32, raw))
            self.assertEqual(result['nonce'], 'a'*32)
            self.assertIs(result['execution_authorized'], False)
            self.assertIs(result['recovery_verified'], False)
            return result['data']
        with patch.object(AccountRecoverySource, '__call__', collect):
            job = call(self.request())['job_id']
            self.owner._active.join(1)
            self.assertFalse(self.owner._active.is_alive())
            self.assertEqual(call(self.request())['job_id'], job)
            self.assertEqual(call(self.request('status', job_id=job))['state'], 'ready')
            self.assertTrue(call(self.request('result', job_id=job))['manifest']['required_files'])
            self.assertEqual(call(self.request('release', job_id=job)), call(self.request('release', job_id=job)))
            with self.assertRaises(RecoveryRPCError): call(self.request('result', job_id=job))

    def test_unknown_job_generic_and_close_stops_admission(self):
        with self.assertRaises(RecoveryRPCError): self.rpc.call('r'*32, self.request('status'))
        self.rpc.close()
        with self.assertRaises(RecoveryRPCError): self.rpc.call('r'*32, self.request())


if __name__ == '__main__': unittest.main()
