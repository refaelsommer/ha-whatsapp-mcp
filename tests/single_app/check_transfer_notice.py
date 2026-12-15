from pathlib import Path
import json
import hashlib
import hmac
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from invocation_provider import InvocationProvider
from voice_progress import make_voice_progress
from worker_policy import native_policy
from cloud_catalog import AccountEndpoint
from scoped_progress import bind, BEGIN, SYNC, poll_notices
from transfer_notice import TransferNotices, EditWindowClosed


class NoticesTest(unittest.TestCase):
    def test_notice_locale_persists_and_invalid_request_never_falls_back(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'jobs.sqlite'
            provider = Mock()
            provider.send.return_value = 'progress1'
            tracker = TransferNotices(path, provider)
            with self.assertRaises(ValueError):
                tracker.enable('job', 'invalid')
            tracker.enable('job', 'he')
            TransferNotices(path, provider).update('job', dict(job='job', ha_fetch_percent=49))
            provider.send.assert_called_once_with('job', '🤖 מוריד ל-Home Assistant… 45%')
            tracker.update('job', dict(job='job', media_state='interrupted', upload_percent=100,
                                       drive_state='review_required'))
            provider.edit.assert_called_once_with(
                'job', 'progress1', '🤖 הקובץ הועלה ל-Drive. טרם התקבל אישור מסירה מ-WhatsApp.')

    def test_thresholds_and_final_replacement(self):
        with TemporaryDirectory() as folder:
            provider=Mock()
            provider.send.side_effect=['progress1','progress2']
            tracker=TransferNotices(Path(folder)/'jobs.sqlite',provider)
            def update(**args):
                tracker.update('job',dict(job='job',**args))
            update(upload_percent=10)
            provider.send.assert_not_called()
            tracker.enable('job','he')
            update(upload_percent=6)
            provider.send.assert_called_once_with('job','🤖 מעלה ל-Drive… 5%')
            update(upload_percent=9)
            provider.edit.assert_not_called()
            update(upload_percent=24)
            provider.edit.assert_called_once_with('job','progress1','🤖 מעלה ל-Drive… 20%')
            provider.edit.side_effect=EditWindowClosed()
            update(ha_fetch_percent=5)
            update(ha_fetch_percent=100)
            self.assertEqual(provider.send.call_count,1)
            update(media_state='succeeded',receipt='mediaReceipt')
            update(media_state='succeeded',receipt='mediaReceipt')
            self.assertEqual(provider.send.call_count,2)
            provider.send.assert_called_with('job','🤖 ✅ נמסר ל-WhatsApp')

    def test_gateway_binds_recipient_and_edits_only_its_receipt(self):
        with TemporaryDirectory() as folder:
            accounts=Accounts(Path(folder))
            ref=accounts.add('Example','generation')
            job='media_'+'a'*32
            writes=[]
            def upstream(tool,args):
                if tool in ('send_message','edit_message'):
                    writes.append((tool,args))
                    value=dict(id='notice',chat_jid='chat',from_me=True)
                elif tool=='drive_status':
                    value=dict(job=job,media_state='succeeded',receipt='document')
                else:
                    value=dict(job=job,upload_percent=20)
                return dict(structuredContent=value)
            required={'drive_begin','drive_commit','drive_status','drive_report_upload','send_message','edit_message'}
            gateway=bind(AccountEndpoint(ref,required|{BEGIN,SYNC},lambda:[],upstream),accounts)
            args=dict(recipient='chat',progress_language='en',reply_to='source')
            gateway.call_tool(BEGIN,args)
            gateway.call_tool(BEGIN,args)
            gateway.call_tool('drive_report_upload',dict(job=job,acknowledged_bytes=20))
            gateway.call_tool('drive_status',dict(job=job))
            self.assertEqual(len(writes),2)
            stop=Mock()
            stop.wait.side_effect=[False,True]
            stop.is_set.return_value=False
            poll_notices(accounts,gateway,stop)
            self.assertEqual(len(writes),3)
            gateway.call_tool(SYNC,dict(job=job))
            self.assertEqual(len(writes),3)
            self.assertEqual(writes[0][1]['reply_to'],'source')
            for tool,edit in writes[1:]:
                self.assertEqual((tool,edit['chat_jid'],edit['message_id']),('edit_message','chat','notice'))
            with self.assertRaises(ValueError):
                bind(AccountEndpoint(ref,required-{'edit_message'},lambda:[],upstream),accounts)

    def test_fixture_rejects_other_jobs_before_forwarding(self):
        with TemporaryDirectory() as folder:
            accounts = Accounts(Path(folder))
            ref = accounts.add('Example', 'generation')
            tools = {'drive_begin','drive_commit','drive_status','drive_report_upload','send_message','edit_message'}
            job = 'media_' + 'a' * 32
            upstream = Mock(return_value={'structuredContent': {'job':job}})
            fixture = dict(request_key='key', reply_to='target', chat_jid='chat')
            gateway = bind(AccountEndpoint(ref, tools, lambda:[], upstream), accounts, fixture=fixture)
            with patch('scoped_progress.active_fixture', return_value=True):
                for operation in (SYNC, 'drive_report_upload'):
                    with self.assertRaises(ValueError):
                        gateway.call_tool(operation, {'job':job})
                upstream.assert_not_called()
                gateway.call_tool(BEGIN,dict(request_key='key',reply_to='target',recipient='chat',progress_language='en'))
                upstream.reset_mock()
                with self.assertRaises(ValueError):
                    gateway.call_tool('drive_report_upload',dict(job='media_'+'b'*32,acknowledged_bytes=5))
                upstream.assert_not_called()
                gateway.call_tool('drive_report_upload',dict(job=job,acknowledged_bytes=5))
                upstream.assert_called_once()
            upstream.reset_mock()
            with patch('scoped_progress.active_fixture',return_value=False):
                with self.assertRaises(ValueError):
                    gateway.call_tool(SYNC,dict(job=job))
                upstream.assert_not_called()
                gateway.call_tool('drive_commit',dict(job=job))
                upstream.assert_called_once_with('drive_commit',dict(job=job))

    def test_fetch_complete_and_unknown_outcome_never_claim_delivery(self):
        with TemporaryDirectory() as folder:
            provider=Mock()
            provider.send.return_value='progress1'
            tracker=TransferNotices(Path(folder)/'jobs.sqlite',provider)
            tracker.enable('job','en')
            tracker.update('job',dict(job='job',ha_fetch_percent=100))
            provider.send.assert_called_once_with('job','🤖 Sending to WhatsApp…')
            tracker.update('job',dict(job='job',media_state='succeeded',receipt={'id':'malformed'}))
            provider.edit.assert_called_once_with('job','progress1','🤖 WhatsApp delivery is unconfirmed')
            tracker.update('job',dict(job='job',media_state='unknown_outcome'))
            provider.edit.assert_called_once_with('job','progress1','🤖 WhatsApp delivery is unconfirmed')
            tracker.update('job',dict(job='job',media_state='succeeded',receipt='reconciled'))
            provider.edit.assert_called_with('job','progress1','🤖 ✅ Delivered to WhatsApp')

    def test_interruption_after_full_upload_edits_existing_notice_once(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'jobs.sqlite'
            provider = Mock()
            provider.send.return_value = 'progress1'
            tracker = TransferNotices(path, provider)
            tracker.enable('job', 'en')
            tracker.update('job', dict(job='job', upload_percent=100))
            stopped = dict(job='job', upload_percent=100, media_state='interrupted',
                           drive_state='review_required', receipt=None)
            TransferNotices(path, provider).update('job', stopped)
            TransferNotices(path, provider).update('job', stopped)
            provider.send.assert_called_once_with('job', '🤖 Uploading to Drive… 100%')
            provider.edit.assert_called_once_with('job', 'progress1', '🤖 Uploaded to Drive. WhatsApp delivery is unconfirmed.')

    def test_restart_after_uncertain_send(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'jobs.sqlite'
            provider=Mock()
            provider.send.side_effect=TimeoutError()
            tracker=TransferNotices(path,provider)
            tracker.enable('job','en')
            with self.assertRaises(TimeoutError):
                tracker.update('job',dict(job='job',upload_percent=30))
            TransferNotices(path,provider).update('job',dict(job='job',upload_percent=35))
            self.assertEqual(provider.send.call_count,1)


class VoiceNoticeTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.accounts = Accounts(Path(root.name))
        self.ref = self.accounts.add('Example', 'generation')
        self.chat = '100000001@s.whatsapp.net'
        self.key = 'ab'*32
        self.operations = []
        self.access = Mock(return_value=None)
        self.rpc = Mock(side_effect=self.worker)
        self.provider = InvocationProvider(AccountEndpoint(
            self.ref, {'send_message'}, lambda: [], self.rpc), reaction_key=self.key)

    def worker(self, tool, args):
        if tool == 'check_text_send':
            return dict(structuredContent=dict(allow_send=True, recipient_allowed=True,
                jid=self.chat, reply_chat_jid=self.chat, reply_id='source'))
        self.operations.append((tool,args))
        return dict(structuredContent=dict(from_me=True,chat_jid=self.chat,id='receipt'))

    def callback(self, event='e'*32, language='he'):
        return make_voice_progress(self.accounts,self.provider,self.ref,'generation',
                                   self.chat,'source',event,language,self.access)

    def test_local_edit_window_rollover(self):
        from contextlib import closing
        for case, event in enumerate(('a'*32,'b'*32,'c'*32)):
            self.operations.clear()
            self.rpc.side_effect = self.worker
            notify = self.callback(event)
            def step(stage, pct):
                return notify(pct, local_stage=stage, verify=lambda:None)
            self.assertTrue(step('downloading',0)['ok'])
            if case == 0:
                with closing(self.accounts.connect()) as db, db:
                    db.execute('UPDATE voice_notice_clock SET sent=unixepoch()-901')
            def rpc(tool,args):
                response = self.worker(tool,args)
                if tool == 'edit_transfer_notice' and args['message_id']=='receipt':
                    if case == 2:
                        raise TimeoutError()
                    return dict(isError=True,structuredContent=dict(error_code='EDIT_WINDOW_CLOSED'))
                if tool in ('send_message','edit_transfer_notice'):
                    response['structuredContent']['id']='replacement'
                return response
            self.rpc.side_effect = rpc
            result = step('downloading',100)
            if case == 2:
                self.assertEqual(result['error_code'],'AUDIO_NOTICE_UNCONFIRMED')
                self.assertFalse(step('transcribing',0).get('ok'))
                self.assertEqual(len(self.operations),2)
                continue
            self.assertTrue(result['ok'])
            self.assertTrue(step('transcribing',0)['ok'])
            self.assertEqual([op for op,_ in self.operations],
                ['send_message']+['edit_transfer_notice']*case+['send_message','edit_transfer_notice'])
            self.assertEqual(self.operations[-1][1]['message_id'],'replacement')

    def test_terminal_notices_are_localized_signed_and_irreversible(self):
        from voice_progress import FAILURE_STEPS
        cases = [('failed', reason) for reason in FAILURE_STEPS] + [('cancelled', None), ('done', None)]
        for locale in ('en','he'):
            for index, (stage, reason) in enumerate(cases):
                with self.subTest(locale=locale, stage=stage, reason=reason):
                    self.operations.clear()
                    event = ('1' if locale=='en' else '2') + f'{index:031x}'
                    notify = self.callback(event,locale)
                    def step(stage, percent=None, reason=None):
                        return notify(percent, local_stage=stage, reason=reason, verify=lambda:None)
                    self.assertEqual(step(stage, reason=reason)['error_code'],'AUDIO_PROGRESS_INVALID')
                    self.assertTrue(step('downloading',0)['ok'])
                    self.assertEqual(step('done')['error_code'],'AUDIO_PROGRESS_INVALID')
                    if stage == 'done':
                        for name, pct in [('downloading',100),('transcribing',0),('transcribing',100)]:
                            self.assertTrue(step(name,pct)['ok'])
                    self.assertEqual(step(stage,reason=reason),dict(ok=True,state='updated'))
                    count = len(self.operations)
                    self.assertEqual(step(stage,reason=reason),dict(ok=True,state='duplicate'))
                    for later in ('cancelled','done','failed'):
                        if later != stage:
                            self.assertEqual(step(later)['error_code'],'AUDIO_PROGRESS_INVALID')
                    self.assertEqual(step('transcribing',100)['error_code'],'AUDIO_PROGRESS_INVALID')
                    self.assertEqual(len(self.operations),count)
                    op, payload = self.operations[-1]
                    self.assertEqual(op,'edit_transfer_notice')
                    text = payload['text']
                    self.assertTrue(text.startswith('🤖 '))
                    self.assertNotIn('%',text)
                    self.assertLessEqual(len(text.encode('utf-8')),256)
                    self.assertIn('התמלול' if locale=='he' else 'Transcription',text)
                    if reason == 'ASR_BUSY':
                        self.assertIn('עמוס' if locale=='he' else 'busy',text)
                    fields = ['notice-edit-v1',self.ref,payload['job'],self.chat,'receipt','source',text,str(payload['expires'])]
                    proof = hmac.new(bytes.fromhex(self.key),chr(0).join(fields).encode(),hashlib.sha256).hexdigest()
                    self.assertEqual(payload['proof'],proof)

    def test_terminal_staged_failure_and_ambiguous_receipt(self):
        notify = make_voice_progress(self.accounts,self.provider,self.ref,'generation',self.chat,
                                     'source','c'*32,'en',self.access,direct=True)
        self.assertTrue(notify(stage='preflight'))
        self.assertEqual(notify(local_stage='failed',reason='NO_AUDIO_STREAM',verify=lambda:None)['state'],'updated')
        self.assertIn('no audio track',self.operations[-1][1]['text'])
        notify = self.callback()
        self.assertTrue(notify(0,local_stage='downloading',verify=lambda:None)['ok'])
        self.rpc.side_effect = TimeoutError()
        failure = notify(local_stage='failed',reason='ASR_TIMEOUT',verify=lambda:None)
        self.assertEqual(failure['error_code'],'AUDIO_NOTICE_UNCONFIRMED')
        count = self.rpc.call_count
        self.assertEqual(notify(local_stage='failed',reason='ASR_TIMEOUT',verify=lambda:None),failure)
        self.assertEqual(self.rpc.call_count,count)

    def test_external_progress(self):
        from contextlib import closing
        for locale, event, expected in [('he','e'*32,'🤖 מוריד… 0%'), ('en','f'*32,'🤖 Downloading… 0%')]:
            self.operations.clear()
            notify = self.callback(event, locale)
            def step(stage,pct):
                return notify(pct,local_stage=stage,verify=lambda:None)
            self.assertEqual(step('transcribing',0)['error_code'],'AUDIO_PROGRESS_INVALID')
            self.assertEqual(step('downloading',0)['state'],'updated')
            self.assertEqual(self.operations[0][1]['text'],expected)
            self.assertEqual(step('downloading',0)['state'],'duplicate')
            self.assertEqual(step('downloading',5)['state'],'throttled')
            for stage in ('downloading','transcribing'):
                for percent in range(5 if stage=='downloading' else 0,101,5):
                    with closing(self.accounts.connect()) as db, db:
                        db.execute('UPDATE voice_notices SET updated=unixepoch()-10')
                    self.assertEqual(step(stage,percent)['state'],'updated')
                self.assertEqual(step(stage,95)['error_code'],'AUDIO_PROGRESS_INVALID')
            self.assertEqual([op for op,_ in self.operations],['send_message']+['edit_transfer_notice']*41)
            self.assertEqual(self.operations[-1][1]['text'],
                             '🤖 מתמלל… 100%' if locale=='he' else '🤖 Transcribing… 100%')
            self.assertEqual(step('downloading',100)['error_code'],'AUDIO_PROGRESS_INVALID')

    def test_stages_use_request_locale_and_one_signed_receipt(self):
        from owner_phone_policy import request_language
        for request, fallback, total, expected in [
                ('Helper תמלל את ההקלטה באנגלית', 'en', 15, 'he'),
                ('עוזר Please transcribe this Hebrew recording', 'he', 20, 'en')]:
            self.operations.clear()
            language = request_language(request, ['Helper','עוזר'], fallback)
            self.assertEqual(language, expected)
            notify = make_voice_progress(self.accounts,self.provider,self.ref,'generation',
                    self.chat,'source',('e' if total==15 else 'f')*32,language,self.access,direct=True)
            notify(stage='start')
            notify(stage='download',percent=53)
            notify(stage='download',percent=35)
            notify(stage='download',percent=100)
            notify(stage='prepare')
            for i in range(1,total+1):
                notify(stage='split',part=i,total=total)
            for i in range(total+1):
                notify(stage='recognition',part=i,total=total)
            notify(stage='translate')
            notify(stage='recognition',part=total,total=total)
            texts = [args['text'] for _,args in self.operations]
            self.assertEqual(len(texts),6+2*total)
            self.assertEqual(self.operations[0][0],'send_message')
            for op,args in self.operations[1:]:
                self.assertEqual((op,args['message_id']),('edit_transfer_notice','receipt'))
            self.assertFalse('%' in texts[0])
            self.assertIn('53%',texts[1])
            self.assertIn('100%',texts[3+total])
            self.assertTrue(texts[4+total].endswith('0%'))
            self.assertTrue(texts[-2].endswith('100%'))
            if expected=='he':
                self.assertTrue(all(any('א'<=ch<='ת' for ch in s) for s in texts))
                self.assertIn('מתמלל · חלק 2 מתוך 15 · 13%',texts[6+total])
                self.assertIn('מתרגם',texts[-1])
            else:
                self.assertTrue(all(not any('א'<=ch<='ת' for ch in s) for s in texts))
                self.assertIn('Transcribing · part 1 of 20 · 5%',texts[5+total])
                self.assertIn('Translating',texts[-1])

    def test_preflight_is_idempotent_and_reuses_the_receipt(self):
        for language in ('he', 'en'):
            self.operations.clear()
            notify = make_voice_progress(self.accounts, self.provider, self.ref, 'generation',
                self.chat, 'source', 'e'*32 if language=='en' else 'a'*32,
                language, self.access, direct=True)
            self.assertTrue(notify(stage='preflight'))
            self.assertFalse(notify(stage='preflight'))
            self.assertTrue(notify(stage='start'))
            self.assertFalse(notify(stage='preflight'))
            self.assertTrue(notify(stage='download', percent=50))
            self.assertEqual([op for op, _ in self.operations],
                             ['send_message','edit_transfer_notice','edit_transfer_notice'])
            first, second, third = [args for _, args in self.operations]
            self.assertNotIn('%', first['text'])
            self.assertNotEqual(first['text'], second['text'])
            self.assertEqual(any('א'<=c<='ת' for c in first['text']), language=='he')
            self.assertEqual(second['message_id'], third['message_id'])
            self.assertIn('50%', third['text'])

    def test_gap_never_counts_as_recognized(self):
        for lang, label in [('en','gaps 1'),('he','חסרים 1')]:
            self.operations.clear()
            notify = make_voice_progress(self.accounts,self.provider,self.ref,'generation',
                    self.chat,'source',('e' if lang=='he' else 'f')*32,lang,self.access,direct=True)
            notify(stage='start')
            for i in range(1,5):
                notify(stage='recognition',part=i,total=4,gaps=int(i>=3))
            texts = [args['text'] for _,args in self.operations]
            self.assertEqual(len(texts),5)
            for text,pct in zip(texts[1:],(25,50,50,75)):
                self.assertIn(str(pct)+'%',text)
            self.assertIn(label,texts[-1])
            self.assertNotIn('100%',texts[-1])

    def test_stopped_and_late_recognition(self):
        from voice_stages import Recognition
        from whisper_client import TranscriptionError
        worker = object()
        state = Recognition(worker, ('source',), 20)
        for i in range(3):
            digest = str(i)*64
            state.released(i,digest)
            stage, percent = state.report(worker, ('source',), i, digest, 'recognized' if i<2 else 'stopped')
        self.assertEqual((stage,percent,state.completed),('stop',None,2))
        with self.assertRaises(TranscriptionError):
            state.report(worker, ('source',),2,digest,'recognized')
        state = Recognition(worker, ('source',), 20)
        state.released(0,digest)
        with patch('voice_stages.monotonic',return_value=state.expires):
            with self.assertRaises(TranscriptionError):
                state.report(worker, ('source',),0,digest,'recognized')

    def test_signed_same_chat_edits_only_at_reached_steps(self):
        notify = self.callback()
        for value in (5, 6, 5, True, 4, -1, 101, 11):
            notify(value)
        # Restart and repeated polls keep the original receipt and high water mark.
        self.callback()(10)
        self.callback()(100)
        self.callback()(None)
        self.assertEqual([op for op, _ in self.operations],
                         ['send_message','edit_transfer_notice','edit_transfer_notice'])
        self.assertEqual(self.operations[0][1], dict(recipient=self.chat,reply_to='source',
                                                     text='🤖 מתמלל את ההקלטה… 5%'))
        for (_, args), pct in zip(self.operations[1:], ('10%', '100%')):
            self.assertEqual(args['message_id'], 'receipt')
            self.assertIn(pct, args['text'])
            self.assertRegex(args['job'],r'^media_[0-9a-f]{32}$')
            fields = ['notice-edit-v1',self.ref,args['job'],self.chat,'receipt','source',
                      args['text'],str(args['expires'])]
            self.assertEqual(args['proof'],hmac.new(bytes.fromhex(self.key),
                             chr(0).join(fields).encode(),hashlib.sha256).hexdigest())

    def test_no_fallback_after_revocation_ambiguity_or_stale_generation(self):
        self.assertIsNone(self.callback(event=''))
        self.callback()(100)
        self.callback()(None)
        self.assertFalse(self.operations)
        self.access.return_value = 'DENIED'
        self.callback()(5)
        self.access.return_value = None
        self.callback()(30)
        self.assertFalse(self.operations)
        self.rpc.side_effect = lambda op, args: (self.worker(op,args) if op=='check_text_send'
                                               else self.operations.append((op,args)))
        self.callback('a'*32)(5)
        self.rpc.side_effect = self.worker
        self.callback('a'*32)(15)
        self.assertEqual(len(self.operations), 1)
        self.callback('b'*32)(5)
        self.access.return_value = 'DENIED'
        self.callback('b'*32)(10)
        self.assertEqual(len(self.operations), 2)
        self.accounts.begin_delete(self.ref, 'generation')
        self.access.return_value = None
        self.callback('c'*32)(5)
        self.assertEqual(len(self.operations), 2)

    def test_stopped_edits_only_the_existing_notice(self):
        notify = self.callback(language='en')
        notify(5)
        notify(None)
        notify(100)
        self.assertEqual(len(self.operations), 2)
        self.assertEqual(self.operations[1][1]['text'], '🤖 Transcription stopped')

    def test_derived_signed_edit_grant_inherits_only_invocation_send_scope(self):
        send = dict(tool='send_message', argument_scope='constrained', starts_at='start',expires_at='end',
                    arguments=dict(recipient=['eligible','other']))
        profile = dict(policy=json.dumps(dict(grants=[send])),cloud_write_preflight=True,
                       invocation_routes={'eligible':{}},send_recipients=['eligible','other'])
        self.assertFalse(any('edit' in g['tool'] for g in json.loads(native_policy(profile))['grants']))
        profile['notice_edit_key'] = self.key
        grants = [g for g in json.loads(native_policy(profile))['grants'] if 'edit' in g['tool']]
        self.assertEqual(grants,[dict(send,tool='edit_transfer_notice',arguments=dict(chat_jid=['eligible']))])


if __name__=='__main__':
    unittest.main()
