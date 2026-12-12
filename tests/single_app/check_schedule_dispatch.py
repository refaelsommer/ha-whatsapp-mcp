"""Synthetic native worker replies behind the public catalog and a real SQLite journal."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
from automation_state import digest
from cloud_catalog import AccountEndpoint, CloudCatalog


class ScheduledChanges(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Example','generation')
        self.key = 'example-schedule'
        self.chat = '100@g.us'
        self.now = datetime.now(timezone.utc)
        self.alias = 'CHAT_'+'a'*32
        doc = dict(name='Fixture',instructions='Fixture',triggers=[],dependencies=[],routes=[],
                   extensions={},schema_version=1,accounts=[self.ref],intended_enabled=True)
        lib = AutomationLibrary(self.accounts,[self.ref])
        lib.call('automation_save',dict(key=self.key,definition=doc,revision=0))
        with closing(self.accounts.connect()) as db, db:
            db.execute('CREATE TABLE named_aliases(account,generation,alias,jid)')
            db.execute('INSERT INTO named_aliases VALUES(?,?,?,?)',(self.ref,'generation',self.alias,self.chat))
            db.execute("INSERT INTO automation_actions VALUES(?,'old.edit','uncertain','{}')",(self.key,))
        backup = json.loads(lib.call('automation_backup',dict(key=self.key))['content'][0]['text'])
        self.rule = dict(account=self.ref,generation='generation',chat=self.chat,alias=self.alias,post='morning',
                         day=self.now.date().isoformat(),timezone='UTC',definition_sha256=backup['definition_sha256'],
                         source_sha256=digest('schedule'),text_sha256=digest('updated'),method='send_message',
                         change_id='change-1',legacy_posts={'old.edit':{'day':(self.now.date()-timedelta(days=3)).isoformat(),'post':'old-morning'}})
        self.policy = {self.key:{'change':self.rule,'alternate':dict(self.rule,method='edit_message')}}
        self.msg = dict(id='morning',chat_jid=self.chat,from_me=True,text='schedule',timestamp=self.now.isoformat())
        self.calls=[]
        self.lose=False
        self.reopen()
        lease = self.catalog.call_tool('automation_lease',dict(key=self.key,executor_token='a'*32,epoch=0,operation='claim'))
        self.args=dict(key=self.key,action_key='change',text='updated',executor_token='a'*32,
                       epoch=json.loads(lease['content'][0]['text'])['epoch'])

    def reopen(self):
        allowed = frozenset(('write_approved_chat','message_context'))
        endpoint = AccountEndpoint(self.ref,allowed,lambda:[dict(name=n) for n in allowed],self.worker)
        self.catalog = CloudCatalog([endpoint],self.accounts,[self.ref])
        self.catalog.library = AutomationLibrary(self.accounts,[self.ref],post_policy=self.policy)

    def worker(self,name,args):
        if name=='message_context':
            return dict(structuredContent=dict(chat_jid=self.chat,target_index=0,messages=[self.msg]))
        self.calls.append(args)
        if self.lose:
            raise OSError('fixture lost receipt')
        return dict(structuredContent=dict(id='replacement' if args['operation']=='send_message' else 'morning',
                                          from_me=True,chat_jid=self.chat))

    def call(self,**kw):
        return self.catalog.call_tool('scheduled_post_update',dict(self.args,**kw))['structuredContent']

    def test_concurrent_replacement_and_edit_share_one_update(self):
        def run(action):
            try:
                return self.call(action_key=action)
            except ValueError as exc:
                self.assertIn(str(exc),('Scheduled change already bound','Reconcile outstanding action first'))
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(run,['change','alternate']))
        self.assertEqual(len(self.calls),1)
        request = self.calls[0]
        old = 'reply_to' if request['operation']=='send_message' else 'message_id'
        self.assertEqual(request['arguments'][old],'morning')
        self.assertEqual(request['alias'],self.alias)
        winner = 'change' if old=='reply_to' else 'alternate'
        self.reopen()
        self.assertEqual(self.call(action_key=winner)['state'],'complete')
        self.assertEqual(len(self.calls),1)
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("SELECT state FROM automation_actions WHERE action='old.edit'").fetchone(),('uncertain',))

    def test_rebound_text_cannot_read_the_previous_schedule_receipt(self):
        self.assertEqual(self.call()['receipt'], 'replacement')
        self.rule['text_sha256'] = digest('different schedule')
        self.reopen()
        with self.assertRaisesRegex(ValueError, 'Scheduled action belongs to another occurrence'):
            self.call(text='different schedule')
        self.assertEqual(len(self.calls), 1)

    def test_unbound_journal_receipt_cannot_confirm_a_schedule(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO automation_actions VALUES(?,?,'complete',?)",
                       (self.key, 'change', '{"receipt":"different-action"}'))
        with self.assertRaisesRegex(ValueError, 'Scheduled action belongs to another occurrence'):
            self.call()
        self.assertEqual(self.calls, [])

    def test_lost_receipt_and_expired_edit_do_not_fall_back(self):
        self.lose=True
        with self.assertRaises(OSError):
            self.call(action_key='alternate')
        self.reopen()
        self.assertEqual(self.call(action_key='alternate')['state'],'uncertain')
        with self.assertRaises(ValueError):
            self.call()
        self.assertEqual(len(self.calls),1)

    def test_source_and_fence(self):
        for change in [dict(from_me=False),dict(chat_jid='other'),dict(id='other'),dict(text='other'),
                       dict(timestamp=(self.now-timedelta(days=1)).isoformat())]:
            original=self.msg
            self.msg=dict(original,**change)
            with self.assertRaises(ValueError): self.call()
            self.msg=original
        for fields in [dict(epoch=99),dict(text='different'),dict(action_key='another')]:
            with self.assertRaises(ValueError): self.call(**fields)
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE named_aliases SET jid='other'")
        with self.assertRaises(ValueError): self.call()
        self.assertFalse(self.calls)

    def test_edit_window_denial_does_not_send_replacement(self):
        original = self.catalog.endpoints[self.ref]
        def denied(name, args):
            if name == 'message_context':
                return self.worker(name,args)
            self.calls.append(args)
            return dict(isError=True,structuredContent={'error_code':'EDIT_WINDOW_CLOSED'})
        self.catalog.endpoints[self.ref] = AccountEndpoint(self.ref,original.allowed_tools,original.list_tools,denied)
        self.assertEqual(self.call(action_key='alternate')['state'],'uncertain')
        with self.assertRaises(ValueError): self.call()
        self.assertEqual([c['operation'] for c in self.calls],['edit_message'])

    def test_changed_definition_or_generation(self):
        self.catalog.local_generations[self.ref]='new-generation'
        with self.assertRaises(ValueError): self.call()
        self.reopen()
        with closing(self.accounts.connect()) as db, db:
            db.execute("UPDATE dot_automations SET definition=definition||' '")
        with self.assertRaises(ValueError): self.call()
        self.assertFalse(self.calls)

    def test_owner_reviewed_prior_day_edit_without_receipt(self):
        prior = self.rule['legacy_posts']['old.edit']
        del self.policy[self.key]['alternate']
        del prior['post']
        prior['owner_reviewed_edit'] = True
        self.reopen()
        self.assertEqual(self.call()['state'], 'complete')
        self.assertEqual(self.call()['state'], 'complete')
        self.assertEqual(len(self.calls), 1)
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute("SELECT state,evidence FROM automation_actions WHERE action='old.edit'").fetchone(),
                             ('uncertain','{}'))
        prior['day'] = self.rule['day']
        with self.assertRaises(ValueError): self.reopen()

    def test_unclassified_legacy_action_blocks(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO automation_actions VALUES(?,'unknown','uncertain','{}')",(self.key,))
        with self.assertRaisesRegex(ValueError,'outstanding'): self.call()
        self.assertFalse(self.calls)


if __name__=='__main__':
    unittest.main()
