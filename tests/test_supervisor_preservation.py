import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import COMPONENTS
from cloud_preservation_collection import collect_configuration_digests,PreservationCollectionError
from supervisor_preservation import SupervisorSnapshotProvider,SupervisorPreservationError,BOOL_FIELDS,NULLABLE_FIELDS

KEY=b'x'*32
BINDINGS={r:dict(slug='fixture_'+r.replace('-','_'),repository='fixture_repo') for r in COMPONENTS}


def info(role):
    return dict(**BINDINGS[role],options={'allow_send':False,'allowed_recipients':['PRIVATE_ID'],'token':'PRIVATE_TOKEN'},
        **{name:False for name in BOOL_FIELDS},**{name:None for name in NULLABLE_FIELDS},
        boot='auto',network={},state='started',version='1',ip_address='PRIVATE_ADDRESS')


def response(value):return json.dumps({'result':'ok','data':value}).encode()


class SupervisorPreservationTests(unittest.TestCase):
    def test_provider_and_collector_use_six_bound_reads_and_hide_private_data(self):
        calls=[]
        def request(method,path,payload):
            calls.append((method,path,payload))
            role=next(r for r in COMPONENTS if path=='/addons/'+BINDINGS[r]['slug']+'/info')
            value=info(role);value['state']='stopped' if len(calls)>3 else 'started'
            return response(value)
        provider=SupervisorSnapshotProvider(request,BINDINGS,lambda r,s:{'runtime_token':'PRIVATE_RUNTIME'})
        result=collect_configuration_digests(provider,BINDINGS,KEY)
        self.assertEqual(calls,[('GET','/addons/'+BINDINGS[r]['slug']+'/info',None) for r in COMPONENTS]*2)
        self.assertTrue(result['stable_across_reads']);self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertFalse(result['snapshot_complete'])

    def test_option_system_and_protected_drift_each_fail_collection(self):
        for kind in ('options','system','protected'):
            calls=[0]
            def request(*args):
                role=next(r for r in COMPONENTS if BINDINGS[r]['slug'] in args[1]);value=info(role);calls[0]+=1
                if calls[0]>3:
                    if kind=='options':value['options']['allow_send']=True
                    if kind=='system':value['watchdog']=True
                return response(value)
            provider=SupervisorSnapshotProvider(request,BINDINGS,
                lambda r,s:{'token':'changed' if kind=='protected' and calls[0]>3 else 'original'})
            with self.assertRaises(PreservationCollectionError):collect_configuration_digests(provider,BINDINGS,KEY)

    def test_redaction_missing_settings_and_wrong_identity_fail_before_protected_read(self):
        for field,value in [('options',{}),('repository','other'),('watchdog',1),('log_format',42),('network',[]),('boot','')]:
            data=info('person-a');data[field]=value;calls=[]
            provider=SupervisorSnapshotProvider(lambda *a:response(data),BINDINGS,lambda *a:calls.append(a))
            with self.assertRaises(SupervisorPreservationError):provider('person-a',BINDINGS['person-a']['slug'])
            self.assertFalse(calls)
        data=info('person-a');del data['audio_input']
        provider=SupervisorSnapshotProvider(lambda *a:response(data),BINDINGS,lambda *a:{'file':'absent'})
        with self.assertRaises(SupervisorPreservationError):provider('person-a',BINDINGS['person-a']['slug'])

    def test_wrong_binding_no_io_and_empty_protected_rejected(self):
        calls=[]
        provider=SupervisorSnapshotProvider(lambda *a:calls.append(a),BINDINGS,lambda *a:{})
        with self.assertRaises(SupervisorPreservationError):provider('person-a',BINDINGS['person-b']['slug'])
        self.assertFalse(calls)
        provider=SupervisorSnapshotProvider(lambda *a:response(info('person-a')),BINDINGS,lambda *a:{})
        with self.assertRaises(SupervisorPreservationError):provider('person-a',BINDINGS['person-a']['slug'])
