"""Bounded private framing and failure checks using anonymous pipes."""
import json
import os
from pathlib import Path
import sys
from threading import Thread
from time import monotonic, time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'clients'), str(ROOT/'whatsapp_mcp')]
from dot_voice_worker import _transcribe
from dot_voice_bridge import FRAME_LIMIT, _Link, run
from dot_voice_parallel import ParallelSession, _Slot
from voice_audio import chunk
from voice_pipeline import Failure, Part, PartStatus


class RecognitionSettings(unittest.TestCase):
    def test_one_beam_search_without_sampling_fallback(self):
        for language in ('en', 'he', None):
            with self.subTest(language=language):
                model = Mock()
                samples = object()
                result = _transcribe(model, samples, language)
                self.assertIs(result, model.transcribe.return_value)
                model.transcribe.assert_called_once_with(
                    samples, language=language, beam_size=5, temperature=0.0,
                    condition_on_previous_text=False, vad_filter=False)


class ControlDeadline(unittest.TestCase):
    def setUp(self):
        self.now = int(monotonic())
        session = ParallelSession('unused', {}, 'en', width=8)
        self.addCleanup(session.close)
        self.link = _Link(None, None, session)
        self.args = dict(part=0, part_sha256='a' * 64)
        self.slot = _Slot(Part(0, 2, 0, 1000, self.args['part_sha256']), self.now + 120, Mock())
        session._slots[0] = self.slot
        session._status[0] = PartStatus(0, 'processing')
        self.write = self.enterContext(patch.object(self.link, '_write'))
        self.future = self.enterContext(patch('dot_voice_bridge.Future')).return_value
        for module in ('voice_pipeline', 'dot_voice_parallel', 'dot_voice_bridge'):
            self.enterContext(patch(module + '.monotonic', side_effect=lambda: self.now))

    def test_page_delay_keeps_one_original_control_request(self):
        def delayed(*, timeout):
            self.assertAlmostEqual(timeout, 120)
            self.now += 65
            return {'ok': True}
        self.future.result.side_effect = delayed
        for index, op in enumerate(('verify', 'result', 'gap'), 1):
            self.slot.deadline = self.now + 120
            self.assertEqual(self.link.request(op, **self.args), {'ok': True})
            self.write.assert_called_with(dict(op=op, id=index, **self.args), deadline=self.slot.deadline)
            self.assertEqual(self.write.call_count, index)
            self.assertEqual(self.future.result.call_count, index)

    def test_original_slot_bounds_wait_including_write(self):
        def queued_write(frame, *, deadline):
            self.assertEqual(deadline, self.slot.deadline)
            self.now += 70
            self.link.session._idle = self.now + 300
        self.write.side_effect = queued_write
        self.future.result.side_effect = TimeoutError
        with self.assertRaisesRegex(Failure, 'lease_deadline'):
            self.link.request('result', **self.args)
        self.future.result.assert_called_once_with(timeout=50)
        self.write.assert_called_once()

    def test_earliest_outstanding_bound_survives_head_release(self):
        other = _Slot(Part(1, 2, 1000, 2000, 'b' * 64), self.now + 220, Mock())
        self.link.session._status[1] = PartStatus(1, 'processing')
        self.link.session._slots[1] = other
        def release_head(frame, *, deadline):
            self.assertEqual(deadline, self.slot.deadline)
            del self.link.session._slots[0]
        self.write.side_effect = release_head
        self.future.result.return_value = {'state': 'authorized'}
        self.link.request('verify', part=1, part_sha256=other.part.digest)
        self.future.result.assert_called_once_with(timeout=120)
        self.write.assert_called_once()

    def test_late_reply_rejected_at_absolute_cap(self):
        self.link.deadline = self.now + 20
        def late(*, timeout):
            self.assertAlmostEqual(timeout, 20)
            self.now += 21
            return {'ok': True}
        self.future.result.side_effect = late
        with self.assertRaisesRegex(Failure, 'lease_deadline'):
            self.link.request('gap', **self.args)
        self.write.assert_called_once()

    def test_wrong_slot_or_expired_never_sent(self):
        for change in (dict(part=1), dict(part_sha256='b' * 64)):
            with self.assertRaisesRegex(Failure, 'authorization'):
                self.link.request('verify', **{**self.args, **change})
        self.now = self.slot.deadline
        with self.assertRaisesRegex(Failure, 'lease_deadline'):
            self.link.request('verify', **self.args)
        self.write.assert_not_called()

    def test_abort_while_reply_pending(self):
        def aborted(*, timeout):
            self.link.abort()
            return {'ok': True}
        self.future.result.side_effect = aborted
        with self.assertRaisesRegex(Failure, 'closed'):
            self.link.request('verify', **self.args)
        self.write.assert_called_once()


class Frames(unittest.TestCase):
    def setUp(self):
        src, write = os.pipe()
        read, sink = os.pipe()
        self.tx = os.fdopen(write, 'wb', buffering=0)
        self.rx = os.fdopen(read, 'rb')
        self.session = ParallelSession('unused', {}, 'en', width=8)
        self.thread = Thread(target=run, args=(self.session,src,sink), daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup, src, sink)
        self.first = self.receive()
        self.assertEqual(self.first, dict(op='read',id=1,part=0,byte_offset=0))

    def cleanup(self, src, sink):
        self.tx.close()
        self.thread.join(3)
        self.rx.close()
        os.close(src)
        os.close(sink)
        self.assertFalse(self.thread.is_alive())

    def receive(self):
        import select
        self.assertTrue(select.select([self.rx], [], [], 4)[0])
        return json.loads(self.rx.readline())

    def failed(self, reason=None):
        reply = self.receive()
        self.assertEqual(set(reply), {'op','stage'})
        self.assertEqual(reply['op'], 'failed')
        if reason:
            self.assertEqual(reply['stage'], reason)
        self.assertIsNone(self.session._child)

    def test_eof_aborts_without_readmission(self):
        self.tx.close()
        self.failed()

    def test_malformed(self):
        self.tx.write(b'{"unexpected":"sensitive fake text"}\n')
        self.failed()

    def test_unknown_correlation(self):
        self.tx.write(b'{"id":2,"reply":{}}\n')
        self.failed()

    def test_no_newline(self):
        self.tx.write(b'x' * (FRAME_LIMIT + 1))
        self.failed()

    def test_split_expired_page(self):
        page = chunk(b'fixture',0)
        page.update(part=0, parts=1, part_start_ms=0, part_end_ms=1000, lease_expires=time()-1, window=8)
        data = json.dumps(dict(id=1,reply=page)).encode() + b'\n'
        for i in range(0,len(data),7):
            self.tx.write(data[i:i+7])
        self.failed('lease_deadline')

    def test_tampered_page(self):
        page = chunk(b'fixture',0)
        page.update(part=0, parts=1, part_start_ms=0, part_end_ms=1000, lease_expires=time()+180, window=8,
                    part_sha256='0'*64)
        self.tx.write(json.dumps(dict(id=1,reply=page)).encode()+b'\n')
        self.failed('integrity')


if __name__ == '__main__':
    unittest.main()
