import hashlib
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_payload import PayloadPool, PayloadError


class ReservationTests(unittest.TestCase):
    def test_real_blocks_private_descriptor_and_release(self):
        with tempfile.TemporaryDirectory() as directory:
            pool = PayloadPool(directory, 1048576, reserve=0, reserve_storage=True)
            self.addCleanup(pool.close)
            data = b'x'*262144
            digest = hashlib.sha256(data).hexdigest()
            pool.begin('person-a', 'job', len(data), digest, 300)
            stream = pool.jobs[('person-a','job')]['file']
            info = os.fstat(stream.fileno())
            self.assertGreaterEqual(info.st_blocks*512, len(data))
            self.assertEqual(info.st_nlink, 0)
            self.assertEqual(list(Path(directory).iterdir()), [])
            # Already-reserved bytes need no second allocation budget.
            with patch('media_payload.shutil.disk_usage', return_value=SimpleNamespace(free=0)):
                pool.upload('person-a', 'job', 0, data, digest)
            pool.commit('person-a', 'job')
            self.assertEqual(pool.download('person-a','job',0)['data'], data)
            pool.release('person-a','job')
            self.assertTrue(stream.closed)

    def test_reservation_and_postallocation_reserve_failures_close_descriptor(self):
        for failure in ('allocation', 'reserve'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                pool = PayloadPool(directory, 1000, reserve=10, reserve_storage=True)
                streams = []
                original = tempfile.TemporaryFile
                def create(*args, **kwargs):
                    stream = original(*args, **kwargs)
                    streams.append(stream)
                    return stream
                allocation = OSError('fixture full') if failure == 'allocation' else None
                with patch('media_payload.tempfile.TemporaryFile', side_effect=create), \
                     patch('media_payload.reserve_payload', side_effect=allocation), \
                     patch('media_payload.shutil.disk_usage', side_effect=[SimpleNamespace(free=10000), SimpleNamespace(free=0)]):
                    with self.assertRaises(PayloadError):
                        pool.begin('person-b','job',100,'a'*64,300)
                self.assertEqual(len(streams),1)
                self.assertTrue(streams[0].closed)
                self.assertFalse(pool.jobs)
                self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == '__main__': unittest.main()
