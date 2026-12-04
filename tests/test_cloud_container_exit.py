import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_container_exit import observe_container_exit,ContainerExitError,_timestamp


class ContainerExitTests(unittest.TestCase):
    def fixture(self,component='person-a'):
        started='2026-12-04T10:00:00.123456789Z';finished='2026-12-04T11:00:00.987654321Z'
        value=dict(Id='a'*64,Name='/fixture_'+component,Image='sha256:'+'b'*64,
            Config={'Env':['PRIVATE_TOKEN=fixture-secret']},Mounts=[{'Source':'/private/path'}],
            State=dict(Status='exited',Running=False,Paused=False,Dead=False,Restarting=False,OOMKilled=False,
                Pid=0,ExitCode=0,Error='',StartedAt=started,FinishedAt=finished,
                Health={'Status':'healthy','Log':[{'Output':'PRIVATE_SECRET'}]}))
        args=dict(component=component,container_id=value['Id'],container_name=value['Name'],image_id=value['Image'],
            expected_started_at=started,observed_at_ns=_timestamp(finished)+1,now_ns=_timestamp(finished)+10)
        return value,args

    def call(self,value,args):return observe_container_exit(json.dumps(value).encode(),**args)

    def test_exact_components_match_without_live_authorization_or_private_fields(self):
        for component in ('person-a','person-b','gateway'):
            value,args=self.fixture(component);result=self.call(value,args)
            self.assertEqual(result['result'],'matches_stopped_container_snapshot')
            self.assertEqual(result['component'],component)
            for key in ('source_authenticated','live_barrier_verified','execution_authorized'):self.assertFalse(result[key])
            for private in ('PRIVATE','fixture-secret','/private','fixture_','Health','Env','Mounts'):
                self.assertNotIn(private,json.dumps(result))

    def test_running_ambiguous_or_unclean_states_never_match(self):
        value,args=self.fixture()
        changes=[(key,True) for key in ('Running','Paused','Dead','Restarting','OOMKilled')]
        changes += [('Status',state) for state in ('created','running','paused','restarting','removing','dead')]
        changes += [('Pid',42),('Pid',False),('ExitCode',1),('ExitCode',False),('Error','PRIVATE_SECRET'),('Running',0)]
        for key,change in changes:
            altered=copy.deepcopy(value);altered['State'][key]=change
            with self.assertRaises(ContainerExitError):self.call(altered,args)

    def test_exact_run_identity_rejects_restart_and_container_or_image_substitution(self):
        value,args=self.fixture()
        for key,change in [('Id','c'*64),('Name','/foreign'),('Image','sha256:'+'c'*64)]:
            altered=copy.deepcopy(value);altered[key]=change
            with self.assertRaises(ContainerExitError):self.call(altered,args)
        value['State']['StartedAt']='2026-12-04T10:00:00.123456790Z'
        with self.assertRaises(ContainerExitError):self.call(value,args)

    def test_nanosecond_time_order_and_observation_freshness(self):
        value,args=self.fixture()
        for change in ({'now_ns':args['observed_at_ns']+30_000_000_001},
                       {'observed_at_ns':args['now_ns']+1},{'now_ns':True},
                       {'observed_at_ns':_timestamp(value['State']['FinishedAt'])-1}):
            with self.assertRaises(ContainerExitError):self.call(value,args|change)
        for finished in ('2026-12-04T09:00:00Z','0001-01-01T00:00:00Z',
                         '2026-12-04T11:00:00.9876543210Z','2026-02-30T11:00:00Z'):
            changed=copy.deepcopy(value);changed['State']['FinishedAt']=finished
            with self.assertRaises(ContainerExitError):self.call(changed,args)
        self.call(value,args|{'now_ns':args['observed_at_ns']+30_000_000_000})

    def test_malformed_missing_and_oversized_input_is_redacted(self):
        value,args=self.fixture()
        for raw in (b'PRIVATE_SECRET',b'{"State":1,"State":2}',b'{"x":NaN}',b'['*2000,b'x'*1048577):
            with self.assertRaises(ContainerExitError) as error:observe_container_exit(raw,**args)
            self.assertEqual(str(error.exception),'Container exit observation unavailable or mismatched')
        for key in value['State']:
            if key=='Health':continue
            changed=copy.deepcopy(value);del changed['State'][key]
            with self.assertRaises(ContainerExitError):self.call(changed,args)


if __name__=='__main__':unittest.main()
