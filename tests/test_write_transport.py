from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).parents[1]/'whatsapp_mcp_gateway'))
from upstream import WriteTransport, ReadTransport, UpstreamError


class WriteTransportTests(unittest.TestCase):
    def setUp(self):
        # These tests intentionally exercise validation without any network.
        self.adapter=object.__new__(WriteTransport)
        self.query={'recipient':'100@s.whatsapp.net','text':'🤖 fixture','reply_to':'quote'}

    def test_receipt_projection(self):
        self.adapter.call=Mock(return_value={'chat_jid':self.query['recipient'],
            'text':self.query['text'],'from_me':True,'id':'receipt','sender':'private','extra':'omit'})
        self.assertEqual(self.adapter.send_text(**self.query),{'message_id':'receipt'})
        self.adapter.call.assert_called_once_with('send_message',self.query)

    def test_wrong_receipt_never_claims_success(self):
        valid={'chat_jid':self.query['recipient'],'text':self.query['text'],'from_me':True,'id':'receipt'}
        for change in ({'chat_jid':'200@s.whatsapp.net'},{'text':'wrong'},
                {'from_me':1},{'id':''},{'id':'a'*129},{'id':None}):
            self.adapter.call=Mock(return_value=dict(valid,**change))
            with self.assertRaises(UpstreamError): self.adapter.send_text(**self.query)

    def test_closed_tool_contracts_before_network(self):
        for tool, args in [('delete_message',{}),('recent_messages',{}),
                ('send_message',dict(self.query,extra='bad')),('send_message',{})]:
            with self.assertRaises(UpstreamError): self.adapter.call(tool,args)
        read=object.__new__(ReadTransport)
        for tool in ('send_message','check_text_send'):
            with self.assertRaises(UpstreamError): read.call(tool,{})


if __name__=='__main__': unittest.main()
