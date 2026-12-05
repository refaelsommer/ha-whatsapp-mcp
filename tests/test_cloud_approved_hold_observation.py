"""Real journal/consent/parent RPC composition; no network or WhatsApp calls."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_account_observation import AccountObservationRPC,AccountObservationClient
from cloud_remote_preservation import RemotePreservationCollector,RemotePreservationError
from cloud_installation_inspection import RemoteInstallationInspection
from cloud_artifact_check import COMPONENTS
import test_cloud_standby_dispatch as standby_fixture


class ApprovedHoldObservationTests(unittest.TestCase):
    def setUp(self):
        self.fixture=standby_fixture.StandbyDispatchTests();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.approve();self.dispatches={}
        self.facts={};self.clients={};self.reads=[];self.change=None
        for role in COMPONENTS:
            sender=self.fixture.dispatcher(role);sender.dispatch()
            self.fixture.parents[role].mark_held();self.dispatches[role]=sender
            self.facts[role]=dict(protected_state_digest='d'*64,inventory_digest='b'*64,
                maintenance_cycle_digest='e'*64,
                maintenance=dict(phase='held',active=0,supervision_active=0,unknown=0,completed=0))
            def read(role=role):
                self.reads.append(role)
                if self.change:self.change(role,len(self.reads))
                return copy.deepcopy(self.facts[role])
            rpc=AccountObservationRPC(role,'a'*64,'t'*32,read)
            self.clients[role]=AccountObservationClient(role,'a'*64,'t'*32,rpc.call)
        bindings={role:dict(slug='fixture_'+role,repository='fixture') for role in COMPONENTS}
        self.collector=RemotePreservationCollector(lambda *args:None,bindings,self.clients,b'k'*32)
        self.fixture.calls.clear()

    def test_acquires_exact_cycle_and_approval_bindings_without_dispatch(self):
        result=self.collector.observe_approved_holds(self.dispatches)
        self.assertEqual(len(self.reads),9)
        self.assertEqual([v['operation'] for v in self.fixture.calls],['status']*6)
        self.assertFalse(result['live_barrier_verified']);self.assertFalse(result['execution_authorized'])
        for role in COMPONENTS:
            self.assertEqual(result['components'][role]['maintenance_cycle_digest'],'e'*64)
            self.assertEqual(result['parent_holds'][role]['runtime_id'],self.dispatches[role].runtime)
            self.assertEqual(result['parent_holds'][role]['approval_id'],'approval')

    def test_expired_or_unheld_parent_never_reads_account_state(self):
        self.fixture.now=1500
        with self.assertRaises(RemotePreservationError):self.collector.observe_approved_holds(self.dispatches)
        self.assertEqual(self.reads,[])
        self.fixture.now=1000;self.fixture.parents['person-a'].mark_failed()
        with self.assertRaises(RemotePreservationError):self.collector.observe_approved_holds(self.dispatches)
        self.assertEqual(self.reads,[])

    def test_revocation_during_reads_denies_complete_report(self):
        def revoke(role,count):
            if count==9:self.fixture.consent.revoke('approval',actor_id='owner')
        self.change=revoke
        with self.assertRaises(RemotePreservationError):self.collector.observe_approved_holds(self.dispatches)

    def test_cycle_change_denies_complete_report(self):
        def cycle(role,count):
            if count==4:self.facts[role]['maintenance_cycle_digest']='f'*64
        self.change=cycle
        with self.assertRaises(RemotePreservationError):self.collector.observe_approved_holds(self.dispatches)

    def test_foreign_role_or_profile_fails_before_io(self):
        wrong=dict(self.dispatches);wrong['person-a']=wrong['person-b']
        with self.assertRaises(RemotePreservationError):self.collector.observe_approved_holds(wrong)
        self.dispatches['person-a'].profile='f'*64
        with self.assertRaises(RemotePreservationError):self.collector.observe_approved_holds(self.dispatches)
        self.assertEqual(self.reads,[]);self.assertEqual(self.fixture.calls,[])

    def test_inspection_brackets_review_with_real_approved_hold_collector(self):
        calls=[]
        def review(*args,**kwargs):calls.append(True);return dict(execution_authorized=False)
        with patch('cloud_installation_inspection.open_preservation_collector',return_value=self.collector), \
             patch('cloud_installation_inspection.collect_rollout_review',side_effect=review):
            provider=RemoteInstallationInspection('/private',lambda:None,object(),{}, {},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='fixture',
                approved_holds=self.dispatches)
            result=provider()
            self.assertEqual(calls,[True]);self.assertEqual(len(self.reads),18)
            self.assertFalse(result['held_account_observations']['execution_authorized'])
            self.fixture.now=1500
            with self.assertRaises(ValueError):provider()
            self.assertEqual(calls,[True])


if __name__=='__main__':unittest.main()
