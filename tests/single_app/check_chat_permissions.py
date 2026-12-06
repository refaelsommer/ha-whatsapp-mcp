from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
import chat_permissions as grants
from cloud_catalog import AccountEndpoint
from named_chats import bind, RESOLVE, STATUS


class SharedPermissions(unittest.TestCase):
    def test_shared_grant_lifecycle(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root)
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            native = AccountEndpoint(ref,{RESOLVE,STATUS,'send_message','list_messages'},lambda:[],Mock())
            worker = SimpleNamespace(token='fixture',process=SimpleNamespace(poll=lambda:None))
            workers = SimpleNamespace(lock=RLock(),running={ref:worker})
            profile = {'token':'fixture','send_recipients':['1@g.us'],'policy':'{"grants":[]}'}
            endpoint = bind(native,profile,SimpleNamespace(root=root,accounts=accounts),workers)
            def call(tool,**args):
                return endpoint.call_tool(tool,args)
            with patch('named_chats.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout='["1@g.us"]')):
                alias = call(RESOLVE,name='Group')['structuredContent']['alias']
            def request():
                return call('request_chat_permissions',alias=alias,operations=['read','send_text'])['structuredContent']['operations']
            self.assertEqual(request(),{'read':'pending','send_text':'pending'})
            with closing(accounts.connect()) as db:
                keys = dict(db.execute('SELECT operation,id FROM shared_chat_permissions'))
            grants.decide(accounts,keys['read'],'approve')
            grants.decide(accounts,keys['send_text'],'decline')
            self.assertEqual(request(),{'read':'approved','send_text':'declined'})
            self.assertEqual(call(STATUS,alias=alias)['structuredContent']['max_messages'],20)
            with patch('codex_sends.WorkerTextClient.request',return_value={'receipt':'fixture'}) as send:
                with self.assertRaises(ValueError):
                    call('send_approved_chat_text',alias=alias,text='example')
                grants.decide(accounts,keys['send_text'],'reconsider')
                grants.decide(accounts,keys['send_text'],'approve')
                self.assertEqual(call('send_approved_chat_text',alias=alias,text='example'),{'receipt':'fixture'})
                grants.decide(accounts,keys['send_text'],'revoke')
                with self.assertRaises(ValueError):
                    call('send_approved_chat_text',alias=alias,text='example')
                send.assert_called_once()
                def react(**extra):
                    return call('write_approved_chat',alias=alias,operation='react',
                                arguments=dict(message_id='fixture',emoji='👍',**extra))
                with self.assertRaises(ValueError):
                    react()
                call('request_chat_permissions',alias=alias,operations=['write'])
                with closing(accounts.connect()) as db:
                    write_id = db.execute("SELECT id FROM shared_chat_permissions WHERE operation='write'").fetchone()[0]
                grants.decide(accounts,write_id,'approve')
                react()
                call('react_approved_chat',alias=alias,message_id='fixture',emoji='👍')
                self.assertEqual(send.call_args.args[1]['arguments']['chat_jid'],'1@g.us')
                with self.assertRaises(ValueError):
                    react(chat_jid='other@g.us')
                grants.decide(accounts,write_id,'revoke')
                with self.assertRaises(ValueError):
                    react()
            grants.decide(accounts,keys['read'],'revoke')
            self.assertEqual(call(STATUS,alias=alias)['structuredContent']['error_code'],'READ_NOT_GRANTED')

if __name__=='__main__':
    unittest.main()
