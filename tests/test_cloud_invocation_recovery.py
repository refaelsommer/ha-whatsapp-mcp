from pathlib import Path
from contextlib import closing
import hashlib
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_invocation_recovery import reconcile_invocation,inspect_invocation_recovery,resume_invocation_review
from invocation_queue import InvocationQueue,InvocationQueueError
from invocation_dispatch import InvocationDispatcher,InvocationDispatchError
from cloud_maintenance_rpc import MaintenanceSocket
from cloud_maintenance_client import MaintenanceClient


class InvocationRecoveryTests(unittest.TestCase):
    def fixture(self,account='person-a',participant='publisher_invocation',terminal=None):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        gate=MaintenanceGate(root/'gate',account,initialize=True)
        queue=InvocationQueue(root/'queue',account,initialize=True)
        self.addCleanup(gate.close);self.addCleanup(queue.close)
        batch='invoke_fixture'
        ticket=hashlib.sha256((participant+'\0'+batch).encode()).hexdigest()
        gate.release_after_review('initial_setup','a'*64)
        gate.admit(ticket,'invocation',participant=participant,local_id=batch)
        queue.accept('1@s.whatsapp.net');queue.claim(batch_id=batch)
        queue.finish(batch,terminal or 'unknown');gate.finish(ticket,unknown=True)
        gate.drain('recovery')
        args=dict(work_id=ticket,batch_id=batch,outcome='delivered',
            maintenance_snapshot=gate.unknown_work()['items'][0]['snapshot'],
            queue_snapshot=(queue.terminal_snapshot(batch) if terminal else queue.review_snapshot(batch))['snapshot'],evidence_digest='b'*64)
        if terminal:args.update(recorded=True,outcome=terminal)
        return gate,queue,args,root

    def test_both_accounts_outcomes_and_retry_stay_closed(self):
        for account in ('person-a','person-b'):
            for outcome in ('delivered','not_sent'):
                with self.subTest(account=account,outcome=outcome):
                    gate,queue,args,_=self.fixture(account);args['outcome']=outcome
                    first=reconcile_invocation(gate,queue,**args)
                    self.assertEqual(first,reconcile_invocation(gate,queue,**args))
                    self.assertFalse(first['execution_authorized'])
                    self.assertEqual(gate.status()['unknown'],0)
                    self.assertEqual(gate.status()['phase'],'draining')
                    self.assertEqual(queue.counts(),{'delivered' if outcome=='delivered' else 'pending':1})
                    with self.assertRaises(MaintenanceError):gate.admit('new','invocation')

    def test_crash_between_commits_reopens_and_finishes_without_replay(self):
        gate,queue,args,root=self.fixture()
        with patch.object(gate,'reconcile',side_effect=OSError('fixture disk failure')):
            with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
        self.assertEqual(gate.status()['unknown'],1)
        self.assertEqual(queue.counts(),{'delivered':1})
        gate.close();queue.close()
        gate=MaintenanceGate(root/'gate','person-a');queue=InvocationQueue(root/'queue','person-a')
        self.addCleanup(gate.close);self.addCleanup(queue.close)
        reconcile_invocation(gate,queue,**args)
        self.assertIsNone(queue.claim())
        self.assertEqual(gate.status()['phase'],'draining')

    def test_changed_queue_observation_retains_both_unknowns(self):
        gate,queue,args,_=self.fixture()
        queue.accept('1@s.whatsapp.net')
        with self.assertRaises(InvocationQueueError):reconcile_invocation(gate,queue,**args)
        self.assertEqual(gate.status()['unknown'],1)
        self.assertEqual(queue.counts(),{'unknown':1})
        args['queue_snapshot']=queue.review_snapshot(args['batch_id'])['snapshot']
        reconcile_invocation(gate,queue,**args)
        self.assertEqual(queue.counts(),{'pending':1})

    def test_conflicting_retry_never_rewrites_review_or_later_arrival(self):
        gate,queue,args,_=self.fixture()
        reconcile_invocation(gate,queue,**args)
        queue.accept('1@s.whatsapp.net')
        for change in ({'outcome':'not_sent'},{'evidence_digest':'c'*64},{'queue_snapshot':'c'*64}):
            with self.assertRaises(MaintenanceError):reconcile_invocation(gate,queue,**(args|change))
        reconcile_invocation(gate,queue,**args)
        self.assertEqual(queue.counts(),{'pending':1})

    def test_origin_scope_and_snapshot_mismatches_are_nonmutating(self):
        for participant in ('publisher_invocation','cloud_original'):
            gate,queue,args,_=self.fixture(participant=participant)
            bad=[{'batch_id':'different'},{'maintenance_snapshot':'c'*64}]
            if participant!='publisher_invocation':bad.append({})
            for change in bad:
                with self.assertRaises(MaintenanceError):reconcile_invocation(gate,queue,**(args|change))
                self.assertEqual(gate.status()['unknown'],1)
                self.assertEqual(queue.counts(),{'unknown':1})
        other,_,_,_=self.fixture('person-b')
        with self.assertRaises(MaintenanceError):reconcile_invocation(other,queue,**args)

    def test_open_active_unattributed_and_already_completed_tickets_reject(self):
        for variant in ('open','active','unattributed','done'):
            gate,queue,args,_=self.fixture()
            with gate.db:
                if variant=='open':gate.db.execute("UPDATE gate SET phase='open'")
                elif variant=='active':gate.db.execute("UPDATE work SET state='active'")
                elif variant=='unattributed':gate.db.execute('UPDATE work SET participant=NULL,local_id=NULL')
                else:gate.db.execute("UPDATE work SET state='done'")
            with self.assertRaises(MaintenanceError):reconcile_invocation(gate,queue,**args)
            self.assertEqual(queue.counts(),{'unknown':1})

    def test_terminal_review_both_accounts_preserves_later_batches(self):
        for account in ('person-a','person-b'):
            for outcome in ('delivered','not_sent'):
                gate,queue,args,_=self.fixture(account,terminal=outcome)
                snapshot=queue.terminal_snapshot(args['batch_id'])
                self.assertNotIn('@',repr(snapshot))
                queue.accept('1@s.whatsapp.net');later=queue.claim()
                reconcile_invocation(gate,queue,**args)
                reconcile_invocation(gate,queue,**args)
                self.assertEqual(queue.counts(),{'claimed':1})
                self.assertEqual(queue.terminal_snapshot(args['batch_id']),snapshot)
                self.assertEqual(gate.status()['unknown'],0)
                self.assertEqual(gate.status()['phase'],'draining')
                queue.finish(later.id,'delivered')
                self.assertIsNone(queue.claim())

    def test_terminal_review_interrupted_commit_and_conflicts(self):
        gate,queue,args,root=self.fixture(terminal='delivered')
        with patch.object(gate,'reconcile',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
        self.assertEqual(gate.status()['unknown'],1)
        gate.close();queue.close()
        gate=MaintenanceGate(root/'gate','person-a');queue=InvocationQueue(root/'queue','person-a')
        self.addCleanup(gate.close);self.addCleanup(queue.close)
        for change in ({'outcome':'not_sent'},{'queue_snapshot':'c'*64},{'evidence_digest':'c'*64},{'recorded':False}):
            with self.assertRaises(InvocationQueueError):reconcile_invocation(gate,queue,**(args|change))
            self.assertEqual(gate.status()['unknown'],1)
        reconcile_invocation(gate,queue,**args)
        self.assertIsNone(queue.claim())

    def test_terminal_receipt_validation_cannot_clear_uncertain_work(self):
        gate,queue,args,_=self.fixture()
        with self.assertRaises(InvocationQueueError):reconcile_invocation(gate,queue,**(args|{'recorded':True}))
        with self.assertRaises(MaintenanceError):reconcile_invocation(gate,queue,**(args|{'recorded':1}))
        self.assertEqual(gate.status()['unknown'],1)
        gate,queue,args,_=self.fixture(terminal='not_sent')
        with queue.db:queue.db.execute('DELETE FROM items')
        with self.assertRaises(InvocationQueueError):reconcile_invocation(gate,queue,**args)
        self.assertEqual(gate.status()['unknown'],1)

    def test_real_dispatch_lost_finish_recovery_does_not_republish(self):
        for account in ('person-a','person-b'):
            with tempfile.TemporaryDirectory(dir='/tmp') as directory:
                root=Path(directory)
                gate=MaintenanceGate(root/'gate',account,initialize=True)
                queue=InvocationQueue(root/'queue',account,initialize=True)
                self.addCleanup(gate.close);self.addCleanup(queue.close)
                gate.release_after_review('initial_setup','a'*64)
                listener=MaintenanceSocket(root/'ipc',gate,{
                    'publisher_invocation':{'token':'i'*32,'kinds':['invocation']}})
                listener.start();self.addCleanup(listener.close)
                client=MaintenanceClient(root/'ipc','i'*32)
                sent=[]
                dispatcher=InvocationDispatcher(queue,account,'PERSON_A' if account=='person-a' else 'PERSON_B',
                    lambda chat:'AUTO_FIXTURE',sent.append,client)
                dispatcher.accept(b'INVOKE:1@s.whatsapp.net')
                with patch.object(client,'finish',side_effect=RuntimeError('lost IPC')):
                    with self.assertRaises(InvocationDispatchError):dispatcher.dispatch_once()
                self.assertEqual(len(sent),1)
                self.assertEqual(gate.status()['active'],1)
                listener.close();gate.close();queue.close()
                gate=MaintenanceGate(root/'gate',account);queue=InvocationQueue(root/'queue',account)
                self.addCleanup(gate.close);self.addCleanup(queue.close)
                ticket=gate.unknown_work()['items'][0]
                batch=ticket['local_work_id'];receipt=queue.terminal_snapshot(batch)
                args=dict(work_id=ticket['work_id'],batch_id=batch,outcome='delivered',recorded=True,
                    maintenance_snapshot=ticket['snapshot'],queue_snapshot=receipt['snapshot'],evidence_digest='b'*64)
                reconcile_invocation(gate,queue,**args);reconcile_invocation(gate,queue,**args)
                self.assertEqual(gate.status()['unknown'],0)
                self.assertEqual(gate.status()['phase'],'draining')
                self.assertIsNone(queue.claim());self.assertEqual(len(sent),1)
                gate.close();queue.close()

    def test_inspection_matches_modes_without_changing_either_journal(self):
        for account in ('person-a','person-b'):
            for terminal in (None,'delivered','not_sent'):
                gate,queue,args,_=self.fixture(account,terminal=terminal)
                before=(list(gate.db.iterdump()),list(queue.db.iterdump()))
                report=inspect_invocation_recovery(gate,queue)
                item=report['items'][0]
                self.assertEqual(item['work_id'],args['work_id'])
                self.assertEqual(item['review_mode'],'recorded' if terminal else 'unknown')
                self.assertEqual(item['queue']['snapshot'],args['queue_snapshot'])
                self.assertTrue(report['observation_only']);self.assertFalse(report['execution_authorized'])
                self.assertNotIn('@',repr(report))
                self.assertEqual(before,(list(gate.db.iterdump()),list(queue.db.iterdump())))

    def test_inspection_exposes_retained_review_for_exact_retry_only(self):
        for terminal in (None,'delivered'):
            gate,queue,args,_=self.fixture(terminal=terminal)
            with patch.object(gate,'reconcile',side_effect=OSError('fixture')):
                with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
            item=inspect_invocation_recovery(gate,queue)['items'][0]
            self.assertEqual(item['review_mode'],'retry_original')
            self.assertEqual(item['queue']['state'],'review_recorded')
            self.assertEqual(item['queue']['snapshot'],args['queue_snapshot'])
            self.assertEqual(gate.status()['unknown'],1)

    def test_inspection_does_not_infer_orphan_or_foreign_origin_outcomes(self):
        gate,queue,args,_=self.fixture()
        with queue.db:
            queue.db.execute('DELETE FROM items');queue.db.execute('DELETE FROM batches')
        item=inspect_invocation_recovery(gate,queue)['items'][0]
        self.assertEqual(item['queue']['state'],'not_found');self.assertIsNone(item['review_mode'])
        for participant in ('cloud_original','publisher_signal'):
            gate,queue,args,_=self.fixture(participant=participant)
            item=inspect_invocation_recovery(gate,queue)['items'][0]
            self.assertIsNone(item['queue']);self.assertIsNone(item['review_mode'])
        with gate.db:gate.db.execute('UPDATE work SET participant=NULL,local_id=NULL')
        self.assertIsNone(inspect_invocation_recovery(gate,queue)['items'][0]['review_mode'])

    def test_inspection_bounds_account_and_corrupt_review_rejection(self):
        gate,queue,args,_=self.fixture()
        for limit in (0,101,True):
            with self.assertRaises(MaintenanceError):inspect_invocation_recovery(gate,queue,limit=limit)
        self.assertEqual(inspect_invocation_recovery(gate,queue,after=args['work_id'])['items'],[])
        other,_,_,_=self.fixture('person-b')
        with self.assertRaises(MaintenanceError):inspect_invocation_recovery(other,queue)
        with queue.db:queue.db.execute('INSERT INTO reviews VALUES (?,?,?,?)',(args['batch_id'],'delivered','b'*64,'c'*64))
        with self.assertRaises(InvocationQueueError):inspect_invocation_recovery(gate,queue)

    def test_retained_request_resumes_after_restart_for_both_modes_and_accounts(self):
        for account in ('person-a','person-b'):
            for terminal in (None,'delivered','not_sent'):
                gate,queue,args,root=self.fixture(account,terminal=terminal)
                with patch.object(gate,'reconcile',side_effect=OSError('fixture')):
                    with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
                request=inspect_invocation_recovery(gate,queue)['items'][0]['queue']['request_id']
                gate.close();queue.close()
                gate=MaintenanceGate(root/'gate',account);queue=InvocationQueue(root/'queue',account)
                self.addCleanup(gate.close);self.addCleanup(queue.close)
                result=resume_invocation_review(gate,queue,request)
                self.assertEqual(result,resume_invocation_review(gate,queue,request))
                self.assertEqual(result['request_id'],request)
                self.assertEqual(gate.status()['unknown'],0)
                self.assertEqual(gate.status()['phase'],'draining')

    def test_request_persistence_failure_precedes_outcome_changes(self):
        gate,queue,args,_=self.fixture()
        before=(list(gate.db.iterdump()),list(queue.db.iterdump()))
        with patch.object(queue,'remember_recovery_request',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
        self.assertEqual(before,(list(gate.db.iterdump()),list(queue.db.iterdump())))

    def test_stale_saved_proposal_does_not_block_a_new_review(self):
        gate,queue,args,_=self.fixture()
        with patch.object(queue,'resolve_unknown',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
        request=inspect_invocation_recovery(gate,queue)['items'][0]['saved_requests']['items'][0]['request_id']
        queue.accept('1@s.whatsapp.net')
        with self.assertRaises(InvocationQueueError):resume_invocation_review(gate,queue,request)
        args['queue_snapshot']=queue.review_snapshot(args['batch_id'])['snapshot']
        result=reconcile_invocation(gate,queue,**args)
        self.assertNotEqual(result['request_id'],request)
        self.assertEqual(queue.counts(),{'pending':1})
        self.assertEqual(queue.db.execute('SELECT count(*) FROM recovery_requests').fetchone()[0],2)
        first=queue.saved_recovery_requests(args['batch_id'],limit=1)
        second=queue.saved_recovery_requests(args['batch_id'],limit=1,after=first['next_cursor'])
        self.assertEqual(len(first['items']),1);self.assertEqual(len(second['items']),1)
        self.assertNotEqual(first['items'],second['items']);self.assertIsNone(second['next_cursor'])

    def test_missing_corrupt_foreign_and_capacity_requests_fail_closed(self):
        gate,queue,args,_=self.fixture()
        with self.assertRaises(InvocationQueueError):resume_invocation_review(gate,queue,'a'*64)
        with patch.object(queue,'resolve_unknown',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):reconcile_invocation(gate,queue,**args)
        request=queue.db.execute('SELECT id FROM recovery_requests').fetchone()[0]
        packet=queue.recovery_request(request)
        other,other_queue,_,_=self.fixture('person-b')
        with self.assertRaises(InvocationQueueError):other_queue.remember_recovery_request(packet)
        with self.assertRaises(MaintenanceError):resume_invocation_review(other,queue,request)
        queue.batch_capacity=1
        self.assertEqual(queue.remember_recovery_request(packet),request)
        with self.assertRaises(InvocationQueueError):queue.remember_recovery_request(packet|{'evidence':'c'*64})
        with queue.db:queue.db.execute("UPDATE recovery_requests SET batch='wrong'")
        with self.assertRaises(InvocationQueueError):queue.remember_recovery_request(packet)
        with self.assertRaises(InvocationQueueError):resume_invocation_review(gate,queue,request)
        with queue.db:queue.db.execute("UPDATE recovery_requests SET packet='{}'")
        with self.assertRaises(InvocationQueueError):resume_invocation_review(gate,queue,request)
        self.assertEqual(gate.status()['unknown'],1)

    def test_additive_request_storage_preserves_historical_review(self):
        gate,queue,args,root=self.fixture()
        reconcile_invocation(gate,queue,**args)
        with queue.db:queue.db.execute('DROP TABLE recovery_requests')
        queue.close()
        with self.assertRaises(InvocationQueueError):InvocationQueue(root/'queue','person-b')
        with closing(sqlite3.connect(root/'queue'/'invocations.sqlite3')) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='recovery_requests'").fetchone())
        queue=InvocationQueue(root/'queue','person-a');self.addCleanup(queue.close)
        observation=queue.recovery_observation(args['batch_id'])
        self.assertEqual(observation['state'],'review_recorded')
        self.assertIsNone(observation['request_id'])
        self.assertEqual(queue.saved_recovery_requests(args['batch_id'])['items'],[])
        self.assertEqual(queue.counts(),{'delivered':1})


if __name__=='__main__':unittest.main()
