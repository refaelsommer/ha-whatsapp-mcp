"""Sealed-host protocol with synthetic samples. No live speech or network."""
from collections import Counter
from types import SimpleNamespace
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'clients'), str(ROOT/'whatsapp_mcp')]

import dot_voice_parallel as parallel
import dot_voice_worker as worker
from voice_audio import chunk
from voice_pipeline import Failure, Gap, REPORT_MARGIN
from voice_service import VoiceJobs

ORIGINAL = parallel._host


def synthetic_host(endpoints, folder, hashes, language):
    from threading import Barrier
    calls = Counter()
    load = Mock(return_value=object())
    gate = Barrier(len(endpoints), timeout=10)
    def recognize(model, pcm, lang, metrics):
        assert model is load.return_value and load.call_count == 1
        assert load.call_args.kwargs['num_workers'] == len(endpoints)
        assert load.call_args.kwargs['cpu_threads'] == (2 if len(endpoints) == 1 else 1)
        assert lang == language == 'en'
        marker = pcm[0]
        calls[marker] += 1
        if folder == 'barrier' and marker < len(endpoints):
            gate.wait()  # No participant can complete without real concurrency.
            if marker == 0:
                time.sleep(0.3)
        if folder == 'transient' and marker == 0 and calls[0] < 3:
            raise Failure('recognition_resource')
        if folder == 'gap' and marker == 1:
            raise Failure('recognition_resource')
        if folder == 'silent' and marker == 0:
            raise Failure('no_speech')
        if folder in ('active', 'stalled'):
            if folder == 'stalled' and marker == 0:
                time.sleep(90)
            if marker == 0 or folder == 'stalled':
                def segments():
                    for _ in range(24):
                        time.sleep(.1)
                        yield SimpleNamespace(text='fixture')
                list(worker._segment_text(segments(), metrics))
        if folder == 'hang':
            time.sleep(90)
        if folder == 'large':
            return 'x' * (parallel.MAX_RESULT_BYTES + 1)
        return str(marker) + '/' + str(calls[marker])
    with patch.object(worker, '_load_model', load), patch.object(worker, '_recognize', recognize):
        ORIGINAL(endpoints, folder, hashes, language)


def pages(index, total, width):
    page = chunk(bytes([index])*32, 0)
    page.update(part=index, parts=total, part_start_ms=index*1000, part_end_ms=(index+1)*1000, window=width)
    if index + 1 < total:
        page['next_part'] = index + 1
    return [page]


