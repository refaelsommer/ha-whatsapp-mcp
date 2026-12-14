"""Offline HA service ↔ Dot window. Real Opus, pipes and service receipts, stub ASR."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Event
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'clients'), str(ROOT / 'whatsapp_mcp')]
import dot_voice_parallel as parallel
import dot_voice_worker as worker
from voice_audio import PreparedClip, _encode
from voice_pipeline import Failure
import voice_service as service


def fixture_host(endpoints, folder, hashes, language):
    # The spawned child receives only generated PCM. No model or network.
    def recognize(model, pcm, language, metrics):
        return str(len(pcm) // 2)
    with patch.object(worker, '_load_model', return_value=object()), \
            patch.object(worker, '_recognize', recognize):
        parallel._host(endpoints, folder, hashes, language)


class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clips = []
        offset = 0
        for seconds in (59, 2, 3):
            pcm = b'\x00\x40' * (worker.RATE * seconds)
            cls.clips.append(PreparedClip(_encode(pcm), offset, offset + len(pcm)))
            offset += len(pcm)

    def setUp(self):
        self.jobs = service.VoiceJobs()
        host = Mock()
        host.process.poll.return_value = None
        self.workers = SimpleNamespace(running={'a': host}, voice_jobs=self.jobs, storage=None)
        self.notify = Mock()
        self.access = Mock(return_value=None)
        self.renew = Mock(side_effect=lambda: time.time() + 240)
        self.digests = {}
        self.checks = []
        self.waiting, self.release, self.returned = Event(), Event(), Event()
        self.enterContext(patch.object(parallel, '_host', fixture_host))
        self.enterContext(patch.object(service, 'account_is_current', return_value=True))
        self.enterContext(patch.object(service.legacy_permissions, 'blocked', return_value=False))
        self.enterContext(patch.object(service.archive_client, 'query', return_value='audio'))
        self.enterContext(patch('codex_sends.WorkerTextClient'))
        self.prepare = self.enterContext(patch('voice_audio.prepare', return_value=self.clips))
        self.session = self.enterContext(parallel.ParallelSession('fixture', {}, 'en', width=2))

    def tearDown(self):
        self.release.set()
        self.session.close()
        with self.jobs.lock:
            for job in self.jobs.current.values():
                job['consumed'].set()

    def call(self, action, i, offset=0):
        read = action == 'read'
        return service.transcribe_authorized(
            Mock(), self.workers, 'a', 'generation', '1@lid', 'source', 'auto', self.access,
            renew=self.renew, notify=self.notify, event_ref='event', alias='test',
            all_access=lambda *_: True, part=i, byte_offset=offset, progress_action=action,
            part_digest=None if read else self.digests[i], window=2 if read else 1)

    def submit(self, i, *, delay_release=False):
        pages = []
        offset = 0
        while True:
            page = self.call('read', i, offset)
            pages.append(page)
            if page['part_complete']:
                break
            offset = page['next_byte_offset']
        self.assertEqual(len(pages), 2 if i == 0 else 1)
        digest = self.digests[i] = page['part_sha256']

        def authorize():
            delayed = delay_release and i in self.checks
            self.checks.append(i)
            if delayed:
                self.waiting.set()
                if not self.release.wait(10):
                    return False
            response = self.call('verify', i)
            if delayed:
                self.returned.set()
            return response == dict(state='authorized', part=i, part_sha256=digest)

        self.session.submit(pages, lease_expires=page['lease_expires'], authorize=authorize)

    def commit(self, result):
        i = self.session.completed
        self.assertEqual((result.part, result.part_sha256), (i, self.digests[i]))
        self.assertEqual(result.text, str((59, 2, 3)[i] * worker.RATE))
        self.assertEqual(self.session.capacity, 0)
        self.session.confirm(self.call('recognized', i))

    def test_slow_release_and_real_ordered_receipts(self):
        self.submit(0, delay_release=True)
        self.submit(1)
        renewals = self.renew.call_count
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(self.session.poll, 10)
            try:
                self.assertTrue(self.waiting.wait(5))
                self.assertFalse(result.done())
                self.assertEqual(self.call('read', 2)['error_code'], 'AUDIO_PART_UNAVAILABLE')
                self.assertEqual(self.renew.call_count, renewals)  # verify and rejected reads cannot renew
            finally:
                self.release.set()
            self.commit(result.result(timeout=5))
        self.submit(2)
        self.commit(self.session.poll(5))
        self.commit(self.session.poll(5))
        self.assertTrue(self.session.done)
        self.assertFalse(self.jobs.current)
        self.prepare.assert_called_once()
        self.assertCountEqual(self.checks, [0, 0, 1, 1, 2, 2])
        self.assertEqual([c.args[0] for c in self.notify.call_args_list
                          if c.kwargs['stage'] == 'recognition'], [0, 33, 66, 100])

    def test_stop_while_head_waits_for_authorization_discards_buffered_tail(self):
        self.submit(0, delay_release=True)
        self.submit(1)
        with self.session._condition:
            self.assertTrue(self.session._condition.wait_for(
                lambda: self.session._slots[1].awaiting_release, timeout=5))
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(self.session.poll, 10)
            try:
                self.assertTrue(self.waiting.wait(5))
                self.assertEqual(self.call('stopped', 0)['stage'], 'stop')
                self.assertFalse(self.jobs.current)
                self.assertEqual(self.call('verify', 1)['error_code'], 'AUDIO_REPORT_INVALID')
            finally:
                self.release.set()
            with self.assertRaisesRegex(Failure, 'authorization'):
                result.result(timeout=5)
        self.assertTrue(self.returned.is_set())
        self.assertFalse(self.session._slots)
        self.assertIsNone(self.session._child)
        self.assertEqual(self.session.completed, 0)
        self.assertEqual(self.call('recognized', 0)['error_code'], 'AUDIO_REPORT_INVALID')
        self.assertEqual(self.notify.call_args_list[-1].kwargs['stage'], 'stop')


if __name__ == '__main__':
    unittest.main()
