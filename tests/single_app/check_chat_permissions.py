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
    def test_existing_policy_inventory_and_revocation(self):
        import json
        from legacy_permissions import inventory, revoke, guard
        with TemporaryDirectory() as directory:
            accounts = Accounts(Path(directory))
            ref = accounts.add('Example','generation')
            grants.initialize(accounts)
            operation = dict(tool='send_message', argument_scope='constrained',
                starts_at='2020-01-01T00:00:00Z',expires_at='2099-01-01T00:00:00Z',
                arguments={'recipient':['1@g.us','2@g.us']})
            profile = {'policy':json.dumps({'grants':[operation]})}
            approvals = SimpleNamespace(profile=lambda r:profile)
            server = SimpleNamespace(accounts=accounts,workers=SimpleNamespace(approvals=approvals),
                catalog=SimpleNamespace(endpoints={ref:SimpleNamespace(allowed_tools={'send_message'})}))
            entries = inventory(server)
            self.assertEqual(len(entries),2)
            key = next(k for k,v in entries.items() if v[0][-1]=='1@g.us')
            revoke(server,key)
            self.assertEqual(len(inventory(server)),1)
            with self.assertRaises(ValueError):
                guard(accounts,ref,'send_message',{'recipient':'1@g.us'})
            guard(accounts,ref,'send_message',{'recipient':'2@g.us'})
            guard(accounts,ref,'list_messages',{'chat_jid':'1@g.us'})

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
            profile['send_recipients'] = []
            pending = call('request_chat_permissions',alias=alias,operations=['send_text'])['structuredContent']
            self.assertEqual(pending['worker_recipient_status'],'NOT_CONFIGURED')
            self.assertEqual(pending['operations'],{'send_text':'pending'})
            with self.assertRaises(ValueError):
                call('send_approved_chat_text',alias=alias,text='example')
            profile['send_recipients'] = ['1@g.us']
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
                self.assertNotIn('react_approved_chat', endpoint.allowed_tools)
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
