from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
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


if __name__=='__main__':
    unittest.main()
