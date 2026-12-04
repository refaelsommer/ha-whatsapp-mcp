from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from write_config import load_writes
from write_policy import WriteDenied
from read_policy import utc
import pilot


class WriteConfigTests(unittest.TestCase):
    def options(self,account='a'):
        values=dict(enabled=True,approval_id='approved',chat_ref='AUTO_'+account,
            canonical_jid='100@s.whatsapp.net',text='🤖 fixture',reply_to='quote',
            starts_at='2026-12-04T09:59:00Z',expires_at='2026-12-04T10:59:00Z',
            upstream_url='https://127.0.0.1/mcp',token='secret',ca_pem='fixture')
        return {'person_'+account+'_write_'+k:v for k,v in values.items()}

    def rpc(self,account,method,params=None):
        return pilot.dispatch(account,dict(jsonrpc='2.0',id=1,method=method,params=params or {}))['result']

    def test_disabled_no_storage_or_backend(self):
        transport,ledger=Mock(),Mock()
        service=load_writes({'person_a_write_token':'invalid'},transport_factory=transport,ledger_factory=ledger)
        service.start()
        self.assertEqual(service.catalog('person-a'),[])
        transport.assert_not_called();ledger.assert_not_called()
        self.assertTrue(service.close())

    def test_invalid_config_is_sanitized_and_does_not_open_storage(self):
        for options in ({'person_a_write_enabled':1},{'person_a_write_enabled':True}):
            with self.assertRaises(WriteDenied):load_writes(options)
        ledger=Mock()
        with self.assertRaises(WriteDenied) as error:
            load_writes(self.options(),transport_factory=Mock(side_effect=RuntimeError('SECRET')),ledger_factory=ledger)
        self.assertNotIn('SECRET',str(error.exception));ledger.assert_not_called()

    def test_dispatch_and_status_with_one_enabled_account(self):
        backend=Mock()
        backend.preflight.return_value={'jid':'100@s.whatsapp.net','reply_chat_jid':'100@s.whatsapp.net',
            'reply_id':'quote','allow_send':True,'recipient_allowed':True}
        backend.send_text.return_value={'message_id':'receipt'}
        with tempfile.TemporaryDirectory() as directory:
            service=load_writes(self.options(),directory,Mock(return_value=backend),clock=lambda:utc('2026-12-04T10:00:00Z'))
            try:
                with patch.object(pilot,'writes',service):
                    names=lambda a:[t['name'] for t in self.rpc(a,'tools/list')['tools']]
                    self.assertNotIn('approved_text_send',names('Person A'))
                    service.start()
                    self.assertIn('approved_text_send',names('Person A'))
                    self.assertNotIn('approved_text_send',names('Person B'))
                    params={'name':'approved_text_send','arguments':{'approval_id':'approved','idempotency_key':'key'}}
                    self.assertTrue(self.rpc('Person B','tools/call',params)['isError'])
                    result=self.rpc('Person A','tools/call',params)
                    self.assertFalse(result['isError'])
                    job=result['structuredContent']['job_id']
                    deadline=time.monotonic()+3
                    while time.monotonic()<deadline:
                        status=self.rpc('Person A','tools/call',{'name':'approved_text_status','arguments':{'job_id':job}})
                        if status['structuredContent']['state']=='succeeded':break
                        time.sleep(.01)
                    self.assertEqual(status['structuredContent']['state'],'succeeded')
                    self.assertEqual(self.rpc('Person A','tools/call',params)['structuredContent']['job_id'],job)
                    self.assertEqual(self.rpc('Person A','tools/call',{'name':'connection_health'})['structuredContent']['mode'],'approved_text_write')
                    service.workers.stop()
                    self.assertNotIn('approved_text_send',names('Person A'))
                    self.assertTrue(self.rpc('Person A','tools/call',params)['isError'])
                    self.assertFalse(self.rpc('Person A','tools/call',{'name':'approved_text_status','arguments':{'job_id':job}})['isError'])
                backend.send_text.assert_called_once()
            finally:service.close()

    def test_second_invalid_account_prevents_ledger_recovery(self):
        ledger=Mock()
        config=self.options();config['person_b_write_enabled']=True
        with self.assertRaises(WriteDenied):
            load_writes(config,transport_factory=Mock(),ledger_factory=ledger)
        ledger.assert_not_called()


if __name__=='__main__':unittest.main()
