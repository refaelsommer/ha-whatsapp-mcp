from contextlib import closing
import concurrent.futures
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_consent import RolloutConsent
from cloud_standby_request import ParentStandbyRequests
from cloud_standby_dispatch import StandbyDispatch, StandbyDispatchError


class StandbyDispatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / 'journal'
        bundles = json.loads(CATALOG.read_text())['bundles']
        self.snapshot = dict(target_bundle=bundles[-1]['id'], components={r:dict(
            installed_version=bundles[0]['components'][r]['version'],
            store_version=bundles[-1]['components'][r]['version'], available=True) for r in COMPONENTS})
        self.bindings = {r:dict(slug='fixture_'+r, configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.now = 1000; self.calls = []; self.lost = False; self.unavailable = False; self.forge = None
        self.parents = {role:ParentStandbyRequests(role, 'a'*64, 'c'*32, 'o'*32,
                        lambda _: True) for role in COMPONENTS}
        self.open(); self.addCleanup(lambda: self.journal.close())

    def open(self):
        self.journal = RolloutJournal(self.directory, self.snapshot, self.bindings, 'arm64')
        self.approval = MaintenanceApproval('approval', self.journal.fingerprint, 'recovery', 900, 1500, True)
        self.consent = RolloutConsent(self.journal, clock=lambda: self.now)

    def approve(self):
        self.consent.record(self.approval, actor_id='owner')

    def dispatcher(self, role='person-a', profile='a'*64):
        parent = self.parents[role]
        identity = json.loads(parent.call('c'*32, json.dumps(dict(operation='identity',
            nonce='0'*32, account=role, profile_digest='a'*64)).encode()))
        def exchange(body):
            self.calls.append(dict(body))
            if body['operation'] == 'standby':
                # An independent connection must see the committed claim before I/O.
                with closing(sqlite3.connect(self.directory/'rollout.sqlite3')) as db:
                    phase = db.execute('SELECT phase FROM standby_intents WHERE request_id=?',
                                       (body['request_id'],)).fetchone()[0]
                self.assertEqual(phase, 'claimed')
            if self.unavailable: raise OSError('PRIVATE transport fixture')
            value = json.loads(parent.call('c'*32, json.dumps(body).encode()))
            if self.lost and body['operation'] == 'standby': raise OSError('lost acknowledgement')
            if self.forge: value.update(self.forge)
            return value
        return StandbyDispatch(self.journal, self.approval, self.consent, role, profile,
                               identity['runtime_id'], exchange)

    def test_all_roles_commit_before_send_and_reconcile_parent_progress(self):
        self.approve()
        for role in COMPONENTS:
            sender = self.dispatcher(role)
            self.assertEqual(sender.dispatch()['phase'], 'requested')
            self.parents[role].mark_held()
            value = sender.reconcile()
            self.assertEqual(value['phase'], 'held'); self.assertTrue(value['observed_now'])
            self.assertFalse(value['live_barrier_verified']); self.assertFalse(value['execution_authorized'])
            historical = sender.dispatch()
            self.assertEqual(historical['result'], 'standby_intent_exists')
            self.assertFalse(historical['observed_now'])
        self.assertEqual([v['operation'] for v in self.calls], ['standby','status']*3)

    def test_missing_revoked_and_expired_consent_never_dispatch(self):
        sender = self.dispatcher()
        self.assertEqual(sender.dispatch()['result'], 'maintenance_approval_inactive')
        self.approve(); self.now = 1500
        self.assertEqual(sender.dispatch()['result'], 'maintenance_approval_inactive')
        self.now = 1000; self.consent.revoke('approval', actor_id='owner')
        self.assertEqual(sender.dispatch()['result'], 'maintenance_approval_inactive')
        self.assertEqual(self.calls, [])

    def test_lost_receipt_restart_and_repeated_dispatch_never_resend(self):
        self.approve(); sender = self.dispatcher(); self.lost = True
        self.assertEqual(sender.dispatch()['phase'], 'unknown')
        self.journal.close(); self.open(); sender = self.dispatcher()
        self.assertEqual(sender.dispatch()['result'], 'standby_intent_exists')
        self.now = 1600  # Reading the existing request is allowed after consent expiry.
        self.assertEqual(sender.reconcile()['phase'], 'requested')
        self.assertEqual([v['operation'] for v in self.calls], ['standby','status'])
        self.assertEqual(self.calls[0]['request_id'], self.calls[1]['request_id'])

    def test_process_loss_after_claim_is_unknown_without_network(self):
        self.approve(); sender = self.dispatcher(); sender.dispatch()
        with self.journal.db: self.journal.db.execute("UPDATE standby_intents SET phase='claimed'")
        self.journal.close(); self.open(); sender = self.dispatcher()
        self.assertEqual(sender.dispatch()['phase'], 'unknown')
        self.assertEqual(len(self.calls), 1)

    def test_replacement_parent_cannot_bypass_unresolved_old_intent(self):
        self.approve(); old = self.dispatcher(); old.dispatch()
        self.parents['person-a'] = ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda _:True)
        replacement = self.dispatcher()
        self.assertEqual(replacement.dispatch()['result'], 'earlier_standby_requires_review')
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(replacement.reconcile()['result'], 'standby_intent_missing')

    def test_explicit_new_parent_binding_after_known_hold_is_separate_intent(self):
        self.approve(); old = self.dispatcher(); old.dispatch()
        self.parents['person-a'].mark_held(); old.reconcile()
        self.parents['person-a'] = ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda _:True)
        self.assertEqual(self.dispatcher().dispatch()['phase'], 'requested')
        sends = [v for v in self.calls if v['operation']=='standby']
        self.assertNotEqual(sends[0]['runtime_id'], sends[1]['runtime_id'])
        self.assertNotEqual(sends[0]['request_id'], sends[1]['request_id'])

    def test_unavailable_status_keeps_history_without_current_hold_claim(self):
        self.approve(); sender=self.dispatcher(); sender.dispatch()
        self.parents['person-a'].mark_held(); sender.reconcile(); self.unavailable=True
        value=sender.reconcile()
        self.assertEqual(value['result'],'standby_status_unavailable')
        self.assertEqual(value['phase'],'held'); self.assertFalse(value['observed_now'])
        self.assertEqual(sender.dispatch()['result'],'standby_intent_exists')

    def test_foreign_or_regressed_response_is_not_recorded(self):
        self.approve(); sender=self.dispatcher(); sender.dispatch()
        for forged in ({'runtime_id':'0'*64}, {'nonce':'0'*32}, {'account':'person-b'},
                       {'request_id':'foreign'}, {'execution_authorized':True}, {'protocol':True}):
            self.forge=forged
            self.assertEqual(sender.reconcile()['result'],'standby_status_unavailable')
        self.forge=None; self.parents['person-a'].mark_failed(); sender.reconcile()
        self.forge={'phase':'held'}
        self.assertEqual(sender.reconcile()['phase'],'failed')

    def test_concurrent_dispatchers_share_one_durable_intent(self):
        self.approve(); senders=[self.dispatcher(),self.dispatcher()]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda sender:sender.dispatch(),senders))
        self.assertEqual(len(self.calls),1)
        self.assertEqual({v['result'] for v in results},{'standby_response_recorded','standby_intent_exists'})

    def test_profile_drift_and_storage_failure_do_not_fall_back_to_memory(self):
        self.approve(); sender=self.dispatcher(); sender.dispatch()
        with self.assertRaises(StandbyDispatchError): self.dispatcher(profile='b'*64).dispatch()
        self.journal.close()
        with self.assertRaises(StandbyDispatchError): sender.dispatch()
        self.assertEqual(len(self.calls),1)

    def test_expiry_after_commit_prevents_send_and_does_not_reset_claim(self):
        self.approve(); sender=self.dispatcher()
        with patch.object(self.consent,'is_active',side_effect=[True,False]):
            self.assertEqual(sender.dispatch()['phase'],'unknown')
        self.assertEqual(self.calls,[])
        self.assertEqual(sender.dispatch()['result'],'standby_intent_exists')

    def test_bad_or_late_acknowledgement_requires_read_only_reconciliation(self):
        self.approve(); sender=self.dispatcher(); self.forge={'live_barrier_verified':True}
        self.assertEqual(sender.dispatch()['phase'],'unknown')
        self.forge=None
        with patch.object(sender,'_monotonic',side_effect=[100,106]):
            self.assertEqual(sender.reconcile()['result'],'standby_status_unavailable')
        self.assertEqual(sender.reconcile()['phase'],'requested')
        self.assertEqual([v['operation'] for v in self.calls],['standby','status','status'])

    def test_current_hold_requires_existing_exact_intent_and_fresh_held_status(self):
        self.approve();sender=self.dispatcher()
        with self.assertRaises(StandbyDispatchError):sender.observe_approved_hold()
        self.assertEqual(self.calls,[])
        sender.dispatch()
        with self.assertRaises(StandbyDispatchError):sender.observe_approved_hold()
        self.parents['person-a'].mark_held()
        result=sender.observe_approved_hold()
        self.assertEqual(result['runtime_id'],sender.runtime)
        self.assertEqual(result['approval_id'],self.approval.approval_id)
        self.assertEqual(result['request_id'],self.calls[0]['request_id'])
        self.assertFalse(result['live_barrier_verified'])
        self.assertFalse(result['execution_authorized'])
        self.assertEqual([v['operation'] for v in self.calls],['standby','status','status'])
        self.unavailable=True
        with self.assertRaises(StandbyDispatchError):sender.observe_approved_hold()

    def test_current_hold_cannot_use_expired_revoked_or_replaced_approval(self):
        self.approve();sender=self.dispatcher();sender.dispatch()
        self.parents['person-a'].mark_held()
        self.now=1500
        with self.assertRaises(StandbyDispatchError):sender.observe_approved_hold()
        self.now=1000
        self.consent.revoke('approval',actor_id='owner')
        with self.assertRaises(StandbyDispatchError):sender.observe_approved_hold()
        self.approval=MaintenanceApproval('new_approval',self.journal.fingerprint,'recovery',900,1500,True)
        self.approve();replacement=self.dispatcher()
        with self.assertRaises(StandbyDispatchError):replacement.observe_approved_hold()
        self.assertEqual(len(self.calls),1)

    def test_current_hold_rechecks_consent_after_read(self):
        self.approve();sender=self.dispatcher();sender.dispatch()
        self.parents['person-a'].mark_held()
        with patch.object(self.consent,'is_active',side_effect=[True,False]):
            with self.assertRaises(StandbyDispatchError):sender.observe_approved_hold()
        # Historical status remains available without granting maintenance.
        self.assertEqual(sender.reconcile()['phase'],'held')


if __name__ == '__main__': unittest.main()
