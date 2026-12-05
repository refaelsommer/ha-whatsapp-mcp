import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_parent_resume import ParentResumeRequests


class ParentResumeTests(unittest.TestCase):
    def setup_parent(self,account='person-a'):
        value=dict(operation='resume',nonce='0'*32,approval_id='resume',account=account,plan_fingerprint='a'*64,
            profile_digest='b'*64,runtime_id='c'*64,maintenance_id='cycle',evidence_digest='d'*64,request_id='request')
        held=Mock(return_value=dict(account=account,profile_digest='b'*64,runtime_id='c'*64,maintenance_id='cycle',phase='held'))
        authorize=Mock(return_value=True);reserve=Mock(return_value=None)
        parent=ParentResumeRequests(account,'b'*64,'c'*64,'t'*32,'o'*32,held,authorize,reserve)
        return value,held,authorize,reserve,parent

    def call(self,parent,value,token='t'*32):return parent.call(token,json.dumps(value).encode())

    def test_all_accounts_reserve_once_with_exact_retries_and_status(self):
        for account in ('person-a','person-b','gateway'):
            value,held,authorize,reserve,parent=self.setup_parent(account)
            result=self.call(parent,value)
            self.assertEqual(result['phase'],'reserved');self.assertFalse(result['workers_started'])
            self.assertFalse(result['cloud_acceptance_verified'])
            self.assertEqual(self.call(parent,value),result)
            self.assertEqual(self.call(parent,dict(value,operation='status')),result)
            reserve.assert_called_once_with('cycle','d'*64);self.assertEqual(held.call_count,2)
            authorize.assert_called_once()

    def test_scope_token_and_missing_status_do_not_touch_providers(self):
        value,held,authorize,reserve,parent=self.setup_parent()
        for changed in (dict(value,account='person-b'),dict(value,runtime_id='e'*64),dict(value,extra=True),dict(value,operation='status')):
            with self.assertRaises(ValueError):self.call(parent,changed)
        with self.assertRaises(ValueError):self.call(parent,value,token='o'*32)
        held.assert_not_called();authorize.assert_not_called();reserve.assert_not_called()

    def test_changed_hold_or_denied_authorization_never_reserves(self):
        value,held,authorize,reserve,parent=self.setup_parent()
        authorize.return_value=False
        with self.assertRaises(ValueError):self.call(parent,value)
        reserve.assert_not_called()
        authorize.return_value=True
        original=dict(held.return_value)
        held.side_effect=[original,dict(original,maintenance_id='different')]
        with self.assertRaises(ValueError):self.call(parent,value)
        reserve.assert_not_called()

    def test_ambiguous_reservation_is_retained_without_replay(self):
        value,_,_,reserve,parent=self.setup_parent()
        reserve.side_effect=TimeoutError('synthetic acknowledgement loss')
        self.assertEqual(self.call(parent,value)['phase'],'unknown')
        self.assertEqual(self.call(parent,value)['phase'],'unknown')
        reserve.assert_called_once()
        with self.assertRaises(ValueError):self.call(parent,dict(value,request_id='new'))
        parent.close()
        with self.assertRaises(ValueError):self.call(parent,dict(value,operation='status'))

    def test_authorization_mutation_cannot_change_reserved_binding(self):
        value,_,authorize,reserve,parent=self.setup_parent()
        def authorize_mutated(document):
            document.update(maintenance_id='foreign',evidence_digest='f'*64)
            return True
        authorize.side_effect=authorize_mutated
        result=self.call(parent,value)
        self.assertEqual(result['maintenance_id'],'cycle')
        reserve.assert_called_once_with('cycle','d'*64)
