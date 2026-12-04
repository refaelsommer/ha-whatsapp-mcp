import copy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_rollout_journal import RolloutJournal,RolloutError
from cloud_rollout_executor import MaintenanceApproval,RolloutExecutor
from supervisor_rollout_adapter import SupervisorRolloutAdapter
from test_cloud_rollout_executor import FakeHA,BUNDLES,COMPONENTS
from test_supervisor_job_protocol import response,job


class SupervisorRolloutAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        snapshot=dict(target_bundle=BUNDLES[-1]['id'],components={role:dict(
            installed_version=BUNDLES[0]['components'][role]['version'],
            store_version=BUNDLES[-1]['components'][role]['version'],available=True) for role in COMPONENTS})
        bindings={role:dict(slug='fixture_'+role.replace('-','_'),configuration_digest=str(i)*64) for i,role in enumerate(COMPONENTS)}
        self.journal=RolloutJournal(Path(self.temp.name)/'journal',snapshot,bindings,'arm64')
        self.addCleanup(self.journal.close)
        self.now=[1000];self.fake=FakeHA(self.journal,self.now);self.requests=[]
        self.no_receipt=False;self.child_error=False
        self.adapter=SupervisorRolloutAdapter(self.journal,self.request,self.fake.observe,self.fake.preflight)
        grant=MaintenanceApproval('fixture',self.journal.fingerprint,'fixture_backup',900,1500,True)
        self.executor=RolloutExecutor(self.journal,grant,self.adapter,clock=lambda:self.now[0])

    def request(self,method,path,payload):
        self.requests.append((method,path,copy.deepcopy(payload)))
        if method=='POST':
            _,_,_,slug,action=path.split('/')
            receipt=self.fake.submit(slug,action)
            return response(None if self.no_receipt else receipt)
        job_id=path.split('/')[-1]
        role=self.fake.jobs[job_id]
        value=job(job_id,children=[job('child_'+role,errors=[{'message':'PRIVATE_ERROR'}] if self.child_error else [])])
        value['reference']=self.journal.spec['bindings'][role]['slug']
        return response(value)

    def test_wire_requests_match_bounded_operation_and_exact_job(self):
        for role in COMPONENTS:
            self.assertEqual(self.executor.advance()['result'],'operation_submitted')
            self.assertEqual(self.executor.advance()['result'],'operation_succeeded')
            self.assertEqual(self.executor.advance()['result'],'component_verified')
            slug=self.journal.spec['bindings'][role]['slug']
            self.assertIn(('POST','/store/addons/'+slug+'/update',{'background':True,'backup':False}),self.requests)
            self.assertIn(('GET','/jobs/operation_'+role,None),self.requests)
        self.assertEqual(len(self.requests),6)
        self.assertFalse(self.executor.advance()['journal']['cloud_acceptance_verified'])

    def test_success_without_receipt_is_unknown_and_never_resubmitted(self):
        self.no_receipt=True
        self.assertEqual(self.executor.advance()['result'],'operation_outcome_unknown')
        self.assertEqual(self.executor.advance()['result'],'operation_requires_review')
        self.assertEqual(len(self.requests),1)
        self.assertEqual(self.fake.current['person-a'],self.journal.expected['person-a']['after'])

    def test_child_error_prevents_next_account_and_unbound_requests_never_leave(self):
        for call in (lambda:self.adapter.submit('foreign','update'),
                     lambda:self.adapter.submit('fixture_person_a','update'),
                     lambda:self.adapter.poll('foreign')):
            with self.assertRaises(RolloutError):call()
        self.assertEqual(self.requests,[])
        self.executor.advance();self.child_error=True
        self.assertEqual(self.executor.advance()['result'],'operation_failed')
        self.assertEqual(self.executor.advance()['result'],'operation_requires_review')
        self.assertEqual(len(self.requests),2)
