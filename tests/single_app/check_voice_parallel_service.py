"""Synthetic Dot staged pages and bounded, ordered report receipts. No real audio."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import voice_service as service
import voice_outcome
from whisper_client import TranscriptionError


class ParallelService(unittest.TestCase):
    def setUp(self):
        self.jobs = service.VoiceJobs()
        self.worker = object()
        self.source = ('generation', 'chat', 'audio', 'auto', 'staged', 'event')
        self.clips = tuple(bytes([i]) * 100 for i in range(20))
        self.renew = Mock()

    def tearDown(self):
        with self.jobs.lock:
            for job in self.jobs.current.values():
                job['consumed'].set()

    def read(self, part, window=2, *, source=None, worker=None, **fields):
        return self.jobs.read('a', worker or self.worker, source or self.source,
                              lambda _: self.clips, renew=self.renew,
                              part=part, staged=True, window=window, **fields)

    def verify(self, part, digest, *, source=None, worker=None):
        self.jobs.verify_part('a', worker or self.worker, source or self.source, part, digest)

    def report(self, part, digest, action='recognized', **fields):
        return self.jobs.report('a', self.worker, self.source, part, digest, action, **fields)

    def test_rolling_window_limit_backpressure_and_order(self):
        for width in range(1, 9):
            with self.subTest(width=width):
                self.source = ('source', width)
                released = 0
                for head, clip in enumerate(self.clips):
                    while released < min(head + width, len(self.clips)):
                        page = self.read(released, width)
                        self.assertEqual(page.get('window', 1), width)
                        if width == 1:
                            self.assertNotIn('window', page)
                        released += 1
                    for part in reversed(range(head, released)):
                        digest = sha256(self.clips[part]).hexdigest()
                        self.verify(part, digest)
                        if part != head:
                            with self.assertRaisesRegex(TranscriptionError, 'REPORT_INVALID'):
                                self.report(part, digest)
                    if released < len(self.clips):
                        before = self.renew.call_count
                        with self.assertRaisesRegex(TranscriptionError, 'PART_UNAVAILABLE'):
                            self.read(released, width)
                        self.assertEqual(self.renew.call_count, before)
                    digest = sha256(clip).hexdigest()
                    self.assertEqual(self.report(head, digest),
                                     ('recognition', 5 * (head + 1), 20, head + 1, 0))
                    with self.assertRaises(TranscriptionError):
                        self.verify(head, digest)
                self.assertEqual(self.report(19, digest, 'translating'), ('translate', None, 20, 20, 0))
                with self.assertRaises(TranscriptionError):
                    self.report(19, digest, 'translating')
                self.assertFalse(self.jobs.current)

    def test_overlapping_first_reads_refuse_before_renew_or_second_compute(self):
        started, release = Event(), Event()

        def compute(_):
            started.set()
            release.wait(5)
            return (b'a' * (service.CHUNK_BYTES + 1),)

        work = Mock(side_effect=compute)
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.jobs.read, 'a', self.worker, self.source, work,
                                renew=self.renew, part=0, staged=True)
            try:
                self.assertTrue(started.wait(5))
                with self.assertRaisesRegex(TranscriptionError, '^AUDIO_RUN_ACTIVE$'):
                    self.read(0, 1)
                self.assertEqual(self.renew.call_count, 1)
            finally:
                release.set()
            page = first.result(timeout=5)
        self.assertFalse(self.jobs.opening)
        with self.assertRaisesRegex(TranscriptionError, '^AUDIO_RUN_ACTIVE$'):
            self.read(0, 1)
        last = self.read(0, 1, byte_offset=page['next_byte_offset'])
        self.assertTrue(last['part_complete'])
        self.assertNotIn('a', self.jobs.current)
        for language, mode in [('auto', 'staged'), ('he', 'staged'), ('auto', 'direct')]:
            source = self.source[:3] + (language, mode, 'event')
            with self.assertRaisesRegex(TranscriptionError, '^AUDIO_RUN_ACTIVE$'):
                self.jobs.read('a', self.worker, source, work, renew=self.renew,
                               part=0, staged=mode == 'staged')
        work.assert_called_once()
        self.assertEqual(self.renew.call_count, 2)
        identity = ('a', self.worker, 'generation', 'chat', 'audio', 'event')
        self.assertFalse(self.jobs.recognition_complete(*identity))
        self.report(0, last['part_sha256'])
        self.assertTrue(self.jobs.recognition_complete(*identity))
        for idx in range(len(identity)):
            other = list(identity)
            other[idx] = 'other'
            self.assertFalse(self.jobs.recognition_complete(*other))
        with self.assertRaisesRegex(TranscriptionError, '^AUDIO_PART_UNAVAILABLE$'):
            self.read(0, 1)
        self.jobs.reports['a', self.source].expires = 0
        self.assertFalse(self.jobs.recognition_complete(*identity))

    def test_renew_exception_releases_start_guard(self):
        self.renew.side_effect = TranscriptionError('READ_NOT_GRANTED')
        with self.assertRaisesRegex(TranscriptionError, 'READ_NOT_GRANTED'):
            self.read(0)
        self.assertFalse(self.jobs.opening)
        self.renew.side_effect = None
        self.assertEqual(self.read(0)['part'], 0)

    def test_consecutive_gaps_require_order_and_exact_digest(self):
        self.clips = self.clips[:3]
        a, b = [self.read(i)['part_sha256'] for i in range(2)]
        with self.assertRaisesRegex(TranscriptionError, 'AUDIO_REPORT_INVALID'):
            self.report(1, b, 'gap', failure_stage='decode')
        self.assertEqual(self.report(0, a, 'gap', failure_stage='decode'),
                         ('recognition', 0, 3, 0, 1))
        for index, digest, stage in [(0, a, 'decode'), (1, a, 'decode'), (1, b, 'transfer')]:
            with self.assertRaisesRegex(TranscriptionError, 'AUDIO_REPORT_INVALID'):
                self.report(index, digest, 'gap', failure_stage=stage)
        self.assertEqual(self.report(1, b, 'gap', failure_stage='recognition'),
                         ('recognition', 0, 3, 0, 2))
        last = self.read(2)
        self.assertEqual(last['gaps'], 2)
        self.assertEqual(self.report(2, last['part_sha256']), ('recognition', 33, 3, 1, 2))
        self.assertFalse(self.jobs.recognition_complete('a', self.worker, 'generation', 'chat', 'audio', 'event'))

    def test_pending_fixes_width_before_first_release(self):
        ready = Event()
        self.addCleanup(ready.set)
        def compute(_):
            ready.wait(5)
            return self.clips
        with patch.object(service, 'WAIT_SECONDS', 0):
            pending = self.jobs.read('a', self.worker, self.source, compute,
                                     part=0, staged=True, window=6)
        self.assertEqual((pending['state'], pending['window']), ('processing', 6))
        for width in (1, 2, 8):
            with self.assertRaises(TranscriptionError):
                self.read(0, width)
        self.renew.assert_not_called()
        ready.set()
        self.assertEqual(self.read(0, 6)['window'], 6)

    def test_invalid_widths_and_nonstaged_fail_before_work(self):
        for window in (0, 9, True, 1.0, None, '6'):
            with self.assertRaises(TranscriptionError):
                self.read(0, window)
        for part in (None, 0):
            with self.assertRaises(TranscriptionError):
                self.jobs.read('a', self.worker, self.source, self.fail, part=part, window=2)
        self.assertFalse(self.jobs.current)
        self.renew.assert_not_called()

    def test_multipage_order_partial_cannot_verify_or_commit(self):
        self.clips = (b'a', b'b' * (service.CHUNK_BYTES + 1), b'c')
        a = self.read(0)['part_sha256']
        first = self.read(1)
        b = first['part_sha256']
        self.verify(0, a)
        with self.assertRaises(TranscriptionError):
            self.verify(1, b)
        self.report(0, a)
        with self.assertRaises(TranscriptionError):
            self.report(1, b)
        for part, offset, width in ((2, 0, 2), (1, 0, 2), (1, service.CHUNK_BYTES, 1)):
            with self.assertRaises(TranscriptionError):
                self.read(part, width, byte_offset=offset)
        self.assertTrue(self.read(1, byte_offset=first['next_byte_offset'])['part_complete'])
        c = self.read(2)['part_sha256']
        self.verify(1, b)
        self.verify(2, c)
        self.assertEqual(self.report(1, b, 'gap', failure_stage='decode'), ('recognition', 33, 3, 1, 1))
        self.assertEqual(self.report(2, c), ('recognition', 66, 3, 2, 1))
        with self.assertRaises(TranscriptionError):
            self.report(2, b, 'translating')
        self.assertEqual(self.report(2, c, 'translating'), ('translate', None, 3, 2, 1))

    def test_partial_stop_cannot_bypass_earliest_digest(self):
        self.clips = (b'x', b'y' * (service.CHUNK_BYTES + 1), b'z')
        a, b = [self.read(i)['part_sha256'] for i in range(2)]
        with self.assertRaises(TranscriptionError):
            self.report(0, b, 'stopped')
        with self.assertRaises(TranscriptionError):
            self.report(1, b, 'stopped')
        self.report(0, a)
        self.assertEqual(self.report(1, b, 'stopped'), ('stop', None, 3, 1, 0))
        self.assertFalse(self.jobs.current)
        with self.assertRaises(TranscriptionError):
            self.read(1, byte_offset=service.CHUNK_BYTES)

    def test_wrong_worker_event_generation_digest_and_expired_tracker(self):
        a, b = [self.read(i)['part_sha256'] for i in range(2)]
        for opts in ({'worker': object()}, {'source': self.source[:-1] + ('other',)},
                     {'source': ('new',) + self.source[1:]}):
            with self.assertRaises(TranscriptionError):
                self.verify(1, b, **opts)
            with self.assertRaises(TranscriptionError):
                self.read(2, **opts)
        with self.assertRaises(TranscriptionError):
            self.verify(1, a)
        with self.assertRaises(TranscriptionError):
            self.report(0, b)
        tracker = self.jobs.reports['a', self.source]
        tracker.expires = 0
        with self.assertRaises(TranscriptionError):
            self.verify(1, b)
        with self.assertRaises(TranscriptionError):
            self.report(0, a)
        with self.assertRaises(TranscriptionError):
            self.read(2)

    def test_stop_clears_window_and_only_its_own_job(self):
        a, b = [self.read(i)['part_sha256'] for i in range(2)]
        with self.assertRaises(TranscriptionError):
            self.report(1, b, 'stopped')
        self.assertEqual(self.report(0, a, 'stopped'), ('stop', None, 20, 0, 0))
        self.assertFalse(self.jobs.current)
        self.assertFalse(self.jobs.reports['a', self.source].outstanding)
        with self.assertRaises(TranscriptionError):
            self.verify(1, b)
        self.clips = self.clips[:2]
        self.source = ('second',)
        self.read(0)
        self.read(1)
        self.read(0, source=('third',))
        current = self.jobs.current['a']
        deadline = current['idle_deadline']
        self.report(0, a)
        self.report(1, b, 'stopped')
        self.assertIs(self.jobs.current['a'], current)
        self.assertEqual(current['idle_deadline'], deadline)
        self.verify(0, a, source=('third',))

    def test_racing_reads_and_reports_move_each_cursor_once(self):
        def race(action):
            barrier = Barrier(2)
            def run(_):
                barrier.wait(timeout=5)
                try:
                    action()
                    return True
                except TranscriptionError:
                    return False
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(pool.map(run, range(2))), 1)
        race(lambda: self.read(0))
        self.read(1)
        race(lambda: self.report(0, sha256(self.clips[0]).hexdigest()))
        self.read(2)
        with self.assertRaises(TranscriptionError):
            self.read(3)

    def test_authorized_progress_only_on_ordered_reports(self):
        host = Mock()
        host.process.poll.return_value = None
        workers = SimpleNamespace(running={'a': host}, voice_jobs=self.jobs, storage=None)
        notify = Mock()
        access = Mock(return_value=None)
        def call(stage, i, digest=None):
            return service.transcribe_authorized(
                Mock(), workers, 'a', 'generation', '1@lid', 'source', 'auto', access,
                renew=lambda: 200, notify=notify, event_ref='event', alias='test',
                all_access=lambda *_: True, part=i, byte_limit=196608, progress_action=stage,
                part_digest=digest, window=2 if stage == 'read' else 1)
        with patch.object(service, 'account_is_current', return_value=True), \
                patch.object(service.legacy_permissions, 'blocked', return_value=False), \
                patch.object(service.archive_client, 'query', return_value='audio'), \
                patch('codex_sends.WorkerTextClient'), \
                patch('voice_audio.prepare', return_value=(b'a' * 100000, b'b' * 100000)):
            a, b = [call('read', i)['part_sha256'] for i in range(2)]
            self.assertEqual([c.kwargs['stage'] for c in notify.call_args_list], ['start', 'recognition'])
            notify.reset_mock()
            duplicate = call('read', 0)
            self.assertEqual(duplicate, dict(error_code='AUDIO_RUN_ACTIVE'))
            self.assertEqual(voice_outcome.outcome(duplicate), dict(
                state='failed', failed_stage='capacity', error_code='AUDIO_RUN_ACTIVE'))
            self.assertEqual(call('verify', 1, b)['state'], 'authorized')
            self.assertEqual(call('recognized', 1, b)['error_code'], 'AUDIO_REPORT_INVALID')
            access.return_value = 'READ_NOT_GRANTED'
            self.assertEqual(call('verify', 1, b)['error_code'], 'READ_NOT_GRANTED')
            self.assertEqual(call('recognized', 0, a)['error_code'], 'READ_NOT_GRANTED')
            notify.assert_not_called()
            access.return_value = None
            for i, digest in enumerate((a, b)):
                self.assertEqual(call('recognized', i, digest), dict(
                    state='reported', stage='recognition', part=i, part_sha256=digest,
                    progress_percent=(i+1)*50, completed=i+1, gaps=0, lease_expires=200))
            self.assertEqual([c.args[0] for c in notify.call_args_list], [50, 100])


if __name__ == '__main__':
    unittest.main()
