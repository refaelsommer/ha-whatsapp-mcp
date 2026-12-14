"""Exercise the owner audio route, job ledger and MCP page shape offline."""
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
import sys
from threading import Event
from time import time
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from cloud_catalog import AccountEndpoint
import paired_audio
from scoped_invocation import COMMON, bind
from voice_audio import PreparedClip, PCM_BYTES_PER_SECOND, WIDE_CHUNK_BYTES
from voice_service import VoiceJobs
from whisper_client import TranscriptionError


class WholeNoteRoute(TestCase):
    def setUp(self):
        self.chat = '100000001@s.whatsapp.net'
        self.quote = 'note'
        self.request = dict(chat_jid=self.chat, message_id='request', event_ref='a'*32,
                            executor_token='t'*48, epoch=3)
        event = ('new', 'stamp')
        origin = dict(reply_to=dict(status='available', media_type='audio', message_id=self.quote))
        _, digest = paired_audio.audio_source(origin, self.request['event_ref'], event[0])
        action = paired_audio.invocation_action_key('person-a', 'generation', self.chat, 'request', event)
        accounts = Mock(context_sync=None)
        accounts.generation.return_value = 'generation'

        def query(statement, *args):
            if 'FROM invocation_event_refs' in statement:
                return Mock(fetchone=lambda: (*event, digest, 'he'))
            if 'FROM invocation_sources' in statement:
                return Mock(fetchone=lambda: (*event, 100, 'owner'))
            return Mock(fetchone=lambda: None)
        accounts.connect.return_value.execute.side_effect = query

        def context(name, args):
            self.assertEqual(name, 'message_context')
            row = dict(id=args['message_id'], chat_jid=self.chat)
            if row['id'] == 'request':
                row['reply_to'] = self.quote
            else:
                row['media_type'] = 'audio'
            return dict(structuredContent=dict(chat_jid=self.chat, target_index=0, messages=[row]))

        self.enterContext(patch('approval_notices.ApprovalNotices'))
        self.enterContext(patch('paired_audio.require_owner'))
        self.enterContext(patch('paired_audio.require_active_owner', return_value=action))
        self.enterContext(patch('paired_audio.awaiting_activation', return_value=False))
        self.enterContext(patch('voice_window.window', return_value=300))
        self.expiry = int(time()) + 300
        self.renew = self.enterContext(patch('voice_window.renew', return_value=self.expiry))
        self.enterContext(patch('archive_client.query', side_effect=lambda *_: dict(
            verified=True, voice_attachment_kind='audio')))
        self.enterContext(patch('voice_service.account_is_current', return_value=True))
        self.blocked = self.enterContext(patch('legacy_permissions.blocked', return_value=False))
        self.enterContext(patch('chat_permissions.account_role', return_value='read'))
        self.notify = Mock(return_value=True)
        self.enterContext(patch('voice_progress.make_voice_progress', return_value=self.notify))
        self.enterContext(patch('codex_sends.WorkerTextClient'))
        self.regular = self.enterContext(patch('voice_audio.prepare'))
        self.prepare = self.enterContext(patch('voice_audio.prepare_whole'))
        self.clip = PreparedClip(b'OggS' + bytes(34000), 0, 11 * PCM_BYTES_PER_SECOND)
        self.prepare.return_value = (self.clip,)
        self.jobs = VoiceJobs()
        worker = Mock(token='fixture')
        worker.process.poll.return_value = None
        workers = SimpleNamespace(running={'person-a': worker}, voice_jobs=self.jobs, profiles={})
        profile = dict(invocation_source_events=True, cloud_write_preflight=True, token='fixture',
                       send_recipients=[self.chat], signal=dict(invocation_names='Example'),
                       invocation_routes={self.chat: dict(automation='example', editable=False, quote_required=True)})
        endpoint = AccountEndpoint('person-a', {'invocation_start', 'invocation_finish', 'typing',
            'message_context', 'send_message'}, lambda: [], context)
        self.route = bind(endpoint, profile, SimpleNamespace(root=Path('/fixture'), accounts=accounts),
                          Mock(), workers=workers)

    def tearDown(self):
        with self.jobs.lock:
            for job in self.jobs.current.values():
                job['consumed'].set()

    def call(self, **options):
        result = self.route.call_tool('get_invocation_audio', dict(self.request, **options))
        data = result['structuredContent']
        self.assertNotIn('audio_base64', result['content'][0]['text'])
        self.assertEqual(json.loads(result['content'][0]['text']),
                         {k: v for k, v in data.items() if k != 'audio_base64'})
        return data

    def read(self, **options):
        args = dict(whole=True, progress_action='read', part=0, byte_limit=WIDE_CHUNK_BYTES)
        return self.call(**(args | options))

    def test_one_note_one_digest_one_receipt(self):
        self.assertTrue(self.call(progress_action='preflight')['notice_confirmed'])
        self.renew.assert_not_called()
        self.prepare.assert_not_called()
        self.notify.reset_mock()
        page = self.read()
        raw = b64decode(page.pop('audio_base64'), validate=True)
        self.assertEqual(raw, self.clip)
        digest = sha256(raw).hexdigest()
        self.assertEqual(page, dict(part=0, parts=1, part_complete=True, part_start_ms=0,
            part_end_ms=11000, byte_offset=0, byte_count=len(raw), part_bytes=len(raw),
            chunk_sha256=digest, part_sha256=digest, mime_type='audio/ogg',
            gaps=0, lease_expires=self.expiry))
        self.notify.assert_not_called()
        self.assertEqual(self.read()['error_code'], 'AUDIO_PART_UNAVAILABLE')
        self.assertEqual(self.call(progress_action='read', part=0)['error_code'], 'AUDIO_PART_UNAVAILABLE')
        self.renew.reset_mock()
        self.assertEqual(self.call(progress_action='verify', part=0, part_sha256='0'*64)['error_code'],
                         'AUDIO_REPORT_INVALID')
        for _ in range(2):
            self.assertEqual(self.call(progress_action='verify', part=0, part_sha256=digest),
                             dict(state='authorized', part=0, part_sha256=digest))
        self.renew.assert_not_called()
        self.renew.return_value = self.expiry + 5
        self.assertEqual(self.call(progress_action='recognized', part=0, part_sha256=digest),
                         dict(state='reported', part=0, part_sha256=digest, completed=1,
                              progress_percent=100, gaps=0, stage='recognition', lease_expires=self.expiry+5))
        self.assertEqual(self.call(progress_action='recognized', part=0, part_sha256=digest)['error_code'],
                         'AUDIO_REPORT_INVALID')
        self.notify.assert_called_once_with(100, stage='recognition', part=1, total=1, gaps=0)
        self.prepare.assert_called_once()
        self.regular.assert_not_called()

    def test_pages_stay_one_part_and_recheck_selection_and_permissions(self):
        clip = PreparedClip(b'OggS' + bytes(WIDE_CHUNK_BYTES), 0, 110 * PCM_BYTES_PER_SECOND)
        self.prepare.return_value = (clip,)
        first = self.read(window=1)
        self.assertFalse(first['part_complete'])
        self.assertNotIn('next_part', first)
        offset = first['next_byte_offset']
        self.assertEqual(offset, WIDE_CHUNK_BYTES)
        before = self.renew.call_count
        self.assertEqual(self.call(progress_action='verify', part=0, part_sha256=first['part_sha256'])['error_code'],
                         'AUDIO_REPORT_INVALID')
        self.assertEqual(self.read()['error_code'], 'AUDIO_PART_UNAVAILABLE')
        self.assertEqual(self.call(progress_action='read', part=0, byte_offset=offset)['error_code'],
                         'AUDIO_PART_UNAVAILABLE')
        self.blocked.return_value = True
        self.assertEqual(self.read(byte_offset=offset), {'error_code': 'READ_NOT_GRANTED'})
        self.blocked.return_value = False
        self.quote = 'replacement'
        self.assertEqual(self.read(byte_offset=offset), {'error_code': 'AUDIO_SOURCE_UNAVAILABLE'})
        self.assertEqual(self.renew.call_count, before)
        self.quote = 'note'
        last = self.read(byte_offset=offset)
        self.assertTrue(last['part_complete'])
        self.assertNotIn('next_byte_offset', last)
        self.assertNotIn('next_part', last)
        self.assertEqual([p['part_sha256'] for p in (first, last)], [sha256(clip).hexdigest()]*2)
        self.assertEqual(b''.join(b64decode(p['audio_base64']) for p in (first, last)), clip)
        self.notify.assert_not_called()
        self.prepare.assert_called_once()

    def test_pending_polls_stay_on_one_job(self):
        release = Event()
        self.addCleanup(release.set)
        def pending(*_, download_progress):
            release.wait(5)
            download_progress(0, len(self.clip))
            download_progress(len(self.clip), len(self.clip))
            return (self.clip,)
        self.prepare.side_effect = pending
        with patch('voice_service.WAIT_SECONDS', 0):
            self.assertEqual(self.read(), dict(error_code='TRANSCRIPTION_PREPARING',
                state='processing', retry_after_seconds=1, lease_expires=self.expiry))
            self.assertEqual(self.call(progress_action='read', part=0)['error_code'], 'AUDIO_PART_UNAVAILABLE')
        release.set()
        self.assertTrue(self.read()['part_complete'])
        self.prepare.assert_called_once()
        self.regular.assert_not_called()
        self.notify.assert_not_called()

    def test_reject_ineligible_requests_before_starting_work(self):
        schema = paired_audio.direct_schema(COMMON)['inputSchema']
        self.assertNotIn('whole', schema['required'])
        self.assertNotIn('whole', paired_audio.schema(COMMON)['inputSchema']['properties'])
        for invalid in (False, 1, 'true', None):
            with self.assertRaises(ValueError):
                self.read(whole=invalid)
        for options in (dict(part=1), dict(window=2), dict(progress_action='verify'),
                        dict(progress_action='recognized'), dict(progress_action='preflight')):
            with self.assertRaises(ValueError):
                self.read(**options)
        with self.assertRaises(ValueError):
            self.call(whole=True)
        self.blocked.return_value = True
        self.assertEqual(self.read(), {'error_code': 'READ_NOT_GRANTED'})
        self.renew.assert_not_called()
        self.prepare.assert_not_called()
        self.regular.assert_not_called()

    def test_excess_duration_no_fallback(self):
        self.prepare.side_effect = TranscriptionError('AUDIO_DURATION_UNSUPPORTED')
        self.assertEqual(self.read(), dict(error_code='AUDIO_DURATION_UNSUPPORTED', limit_seconds=120))
        self.assertFalse(self.jobs.current)
        self.assertFalse(self.jobs.reports)
        self.regular.assert_not_called()

    def test_revocation_during_download_aborts_without_releasing_audio(self):
        def revoked(*_, download_progress):
            download_progress(0, len(self.clip))
            self.blocked.return_value = True
            download_progress(len(self.clip), len(self.clip))
            self.fail('download callback accepted revoked access')
        self.prepare.side_effect = revoked
        self.assertEqual(self.read(), {'error_code': 'READ_NOT_GRANTED'})
        self.assertFalse(self.jobs.current)
        self.assertFalse(self.jobs.reports)
        self.notify.assert_not_called()

    def test_regular_continuation_cannot_become_whole(self):
        self.regular.return_value = (self.clip,)
        first = self.call(progress_action='read', part=0, byte_limit=8192)
        offset = first['next_byte_offset']
        self.assertEqual(self.read(byte_offset=offset), {'error_code': 'AUDIO_PART_UNAVAILABLE'})
        self.prepare.assert_not_called()
        self.assertTrue(self.call(progress_action='read', part=0, byte_offset=offset)['part_complete'])
        self.regular.assert_called_once()


if __name__ == '__main__':
    main()
