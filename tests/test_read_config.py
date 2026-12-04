from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from read_config import load_reads
from read_policy import ReadDenied,utc
import pilot


class ReadConfigTests(unittest.TestCase):
    def options(self,account='a'):
        values=dict(enabled=True,chat_ref='AUTO_'+account,canonical_jid=account+'@example.test',
            since='2026-12-04T09:00:00Z',until='2026-12-04T10:00:00Z',expires_at='2026-12-04T11:00:00Z',
            upstream_url='https://127.0.0.1/mcp',token='fixture-token',ca_pem='fixture-ca')
        return {'person_'+account+'_read_'+k:v for k,v in values.items()}
    def rpc(self,account,method,params=None):
        return pilot.dispatch(account,dict(jsonrpc='2.0',id=1,method=method,params=params or {}))['result']

    def test_disabled_ignores_credentials_and_never_constructs_adapter(self):
        factory=Mock()
        reads=load_reads({'person_a_read_token':'not-valid'},factory)
        self.assertEqual(reads.catalog('person-a'),[])
        factory.assert_not_called()
        with patch.object(pilot,'reads',reads):
            self.assertEqual(len(self.rpc('Person A','tools/list')['tools']),7)
            denied=self.rpc('Person A','tools/call',{'name':'approved_chat_identity','arguments':{'chat_ref':'AUTO_a'}})
            self.assertTrue(denied['isError'])
            health=self.rpc('Person A','tools/call',{'name':'connection_health'})['structuredContent']
            self.assertFalse(health['whatsapp_access'])

    def test_one_account_activation_does_not_expose_other_account(self):
        backend=Mock();backend.resolve.return_value={'jid':'a@example.test','name':'Fixture'}
        factory=Mock(return_value=backend)
        reads=load_reads(self.options(),factory,clock=lambda:utc('2026-12-04T10:00:00Z'))
        factory.assert_called_once_with('https://127.0.0.1/mcp','fixture-token','fixture-ca')
        backend.resolve.assert_not_called()
        with patch.object(pilot,'reads',reads):
            self.assertEqual(len(self.rpc('Person A','tools/list')['tools']),9)
            self.assertEqual(len(self.rpc('Person B','tools/list')['tools']),7)
            args={'name':'approved_chat_identity','arguments':{'chat_ref':'AUTO_a'}}
            self.assertTrue(self.rpc('Person B','tools/call',args)['isError'])
            backend.resolve.assert_not_called()
            self.assertFalse(self.rpc('Person A','tools/call',args)['isError'])
            self.assertEqual(self.rpc('Person A','tools/call',{'name':'connection_health'})['structuredContent']['mode'],'approved_read_only')

    def test_invalid_configuration_fails_without_secret_output(self):
        for config in ({'person_a_read_enabled':'true'}, {'person_a_read_enabled':True}):
            with self.assertRaises(ReadDenied):load_reads(config,Mock())
        factory=Mock(side_effect=RuntimeError('SECRET_TOKEN'))
        with self.assertRaises(ReadDenied) as error:load_reads(self.options(),factory)
        self.assertNotIn('SECRET_TOKEN',str(error.exception))

    def test_expired_scope_disappears_and_is_not_callable(self):
        backend=Mock()
        reads=load_reads(self.options(),Mock(return_value=backend),clock=lambda:utc('2026-12-04T11:00:00Z'))
        with patch.object(pilot,'reads',reads):
            self.assertEqual(len(self.rpc('Person A','tools/list')['tools']),7)
            self.assertTrue(self.rpc('Person A','tools/call',{'name':'approved_chat_identity','arguments':{'chat_ref':'AUTO_a'}})['isError'])
        backend.resolve.assert_not_called()
