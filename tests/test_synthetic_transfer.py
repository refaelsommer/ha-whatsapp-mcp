import base64
import hashlib
import sys
import time
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from synthetic import Transfers, MAX_BYTES, CHUNK_BYTES

class TransferTests(unittest.TestCase):
    def setUp(self): self.now=100; self.t=Transfers(clock=lambda:self.now)
    def begin(self,data=b'hello',account='Person A',request_key='test',digest=None):
        return self.t.call(account,'synthetic_begin',dict(request_key=request_key,size=len(data),sha256=digest or hashlib.sha256(data).hexdigest()))['job_id']
    def call(self,name,job,account='Person A',**args): return self.t.call(account,name,dict(job_id=job,**args))
    def upload(self,job,data,offset=0,account='Person A'):return self.call('synthetic_upload_chunk',job,account,offset=offset,data_base64=base64.b64encode(data).decode())
    def ready(self,job,account='Person A'):
        for _ in range(100):
            r=self.call('synthetic_status',job,account)
            if r['state']!='queued':return r
            time.sleep(.001)
        self.fail('worker did not finish')
    def test_roundtrip_both_accounts_maximum_and_cleanup(self):
        data=bytes(range(256))*256
        for account in ('Person A','Person B'):
            job=self.begin(data,account)
            for offset in range(0,len(data),CHUNK_BYTES):self.upload(job,data[offset:offset+CHUNK_BYTES],offset,account)
            self.assertEqual(self.call('synthetic_commit',job,account)['state'],'queued')
            self.assertEqual(self.ready(job,account)['sha256'],hashlib.sha256(data).hexdigest())
            result=b''
            for offset in range(0,len(data),CHUNK_BYTES):
                r=self.call('synthetic_download_chunk',job,account,offset=offset)
                chunk=base64.b64decode(r['data_base64']);self.assertEqual(r['chunk_sha256'],hashlib.sha256(chunk).hexdigest());result+=chunk
            self.assertEqual(result,data)
            self.call('synthetic_release',job,account);self.call('synthetic_release',job,account)
            self.assertEqual(len(self.t.jobs[(account,job)]['data']),0)
            with self.assertRaises(ValueError):self.call('synthetic_download_chunk',job,account,offset=0)
    def test_isolation_retries_conflicts_and_bounds(self):
        job=self.begin();self.assertEqual(job,self.begin())
        with self.assertRaises(ValueError):self.begin(b'other')
        with self.assertRaises(ValueError):self.call('synthetic_status',job,'Person B')
        self.call('synthetic_release',job,'Person B')
        self.upload(job,b'hello');self.upload(job,b'hello')
        for data,offset in ((b'other',0),(b'x',5)):
            with self.assertRaises(ValueError):self.upload(job,data,offset)
        with self.assertRaises(ValueError):self.begin(b'x'*(MAX_BYTES+1),request_key='large')
        with self.assertRaises(ValueError):self.call('synthetic_upload_chunk',job,offset=True,data_base64='eA==')
        with self.assertRaises(ValueError):self.call('synthetic_upload_chunk',job,offset=0,data_base64='%%%')
    def test_hash_failure_expiration_and_restart(self):
        job=self.begin(digest='0'*64);self.upload(job,b'hello');self.call('synthetic_commit',job)
        self.assertEqual(self.ready(job)['state'],'failed');self.assertFalse(self.t.jobs[('Person A',job)]['data'])
        other=self.begin(b'test',request_key='expiry');self.upload(other,b'test')
        self.now+=301;self.t.sweep();self.assertFalse(self.t.jobs)
        with self.assertRaises(ValueError):self.call('synthetic_status',other)
        with self.assertRaises(ValueError):Transfers().call('Person A','synthetic_status',{'job_id':other})
    def test_incomplete_cancel_quota_and_concurrent_dedup(self):
        with ThreadPoolExecutor(max_workers=8) as pool:jobs=list(pool.map(lambda _:self.begin(),range(8)))
        self.assertEqual(len(set(jobs)),1);job=jobs[0]
        with self.assertRaises(ValueError):self.call('synthetic_commit',job)
        self.call('synthetic_release',job)
        with self.assertRaises(ValueError):self.upload(job,b'hello')
        for i in range(3):self.begin(request_key=str(i))
        with self.assertRaises(ValueError):self.begin(request_key='overflow')
        self.begin(account='Person B')
