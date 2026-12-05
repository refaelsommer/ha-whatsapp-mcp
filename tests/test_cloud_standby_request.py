import concurrent.futures
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_standby_request import ParentStandbyRequests, StandbyRequestError


class StandbyRequestTests(unittest.TestCase):
    def setUp(self):
        self.allowed = True
        self.now = 1000
        self.authorize = Mock(side_effect=lambda _: self.allowed)
        self.owner = self.make()

    def make(self, role='person-a', **kwargs):
        values = dict(account=role, profile_digest='a'*64, control_token='c'*32,
                      observation_token='o'*32, authorize=self.authorize,
                      clock=lambda: self.now, monotonic=lambda: self.now)
        values.update(kwargs)
        return ParentStandbyRequests(**values)

    def test_parent_binding_rejects_foreign_profile_role_and_closed_owner(self):
        self.owner.verify_binding('person-a','a'*64)
        for role,profile in [('person-b','a'*64),('person-a','b'*64),('person-a',None)]:
            with self.assertRaises(StandbyRequestError):self.owner.verify_binding(role,profile)
        self.owner.close()
        with self.assertRaises(StandbyRequestError):self.owner.verify_binding('person-a','a'*64)

    def call(self, owner=None, operation='identity', **changes):
        owner = owner or self.owner
        request = dict(operation=operation, nonce='0'*32, account='person-a', profile_digest='a'*64)
        request.update(changes)
        return json.loads(owner.call('c'*32, json.dumps(request).encode()))

    def request(self, owner=None, role='person-a'):
        identity = self.call(owner, account=role)
        return dict(runtime_id=identity['runtime_id'], request_id='request_1',
                    approval_id='approval_1', plan_fingerprint='b'*64, account=role)

    def test_each_role_accepts_once_and_only_parent_can_report_held(self):
        for role in ('person-a', 'person-b', 'gateway'):
            owner = self.make(role)
            request = self.request(owner, role)
            self.assertFalse(owner.event.is_set())
            value = self.call(owner, 'standby', **request)
            self.assertEqual(value['phase'], 'requested'); self.assertTrue(owner.event.is_set())
            self.assertFalse(value['live_barrier_verified']); self.assertFalse(value['execution_authorized'])
            self.assertEqual(self.call(owner, 'status', **request)['phase'], 'requested')
            owner.mark_held(); owner.mark_held()
            self.assertEqual(self.call(owner, 'status', **request)['phase'], 'held')
            owner.event.clear()
            self.assertEqual(self.call(owner, 'standby', **request)['phase'], 'held')
            self.assertFalse(owner.event.is_set())
        self.assertEqual(self.authorize.call_count, 3)

    def test_denied_revoked_or_expired_new_request_does_not_set_event(self):
        request = self.request(); self.allowed = False
        with self.assertRaises(StandbyRequestError): self.call(operation='standby', **request)
        self.assertFalse(self.owner.event.is_set())
        self.allowed = True; self.call(operation='standby', **request); self.allowed = False
        # Reading an already accepted request after revocation does not resume it.
        self.assertEqual(self.call(operation='status', **request)['phase'], 'requested')

    def test_observation_token_and_equal_credential_configuration_are_denied(self):
        raw = json.dumps(dict(operation='identity', nonce='0'*32, account='person-a', profile_digest='a'*64)).encode()
        with self.assertRaises(StandbyRequestError): self.owner.call('o'*32, raw)
        with self.assertRaises(StandbyRequestError): self.make(control_token='o'*32)
        self.authorize.assert_not_called(); self.assertFalse(self.owner.event.is_set())

    def test_role_profile_runtime_and_conflicting_requests_are_denied(self):
        request = self.request()
        for changes in ({'account':'person-b'}, {'profile_digest':'c'*64}, {'runtime_id':'0'*64}):
            with self.assertRaises(StandbyRequestError):
                self.call(operation='standby', **dict(request, **changes))
        self.authorize.assert_not_called()
        self.call(operation='standby', **request)
        for field, value in (('request_id','other'), ('approval_id','other'), ('plan_fingerprint','c'*64)):
            for operation in ('standby','status'):
                with self.assertRaises(StandbyRequestError):
                    self.call(operation=operation, **dict(request, **{field:value}))
        self.assertEqual(self.authorize.call_count, 1)

    def test_restart_invalidates_old_request_and_does_not_replay(self):
        request = self.request(); self.call(operation='standby', **request)
        replacement = self.make()
        self.assertNotEqual(self.request(replacement)['runtime_id'], request['runtime_id'])
        for operation in ('standby','status'):
            with self.assertRaises(StandbyRequestError): self.call(replacement, operation, **request)
        self.assertFalse(replacement.event.is_set())

    def test_missing_status_and_remote_transition_operations_are_denied(self):
        request = self.request()
        for operation in ('status','held','resume','release','mark_held','cancel'):
            with self.assertRaises(StandbyRequestError): self.call(operation=operation, **request)
        with self.assertRaises(StandbyRequestError): self.owner.mark_held()
        self.assertFalse(self.owner.event.is_set())

    def test_failure_and_close_never_reset_or_resurrect_request(self):
        request = self.request(); self.call(operation='standby', **request)
        self.owner.mark_held(); self.owner.mark_failed()
        self.assertEqual(self.call(operation='standby', **request)['phase'], 'failed')
        with self.assertRaises(StandbyRequestError): self.owner.mark_held()
        self.owner.close(); self.owner.close()
        self.assertTrue(self.owner.event.is_set())
        for operation in ('standby','status'):
            with self.assertRaises(StandbyRequestError): self.call(operation=operation, **request)
        with self.assertRaises(StandbyRequestError): self.call()

    def test_simultaneous_identical_retries_authorize_and_signal_once(self):
        request = self.request()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            values = list(pool.map(lambda _: self.call(operation='standby', **request), range(16)))
        self.assertTrue(all(value == values[0] for value in values))
        self.assertEqual(self.authorize.call_count, 1)

    def test_lost_response_reconciles_without_authorizing_a_replacement(self):
        request = self.request()
        # The response is deliberately discarded, as with transport acknowledgement loss.
        self.call(operation='standby', **request)
        self.assertEqual(self.call(operation='status', **request)['phase'], 'requested')
        self.assertEqual(self.authorize.call_count, 1)

    def test_competing_requests_have_exactly_one_winner(self):
        request = self.request()
        def attempt(request_id):
            try:
                return self.call(operation='standby', **dict(request, request_id=request_id))
            except StandbyRequestError:
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ('first', 'second')))
        self.assertEqual(sum(value is not None for value in results), 1)
        self.assertEqual(self.authorize.call_count, 1)

    def test_authorizer_cannot_mutate_the_retained_request_through_its_copy(self):
        request = self.request()
        def authorize(value):
            value['request_id'] = 'changed'
            return True
        self.owner._authorize = authorize
        self.call(operation='standby', **request)
        self.assertEqual(self.call(operation='status', **request)['request_id'], 'request_1')

    def test_authorizer_exception_slow_result_or_closed_owner_cannot_signal(self):
        for mode in ('exception','slow','closed','non_boolean'):
            owner = self.make(); request = self.request(owner)
            def authorize(value):
                if mode == 'exception': raise RuntimeError('PRIVATE fixture detail')
                if mode == 'slow': self.now += 6
                if mode == 'closed': owner.close()
                return 1 if mode == 'non_boolean' else True
            owner._authorize = authorize
            with self.assertRaisesRegex(StandbyRequestError, '^Parent standby request unavailable or denied$'):
                self.call(owner, 'standby', **request)
            self.assertFalse(owner.event.is_set())

    def test_malformed_input_and_untrusted_evidence_fields_are_denied(self):
        request = self.request()
        for values in ({'nonce':True}, {'request_id':''}, {'approval_id':[]},
                       {'execution_authorized':True}, {'held':True}, {'account':None}):
            with self.assertRaises(StandbyRequestError): self.call(operation='standby', **dict(request, **values))
        for raw in (b'{"operation":"identity","operation":"standby"}', b'x'*16385, b'null'):
            with self.assertRaises(StandbyRequestError): self.owner.call('c'*32, raw)
        self.authorize.assert_not_called(); self.assertFalse(self.owner.event.is_set())


if __name__ == '__main__': unittest.main()
