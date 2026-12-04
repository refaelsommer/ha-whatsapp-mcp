import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from supervisor_job_protocol import submission_receipt,job_status,SupervisorProtocolError


def response(value):
    return json.dumps(dict(result='ok',data=value)).encode()


def job(uuid='operation',done=True,children=None,errors=None):
    return dict(uuid=uuid,reference='fixture_person_a',done=done,errors=errors or [],
                child_jobs=children or [],name='addon_manager_update',progress=100,stage=None)


class SupervisorJobProtocolTests(unittest.TestCase):
    def status(self,value):
        return job_status(response(value),'operation','fixture_person_a')

    def test_submission_requires_durable_receipt_not_http_success(self):
        self.assertEqual(submission_receipt(response({'job_id':'operation'})),{'job_id':'operation'})
        for value in (None,{},True,{'job_id':None},{'job_id':'../job'},{'job_id':'operation','extra':True}):
            with self.assertRaises(SupervisorProtocolError):submission_receipt(response(value))

    def test_parent_and_children_must_all_finish_without_errors(self):
        cases=[(job(),'succeeded'),(job(done=False),'running'),(job(done=None),'running'),
               (job(children=[job('child',False)]),'running'),
               (job(children=[job('child',errors=[{'message':'PRIVATE_ERROR'}])]),'failed'),
               (job(children=[job('child',False,errors=[{'message':'PRIVATE_ERROR'}])]),'running')]
        for value,expected in cases:
            result=self.status(value)
            self.assertEqual(result,{'job_id':'operation','state':expected})
            self.assertNotIn('PRIVATE_ERROR',json.dumps(result))

    def test_not_started_null_reference_is_only_running(self):
        value=job(done=None);value['reference']=None
        self.assertEqual(self.status(value)['state'],'running')
        for done in (True,False):
            value['done']=done
            with self.assertRaises(SupervisorProtocolError):self.status(value)

    def test_cross_job_or_account_and_ambiguous_fields_rejected(self):
        for change in ({'uuid':'other'},{'reference':'fixture_person_b'},{'done':1},
                       {'done':'true'},{'errors':None},{'child_jobs':None},{'errors':['PRIVATE_ERROR']}):
            with self.assertRaises(SupervisorProtocolError):self.status(dict(job(),**change))
        for key in ('uuid','done','errors','child_jobs'):
            value=job();del value[key]
            with self.assertRaises(SupervisorProtocolError):self.status(value)

    def test_duplicate_ids_oversized_and_deep_trees_rejected(self):
        values=[job(children=[job('operation')]),job(children=[job('child'),job('child')]),
                job(children=[job('child_'+str(i)) for i in range(256)])]
        deep=job('leaf')
        for index in range(17):deep=job('level_'+str(index),children=[deep])
        values.append(job(children=[deep]))
        for value in values:
            with self.assertRaises(SupervisorProtocolError):self.status(value)

    def test_raw_json_errors_are_bounded_and_redacted(self):
        cases=[b'',b' '*1048577,b'{"result":"ok","result":"error","data":{}}',
               b'{"result":"ok","data":{"job_id":"operation","job_id":"other"}}',
               b'{"result":"ok","data":NaN}',response({'job_id':'operation'}).decode().encode('utf-16'),
               b'{"result":"error","message":"PRIVATE_ERROR"}']
        for raw in cases:
            with self.assertRaises(SupervisorProtocolError) as caught:submission_receipt(raw)
            self.assertNotIn('PRIVATE_ERROR',str(caught.exception))
