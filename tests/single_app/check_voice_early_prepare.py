"""Early whole-note lifecycle. Mock grants, download and notices, no live services."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event
from time import time
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from voice_audio import PreparedClip, PCM_BYTES_PER_SECOND
from voice_service import VoiceJobs, transcribe_authorized
from whisper_client import TranscriptionError


class EarlyNote(TestCase):
    def setUp(self):
        self.jobs = VoiceJobs()
        self.worker = Mock(token='synthetic')
        self.worker.process.poll.return_value = None
        self.workers = SimpleNamespace(running={'a': self.worker}, voice_jobs=self.jobs)
        self.checked = Mock(return_value=('audio', None))
        self.notify = Mock(return_value=True)
        self.renew = Mock(return_value=int(time()) + 300)
        self.scope = ('action', 4, int(time()) + 125)
        self.clip = PreparedClip(b'OggS' + bytes(34000), 0, 11 * PCM_BYTES_PER_SECOND)
        self.digest = sha256(self.clip).hexdigest()
        self.enterContext(patch('voice_service.account_is_current', return_value=True))
        self.blocked = self.enterContext(patch('legacy_permissions.blocked', return_value=False))
        self.enterContext(patch('codex_sends.WorkerTextClient'))
        self.timer = self.enterContext(patch('voice_service.Timer'))
        self.regular = self.enterContext(patch('voice_audio.prepare', side_effect=AssertionError('split')))
        self.prepare = self.enterContext(patch('voice_audio.prepare_whole', side_effect=self.download))
        self.started, self.release, self.finished = Event(), Event(), Event()
        self.accounts = Mock()
        self.release.set()

    def tearDown(self):
        self.release.set()
        if self.started.is_set():
            self.finished.wait(3)
        self.regular.assert_not_called()

    def download(self, client, jid, mid, *, download_progress):
        try:
            self.started.set()
            self.assertTrue(self.release.wait(3))
            for count in (0, 10000, len(self.clip)):
                download_progress(count, len(self.clip))
            return self.clip,
        finally:
            self.finished.set()

    def invoke(self, action='prepare_note', **changes):
        args = dict(notify=self.notify, renew=self.renew, part=0, event_ref='a'*32,
                    whole=action == 'read', note_scope=self.scope, alias='fixture',
                    progress_action=action, checked_media=self.checked, all_access=lambda *_: True)
        if action in ('verify', 'recognized'):
            args['part_digest'] = self.digest
        args.update(changes)
        return transcribe_authorized(self.accounts, self.workers, 'a', 'generation', '101@lid',
                                     'note', 'auto', self.fail, **args)

    def start(self):
        self.assertEqual(self.invoke(), {'state': 'note_accepted'})
        self.assertTrue(self.started.wait(3))
        return self.jobs.current['a']

    def test_early_ack_no_media_no_renew_and_one_approved_download(self):
        self.release.clear()
        job = self.start()
        self.assertFalse(job['done'].is_set())
        self.assertEqual(self.invoke(), {'state': 'note_accepted'})
        self.notify.assert_called_once_with(stage='note_claim')
        self.renew.assert_not_called()
        with patch('voice_service.WAIT_SECONDS', 0):
            self.assertEqual(self.invoke('read'), dict(error_code='TRANSCRIPTION_PREPARING',
                state='processing', retry_after_seconds=1, lease_expires=self.renew.return_value))
        self.release.set()
        self.assertTrue(job['done'].wait(3))
        self.assertEqual(self.notify.call_args_list, [call(stage=s) for s in
            ('note_claim', 'note_download', 'note_prepare', 'note_ready')])
        fresh = (*self.scope[:2], self.renew.return_value)
        page = self.invoke('read', note_scope=fresh)
        self.assertEqual((page['parts'], page['part'], page['gaps'], page['part_sha256']),
                         (1, 0, 0, self.digest))
        self.assertNotIn('window', page)
        self.assertNotIn('a', self.jobs.current)
        for _ in range(2):
            self.assertEqual(self.invoke('verify', note_scope=fresh)['state'], 'authorized')
        self.assertEqual(self.invoke('recognized', note_scope=fresh),
            dict(state='reported', stage='recognition', completed=1, gaps=0,
                 part=0, part_sha256=self.digest, progress_percent=100, lease_expires=fresh[2]))
        for action in ('prepare_note', 'read', 'recognized'):
            self.assertIn('error_code', self.invoke(action))
        self.prepare.assert_called_once()

    def test_missing_claim_or_job_cannot_trigger_retrieval(self):
        for action in ('prepare_note', 'cancel_note'):
            for scope in (None, ('action', 1), ('action', True, self.scope[2]), ('action', 1, 0)):
                self.assertIn('error_code', self.invoke(action, note_scope=scope))
        self.assertIn('error_code', self.invoke('read'))
        self.assertIn('error_code', self.invoke('cancel_note'))
        self.notify.assert_not_called()
        self.notify.return_value = False
        self.assertIn('error_code', self.invoke())
        self.assertFalse(self.jobs.current)
        self.notify.return_value = True
        self.assertIn('error_code', self.invoke())
        self.notify.assert_called_once_with(stage='note_claim')
        self.prepare.assert_not_called()
        self.renew.assert_not_called()

    def test_cancel_while_preparing_discards_late_result_and_blocks_downgrade(self):
        self.release.clear()
        job = self.start()
        for _ in range(2):
            self.assertEqual(self.invoke('cancel_note'), {'state': 'note_cancelled'})
        self.release.set()
        self.assertTrue(self.finished.wait(3))
        self.assertTrue(job['done'].is_set())
        self.assertNotIn('result', job)
        self.assertFalse(self.jobs.current)
        self.notify.assert_called_once_with(stage='note_claim')
        self.renew.assert_not_called()
        for options in ({}, dict(note_scope=None), dict(note_scope=None, whole=False)):
            self.assertIn('error_code', self.invoke('read', **options))
        self.assertIn('error_code', self.invoke())
        self.prepare.assert_called_once()

    def test_wrong_scope_and_unissued_offset_do_not_consume_the_job(self):
        job = self.start()
        self.assertTrue(job['done'].wait(3))
        for scope in [('other', 4, self.scope[2]), ('action', 5, self.scope[2])]:
            for action in ('read', 'cancel_note', 'prepare_note'):
                self.assertIn('error_code', self.invoke(action, note_scope=scope))
        self.assertIn('error_code', self.invoke('read', event_ref='b'*32))
        self.assertIn('error_code', self.invoke('read', note_scope=None))
        self.assertIn('error_code', self.invoke('read', byte_offset=8192))
        self.renew.assert_not_called()
        page = self.invoke('read', byte_limit=8192)
        self.assertFalse(page['part_complete'])
        self.assertIn('error_code', self.invoke('verify'))
        self.assertIn('error_code', self.invoke('read'))
        self.assertEqual(self.invoke('cancel_note'), {'state': 'note_cancelled'})
        self.assertNotIn('result', job)
        self.assertFalse(self.jobs.reports)
        self.assertIn('error_code', self.invoke('read', byte_offset=8192))
        self.prepare.assert_called_once()

    def test_expired_preparation_cannot_be_extended_by_a_new_server_expiry(self):
        job = self.start()
        self.assertTrue(job['done'].wait(3))
        lifetime, expire, args = self.timer.call_args.args
        self.assertGreater(lifetime, 0)
        self.assertLessEqual(lifetime, 125)
        expire(*args)
        self.assertFalse(self.jobs.current)
        self.assertNotIn('result', job)
        for action in ('prepare_note', 'read'):
            self.assertIn('error_code', self.invoke(action, note_scope=(*self.scope[:2], self.scope[2]+90)))
        self.assertIn('error_code', self.invoke('read', note_scope=None))
        self.prepare.assert_called_once()
        self.renew.assert_not_called()

    def test_expiry_while_final_renewal_pending_withholds_page(self):
        self.assertTrue(self.start()['done'].wait(3))
        _, expire, args = self.timer.call_args.args
        def renew():
            if self.renew.call_count == 2:
                expire(*args)
            return self.renew.return_value
        self.renew.side_effect = renew
        self.assertEqual(self.invoke('read'), {'error_code': 'AUDIO_SOURCE_UNAVAILABLE'})
        self.assertFalse(self.jobs.reports)
        self.assertFalse(self.jobs.current)
        self.assertIn('error_code', self.invoke('verify'))
        self.prepare.assert_called_once()

    def test_revoked_quote_during_final_renewal_withholds_page(self):
        self.assertTrue(self.start()['done'].wait(3))
        def renew():
            if self.renew.call_count == 2:
                self.checked.return_value = (None, 'AUDIO_SOURCE_UNAVAILABLE')
            return self.renew.return_value
        self.renew.side_effect = renew
        self.assertEqual(self.invoke('read'), {'error_code': 'AUDIO_SOURCE_UNAVAILABLE'})
        self.assertFalse(self.jobs.reports)
        self.assertFalse(self.jobs.current)
        self.checked.return_value = ('audio', None)
        self.assertIn('error_code', self.invoke('verify'))
        self.prepare.assert_called_once()

    def test_timing_has_only_bounded_no_content_counters(self):
        with patch('voice_service.print') as trace:
            self.assertTrue(self.start()['done'].wait(3))
        trace.assert_called_once()
        record = json.loads(trace.call_args.args[0])
        self.assertEqual(record.pop('event'), 'voice_note_timing')
        self.assertEqual(set(record), {'download_ms', 'prepare_ms', 'callback_ms'})
        self.assertTrue(all(type(ms) is int and 0 <= ms <= 300_000 for ms in record.values()))

    def test_revoke_after_ready_clears_buffer_and_disallows_regrant(self):
        job = self.start()
        self.assertTrue(job['done'].wait(3))
        self.blocked.return_value = True
        self.assertEqual(self.invoke('read'), {'error_code': 'READ_NOT_GRANTED'})
        self.blocked.return_value = False
        self.assertNotIn('result', job)
        self.assertFalse(self.jobs.current)
        self.assertIn('error_code', self.invoke('read'))
        self.renew.assert_not_called()
        self.prepare.assert_called_once()

    def test_expired_original_clock_rejects_verify_despite_renewed_lease(self):
        self.assertTrue(self.start()['done'].wait(3))
        page = self.invoke('read')
        self.assertGreater(page['lease_expires'], self.scope[2])
        fresh = (*self.scope[:2], page['lease_expires'])
        with patch('voice_service.time', return_value=self.scope[2]):
            self.assertIn('error_code', self.invoke('verify', note_scope=fresh))
            self.assertIn('error_code', self.invoke('recognized', note_scope=fresh))
        self.assertFalse(self.jobs.reports)

    def test_revocation_during_download_blocks_later_notices_and_read(self):
        self.release.clear()
        job = self.start()
        self.blocked.return_value = True
        self.release.set()
        self.assertTrue(job['done'].wait(3))
        self.blocked.return_value = False
        self.assertEqual(self.invoke('read'), {'error_code':'READ_NOT_GRANTED'})
        self.notify.assert_called_once_with(stage='note_claim')
        self.assertNotIn('result', job)
        self.assertFalse(self.jobs.current)
        self.renew.assert_not_called()

    def test_recheck_at_completion_and_before_release(self):
        def revoke(*, stage):
            if stage == 'note_ready':
                self.checked.return_value = (None, 'AUDIO_SOURCE_UNAVAILABLE')
            return True
        self.notify.side_effect = revoke
        self.release.clear()
        job = self.start()
        self.release.set()
        self.assertTrue(job['done'].wait(3))
        self.checked.return_value = ('audio', None)
        self.assertIn('error_code', self.invoke('read'))
        self.assertNotIn('result', job)
        self.renew.assert_not_called()

    def test_unconfirmed_claim_concurrency_cannot_admit_twice(self):
        claimed, resume = Event(), Event()
        def block(*, stage):
            if stage == 'note_claim':
                claimed.set()
                self.assertTrue(resume.wait(3))
            return True
        self.notify.side_effect = block
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.invoke)
            self.assertTrue(claimed.wait(3))
            self.assertIn('error_code', self.invoke())
            self.assertIn('error_code', self.invoke('read'))
            self.assertFalse(self.started.is_set())
            resume.set()
            self.assertEqual(first.result(timeout=3), {'state':'note_accepted'})
        self.assertIn('audio_base64', self.invoke('read'))
        self.prepare.assert_called_once()

    def test_failures_are_bounded_and_cannot_restart(self):
        self.prepare.side_effect = TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
        self.assertEqual(self.invoke(), {'state':'note_accepted'})
        self.assertEqual(self.invoke('read'), {'error_code':'AUDIO_DURATION_UNSUPPORTED','limit_seconds':120})
        self.assertFalse(self.jobs.current)
        self.assertIn('error_code', self.invoke())
        self.assertIn('error_code', self.invoke('read', note_scope=None))
        with patch('voice_service.MAX_NOTE_EVENTS_PER_ACCOUNT', 1):
            self.assertEqual(self.invoke(event_ref='b'*32, note_scope=('other', 1, self.scope[2])),
                             {'error_code':'TRANSCRIPTION_BUSY'})
        self.prepare.assert_called_once()
        self.notify.assert_called_once_with(stage='note_claim')


if __name__ == '__main__':
    main()
