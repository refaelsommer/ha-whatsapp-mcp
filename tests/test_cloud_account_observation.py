import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from cloud_account_observation import AccountObservationRPC, AccountObservationClient, AccountObservationError


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.calls=0;self.now=1000;self.tick=100
        self.facts=dict(inventory_digest='d'*64,maintenance_cycle_digest='e'*64,protected_state_digest='a'*64,maintenance=dict(phase='held',active=0,supervision_active=0,unknown=0,completed=3))
        self.rpc=AccountObservationRPC('person-a','b'*64,'x'*32,self.read,clock=lambda:self.now,monotonic=lambda:self.tick)
    def read(self):self.calls+=1;return copy.deepcopy(self.facts)
    def client(self,request=None,account='person-a',profile='b'*64,token='x'*32):
        return AccountObservationClient(account,profile,token,request or self.rpc.call,clock=lambda:self.now,monotonic=lambda:self.tick)
    def test_bound_read_redaction_and_no_authority(self):
        report=self.client().observe();self.assertEqual(self.calls,1)
        self.assertEqual(report['maintenance'],self.facts['maintenance'])
        self.assertEqual(report['protocol'],5)
        self.assertTrue(all(report[k] is False for k in ('snapshot_complete','live_barrier_verified','execution_authorized')))
        self.assertNotIn('x'*32,json.dumps(report));self.assertNotIn('x'*32,repr(self.rpc))
    def test_held_supervision_counts_are_observed_without_barrier_authority(self):
        for active,unknown in ((1,0),(0,1)):
            self.facts['maintenance'].update(active=active,supervision_active=active,unknown=unknown)
            report=self.client().observe()
            self.assertEqual(report['maintenance'],self.facts['maintenance'])
            self.assertFalse(report['live_barrier_verified']);self.assertFalse(report['execution_authorized'])

    def test_invalid_token_or_operation_never_reads(self):
        for token,body in [('y'*32,dict(operation='observe',nonce='a'*32)),('x'*32,dict(operation='drain',nonce='a'*32)),('x'*32,dict(operation='observe',nonce='a'*32,account='person-b')),('x'*32,dict(operation='observe',nonce='bad'))]:
            with self.assertRaises(AccountObservationError):self.rpc.call(token,json.dumps(body).encode())
        with self.assertRaises(AccountObservationError):self.rpc.call('x'*32,b'{"operation":"observe","operation":"drain","nonce":"'+b'a'*32+b'"}')
        self.assertEqual(self.calls,0)
    def test_account_profile_token_isolation(self):
        for kwargs in ({'account':'person-b'},{'profile':'c'*64},{'token':'y'*32}):
            with self.subTest(kwargs=kwargs),self.assertRaises(AccountObservationError):self.client(**kwargs).observe()
    def test_replay_cannot_satisfy_next_nonce(self):
        saved=[]
        def request(token,body):
            if not saved:saved.append(self.rpc.call(token,body))
            return saved[0]
        client=self.client(request);client.observe()
        with self.assertRaises(AccountObservationError):client.observe()
        self.assertEqual(self.calls,1)
    def test_malformed_and_privilege_promoting_responses_denied(self):
        for field,value in [('protocol',True),('protocol',1),('protocol',2),('protocol',3),('protocol',4),('maintenance_cycle_digest','bad'),('inventory_digest','bad'),('observed_at',999),('snapshot_complete',True),('live_barrier_verified',True),('execution_authorized',True),('nonce','0'*32)]:
            def altered(token,body):
                result=json.loads(self.rpc.call(token,body));result[field]=value
                return json.dumps(result).encode()
            with self.subTest(field=field),self.assertRaises(AccountObservationError):self.client(altered).observe()
        def duplicate(token,body):
            raw=self.rpc.call(token,body)
            return raw[:-1]+b',"protocol":1}'
        with self.assertRaises(AccountObservationError):self.client(duplicate).observe()
    def test_private_extra_fields_counts_and_unproven_barriers_denied(self):
        original=copy.deepcopy(self.facts)
        for mutate in (lambda:self.facts.update(secret='never-return'),lambda:self.facts['maintenance'].update(active=True),lambda:self.facts['maintenance'].update(unknown=-1),lambda:self.facts['maintenance'].update(extra='private')):
            self.facts=copy.deepcopy(original);mutate()
            with self.assertRaises(AccountObservationError) as error:self.client().observe()
            self.assertNotIn('private',str(error.exception))
    def test_clock_changes_and_excessive_read_duration(self):
        def delayed(token,body):
            raw=self.rpc.call(token,body);self.tick+=6;return raw
        with self.assertRaises(AccountObservationError):self.client(delayed).observe()
        self.tick=100
        def backwards(token,body):
            raw=self.rpc.call(token,body);self.now-=1;return raw
        with self.assertRaises(AccountObservationError):self.client(backwards).observe()


    def test_inconsistent_or_missing_supervision_counts_are_denied(self):
        before=copy.deepcopy(self.facts)
        for values in ({'supervision_active':True},{'supervision_active':1},
                       {'active':2,'supervision_active':2},{'supervision_active':-1}):
            self.facts=copy.deepcopy(before);self.facts['maintenance'].update(values)
            with self.assertRaises(AccountObservationError):self.client().observe()
        self.facts=copy.deepcopy(before);del self.facts['maintenance']['supervision_active']
        with self.assertRaises(AccountObservationError):self.client().observe()



if __name__=='__main__':unittest.main()
