"""Offline checks for the optional staged audio read window."""
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import paired_audio
from account_inventory import paired_tools
from grok_runtime import GrokRuntime
from scoped_invocation import COMMON


class VoiceWindowSchema(TestCase):
    def test_discovery_and_grok_isolation(self):
        tools = list(paired_tools())
        for prefix in ('person_a__', 'person_b__'):
            for entry in (paired_audio.direct_schema(COMMON), paired_audio.schema(COMMON, native=True)):
                tools.append(dict(entry, name=prefix + entry['name']))
        host = SimpleNamespace(list_tools=lambda: tools, call_tool=Mock())
        grok = GrokRuntime(host)
        discovered = {entry['name'] for entry in grok.list_tools()}
        for entry in tools:
            name, schema = entry['name'], entry['inputSchema']
            if name.endswith('__get_invocation_audio'):
                self.assertNotIn('window', schema['required'])
                limit = schema['properties']['window']
                self.assertEqual([limit[k] for k in ('type', 'minimum', 'maximum', 'default')],
                                 ['integer', 1, 8, 1])
                if name.startswith('paired_phone__'):
                    self.assertTrue({'account_ref', 'generation_stamp'} <= set(schema['required']))
                self.assertIn(name, discovered)
            elif name.endswith(('__transcribe_invocation_audio','__transcribe_message')):
                self.assertNotIn(name, discovered)
                with self.assertRaises(ValueError):
                    grok.call_tool(name, {})
            else:
                self.assertNotIn('window', schema['properties'])
        host.call_tool.assert_not_called()

    def setUp(self):
        self.accounts = Mock()
        self.request = dict(chat_jid='100000001@s.whatsapp.net', message_id='source',
                            event_ref='e'*32, executor_token='t'*48, epoch=1)
        self.verify = Mock()
        self.service = self.enterContext(patch('voice_service.transcribe_authorized'))

    def execute(self, *, enrolled=False, direct=True, **fields):
        key = 'owner-phone-person-b' if enrolled else 'personal-whatsapp-assistant'
        return paired_audio.execute(
            self.accounts, SimpleNamespace(profiles={}), 'person-b', 'generation',
            dict(self.request, **fields), COMMON, {self.request['chat_jid']: dict(automation=key)},
            self.verify, None, enrolled, 'fixture', direct=direct)

    def test_reject_before_any_selection(self):
        for enrolled in (True, False):
            for value in (None, True, False, 0, -1, 9, 1.0, '2'):
                with self.subTest(value=value, enrolled=enrolled), self.assertRaises(ValueError):
                    self.execute(enrolled=enrolled, progress_action='read', window=value)
            for action in ('preflight', 'verify', 'recognized', 'gap', 'translating', 'stopped'):
                args = dict(progress_action=action)
                if action != 'preflight':
                    args.update(part=0, part_sha256='a'*64)
                if action == 'gap':
                    args['failure_stage'] = 'decode'
                with self.subTest(action=action, enrolled=enrolled), self.assertRaises(ValueError):
                    self.execute(enrolled=enrolled, window=1, **args)
            for direct in (True, False):
                with self.assertRaises(ValueError):
                    self.execute(enrolled=enrolled, direct=direct, window=2)
        self.accounts.connect.assert_not_called()
        self.verify.assert_not_called()
        self.service.assert_not_called()

    def test_owner_caption_selector(self):
        row = dict(media_type='video', from_me=True, text='Bot, please transcribe this video')
        for text in (row['text'], 'רובי תמלל את הסרטון', 'Bot: transcribe'):
            self.assertTrue(paired_audio.video_command(dict(row, text=text), ['Bot','רובי']))
        for edit in (dict(from_me=False),
                     dict(text='Bot, what time?'),dict(text="Bot do not transcribe"),dict(text='Other transcribe')):
            self.assertFalse(paired_audio.video_command(dict(row, **edit), ['Bot']))

    def test_summary_requires_owner_reply_command(self):
        from cloud_listener import read_failure_hint
        for command in ('סכם', 'תסכמי לי', 'תן לי תקציר', 'אפשר סיכום קצר', 'תוכל לסכם',
                        'summarise', 'could you please summarize this'):
            row = dict(text='Bot, ' + command, from_me=True, reply_to='video')
            self.assertTrue(paired_audio.video_command(row, ['Bot']), command)
            self.assertFalse(paired_audio.video_command(dict(row, from_me=False), ['Bot']))
        for text in ('Bot, do not summarize', 'Bot, אל תסכם', 'Other summarize', 'Bot summaryless',
                     'Bot, describe this', 'Bot סיכום הפגישה נשלח'):
            self.assertFalse(paired_audio.video_command(dict(row, text=text), ['Bot']), text)
        for language, word in [('en', 'summarize'), ('he', 'סכם')]:
            hint = read_failure_hint(dict(name='person_a__get_invocation_audio', arguments=dict(language=language)),
                                     dict(error_code='AUDIO_SOURCE_UNAVAILABLE'))
            self.assertIn(word, hint)

    def test_video_reselection_and_no_ha_recognition(self):
        for kind, source, mid in (
                ('new', dict(video_command=True,reply_to=dict(status='available', media_type='video', message_id='quoted')), 'quoted'),
                ('edit', dict(source_media_type='video', source_video_id='source'), 'source'),
                ('reaction', dict(target_message=dict(media_type='video', id='reaction')), 'reaction')):
            verified = dict(verified=True, **source)
            event = (kind, 'stamp')
            selected, digest = paired_audio.audio_source(verified, self.request['event_ref'], kind)
            self.assertEqual(selected, mid)
            self.accounts.connect.return_value.execute.return_value.fetchone.return_value = (*event, digest, 'en')
            self.verify.return_value = (event, lambda: verified)
            action = paired_audio.invocation_action_key('person-b', 'generation', self.request['chat_jid'], 'source', event)
            with patch('paired_audio.require_owner'), patch('paired_audio.require_active_owner', return_value=action), \
                    patch('paired_audio.awaiting_activation', return_value=False), patch('voice_progress.make_voice_progress'):
                self.service.reset_mock()
                self.assertEqual(self.execute(direct=False)['error_code'], 'UNSUPPORTED_AUDIO_FORMAT')
                self.service.assert_not_called()
                for command in ('preflight','read'):
                    self.execute(progress_action=command)
                    self.assertTrue(self.service.call_args.kwargs['video'])
                    self.assertEqual(self.service.call_args.args[5], mid)
                check = self.service.call_args.args[7]
                self.assertIsNone(check())
                verified.clear()
                verified.update(verified=True, reply_to=dict(status='available', media_type='audio', message_id=mid))
                self.assertEqual(check(), 'AUDIO_SOURCE_UNAVAILABLE')
                self.service.reset_mock()
                self.assertEqual(self.execute(progress_action='read')['error_code'], 'AUDIO_SOURCE_UNAVAILABLE')
                self.service.assert_not_called()

    def test_pass_only_explicit_read_window_on_verified_source(self):
        quote = dict(status='available', media_type='audio', message_id='audio')
        verified = dict(verified=True, reply_to=quote)
        event = ('new', 'stamp')
        mid, digest = paired_audio.audio_source(verified, self.request['event_ref'], event[0])
        self.accounts.connect.return_value.execute.return_value.fetchone.return_value = (*event, digest, 'en')
        self.verify.return_value = (event, lambda: verified)
        action = paired_audio.invocation_action_key('person-b', 'generation', self.request['chat_jid'], 'source', event)
        with patch('paired_audio.require_owner'), patch('paired_audio.require_active_owner', return_value=action), \
                patch('paired_audio.awaiting_activation', return_value=False), patch('voice_progress.make_voice_progress'):
            for enrolled in (True, False):
                for args in ({}, {'window': 1}, {'window': 8}):
                    self.execute(enrolled=enrolled, progress_action='read', **args)
                    call = self.service.call_args
                    self.assertEqual(call.args[5], mid)
                    self.assertEqual(call.kwargs.get('extended_dot',False),
                                     not enrolled and args.get('window',1)==1)
                    self.assertEqual('window' in call.kwargs, 'window' in args)
                    self.assertEqual(call.kwargs.get('window'), args.get('window'))
                self.service.reset_mock()
                self.execute(enrolled=enrolled, progress_action='read', window=8, event_ref='f'*32)
                self.service.assert_not_called()


if __name__ == '__main__':
    main()
