"""Offline 20-part acceptance for the real job ledger and signed notice path.

Only preparation, permission answers and the provider are synthetic. These
checks do not exercise an ASR engine, perform a translation or deliver a reply.
"""
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

import check_transfer_notice as fixtures
from owner_phone_policy import request_language
from voice_audio import PreparedClip, PCM_BYTES_PER_SECOND
from voice_progress import make_voice_progress
from voice_service import VoiceJobs, transcribe_authorized


class LongProgress(TestCase):
    def setUp(self):
        self.lane = fixtures.VoiceNoticeTests()
        self.addCleanup(self.lane.doCleanups)
        self.lane.setUp()
        worker = SimpleNamespace(process=Mock(), token='synthetic')
        worker.process.poll.return_value = None
        self.workers = SimpleNamespace(running={self.lane.ref: worker}, voice_jobs=VoiceJobs())
        self.checked = Mock(return_value=('audio', None))
        self.renew = Mock(return_value=300)
        self.enterContext(patch('voice_service.legacy_permissions.blocked', return_value=False))
        self.prepare = self.enterContext(patch('voice_audio.prepare', side_effect=self.make_parts))

    @staticmethod
    def make_parts(client, jid, mid, *, download_progress, encoded):
        # Unequal source byte increments. No reason to wait for real time.
        for count in (0, 23, 100):
            download_progress(count, 100)
        for number in range(1, 21):
            encoded(number, 20)
        step = 135 * PCM_BYTES_PER_SECOND
        return tuple(PreparedClip(bytes([i]), i * step, (i + 1) * step)
                     for i in range(20))

    def configure(self, request, spoken):
        self.spoken = spoken
        self.locale = request_language(request, ['Helper', 'עוזר'], spoken)
        self.assertNotEqual(self.locale, spoken)
        self.notify = make_voice_progress(
            self.lane.accounts, self.lane.provider, self.lane.ref, 'generation',
            self.lane.chat, 'source', 'e' * 32, self.locale, self.lane.access, direct=True)
        self.assertTrue(self.call('preflight')['notice_confirmed'])
        self.assertFalse(self.call('preflight')['notice_confirmed'])
        self.prepare.assert_not_called()
        self.renew.assert_not_called()

    def call(self, action, index=0, digest=None, failure=None):
        return transcribe_authorized(
            self.lane.accounts, self.workers, self.lane.ref, 'generation',
            self.lane.chat, 'clip', self.spoken, self.lane.access, alias='synthetic',
            all_access=lambda *_: True, checked_media=self.checked, notify=self.notify,
            event_ref='e' * 32, renew=self.renew, part=index, progress_action=action,
            part_digest=digest, failure_stage=failure, window=8 if action == 'read' else 1)

    @property
    def texts(self):
        return [args['text'] for _, args in self.lane.operations]

    def run_recording(self, missing):
        completed = 0
        for base in (0, 8, 16):
            pages = {}
            before = len(self.texts)
            for i in range(base, min(base + 8, 20)):
                page = self.call('read', i)
                self.assertEqual(page.get('part'), i, page.get('error_code'))
                self.assertEqual(page['part_end_ms'], (i + 1) * 135000)
                pages[i] = page['part_sha256']
            if base == 0:
                self.assertIn('23%', self.texts[2])
                self.assertIn('100%', self.texts[3])
                self.assertNotIn('%', self.texts[4])
                self.assertTrue(self.texts[-2].endswith('100%'))
                self.assertTrue(self.texts[-1].endswith('0%'))
                before = len(self.texts)
            # Out-of-order authorizations are valid, out-of-order commits are not.
            for i in reversed(pages):
                self.assertEqual(self.call('verify', i, pages[i])['state'], 'authorized')
            self.assertEqual(self.call('recognized', base + 1, pages[base + 1])['error_code'],
                             'AUDIO_REPORT_INVALID')
            self.assertEqual(len(self.texts), before)
            for i, digest in pages.items():
                if i in missing:
                    result = self.call('gap', i, digest, 'recognition')
                else:
                    result = self.call('recognized', i, digest)
                    completed += 1
                self.assertEqual((result['part'], result['part_sha256']), (i, digest))
                self.assertEqual((result['completed'], result['gaps'], result['progress_percent']),
                                 (completed, i + 1 - completed, completed * 5))
                self.assertTrue(self.texts[-1].endswith(f' {completed * 5}%'))
            self.assertEqual(len(self.texts) - before, len(pages))
        self.assertFalse(self.workers.voice_jobs.current)
        self.assertEqual(len({args['job'] for _, args in self.lane.operations[1:]}), 1)
        self.prepare.assert_called_once()
        self.assertTrue(all(any('א' <= c <= 'ת' for c in t) == (self.locale == 'he')
                            for t in self.texts))
        self.assertEqual(self.lane.operations[0][0], 'send_message')
        for op, args in self.lane.operations[1:]:
            self.assertRegex(args['proof'], r'^[a-f0-9]{64}$')
            self.assertEqual((op, args['chat_jid'], args['message_id'], args['reply_to']),
                             ('edit_transfer_notice', self.lane.chat, 'receipt', 'source'))
        return pages[19]

    def test_partial_hebrew_translation_of_english_after_two_gaps(self):
        self.configure('Helper תמלל ותרגם את ההקלטה לעברית', 'en')
        digest = self.run_recording({2, 19})
        self.assertIn('תומללו 18 מתוך 20', self.texts[-1])
        self.assertIn('חסרים 2', self.texts[-1])
        self.assertEqual(self.call('translating', 19, digest)['stage'], 'translate')
        self.assertIn('מתרגם את הטקסט הזמין', self.texts[-1])
        self.assertIn('חסרים 2', self.texts[-1])
        self.assertNotIn('100%', self.texts[-1])

    def test_complete_english_request_about_hebrew_recording(self):
        self.configure('עוזר Transcribe this Hebrew recording and translate it', 'he')
        digest = self.run_recording(set())
        self.assertIn('part 20 of 20 · 100%', self.texts[-1])
        self.assertEqual(self.call('translating', 19, digest)['stage'], 'translate')
        self.assertIn('Translating', self.texts[-1])

    def test_no_recognized_words_cannot_begin_translation(self):
        self.configure('Helper Transcribe this Hebrew recording', 'he')
        digest = self.run_recording(set(range(20)))
        self.assertIn('transcribed 0 of 20 · gaps 20 · 0%', self.texts[-1])
        before = len(self.texts)
        self.assertEqual(self.call('translating', 19, digest)['error_code'], 'AUDIO_REPORT_INVALID')
        self.assertEqual(len(self.texts), before)


if __name__ == '__main__':
    main()
