import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import AccountObservationRPC,AccountObservationClient
from cloud_artifact_check import COMPONENTS
from cloud_remote_preservation import RemotePreservationCollector,RemotePreservationError
from supervisor_preservation import BOOL_FIELDS,NULLABLE_FIELDS


class RemotePreservationTests(unittest.TestCase):
    def setUp(self):
        self.bindings={r:dict(slug='fixture_'+r.replace('-','_'),repository='fixture_repo') for r in COMPONENTS}
        self.facts={r:dict(inventory_digest='d'*64,maintenance_cycle_digest='e'*64,protected_state_digest=str(i+1)*64,
            maintenance=dict(phase='open',active=0,supervision_active=0,unknown=0,completed=0)) for i,r in enumerate(COMPONENTS)}
        self.host_calls=[];self.account_calls=[];self.clients={};self.mode=None
        for i,role in enumerate(COMPONENTS):
            def read(role=role):
                self.account_calls.append(role)
                value=copy.deepcopy(self.facts[role])
                # Valid counter drift is not configuration drift or approval.
                value['maintenance']['active']=len(self.account_calls)
                if self.mode=='local_drift' and len(self.account_calls)>3:value['protected_state_digest']='f'*64
                if self.mode=='inventory_drift' and len(self.account_calls)>3:value['inventory_digest']='f'*64
                return value
            token=chr(97+i)*32;profile=chr(97+i)*64
            rpc=AccountObservationRPC(role,profile,token,read)
            self.clients[role]=AccountObservationClient(role,profile,token,rpc.call)

    def request(self,method,path,payload):
        self.host_calls.append((method,path,payload))
        role=next(r for r in COMPONENTS if path=='/addons/'+self.bindings[r]['slug']+'/info')
        info=dict(**self.bindings[role],options={'token':'PRIVATE_HOST_SECRET','allow_send':False},
            **{k:False for k in BOOL_FIELDS},**{k:None for k in NULLABLE_FIELDS},boot='auto',network={})
        if self.mode=='host_drift' and len(self.host_calls)>3:info['watchdog']=True
        if self.mode=='wrong_host':info['slug']='other'
        return json.dumps(dict(result='ok',data=info)).encode()

    def collector(self):return RemotePreservationCollector(self.request,self.bindings,self.clients,b'k'*32)

    def test_two_fresh_passes_compose_redacted_host_and_account_sources(self):
        collector=self.collector();result=collector()
        self.assertEqual(self.account_calls,list(COMPONENTS)*2)
        self.assertEqual(self.host_calls,[('GET','/addons/'+self.bindings[r]['slug']+'/info',None) for r in COMPONENTS]*2)
        self.assertTrue(result['stable_across_reads'])
        self.assertTrue(all(result[k] is False for k in ('source_authenticated','snapshot_complete','maintenance_barrier_verified','execution_authorized')))
        self.assertNotIn('PRIVATE',json.dumps(result));self.assertNotIn('maintenance',result)
        self.assertEqual(len({v['configuration_digest'] for v in result['components'].values()}),3)
        again=collector();self.assertEqual(result['components'],again['components'])
        self.assertEqual(len(self.account_calls),12)  # No cached observation.

    def test_artifact_profile_change_alone_preserves_configuration(self):
        before=self.collector()()['components']
        for role in self.clients:
            facts=copy.deepcopy(self.facts[role])
            rpc=AccountObservationRPC(role,'e'*64,'t'*32,lambda facts=facts:facts)
            self.clients[role]=AccountObservationClient(role,'e'*64,'t'*32,rpc.call)
        after=self.collector()()['components']
        self.assertEqual(before,after)

    def test_maintenance_cycle_changes_do_not_masquerade_as_configuration_drift(self):
        before=self.collector()()['components']
        for role in self.facts:self.facts[role]['maintenance_cycle_digest']='f'*64
        after=self.collector()()['components']
        self.assertEqual(before,after)
        # Preservation deliberately remains insufficient for maintenance approval.
        self.assertFalse(self.collector()()['maintenance_barrier_verified'])

    def test_either_source_drift_denies_without_partial_report(self):
        for mode in ('local_drift','host_drift','inventory_drift'):
            self.mode=mode;self.account_calls.clear();self.host_calls.clear()
            with self.subTest(mode=mode),self.assertRaises(RemotePreservationError) as error:self.collector()()
            self.assertEqual(str(error.exception),'Remote preservation unavailable or changed')

    def test_inventory_change_is_still_configuration_change(self):
        before=self.collector()()['components']
        self.facts['person-a']['inventory_digest']='f'*64
        after=self.collector()()['components']
        self.assertNotEqual(before['person-a'],after['person-a'])
        self.assertEqual(before['person-b'],after['person-b'])
        self.assertEqual(before['gateway'],after['gateway'])

    def test_wrong_host_is_denied_before_account_read(self):
        self.mode='wrong_host'
        with self.assertRaises(RemotePreservationError):self.collector()()
        self.assertEqual(self.account_calls,[])

    def test_wrong_account_missing_or_shared_client_bindings_fail_without_io(self):
        for mutate in (lambda c:c.pop('gateway'),lambda c:c.update({'person-a':c['person-b']}),lambda c:c.update({'person-a':lambda:None})):
            clients=dict(self.clients);mutate(clients)
            with self.assertRaises(RemotePreservationError):RemotePreservationCollector(self.request,self.bindings,clients,b'k'*32)
        self.assertEqual(self.host_calls,[]);self.assertEqual(self.account_calls,[])

    def test_bindings_copied_and_profile_properties_read_only(self):
        collector=self.collector();original=self.bindings
        self.bindings=copy.deepcopy(original)
        original['person-a']['slug']='wrong'
        self.clients.clear()
        self.assertTrue(collector()['stable_across_reads'])
        client=collector._clients['person-a']
        with self.assertRaises(AttributeError):client.account='person-b'
        with self.assertRaises(AttributeError):client.profile_digest='f'*64

    def test_remote_failure_is_not_retried_or_hidden_by_host_success(self):
        role='person-a';original=self.clients[role]
        calls=[]
        def denied(*args):calls.append(True);raise RuntimeError('PRIVATE_ERROR')
        self.clients[role]=AccountObservationClient(role,original.profile_digest,'a'*32,denied)
        with self.assertRaises(RemotePreservationError) as error:self.collector()()
        self.assertNotIn('PRIVATE',str(error.exception));self.assertEqual(calls,[True])
        self.assertEqual(len(self.host_calls),1)


if __name__=='__main__':unittest.main()
