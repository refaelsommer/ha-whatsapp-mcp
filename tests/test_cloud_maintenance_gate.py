from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sys
import hashlib
import json
import sqlite3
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

    def test_reviewed_release_reserves_runtime_and_crash_closes_admission(self):
        gate=self.gate
        self.assertEqual(gate.release_for_supervised_restart('initial_setup','a'*64,'runtime_next'),'runtime_next')
        state=gate.status()
        self.assertEqual((state['phase'],state['active'],state['supervision_active']),('open',1,1))
        with self.assertRaises(MaintenanceError):gate.release_for_supervised_restart('initial_setup','a'*64,'retry')
        gate.close();self.gate=MaintenanceGate(self.path,'person-a')
        self.assertEqual(self.gate.status()['phase'],'draining')
        self.assertEqual(self.gate.status()['unknown'],1)
        with self.assertRaises(MaintenanceError):self.gate.admit('unreviewed','original_call')

    def test_supervised_release_rolls_back_both_transitions_on_commit_failure(self):
        gate=self.gate
        gate.db.execute("CREATE TRIGGER reject_release BEFORE UPDATE ON cycles BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):gate.release_for_supervised_restart('initial_setup','a'*64,'runtime_next')
        self.assertEqual(gate.status()['phase'],'held')
        self.assertEqual(gate.status()['active'],0)
        self.assertIsNone(gate.db.execute('SELECT 1 FROM work WHERE id=?',('runtime_next',)).fetchone())
        self.assertIsNone(gate.db.execute('SELECT 1 FROM supervision_runs WHERE work_id=?',('runtime_next',)).fetchone())
        self.assertEqual(gate.db.execute('SELECT released FROM cycles WHERE id=?',('initial_setup',)).fetchone()[0],0)

    def test_supervision_sequence_is_atomic_durable_and_not_lexical(self):
        self.gate.begin_supervision('runtime_z');self.gate.finish('runtime_z')
        self.gate.close();self.gate=MaintenanceGate(self.path,'person-a')
        self.gate.begin_supervision('runtime_a');self.gate.finish('runtime_a')
        rows=self.gate.supervision_work()['items']
        self.assertEqual([(r['work_id'],r['run_sequence']) for r in rows],[('runtime_a',2),('runtime_z',1)])
        with self.assertRaises(MaintenanceError):self.gate.begin_supervision('runtime_a')
        self.gate.begin_supervision('runtime_next')
        self.assertEqual({r['work_id']:r['run_sequence'] for r in self.gate.supervision_work()['items']}['runtime_next'],3)

    def test_historical_supervision_does_not_receive_invented_sequence(self):
        self.gate.begin_supervision('historical');self.gate.finish('historical')
        self.gate.db.execute('DROP TABLE supervision_runs');self.gate.db.commit();self.gate.close()
        self.gate=MaintenanceGate(self.path,'person-a')
        self.assertIsNone(self.gate.supervision_work()['items'][0]['run_sequence'])
        self.gate.begin_supervision('new_run')
        values={row['work_id']:row['run_sequence'] for row in self.gate.supervision_work()['items']}
        self.assertEqual(values,{'historical':None,'new_run':1})

    def test_failed_sequence_insert_rolls_back_runtime_reservation(self):
        self.gate.db.execute("CREATE TRIGGER reject_sequence BEFORE INSERT ON supervision_runs BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
        self.gate.db.commit()
        with self.assertRaises(sqlite3.IntegrityError):self.gate.begin_supervision('runtime_failed')
        self.assertEqual(self.gate.status()['active'],0)
        self.assertEqual(self.gate.supervision_work()['items'],[])

    def test_supervision_history_distinguishes_completion_and_review(self):
        first='runtime_'+'a'*32;second='runtime_'+'b'*32
        self.gate.begin_supervision(first);self.gate.finish(first)
        self.gate.begin_supervision(second);self.gate.finish(second,unknown=True)
        before=self.gate.supervision_work()
        self.assertEqual([item['outcome'] for item in before['items']],['recorded_completion','unknown'])
        ticket=self.gate.review_work(second)
        self.gate.reconcile_supervision(second,expected_snapshot=ticket['snapshot'],evidence_digest='a'*64)
        result=self.gate.supervision_work()
        self.assertEqual([item['outcome'] for item in result['items']],['recorded_completion','reviewed_completion'])
        self.assertIsNone(result['items'][0]['review_evidence'])
        self.assertIsNotNone(result['items'][1]['review_evidence'])
        for key in ('chronological_order','container_binding_verified','live_barrier_verified','execution_authorized'):
            self.assertFalse(result[key])
        self.assertEqual(result['phase'],'held')

    def test_supervision_history_paginates_without_guessing_latest(self):
        for ticket in ('runtime_z','runtime_a','runtime_m'):
            self.gate.begin_supervision(ticket);self.gate.finish(ticket)
        first=self.gate.supervision_work(limit=2)
        self.assertEqual([item['work_id'] for item in first['items']],['runtime_a','runtime_m'])
        self.assertEqual(first['next_after'],'runtime_m')
        last=self.gate.supervision_work(limit=2,after=first['next_after'])
        self.assertEqual([item['work_id'] for item in last['items']],['runtime_z'])
        self.assertIsNone(last['next_after'])
        self.assertFalse(last['items'][0]['managed_identity'])
        for limit in (0,101,True):
            with self.assertRaises(MaintenanceError):self.gate.supervision_work(limit=limit)

    def test_supervision_history_after_reopen_retains_unknown(self):
        self.gate.begin_supervision('runtime_'+'c'*32);self.gate.close()
        self.gate=MaintenanceGate(self.path,'person-a')
        result=self.gate.supervision_work()
        self.assertEqual(result['items'][0]['outcome'],'unknown')
        self.assertEqual(result['unknown'],1)
        self.assertTrue(result['items'][0]['managed_identity'])

    def test_supervision_can_reserve_held_state_without_authorizing_operations(self):
        self.gate.begin_supervision('runtime_one')
        self.assertEqual(self.gate.status()['phase'],'held')
        self.assertEqual(self.gate.status()['active'],1)
        with self.assertRaises(MaintenanceError):self.start()
        with self.assertRaises(MaintenanceError):self.gate.admit('call','original_call')
        with self.assertRaises(MaintenanceError):self.gate.begin_supervision('runtime_two')
        self.gate.finish('runtime_one')
        with self.assertRaises(MaintenanceError):self.gate.begin_supervision('runtime_one')
        self.gate.begin_supervision('runtime_two')
        self.assertFalse(self.gate.status()['execution_authorized'])

    def test_interrupted_supervision_survives_restart_and_requires_explicit_review(self):
        self.start();self.gate.begin_supervision('runtime_lost');self.gate.close()
        self.gate=MaintenanceGate(self.path,'person-a')
        item=self.gate.unknown_work()['items'][0]
        self.assertEqual(item['kind'],'supervisor');self.assertIsNone(item['participant'])
        self.assertEqual(self.gate.status()['phase'],'draining')
        with self.assertRaises(MaintenanceError):self.gate.begin_supervision('runtime_next')
        with self.assertRaises(MaintenanceError):self.gate.finish('runtime_lost')
        self.gate.reconcile('runtime_lost','b'*64)
        self.gate.begin_supervision('runtime_next')
        self.assertEqual(self.gate.status()['phase'],'draining')

    def test_supervision_capacity_never_prunes_prior_records(self):
        self.gate.capacity=1
        self.gate.begin_supervision('runtime_one');self.gate.finish('runtime_one')
        with self.assertRaises(MaintenanceError):self.gate.begin_supervision('runtime_two')
        self.assertEqual(self.gate.status()['completed'],1)

    def test_supervision_review_binding_and_closed_scope(self):
        ticket='runtime_'+'a'*32
        self.gate.begin_supervision(ticket);self.gate.finish(ticket,unknown=True)
        snapshot=self.gate.review_work(ticket)['snapshot']
        args=dict(expected_snapshot=snapshot,evidence_digest='b'*64)
        for bad in ({'expected_snapshot':'c'*64},{'evidence_digest':True}):
            with self.assertRaises(MaintenanceError):self.gate.reconcile_supervision(ticket,**(args|bad))
        for column,value,restore in (('state','active','unknown'),('kind','invocation','supervisor')):
            with self.gate.db:self.gate.db.execute('UPDATE work SET '+column+'=?',(value,))
            with self.assertRaises(MaintenanceError):self.gate.reconcile_supervision(ticket,**args)
            with self.gate.db:self.gate.db.execute('UPDATE work SET '+column+'=?',(restore,))
        with self.gate.db:self.gate.db.execute("UPDATE gate SET phase='open'")
        with self.assertRaises(MaintenanceError):self.gate.reconcile_supervision(ticket,**args)
        with self.gate.db:self.gate.db.execute("UPDATE gate SET phase='held'")
        result=self.gate.reconcile_supervision(ticket,**args)
        self.assertEqual(result,self.gate.reconcile_supervision(ticket,**args))
        self.assertFalse(result['execution_authorized']);self.assertEqual(self.gate.status()['phase'],'held')
        with self.assertRaises(MaintenanceError):self.gate.reconcile_supervision(ticket,**(args|{'evidence_digest':'c'*64}))

    def test_supervision_review_is_account_bound(self):
        ticket='runtime_'+'a'*32
        self.gate.begin_supervision(ticket);self.gate.finish(ticket,unknown=True)
        snapshot=self.gate.review_work(ticket)['snapshot']
        other=MaintenanceGate(self.path.parent/'other','person-b',initialize=True);self.addCleanup(other.close)
        other.begin_supervision(ticket);other.finish(ticket,unknown=True)
        with self.assertRaises(MaintenanceError):
            other.reconcile_supervision(ticket,expected_snapshot=snapshot,evidence_digest='b'*64)
        self.assertEqual(other.status()['unknown'],1)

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

    def test_unknown_inventory_pages_only_unresolved_work_without_mutation(self):
        self.start()
        for number in range(105):
            work='work_%03d'%number
            self.gate.admit(work,'invocation');self.gate.finish(work,unknown=True)
        self.gate.admit('active','upload')
        self.gate.admit('done','download');self.gate.finish('done')
        before=self.gate.status()
        first=self.gate.unknown_work(limit=100)
        self.assertEqual(len(first['items']),100)
        self.assertEqual(first['next_after'],'work_099')
        self.assertEqual(first['unknown'],105)
        second=self.gate.unknown_work(limit=100,after=first['next_after'])
        self.assertEqual([item['work_id'] for item in second['items']],['work_%03d'%n for n in range(100,105)])
        self.assertIsNone(second['next_after'])
        self.assertEqual(self.gate.status(),before)
        self.assertFalse(first['execution_authorized'])
        self.assertEqual(first['account'],'person-a')
        self.assertEqual(set(first['items'][0]),{'work_id','kind','snapshot','participant','local_work_id'})
        self.assertEqual(first['items'][0]['kind'],'invocation')
        self.assertEqual(len(first['items'][0]['snapshot']),64)

    def test_inventory_snapshots_are_account_bound_and_survive_reopen(self):
        self.start();self.gate.admit('same','provider');self.gate.finish('same',unknown=True)
        first=self.gate.unknown_work()['items'][0]['snapshot']
        self.gate.close();self.gate=MaintenanceGate(self.path,'person-a')
        self.assertEqual(self.gate.unknown_work()['items'][0]['snapshot'],first)
        other=MaintenanceGate(Path(self.tmp.name)/'other','person-b',initialize=True)
        try:
            other.release_after_review('initial_setup','b'*64)
            other.admit('same','provider');other.finish('same',unknown=True)
            self.assertNotEqual(other.unknown_work()['items'][0]['snapshot'],first)
        finally:other.close()

    def test_inventory_cursor_requires_refresh_for_new_earlier_unknown_work(self):
        self.start()
        for work in ('b','c'):
            self.gate.admit(work,'provider');self.gate.finish(work,unknown=True)
        first=self.gate.unknown_work(limit=1)
        self.gate.reconcile('b','a'*64)
        self.gate.admit('a','provider');self.gate.finish('a',unknown=True)
        later=self.gate.unknown_work(after=first['next_after'])
        self.assertEqual([item['work_id'] for item in later['items']],['c'])
        self.assertEqual(later['unknown'],2)
        self.assertEqual([item['work_id'] for item in self.gate.unknown_work()['items']],['a','c'])
        self.gate.drain('review')
        with self.assertRaises(MaintenanceError):self.gate.hold('review')

    def test_invalid_inventory_arguments_do_not_touch_state(self):
        before=self.gate.status()
        for value in (True,0,101,'1',None):
            with self.assertRaises(MaintenanceError):self.gate.unknown_work(limit=value)
        for value in ('',True,'../work',{'id':'x'}):
            with self.assertRaises(MaintenanceError):self.gate.unknown_work(after=value)
        self.assertEqual(self.gate.status(),before)
        self.assertEqual(self.gate.unknown_work()['items'],[])

    def test_origin_is_bound_to_ticket_and_survives_restart(self):
        self.start()
        participant,local='publisher_invocation','invoke_fixture'
        ticket=hashlib.sha256((participant+'\0'+local).encode()).hexdigest()
        self.gate.admit(ticket,'invocation',participant=participant,local_id=local)
        self.gate.finish(ticket,unknown=True)
        before=self.gate.unknown_work()['items'][0]
        self.assertEqual((before['participant'],before['local_work_id']),(participant,local))
        self.gate.close();self.gate=MaintenanceGate(self.path,'person-a')
        self.assertEqual(self.gate.unknown_work()['items'][0],before)
        with self.assertRaises(MaintenanceError):self.gate.admit('wrong','invocation',participant=participant,local_id=local)
        with self.assertRaises(MaintenanceError):self.gate.admit('partial','invocation',participant=participant)
        self.assertEqual(self.gate.status()['unknown'],1)

    def test_old_schema_is_extended_only_after_account_validation_without_guessing_origin(self):
        self.start();self.gate.admit('legacy_work','upload');self.gate.close()
        database=self.path/'maintenance.sqlite3'
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript("ALTER TABLE work RENAME TO new_work; CREATE TABLE work (id TEXT PRIMARY KEY,kind TEXT NOT NULL,state TEXT NOT NULL,evidence TEXT); INSERT INTO work SELECT id,kind,state,evidence FROM new_work; DROP TABLE new_work;")
        with self.assertRaises(MaintenanceError):MaintenanceGate(self.path,'person-b')
        with closing(sqlite3.connect(database)) as db, db:
            self.assertEqual([row[1] for row in db.execute('PRAGMA table_info(work)')],['id','kind','state','evidence'])
            self.assertEqual(db.execute('SELECT state FROM work').fetchone()[0],'active')
        self.gate=MaintenanceGate(self.path,'person-a')
        result=self.gate.unknown_work();item=result['items'][0]
        self.assertIsNone(item['participant']);self.assertIsNone(item['local_work_id'])
        self.assertEqual((item['work_id'],item['kind']),('legacy_work','upload'))
        expected={'account':'person-a','work_id':'legacy_work','kind':'upload','state':'unknown'}
        self.assertEqual(item['snapshot'],hashlib.sha256(json.dumps(expected,sort_keys=True,separators=(',',':')).encode()).hexdigest())
        self.assertEqual(result['phase'],'draining')

    def test_corrupted_origin_cannot_be_presented_as_verified_metadata(self):
        self.start()
        ticket=hashlib.sha256(b'original\0local').hexdigest()
        self.gate.admit(ticket,'original_call',participant='original',local_id='local')
        self.gate.finish(ticket,unknown=True)
        with self.gate.db:self.gate.db.execute("UPDATE work SET participant='different'")
        with self.assertRaises(MaintenanceError):self.gate.unknown_work()
        self.assertEqual(self.gate.status()['unknown'],1)


    def test_only_tracked_runtime_is_counted_as_active_supervision(self):
        self.start()
        self.gate.begin_supervision('runtime_tracked')
        self.gate.admit('untracked_supervisor_kind','supervisor')
        self.gate.admit('ordinary','original_call')
        state=self.gate.status()
        self.assertEqual((state['active'],state['supervision_active'],state['unknown']),(3,1,0))
        self.gate.finish('runtime_tracked',unknown=True)
        state=self.gate.status()
        self.assertEqual((state['active'],state['supervision_active'],state['unknown']),(2,0,1))
        self.gate.close();self.gate=MaintenanceGate(self.path,'person-a')
        state=self.gate.status()
        self.assertEqual((state['active'],state['supervision_active'],state['unknown']),(0,0,3))
        self.assertFalse(state['live_barrier_verified'])
