"""Offline authorization boundaries for private per-part processing."""
from pathlib import Path
from hashlib import sha256
import sys
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'clients'), str(ROOT / 'whatsapp_mcp')]
import dot_voice_worker as worker
import voice_audio
import voice_pipeline as pipeline


class Authorization(unittest.TestCase):
    def test_verified_pages_get_one_check_each_side_of_attempt(self):
        session = worker.Session('/fixture', {})
        steps = []
        def verify():
            steps.append('verify')
            return True

        def decode(data, deadline, decoders):
            steps.append('decode')
            return b'\0' * 32000

        def recognize(*args):
            steps.append('recognize')
            return 'fixture'

        with patch.object(worker, '_decode', decode), \
                patch.object(worker, '_infer', recognize):
            for index in range(20):
                data = bytes([index]) * (voice_audio.CHUNK_BYTES + 1)
                pages = [dict(voice_audio.chunk(data, offset), part=index, parts=20,
                              part_start_ms=index*1000, part_end_ms=(index+1)*1000)
                         for offset in (0, voice_audio.CHUNK_BYTES)]
                if index < 19:
                    pages[-1]['next_part'] = index+1
                result = session.process(pages if index % 2 else tuple(pages),
                                         authorize=verify, lease_expires=time.time()+200)
                self.assertEqual((result.part, result.part_sha256), (index, sha256(data).hexdigest()))
        self.assertEqual(steps, ['verify', 'decode', 'recognize', 'verify'] * 20)

    def test_lazy_input_denied_before_iteration(self):
        class Lazy(list):
            def __iter__(self):
                raise AssertionError('premature read')

        def source():
            raise AssertionError('premature read')
            yield {}

        for pages in (Lazy(), source(), [Mock()]):
            verify = Mock(return_value=False)
            with self.assertRaisesRegex(pipeline.Failure, 'authorization'):
                worker.Session('/fixture', {}).process(pages, authorize=verify, lease_expires=time.time()+200)
            verify.assert_called_once()

    def test_expired_before_assembly(self):
        with self.assertRaisesRegex(pipeline.Failure, 'lease_deadline'):
            pipeline.authorize_assembly([{}], self.fail, time.monotonic()-1)

    @patch.object(pipeline, 'sleep')
    def test_revocation_blocks_attempt_retry_and_both_result_types(self, sleep):
        success = pipeline.Attempt('fixture', 1)
        transient = pipeline.Failure('recognition_resource')
        for outcomes, permitted in (([], 0), ([transient], 1), ([success], 1), ([transient]*3, 3)):
            service = pipeline.TranscriptionPipeline()
            verify = Mock(side_effect=[True]*permitted + [False])
            attempt = Mock(side_effect=outcomes)
            with self.assertRaisesRegex(pipeline.Failure, 'authorization'):
                service.process(pipeline.Part(0, 2, 0, 1, 'digest'), attempt,
                                authorize=verify, deadline=service.deadline, local=True)
            self.assertEqual(attempt.call_count, permitted)
            self.assertEqual(verify.call_count, permitted+1)
            self.assertEqual(service.progress, pipeline.Progress(0, 0, 2))
            self.assertTrue(service.closed)


if __name__ == '__main__':
    unittest.main()
