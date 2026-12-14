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
        self.assertEqual(pending['retry_after_seconds'], 1)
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


class CombinedMediaChecks(unittest.TestCase):
    def setUp(self):
        worker = Mock()
        worker.process.poll.return_value = None
        self.jobs = Mock()
        self.jobs.read.return_value = dict(audio_base64='fixture', part_complete=True)
        self.workers = SimpleNamespace(running={'a': worker}, voice_jobs=self.jobs, storage=None)
        self.enterContext(patch.object(service, 'account_is_current', return_value=True))
        self.blocked = self.enterContext(patch.object(service.legacy_permissions, 'blocked', return_value=False))
        self.archive = self.enterContext(patch.object(service.archive_client, 'query', return_value='audio'))
        self.access = Mock(return_value=None)
        self.combined = Mock(return_value=('audio', None))
        self.renew = Mock(return_value=200)

    def call(self, **changes):
        opts = dict(renew=self.renew, event_ref='event', alias='test', all_access=lambda *_: True,
                    part=0, progress_action='read', checked_media=self.combined, window=2)
        opts.update(changes)
        return service.transcribe_authorized(
            Mock(), self.workers, 'a', 'generation', '1@lid', 'source', 'auto', self.access, **opts)

    def test_each_release_has_fresh_combined_checks_bracketed_by_permission(self):
        events = []
        self.blocked.side_effect = lambda *_: events.append('permission')
        def check():
            events.append('check')
            return 'document', None
        self.combined.side_effect = check
        self.jobs.read.side_effect = lambda *_a, **_k: events.append('read') or self.jobs.read.return_value
        self.assertEqual(self.call()['audio_base64'], 'fixture')
        self.assertEqual(events, ['permission', 'check', 'permission', 'read',
                                  'permission', 'check', 'permission'])
        self.archive.assert_not_called()
        self.access.assert_not_called()
        self.renew.assert_called_once_with()

    def test_changed_source_and_invalid_media_stop_before_work(self):
        for kind, error, expected in ((False, 'AUDIO_SOURCE_UNAVAILABLE', 'AUDIO_SOURCE_UNAVAILABLE'),
                                      (False, None, 'ATTACHMENT_UNAVAILABLE'),
                                      ('video', None, 'UNSUPPORTED_AUDIO_FORMAT')):
            with self.subTest(kind=kind, error=error):
                self.combined.return_value = kind, error
                self.assertEqual(self.call(), dict(error_code=expected))
        self.jobs.read.assert_not_called()
        self.archive.assert_not_called()
        self.access.assert_not_called()
        self.renew.assert_not_called()

    def test_changed_source_during_read_withholds_page_and_renewal(self):
        self.combined.side_effect = [('audio', None), (None, 'AUDIO_SOURCE_UNAVAILABLE')]
        self.assertEqual(self.call(), dict(error_code='AUDIO_SOURCE_UNAVAILABLE'))
        self.jobs.read.assert_called_once()
        self.renew.assert_not_called()
        self.archive.assert_not_called()
        self.access.assert_not_called()

    def test_revoked_permission_after_final_check_withholds_authorization(self):
        self.blocked.side_effect = [False, False, False, True]
        self.assertEqual(self.call(progress_action='verify', part_digest='a'*64, window=1),
                         dict(error_code='READ_NOT_GRANTED'))
        self.jobs.verify_part.assert_called_once()
        self.assertEqual(self.combined.call_count, 2)
        self.renew.assert_not_called()

    def test_unstaged_and_missing_callback_preserve_separate_checks(self):
        for opts in (dict(progress_action=None, window=1), dict(checked_media=None)):
            with self.subTest(opts=opts):
                self.assertEqual(self.call(**opts)['audio_base64'], 'fixture')
                self.assertEqual(self.archive.call_count, 2)
                self.assertEqual(self.access.call_count, 2)
                self.archive.reset_mock()
                self.access.reset_mock()
        self.combined.assert_not_called()


if __name__ == '__main__':
    unittest.main()
