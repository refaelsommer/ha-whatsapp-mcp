import hashlib
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from cloud_maintenance_controller import MaintenanceController
from cloud_maintenance_gate import MaintenanceGate, MaintenanceError
from cloud_maintenance_client import MaintenanceClient


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ctl-', dir='/tmp')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def prepare(self, account='person-a', opened=True):
        root = self.root / account
        root.mkdir(mode=0o700)
        with_gate = root / 'gate'
        gate = MaintenanceGate(with_gate, account, initialize=True)
        if opened: gate.release_after_review('initial_setup', 'a' * 64)
        gate.close()
        endpoints = {}
        for component in ('cloud', 'legacy'):
            path = root / component; path.mkdir(mode=0o700)
            endpoints[component] = {'directory': path, 'participants': {'original': component * 8}}
        return with_gate, endpoints

    def client(self, endpoints, component='cloud'):
        entry = endpoints[component]
        return MaintenanceClient(entry['directory'] / 'controller.sock', entry['participants']['original'])

    def test_accounts_and_components_have_separate_namespaces(self):
        for account in ('person-a', 'person-b'):
            gate, endpoints = self.prepare(account)
            owner = MaintenanceController(gate, account, endpoints)
            cloud, legacy = self.client(endpoints), self.client(endpoints, 'legacy')
            cloud.admit('same', 'original_call')
            with self.assertRaises(MaintenanceError): legacy.finish('same')
            legacy.admit('same', 'original_call')
            self.assertEqual(owner.status()['active'], 2)
            self.assertFalse(owner.status()['coverage_verified'])
            cloud.finish('same'); legacy.finish('same')
            self.assertTrue(owner.close(0)); self.assertTrue(owner.close(0))
            self.assertFalse((endpoints['cloud']['directory'] / 'controller.sock').exists())
            reopened = MaintenanceGate(gate, account)
            self.assertEqual(reopened.status()['phase'], 'held')
            reopened.close()

    def test_supervision_requires_closed_admission_and_parent_confirmation_both_accounts(self):
        for account in ('person-a','person-b'):
            gate,endpoints=self.prepare(account)
            owner=MaintenanceController(gate,account,endpoints)
            with self.assertRaises(MaintenanceError):owner.confirm_workers_stopped()
            ticket=owner.begin_supervision()
            with self.assertRaises(MaintenanceError):owner.begin_supervision()
            with self.assertRaises(MaintenanceError):owner.confirm_workers_stopped()
            client=self.client(endpoints)
            with self.assertRaises(MaintenanceError):client.admit('runtime','supervisor')
            with self.assertRaises(MaintenanceError):client.finish(ticket)
            self.assertFalse(owner.close(0));self.assertEqual(owner.status()['active'],1)
            owner.confirm_workers_stopped();owner.confirm_workers_stopped()
            self.assertEqual(owner.status()['active'],0)
            self.assertFalse(owner.status()['coverage_verified'])
            self.assertTrue(owner.close(0))
            with self.assertRaises(MaintenanceError):owner.confirm_workers_stopped()

    def test_reviewed_restart_owns_next_runtime_without_starting_workers(self):
        for account in ('person-a','person-b','gateway'):
            gate,endpoints=self.prepare(account)
            owner=MaintenanceController(gate,account,{} if account=='gateway' else endpoints)
            old=owner.begin_supervision()
            with self.assertRaises(MaintenanceError):owner.prepare_reviewed_restart('wrong','a'*64)
            owner.begin_drain();owner.confirm_workers_stopped();held=owner.hold_stopped_runtime()
            with self.assertRaises(MaintenanceError):owner.prepare_reviewed_restart('wrong','a'*64)
            self.assertEqual(owner.status()['phase'],'held')
            ticket=owner.prepare_reviewed_restart(held['maintenance_id'],'a'*64)
            self.assertNotEqual(ticket,old)
            self.assertEqual((owner.status()['phase'],owner.status()['supervision_active']),('open',1))
            self.assertFalse(owner._workers_stopped)
            with self.assertRaises(MaintenanceError):owner.prepare_reviewed_restart(held['maintenance_id'],'a'*64)
            with self.assertRaises(MaintenanceError):owner.hold_stopped_runtime()
            self.assertFalse(owner.close(0))
            owner.confirm_workers_stopped();self.assertTrue(owner.close(0))

    def test_runtime_confirmation_does_not_clear_unknown_account_work(self):
        gate,endpoints=self.prepare()
        owner=MaintenanceController(gate,'person-a',endpoints);owner.begin_supervision()
        client=self.client(endpoints);client.admit('message','original_call');client.finish('message',unknown=True)
        owner.begin_drain();owner.confirm_workers_stopped()
        self.assertEqual(owner.status()['unknown'],1);self.assertFalse(owner.close(0))
        ticket=hashlib.sha256(b'cloud_original\0message').hexdigest()
        owner.gate.reconcile(ticket,'b'*64)
        self.assertTrue(owner.close(0))

    def test_held_runtime_retains_listeners_and_requires_all_work_known(self):
        for account in ('person-a','person-b'):
            gate,endpoints=self.prepare(account)
            owner=MaintenanceController(gate,account,endpoints);owner.begin_supervision()
            client=self.client(endpoints);client.admit('pending','original_call')
            owner.begin_drain()
            with self.assertRaises(MaintenanceError):owner.hold_stopped_runtime()
            owner.confirm_workers_stopped()
            with self.assertRaises(MaintenanceError):owner.hold_stopped_runtime()
            client.finish('pending',unknown=True)
            with self.assertRaises(MaintenanceError):owner.hold_stopped_runtime()
            ticket=hashlib.sha256(b'cloud_original\0pending').hexdigest()
            owner.gate.reconcile(ticket,'b'*64)
            held=owner.hold_stopped_runtime()
            self.assertEqual((held['phase'],held['active'],held['unknown']),('held',0,0))
            self.assertFalse(held['closed']);self.assertFalse(held['execution_authorized'])
            with self.assertRaises(MaintenanceError):client.admit('later','original_call')
            with self.assertRaises(MaintenanceError):MaintenanceGate(gate,account)
            owner.hold_stopped_runtime();self.assertTrue(owner.close(0))

    def test_timeout_keeps_finish_available_and_owner_lock_held(self):
        gate, endpoints = self.prepare()
        owner = MaintenanceController(gate, 'person-a', endpoints)
        client = self.client(endpoints)
        client.admit('one', 'original_call')
        self.assertFalse(owner.close(.01))
        cycle = owner.status()['maintenance_id']
        with self.assertRaises(MaintenanceError): client.admit('two', 'original_call')
        with self.assertRaises(MaintenanceError): MaintenanceGate(gate, 'person-a')
        self.assertFalse(owner.close(0))
        self.assertEqual(owner.status()['maintenance_id'], cycle)
        client.finish('one')
        self.assertTrue(owner.close(0))

    def test_shutdown_waits_for_actual_finish_over_ipc(self):
        gate, endpoints = self.prepare()
        owner = MaintenanceController(gate, 'person-a', endpoints)
        client = self.client(endpoints); client.admit('one', 'original_call')
        result = []
        thread = threading.Thread(target=lambda: result.append(owner.close(2)))
        thread.start()
        deadline = time.monotonic() + 1
        while owner.gate.status()['phase'] == 'open' and time.monotonic() < deadline: time.sleep(.005)
        self.assertTrue(thread.is_alive())
        client.finish('one'); thread.join(3)
        self.assertEqual(result, [True])

    def test_unknown_requires_trusted_review_not_repeated_close(self):
        gate, endpoints = self.prepare()
        owner = MaintenanceController(gate, 'person-a', endpoints)
        client = self.client(endpoints); client.admit('one', 'original_call'); client.finish('one', unknown=True)
        self.assertFalse(owner.close(0)); self.assertFalse(owner.close(0))
        with self.assertRaises(MaintenanceError): client.finish('one')
        ticket = hashlib.sha256(b'cloud_original\0one').hexdigest()
        owner.gate.reconcile(ticket, 'b' * 64)
        self.assertTrue(owner.close(0))

    def test_existing_held_gate_never_opens_implicitly(self):
        gate, endpoints = self.prepare(opened=False)
        owner = MaintenanceController(gate, 'person-a', endpoints)
        with self.assertRaises(MaintenanceError): self.client(endpoints).admit('one', 'original_call')
        self.assertEqual(owner.status()['maintenance_id'], 'initial_setup')
        self.assertTrue(owner.close(0))

    def test_replacement_supervision_preserves_closed_admission_both_accounts(self):
        for account in ('person-a','person-b'):
            with self.subTest(account=account):
                gate,endpoints=self.prepare(account)
                old=MaintenanceController(gate,account,endpoints)
                old_ticket=old.begin_supervision()
                old.begin_drain();old.confirm_workers_stopped();old.hold_stopped_runtime()
                cycle=old.status()['maintenance_id']
                self.assertTrue(old.close(0))
                replacement=MaintenanceController(gate,account,endpoints)
                try:
                    new_ticket=replacement.begin_supervision()
                    self.assertNotEqual(old_ticket,new_ticket)
                    status=replacement.status()
                    self.assertEqual(status['maintenance_id'],cycle)
                    self.assertEqual((status['phase'],status['active'],status['supervision_active'],status['unknown']),
                                     ('held',1,1,0))
                    # Both actual participant sockets continue rejecting operations.
                    for component in ('cloud','legacy'):
                        with self.assertRaises(MaintenanceError):
                            self.client(endpoints,component).admit('after-replacement','original_call')
                    self.assertFalse(status['coverage_verified'])
                    self.assertFalse(status['execution_authorized'])
                    # The new supervision reservation is not a stopped runtime.
                    with self.assertRaises(MaintenanceError):replacement.hold_stopped_runtime()
                    replacement.confirm_workers_stopped();replacement.hold_stopped_runtime()
                finally:
                    self.assertTrue(replacement.close(0))

    def test_invalid_configs_fail_before_opening_gate(self):
        gate, endpoints = self.prepare()
        variants = [
            {},
            {'cloud': {'directory': endpoints['cloud']['directory'], 'participants': {'provider': 'x' * 32}}},
            {key: {'directory': value['directory'], 'participants': {'original': 'x' * 32}} for key, value in endpoints.items()},
            {key: {'directory': endpoints['cloud']['directory'], 'participants': value['participants']} for key, value in endpoints.items()},
        ]
        for bad in variants:
            with self.assertRaises(MaintenanceError): MaintenanceController(gate, 'person-a', bad)
        # Validation did not take ownership or change the persisted gate.
        check = MaintenanceGate(gate, 'person-a'); self.assertEqual(check.status()['phase'], 'open'); check.close()
        with self.assertRaises(MaintenanceError): MaintenanceController(self.root / 'missing', 'person-a', endpoints)
        self.assertFalse((self.root / 'missing').exists())
        with self.assertRaises(MaintenanceError): MaintenanceController(gate, 'person-b', endpoints)

    def test_partial_bind_failure_preserves_foreign_file_and_cleans_owned_socket(self):
        gate, endpoints = self.prepare()
        foreign = endpoints['legacy']['directory'] / 'controller.sock'; foreign.write_text('existing')
        with self.assertRaises(MaintenanceError): MaintenanceController(gate, 'person-a', endpoints)
        self.assertEqual(foreign.read_text(), 'existing')
        self.assertFalse((endpoints['cloud']['directory'] / 'controller.sock').exists())
        check = MaintenanceGate(gate, 'person-a')
        self.assertEqual(check.status()['phase'], 'draining'); check.close()

    def test_invalid_deadlines_do_not_drain(self):
        gate, endpoints = self.prepare()
        owner = MaintenanceController(gate, 'person-a', endpoints)
        for value in (True, -1, 61, float('nan'), float('inf'), '1'):
            with self.assertRaises(MaintenanceError): owner.close(value)
        self.assertEqual(owner.status()['phase'], 'open')
        self.assertTrue(owner.close(0))


if __name__ == '__main__': unittest.main()
