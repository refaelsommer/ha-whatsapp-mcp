import hashlib
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_payload import PayloadPool, PayloadError


class MediaPayloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = 0
        self.pool = PayloadPool(self.temp.name, 1024 * 1024, reserve=0, clock=lambda: self.now)
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.pool.close)

    def begin(self, data, account='a', job='job'):
        return self.pool.begin(account, job, len(data), hashlib.sha256(data).hexdigest(), 60)

    def upload(self, data, offset=0):
        return self.pool.upload('a', 'job', offset, data, hashlib.sha256(data).hexdigest())

    def test_chunk_retry_integrity_isolation_and_release(self):
        data = bytes(range(256)) * 2048
        self.begin(data)
        for offset in (0, 256 * 1024):
            chunk = data[offset:offset + 256 * 1024]
            self.upload(chunk, offset)
            self.assertEqual(self.upload(chunk, offset)['received'], offset + len(chunk))
        self.pool.commit('a', 'job')
        first = self.pool.download('a', 'job', 0)
        second = self.pool.download('a', 'job', first['next_offset'])
        self.assertEqual(first['data'] + second['data'], data)
        self.assertTrue(second['eof'])
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])
        with self.assertRaises(PayloadError):
            self.pool.download('b', 'job', 0)
        self.pool.release('a', 'job'); self.pool.release('a', 'job')
        with self.assertRaises(PayloadError): self.pool.status('a', 'job')

    def test_conflicts_overflow_and_expiry_without_extension(self):
        self.begin(b'abc'); self.upload(b'ab')
        with self.assertRaises(PayloadError): self.upload(b'xy')
        with self.assertRaises(PayloadError): self.upload(b'cd', 2)
        self.now = 50; self.begin(b'abc')
        self.now = 60; self.pool.sweep()
        with self.assertRaises(PayloadError): self.pool.status('a', 'job')
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])

    def test_global_quota_and_failed_hash_cleanup(self):
        self.begin(b'a' * (700 * 1024))
        with self.assertRaises(PayloadError): self.begin(b'b' * (700 * 1024), 'b')
        self.pool.release('a', 'job')
        self.begin(b'abc'); self.upload(b'xyz')
        with self.assertRaises(PayloadError): self.pool.commit('a', 'job')
        with self.assertRaises(PayloadError): self.pool.status('a', 'job')

    def test_process_death_leaves_no_payload_path(self):
        code = '''import sys,os,hashlib
sys.path.insert(0,sys.argv[1])
from media_payload import PayloadPool
p=PayloadPool(sys.argv[2],1024,reserve=0)
data=b'harmless-process-death-fixture'
digest=hashlib.sha256(data).hexdigest()
p.begin('a','job',len(data),digest,60)
p.upload('a','job',0,data,digest)
os._exit(0)
'''
        subprocess.run([sys.executable, '-c', code,
                        str(Path(__file__).parents[1] / 'candidates'), self.temp.name], check=True)
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])


if __name__ == '__main__': unittest.main()
