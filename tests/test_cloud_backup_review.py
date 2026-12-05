import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import COMPONENTS
from cloud_backup_review import collect_backup_review, BackupReviewError
from supervisor_transport import SupervisorBackupReviewTransport, SupervisorTransportError


class BackupReviewTests(unittest.TestCase):
    def setUp(self):
        self.now=1796382000;self.tick=100;self.calls=[]
        self.bindings={r:dict(slug='PRIVATE_'+r,version='0.1.30' if r!='gateway' else '0.0.8') for r in COMPONENTS}
        self.data=dict(slug='fixture_backup',type='partial',compressed=True,date='2026-12-04T10:00:00+00:00',
            name='PRIVATE_NAME',locations=[None,'PRIVATE_MOUNT'],protected=False,
            location_attributes={'.local':dict(protected=True,size_bytes=2000),
                'PRIVATE_MOUNT':dict(protected=False,size_bytes=1000)},
            addons=[dict(v,name='PRIVATE_NAME') for v in self.bindings.values()])
        self.mutate=lambda:None
    def request(self,*args):
        self.calls.append(args)
        if len(self.calls)==2:self.mutate()
        return json.dumps(dict(result='ok',data=self.data)).encode()
    def collect(self,**kwargs):
        return collect_backup_review(self.request,'fixture_backup',self.bindings,location=None,
            created_after=1796378400,created_before=self.now,clock=lambda:self.now,
            monotonic=lambda:self.tick,**kwargs)

    def test_exact_copy_coverage_redaction_and_no_restore_claim(self):
        result=self.collect()
        self.assertEqual(self.calls,[('GET','/backups/fixture_backup/info',None)]*2)
        self.assertTrue(result['protected'])
        self.assertEqual(result['size_bytes'],2000)
        self.assertNotIn('PRIVATE',json.dumps(result))
        self.assertEqual(set(result['components']),set(COMPONENTS))
        for key in ('source_authenticated','archive_integrity_verified','recovery_verified','execution_authorized'):
            self.assertFalse(result[key])

    def test_missing_wrong_duplicate_versions_and_copy_fail(self):
        initial=copy.deepcopy(self.data)
        changes=(lambda:self.data['addons'].pop(),
            lambda:self.data['addons'][0].update(version='other'),
            lambda:self.data['addons'].append(self.data['addons'][0]),
            lambda:self.data.update(locations=['PRIVATE_MOUNT']),
            lambda:self.data['location_attributes']['.local'].update(size_bytes=True),
            lambda:self.data.update(slug='other'))
        for change in changes:
            self.data=copy.deepcopy(initial);self.calls=[];change()
            with self.subTest(change=change),self.assertRaises(BackupReviewError):self.collect()

    def test_time_bounds_and_metadata_drift_fail(self):
        initial=copy.deepcopy(self.data)
        for date in ('2020-01-01T00:00:00Z','2099-01-01T00:00:00Z','2026-12-04T10:00:00'):
            self.data=copy.deepcopy(initial);self.data['date']=date
            with self.subTest(date=date),self.assertRaises(BackupReviewError):self.collect()
        self.data=copy.deepcopy(initial);self.calls=[]
        self.mutate=lambda:self.data['location_attributes']['.local'].update(size_bytes=2001)
        with self.assertRaises(BackupReviewError):self.collect()
        self.data=copy.deepcopy(initial);self.calls=[]
        self.mutate=lambda:setattr(self,'tick',131)
        with self.assertRaises(BackupReviewError):self.collect()

    def test_invalid_scope_and_private_errors_fail_without_partial_report(self):
        self.bindings['person-b']['slug']=self.bindings['person-a']['slug']
        with self.assertRaises(BackupReviewError):self.collect()
        self.assertFalse(self.calls)
        self.setUp()
        self.request=lambda *_:b'{"result":"error","message":"PRIVATE"}'
        with self.assertRaises(BackupReviewError) as error:self.collect()
        self.assertNotIn('PRIVATE',str(error.exception))

    def test_transport_only_allows_named_metadata_get(self):
        transport=SupervisorBackupReviewTransport('t'*32,'fixture_backup')
        self.assertTrue(transport._allowed('GET','/backups/fixture_backup/info',None))
        for method,path,payload in [('GET','/backups',None),('GET','/backups/foreign/info',None),
                ('GET','/backups/fixture_backup/download',None),('POST','/backups/new/full',{}),
                ('POST','/backups/fixture_backup/restore/full',{}),('DELETE','/backups/fixture_backup',None),
                ('GET','/backups/fixture_backup/info',{})]:
            with self.subTest(path=path),self.assertRaises(SupervisorTransportError):transport(method,path,payload)
