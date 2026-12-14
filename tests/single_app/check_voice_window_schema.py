"""Offline checks for Dot's optional staged audio read window."""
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
                self.assertNotIn(name, discovered)
                with self.assertRaises(ValueError):
                    grok.call_tool(name, dict(progress_action='read', window=2))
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
                    self.assertEqual('window' in call.kwargs, 'window' in args)
                    self.assertEqual(call.kwargs.get('window'), args.get('window'))
                self.service.reset_mock()
                self.execute(enrolled=enrolled, progress_action='read', window=8, event_ref='f'*32)
                self.service.assert_not_called()


    def test_combined_check_uses_only_the_original_server_selected_audio(self):
        from scoped_invocation import bind
        from cloud_catalog import AccountEndpoint
        from tempfile import TemporaryDirectory
        chat = self.request['chat_jid']
        source = self.request['message_id']
        event = ('new','stamp')
        ref = 'person-a'
        selected = ['audio']
        quote = dict(message_id=selected[0],status='available',media_type='audio')
        _, digest = paired_audio.audio_source(dict(reply_to=quote),self.request['event_ref'],event[0])
        action = paired_audio.invocation_action_key(ref,'generation',chat,source,event)
        self.accounts.generation.return_value = 'generation'
        self.accounts.context_sync = None
        def sql(statement, *args):
            if 'FROM participant_sources' in statement:
                return Mock(fetchone=lambda:None)
            if 'FROM invocation_sources' in statement:
                return Mock(fetchone=lambda:(*event,100,'owner'))
            if 'FROM invocation_event_refs' in statement:
                return Mock(fetchone=lambda:(*event,digest,'en'))
            return Mock()
        self.accounts.connect.return_value.execute.side_effect = sql
        def worker(name,args):
            self.assertEqual(name,'message_context')
            mid = args['message_id']
            self.assertEqual(args['chat_jid'],chat)
            row = dict(id=mid,chat_jid=chat)
            if mid == source:
                row['reply_to'] = selected[0]
            else:
                row['media_type'] = 'audio'
            return dict(structuredContent=dict(chat_jid=chat,target_index=0,messages=[row]))
        ops = []
        def archive(storage,account,request):
            self.assertEqual((request['jid'],request['message_id'],account),(chat,source,ref))
            ops.append(request['operation'])
            if request['operation']=='verify_voice_attachment':
                self.assertEqual(request['attachment_id'],'audio')
                return dict(verified=True,voice_attachment_kind='audio')
            self.assertNotIn('attachment_id',request)
            return dict(verified=True)
        self.enterContext(patch('paired_audio.require_owner'))
        self.enterContext(patch('paired_audio.require_active_owner',return_value=action))
        self.enterContext(patch('paired_audio.awaiting_activation',return_value=False))
        self.enterContext(patch('voice_progress.make_voice_progress'))
        self.enterContext(patch("approval_notices.ApprovalNotices"))
        self.enterContext(patch('voice_window.window',return_value=300))
        self.enterContext(patch('scoped_invocation.archive_client.query',side_effect=archive))
        endpoint = AccountEndpoint(ref,{'invocation_start','invocation_finish','typing',
            'message_context','send_message'},lambda:[],worker)
        profile = dict(invocation_source_events=True,cloud_write_preflight=True,token='fixture',
            send_recipients=[chat],signal=dict(invocation_names='Example'),
            invocation_routes={chat:dict(automation='example',editable=False,quote_required=True)})
        root = Path(self.enterContext(TemporaryDirectory()))
        bound = bind(endpoint,profile,SimpleNamespace(root=root,accounts=self.accounts),Mock(),
                     workers=SimpleNamespace(profiles={}))
        self.service.return_value = dict(state='preflight')
        bound.call_tool('get_invocation_audio',dict(self.request,progress_action='preflight'))
        checked = self.service.call_args.kwargs['checked_media']
        self.assertEqual(checked(),('audio',None))
        self.assertEqual(self.service.call_args.args[7](),None)
        selected[0] = 'replacement'
        self.assertEqual(checked(),(None,'AUDIO_SOURCE_UNAVAILABLE'))
        self.assertEqual(ops,['verify_invocation','verify_voice_attachment',
                              'verify_invocation','verify_voice_attachment'])


if __name__ == '__main__':
    main()
