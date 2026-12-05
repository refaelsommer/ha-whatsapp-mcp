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
        self.automatic={role:False for role in COMPONENTS};self.info_mode=None
        self.adapter=SupervisorRolloutAdapter(self.journal,self.request,self.fake.observe,self.fake.preflight)
        grant=MaintenanceApproval('fixture',self.journal.fingerprint,'fixture_backup',900,1500,True)
        self.executor=RolloutExecutor(self.journal,grant,self.adapter,clock=lambda:self.now[0])

    def request(self,method,path,payload):
        self.requests.append((method,path,copy.deepcopy(payload)))
        if method=='GET' and path.startswith('/store/addons/'):
            slug=path.split('/')[-1]
            role=next(r for r,b in self.journal.spec['bindings'].items() if b['slug']==slug)
            return response(dict(slug=slug,installed=self.fake.current[role] is not None and self.info_mode!='unexpected_absence'))
        if method=='GET' and path.startswith('/addons/'):
            slug=path.split('/')[2];role=next(r for r,b in self.journal.spec['bindings'].items() if b['slug']==slug)
            value=dict(slug=slug,auto_update=self.automatic[role])
            if self.info_mode=='missing':value.pop('auto_update')
            if self.info_mode=='foreign':value['slug']='foreign'
            if self.info_mode=='failure':raise ValueError('PRIVATE fixture')
            if self.info_mode=='slow':self.now[0]+=31
            return response(value)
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
        self.assertEqual(len([r for r in self.requests if r[0]=='POST' or r[1].startswith('/jobs/')]),6)
        self.assertFalse(self.executor.advance()['journal']['cloud_acceptance_verified'])

    def test_success_without_receipt_is_unknown_and_never_resubmitted(self):
        self.no_receipt=True
        self.assertEqual(self.executor.advance()['result'],'operation_outcome_unknown')
        self.assertEqual(self.executor.advance()['result'],'operation_requires_review')
        self.assertEqual(len([r for r in self.requests if r[0]=='POST']),1)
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
        self.assertEqual(len([r for r in self.requests if r[0]=='POST' or r[1].startswith('/jobs/')]),2)


    def test_any_account_automatic_updates_block_before_claim_and_mutation(self):
        for role in COMPONENTS:
            for value in (True,0,None,'false'):
                with self.subTest(role=role,value=value):
                    self.automatic[role]=value;self.requests.clear()
                    self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
                    self.assertFalse(any(method=='POST' for method,_,_ in self.requests))
                    self.assertTrue(all(row['state']=='pending' for row in self.journal.status()['components']))
                    self.automatic[role]=False
        self.assertEqual(self.executor.advance()['result'],'operation_submitted')

    def test_unavailable_or_foreign_metadata_does_not_dispatch_or_leak(self):
        for mode in ('missing','foreign','failure','unexpected_absence'):
            with self.subTest(mode=mode):
                self.info_mode=mode;self.requests.clear()
                result=self.executor.advance()
                self.assertEqual(result['result'],'maintenance_preconditions_unverified')
                self.assertNotIn('PRIVATE',str(result))
                self.assertFalse(any(method=='POST' for method,_,_ in self.requests))

    def test_reenabled_updates_block_next_component(self):
        for expected in ('operation_submitted','operation_succeeded','component_verified'):
            self.assertEqual(self.executor.advance()['result'],expected)
        self.automatic['person-a']=True;self.requests.clear()
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertFalse(any(method=='POST' for method,_,_ in self.requests))


    def test_update_reads_cannot_refresh_expired_preflight_evidence(self):
        self.info_mode='slow'
        self.assertEqual(self.executor.advance()['result'],'maintenance_preconditions_unverified')
        self.assertFalse(any(method=='POST' for method,_,_ in self.requests))
        self.assertTrue(all(row['state']=='pending' for row in self.journal.status()['components']))

    def test_first_install_allows_only_not_yet_installed_pending_apps(self):
        snapshot=copy.deepcopy(self.journal.spec['snapshot']);bindings=copy.deepcopy(self.journal.spec['bindings'])
        for row in snapshot['components'].values():row['installed_version']=None
        self.journal.close()
        self.journal=RolloutJournal(Path(self.temp.name)/'fresh',snapshot,bindings,'arm64')
        self.addCleanup(self.journal.close)
        self.fake=FakeHA(self.journal,self.now)
        self.adapter=SupervisorRolloutAdapter(self.journal,self.request,self.fake.observe,self.fake.preflight)
        grant=MaintenanceApproval('fresh',self.journal.fingerprint,'fixture_backup',900,1500,True)
        self.executor=RolloutExecutor(self.journal,grant,self.adapter,clock=lambda:self.now[0])
        for role in COMPONENTS:
            for expected in ('operation_submitted','operation_succeeded','component_verified'):
                self.assertEqual(self.executor.advance()['result'],expected)
        writes=[path for method,path,_ in self.requests if method=='POST']
        self.assertEqual(len(writes),3)
        self.assertTrue(all(path.endswith('/install') for path in writes))
