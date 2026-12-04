from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import subprocess
import tempfile
import threading
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_maintenance_gate import MaintenanceGate, MaintenanceError


class MaintenanceGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'gate'
        self.gate=MaintenanceGate(self.path,'person-a',initialize=True)
        self.addCleanup(lambda:self.gate.close())

    def start(self):self.gate.release_after_review('initial_setup','a'*64)

    def test_new_gate_is_closed_and_draining_precedes_held(self):
        with self.assertRaises(MaintenanceError):self.gate.admit('job','upload')
        self.start();self.gate.admit('job','upload')
        self.gate.drain('maintenance_1')
        with self.assertRaises(MaintenanceError):self.gate.admit('new','original_call')
        with self.assertRaises(MaintenanceError):self.gate.hold('maintenance_1')
        self.gate.finish('job');self.gate.finish('job')
        self.assertEqual(self.gate.hold('maintenance_1')['phase'],'held')
        self.gate.release_after_review('maintenance_1','b'*64)
        self.assertEqual(self.gate.status()['phase'],'open')
        with self.assertRaises(MaintenanceError):self.gate.admit('job','upload')

    def test_unknown_work_survives_restart_and_blocks_release(self):
        self.start();self.gate.admit('provider_job','provider')
        self.gate.close();self.gate=MaintenanceGate(self.path,'person-a')
        status=self.gate.status();owner=status['maintenance_id']
        self.assertEqual(status['phase'],'draining');self.assertEqual(status['unknown'],1)
        with self.assertRaises(MaintenanceError):self.gate.finish('provider_job')
        with self.assertRaises(MaintenanceError):self.gate.hold(owner)
        with self.assertRaises(MaintenanceError):self.gate.release_after_review(owner,'b'*64)
        self.gate.reconcile('provider_job','c'*64);self.gate.reconcile('provider_job','c'*64)
        self.gate.hold(owner);self.gate.release_after_review(owner,'d'*64)
        self.assertFalse(self.gate.status()['live_barrier_verified'])

    def test_held_and_draining_never_expire_or_reopen_on_restart(self):
        self.start();self.gate.drain('owned')
        for phase in ('draining','held'):
            if phase=='held':self.gate.hold('owned')
            self.gate.close();self.gate=MaintenanceGate(self.path,'person-a')
            self.assertEqual(self.gate.status()['phase'],phase)
            with self.assertRaises(MaintenanceError):self.gate.admit('work','invocation')
        with self.assertRaises(MaintenanceError):self.gate.release_after_review('other','a'*64)
        self.gate.release_after_review('owned','a'*64)
        with self.assertRaises(MaintenanceError):self.gate.drain('owned')
        self.gate.drain('new_cycle');self.gate.hold('new_cycle')
        with self.assertRaises(MaintenanceError):self.gate.release_after_review('owned','a'*64)

    def test_racing_admission_is_either_rejected_or_counted_before_hold(self):
        self.start();barrier=threading.Barrier(2)
        def admit():
            barrier.wait()
            try:self.gate.admit('racing','original_call');return True
            except MaintenanceError:return False
        def drain():barrier.wait();self.gate.drain('race')
        with ThreadPoolExecutor(2) as pool:
            job=pool.submit(admit);closed=pool.submit(drain);accepted=job.result();closed.result()
        self.assertEqual(self.gate.status()['active'],int(accepted))
        if accepted:
            with self.assertRaises(MaintenanceError):self.gate.hold('race')
            self.gate.finish('racing')
        self.assertEqual(self.gate.hold('race')['phase'],'held')

    def test_every_participant_kind_and_unknown_outcome_counts(self):
        self.start()
        for i,kind in enumerate(sorted(self.gate.KINDS)):self.gate.admit('w'+str(i),kind)
        self.gate.finish('w0',unknown=True);self.gate.drain('all')
        for i in range(1,len(self.gate.KINDS)):self.gate.finish('w'+str(i))
        with self.assertRaises(MaintenanceError):self.gate.hold('all')
        self.gate.reconcile('w0','a'*64);self.gate.hold('all')
        self.assertEqual(self.gate.status()['completed'],len(self.gate.KINDS))

    def test_owner_account_missing_store_and_private_storage_fail_closed(self):
        with self.assertRaises(MaintenanceError):MaintenanceGate(self.path,'person-a')
        self.gate.close()
        with self.assertRaises(MaintenanceError):MaintenanceGate(self.path,'person-b')
        with self.assertRaises(MaintenanceError):MaintenanceGate(self.path,'person-a',initialize=True)
        with self.assertRaises(MaintenanceError):MaintenanceGate(Path(self.tmp.name)/'missing','person-a')
        self.gate=MaintenanceGate(self.path,'person-a')
        self.gate.close();(self.path/'maintenance.sqlite3').chmod(0o644)
        with self.assertRaises(MaintenanceError):MaintenanceGate(self.path,'person-a')

    def test_capacity_and_review_evidence_cannot_be_bypassed(self):
        self.gate.close();self.gate=MaintenanceGate(self.path,'person-a',capacity=1)
        with self.assertRaises(MaintenanceError):self.gate.release_after_review('initial_setup','')
        self.start();self.gate.admit('one','download');self.gate.finish('one')
        with self.assertRaises(MaintenanceError):self.gate.admit('two','download')
        self.gate.drain('m');self.gate.hold('m')
        with self.assertRaises(MaintenanceError):self.gate.release_after_review('m','not-proof')


    def test_abrupt_controller_exit_keeps_admitted_work_unresolved(self):
        self.start();self.gate.close()
        source=Path(__file__).parents[1]/'scripts'
        code="import sys,os; sys.path.insert(0,sys.argv[1]); from cloud_maintenance_gate import MaintenanceGate; gate=MaintenanceGate(sys.argv[2],'person-a'); gate.admit('crash_work','supervisor'); os._exit(17)"
        result=subprocess.run([sys.executable,'-c',code,str(source),str(self.path)],capture_output=True,timeout=10)
        self.assertEqual(result.returncode,17)
        self.gate=MaintenanceGate(self.path,'person-a')
        self.assertEqual(self.gate.status()['unknown'],1)
        self.assertEqual(self.gate.status()['phase'],'draining')
        with self.assertRaises(MaintenanceError):self.gate.admit('next','provider')
