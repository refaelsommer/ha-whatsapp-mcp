"""Synthetic transport and decoding only. No model or live service is called."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'clients'), str(ROOT / 'whatsapp_mcp')]
import dot_voice_worker as worker
import voice_audio
from voice_service import VoiceJobs


def packets(clip, index, count):
    for offset in range(0, len(clip), voice_audio.CHUNK_BYTES):
        item = dict(voice_audio.chunk(clip, offset), part=index, parts=count)
        if item['part_complete'] and index + 1 < count:
            item['next_part'] = index + 1
        yield item


class LocalWorker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clip = voice_audio._encode(b'\x00\x40' * (worker.RATE * 588 // 10))

    def setUp(self):
        self.session = worker.Session('/fixture', {})
        self.infer_patch = patch.object(worker, "_infer", return_value="synthetic")
        self.fake = self.infer_patch.start()
        self.addCleanup(self.infer_patch.stop)

    def test_long_flow(self):
        for i in range(20):
            result = self.session.process(packets(self.clip, i, 20))
            self.assertEqual(result.part, i)
            self.assertNotIn('synthetic', repr(result))
        self.assertEqual(self.session.samples, worker.RATE * 1176)
        self.assertEqual(self.fake.call_count, 20)

    def test_server_reports_follow_private_completion(self):
        jobs, identity = VoiceJobs(), object()
        def prepare(progress):
            return (self.clip,) * 20
        def read(index):
            offset = 0
            while True:
                packet = jobs.read('slot',identity,'event',prepare,part=index,
                                   staged=True,byte_offset=offset)
                yield packet
                if packet['part_complete']:
                    return
                offset = packet['next_byte_offset']
        for index in range(20):
            result = self.session.process(read(index))
            self.assertEqual(jobs.reports['slot','event'].completed,index)
            report = jobs.report('slot',identity,'event',index,result.part_sha256,'recognized')
            self.assertEqual(report,('recognition',5*(index+1),20))
        self.assertEqual(self.session.samples, worker.RATE * 1176)
        self.assertEqual(jobs.report('slot',identity,'event',19,result.part_sha256,'translating'),
                         ('translate',None,20))

    def test_stop_at_third(self):
        for i in range(2):
            self.session.process(packets(self.clip, i, 20))
        self.fake.side_effect = RuntimeError('sensitive')
        with self.assertRaisesRegex(worker.Failure, '^recognition$'):
            self.session.process(packets(self.clip, 2, 20))
        self.assertEqual(self.session.completed, 2)
        self.assertEqual(self.session.samples, worker.RATE * 1176 // 10)
        with self.assertRaisesRegex(worker.Failure, 'closed'):
            self.session.process(packets(self.clip, 2, 20))

    def test_bad_chunks(self):
        items = list(packets(self.clip, 0, 20))
        for modified in (items[:-1], items[::-1], items + items,
                         [dict(v, part_sha256='0'*64) for v in items],
                         [dict(v, chunk_sha256='0'*64) for v in items],
                         [dict(v, parts=True) for v in items]):
            with self.assertRaises(worker.Failure):
                worker.Session('/fixture', {}).process(modified)
        self.fake.assert_not_called()

    def test_decode_timeout(self):
        with patch.object(subprocess, 'check_output', side_effect=subprocess.TimeoutExpired('ffmpeg', 30)):
            with self.assertRaisesRegex(worker.Failure, 'decode_timeout'):
                self.session.process(packets(self.clip, 0, 20))
        self.assertEqual(self.session.completed, 0)
        self.fake.assert_not_called()

    def test_inference_timeout(self):
        self.infer_patch.stop()
        ctx = Mock()
        reader = Mock()
        reader.poll.return_value = False
        ctx.Pipe.return_value = (reader, Mock())
        with patch.object(worker.multiprocessing, 'get_context', return_value=ctx):
            with self.assertRaisesRegex(worker.Failure, 'recognition_timeout'):
                self.session.process(packets(self.clip, 0, 20))
        ctx.Process.return_value.kill.assert_called_once()
        self.assertEqual(self.session.completed, 0)


if __name__ == '__main__':
    unittest.main()
