"""Match the direct HA request/receipt contract to the private window, with synthetic audio."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'clients'), str(ROOT/'whatsapp_mcp')]
import voice_audio
from voice_service import VoiceJobs


class WindowProtocol(unittest.TestCase):
    def test_contiguous_results_while_later_parts_are_buffered(self):
        from check_voice_audio import worker
        for seconds in (1176, 2700):
            with self.subTest(seconds=seconds):
                clips = voice_audio.prepare(worker(seconds), 'example@g.us', 'fixture')
                from dot_voice_worker import _assemble
                jobs = VoiceJobs()
                compute = Mock(return_value=clips)
                key = ('fixture', object(), ('fixture',))
                width = 6
                buffered = {}
                acknowledged = []
                cursor = 0
                pages_read = 0
                for expected in range(20):
                    while cursor < len(clips) and len(buffered) < width:
                        offset, pages = 0, []
                        while True:
                            item = jobs.read(*key, compute, part=cursor, staged=True,
                                             byte_limit=196608, byte_offset=offset, window=width)
                            self.assertEqual(item['window'],width)
                            pages.append(item)
                            pages_read += 1
                            if item['part_complete']:
                                break
                            offset = item['next_byte_offset']
                        raw, part = _assemble(pages, cursor, len(clips))
                        self.assertEqual(raw, clips[cursor])
                        buffered[cursor] = part
                        cursor += 1
                    for idx in reversed(buffered):
                        jobs.verify_part(*key, idx, buffered[idx].digest)
                    if len(buffered)>1:
                        with self.assertRaisesRegex(Exception, 'AUDIO_REPORT_INVALID'):
                            jobs.report(*key, expected+1, buffered[expected+1].digest, 'recognized')
                    part = buffered.pop(expected)
                    result = jobs.report(*key, expected, part.digest, 'recognized')
                    self.assertEqual(result, ('recognition',5*(expected+1),20,expected+1,0))
                    acknowledged.append(part)
                compute.assert_called_once()
                self.assertEqual([p.start_ms for p in acknowledged], [0]+[p.end_ms for p in acknowledged[:-1]])
                self.assertEqual(acknowledged[-1].end_ms, seconds*1000)
                self.assertEqual(pages_read,20 if seconds==1176 else 60)
                self.assertFalse(jobs.current)
                self.assertFalse(buffered)
                self.assertEqual(jobs.report(*key,19,part.digest,'translating')[0],'translate')


if __name__ == '__main__':
    unittest.main()