def receipt(session, result):
    gap = isinstance(result, Gap)
    completed = session.completed + int(not gap)
    value = dict(state='reported', stage='recognition', part=result.part,
                 part_sha256=result.part_sha256, completed=completed,
                 gaps=session.gaps + int(gap), progress_percent=100*completed//result.parts)
    if gap:
        value['failure_stage'] = 'recognition'
    return value


class Parallel(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(parallel, '_host', synthetic_host)
        patcher.start()
        self.addCleanup(patcher.stop)
        decode = patch.object(worker, '_decode', side_effect=lambda data, deadline, decoders: data[:1]*(2*worker.RATE))
        self.decode_patch = decode
        self.decoder = decode.start()
        self.addCleanup(decode.stop)

    def session(self, mode='ok', width=2):
        instance = parallel.ParallelSession(mode, {}, 'en', width=width)
        self.addCleanup(instance.close)
        return instance

    def submit(self, session, total, auth=lambda:True, seconds=120):
        session.submit(pages(session.next_part, total, session.width),
                       authorize=auth, lease_expires=time.time()+seconds)

    def test_allocate_only_usable_lanes_without_changing_window(self):
        for total in (1, 2, 3, 8, 9):
            with self.subTest(total=total):
                session = self.session('barrier', 8)
                checks = [Mock(return_value=True) for _ in range(total)]
                for index in range(total):
                    while session.capacity:
                        self.submit(session, total, checks[session.next_part])
                    self.assertEqual(session.width, 8)
                    self.assertEqual(len(session._pipes), 2 * min(total, 8))
                    result = session.poll(5)
                    self.assertEqual((result.part, result.text), (index, str(index)+'/1'))
                    self.assertEqual(checks[index].call_count, 2)
                    session.confirm(receipt(session, result))
                self.assertTrue(session.done)
                self.assertFalse(session._pipes)
                self.assertIsNone(session._child)

    def test_six_real_threads_one_host_twenty_ordered_receipts(self):
        session = self.session('barrier', 6)
        checks = [Mock(return_value=True) for _ in range(20)]
        for i in range(20):
            while session.capacity:
                self.submit(session, 20, checks[session.next_part])
            if i == 0:
                with self.assertRaisesRegex(Failure, 'window_full'):
                    self.submit(session, 20)
                with session._condition:
                    self.assertTrue(session._condition.wait_for(lambda:session._slots[5].awaiting_release, 5))
                self.assertIsNone(session.poll(0.01))
                self.assertEqual(checks[5].call_count, 1)
            result = session.poll(5)
            self.assertEqual((result.part, result.text), (i, str(i)+'/1'))
            self.assertEqual(session.capacity, 0)
            with self.assertRaisesRegex(Failure, 'receipt_pending'):
                session.poll()
            self.assertEqual(checks[i].call_count, 2)
            session.confirm(receipt(session, result))
        self.assertTrue(session.done)
        self.assertEqual(session.completed, 20)
        self.assertFalse(session._pipes)
        self.assertIsNone(session._child)

    def test_real_codec_multi_page_and_widths(self):
        from voice_audio import _encode, CHUNK_BYTES, WIDE_CHUNK_BYTES
        self.decode_patch.stop()
        clip = _encode(b'\x00\x40' * (worker.RATE*59))
        self.assertGreater(len(clip), CHUNK_BYTES)
        for width in (2, 8):
            session = self.session(width=width)
            for i, limit in enumerate((CHUNK_BYTES, WIDE_CHUNK_BYTES)):
                parts = []
                for offset in range(0,len(clip),limit):
                    page = chunk(clip,offset,limit)
                    page.update(part=i,parts=2,part_start_ms=i*59000,part_end_ms=(i+1)*59000,window=width)
                    if i == 0 and page['part_complete']:
                        page['next_part'] = 1
                    parts.append(page)
                session.submit(parts,authorize=lambda:True,lease_expires=time.time()+120)
            for i in range(2):
                result = session.poll(5)
                self.assertEqual((result.part,result.samples),(i,59*worker.RATE))
                session.confirm(receipt(session,result))
            self.assertTrue(session.done)

    def test_close_during_authorization(self):
        from threading import Event
        entered, release = Event(), Event()
        def check():
            entered.set()
            return release.wait(3)
        session = self.session()
        try:
            self.submit(session,2,check)
            self.assertTrue(entered.wait(1))
            session.close()
            self.assertIsNone(session._child)
            self.assertFalse(session._pipes)
        finally:
            release.set()
        with self.assertRaisesRegex(Failure,'closed'):
            session.poll()
        self.decoder.assert_not_called()

    def test_service_fence(self):
        jobs = VoiceJobs()
        session = self.session()
        key = ('fixture',object(),('event',))
        def compute(progress):
            return tuple(bytes([i])*32 for i in range(4))
        for i in range(4):
            while session.capacity:
                n = session.next_part
                page = jobs.read(*key, compute, part=n, staged=True, window=session.width)
                page.update(part_start_ms=n*1000, part_end_ms=(n+1)*1000)
                def verify(part=n, digest=page['part_sha256']):
                    jobs.verify_part(*key, part, digest)
                    return True
                session.submit([page], lease_expires=time.time()+120, authorize=verify)
            result = session.poll(5)
            stage, pct, total, completed, gaps = jobs.report(*key, i, result.part_sha256, 'recognized')
            session.confirm(dict(state='reported', stage=stage, part=i, completed=completed,
                                 part_sha256=result.part_sha256, gaps=gaps, progress_percent=pct))
        self.assertTrue(session.done)
        self.assertFalse(jobs.current)

    def test_buffered_revocation_is_terminal(self):
        session = self.session('barrier')
        self.submit(session,2)
        self.submit(session,2,Mock(side_effect=[True,False]))
        result = session.poll(5)
        session.confirm(receipt(session,result))
        with self.assertRaisesRegex(Failure, 'authorization'):
            session.poll()
        self.assertFalse(session._slots)
        self.assertIsNone(session._child)
        self.assertEqual(session.completed, 1)

    def test_retries_and_gap_preserve_later_content(self):
        for mode in ('transient','gap'):
            session = self.session(mode)
            for i in range(3):
                while session.capacity:
                    self.submit(session,3)
                result = session.poll(5)
                if mode == 'gap' and i == 1:
                    self.assertIsInstance(result, Gap)
                    self.assertEqual((result.start_ms,result.end_ms), (1000,2000))
                else:
                    self.assertEqual(result.text, str(i) + ('/3' if i==0 and mode=='transient' else '/1'))
                session.confirm(receipt(session,result))
            self.assertEqual(session.completed, 3 if mode=='transient' else 2)
            retried = session.part_status[0 if mode == 'transient' else 1]
            self.assertEqual(retried.attempts, 3)
            self.assertEqual(retried.state, 'completed' if mode == 'transient' else 'failed')
        self.assertEqual(self.decoder.call_count,6)

    def test_silent_head_does_not_close_lane_or_count_as_recognized(self):
        session = self.session('silent')
        for i in range(4):
            while session.capacity:
                self.submit(session, 4)
            result = session.poll(5)
            if i == 0:
                self.assertIsInstance(result, Gap)
                self.assertEqual((result.stage, result.start_ms, result.end_ms), ('no_speech', 0, 1000))
            else:
                self.assertEqual(result.text, f'{i}/1')
            session.confirm(receipt(session, result))
        self.assertEqual((session.completed, session.gaps), (3, 1))
        self.assertTrue(session.done)

    def test_only_part_no_speech_still_fails(self):
        session = self.session('silent')
        self.submit(session, 1)
        with self.assertRaisesRegex(Failure, 'no_speech'):
            session.poll(5)

    def test_unknown_or_wrong_receipt_stops_window(self):
        for change in (None, {'part':False}, {'part_sha256':'bad'}, {'stage':'translate'},
                       {'completed':0}, {'gaps':1}, {'progress_percent':100}, {'state':'pending'},
                       {'error_code':'denied'}, {'failure_stage':'recognition'}):
            session = self.session()
            self.submit(session, 2)
            result = session.poll(5)
            with self.assertRaisesRegex(Failure, 'receipt'):
                session.confirm(dict(receipt(session,result), **change) if change else None)
            self.assertFalse(session._slots)
            self.assertIsNone(session._child)

    def test_malformed_page_and_width_refused(self):
        for width in (1,9,True):
            with self.assertRaisesRegex(Failure,'window'):
                self.session(width=width)
        for change in ({'window':1},{'part':1},{'part_sha256':'x'},{'part_start_ms':1}):
            session = self.session()
            bad = pages(0,2,2)
            bad[0].update(change)
            with self.assertRaises(Failure):
                session.submit(bad,lease_expires=time.time()+120,authorize=lambda:True)
            self.assertIsNone(session._child)
        self.decoder.assert_not_called()

    def test_denial_stops_before_decode_and_no_result_overflow(self):
        for mode,auth,reason in [('denied',False,'authorization'),('large',True,'result_size')]:
            session = self.session(mode)
            self.submit(session,1,lambda:auth)
            with self.assertRaisesRegex(Failure, reason):
                session.poll(5)
            self.assertIsNone(session._child)
            self.assertFalse(session._pipes)
        self.assertEqual(self.decoder.call_count,1)

    def test_only_matching_activity_keeps_one_attempt_alive(self):
        with patch('voice_pipeline.RECOGNITION_IDLE_SECONDS', 1.5):
            for mode in ('active','stalled'):
                session = self.session(mode)
                checks = [Mock(return_value=True) for _ in range(2)]
                for auth in checks:
                    self.submit(session, 2, auth)
                try:
                    for _ in range(100):
                        value = session.poll(.05)
                        if value is not None:
                            break
                    self.assertEqual(mode, 'active')
                    self.assertEqual(value.text, '0/1')
                    self.assertEqual(session.part_status[0].state, 'awaiting_report')
                    self.assertEqual(session.part_status[0].segments, 24)
                    session.confirm(receipt(session, value))
                    # Part 1 waited for the ordered head longer than the
                    # watchdog. It finished computing, so must survive.
                    second = session.poll(1)
                    self.assertEqual(second.text, '1/1')
                    session.confirm(receipt(session, second))
                    self.assertEqual([c.call_count for c in checks], [2,2])
                    self.assertEqual([x.state for x in session.part_status], ['completed'] * 2)
                except Failure as exc:
                    self.assertEqual(mode, 'stalled')
                    self.assertEqual(str(exc), 'recognition_stall')
                    self.assertEqual([c.call_count for c in checks], [1,1])
                    self.assertEqual([x.state for x in session.part_status], ['failed','cancelled'])
                    self.assertEqual((session.completed,session.gaps), (0,0))
                self.assertIsNone(session._child)
                self.assertFalse(session._slots)

    def test_activity_cannot_extend_hard_deadline_or_repeat(self):
        state = parallel.RecognitionActivity(285, last_signal=0)
        state.advance(1, 145)
        with self.assertRaisesRegex(Failure, 'incomplete_frame'):
            state.advance(1, 149)
        self.assertEqual(state.last_signal, 145)
        with self.assertRaisesRegex(Failure, 'lease_deadline'):
            state.advance(2, 285)

    def test_deadline_without_poll_and_process_loss(self):
        for action in ('expired','cancel','death'):
            session = self.session('hang')
            self.submit(session,2,seconds=REPORT_MARGIN+1 if action=='expired' else 120)
            child = session._child
            pipes = session._pipes[:]
            if action=='cancel':
                session.close()
            elif action=='death':
                child.kill()
            with session._condition:
                self.assertTrue(session._condition.wait_for(lambda:session._failure, 5))
            with self.assertRaisesRegex(Failure,dict(expired='lease_deadline',cancel='closed',
                                                     death='incomplete_frame')[action]):
                session.poll()
            self.assertTrue(all(p.closed for p in pipes))
            self.assertFalse(session._slots)
            self.assertIsNone(session._child)


if __name__ == '__main__':
    unittest.main()
