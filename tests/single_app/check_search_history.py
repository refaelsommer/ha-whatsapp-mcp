"""Run the actual isolated reader with disposable worker archives, never a linked chat."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

APP = Path('/app/single') if Path('/app/single/named_archive.py').exists() else Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0,str(APP))
from accounts import Accounts
from chat_alias import alias_for_chat
import chat_permissions
from cloud_catalog import AccountEndpoint
from named_chats import bind, RESOLVE

A, B = '123@g.us','456@s.whatsapp.net'


class ArchiveSearch(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.accounts = Accounts(self.root)
        self.ref = self.accounts.add('Synthetic','gen')
        chat_permissions.initialize(self.accounts)
        chat_permissions.set_account_role(self.accounts,self.ref,'gen','read')
        self.worker = SimpleNamespace(process=SimpleNamespace(poll=lambda:None))
        workers = SimpleNamespace(running={self.ref:self.worker},account_locks={self.ref:RLock()})
        base = AccountEndpoint(self.ref,frozenset({RESOLVE,'list_messages'}),list,None)
        self.endpoint = bind(base,{'token':'synthetic','policy':'{"grants":[]}'},
                             SimpleNamespace(accounts=self.accounts,root=self.root), workers)
        self.db = self.enterContext(closing(sqlite3.connect(self.root/'whatsapp.db')))
        self.db.executescript("""
          CREATE TABLE messages(seq INTEGER PRIMARY KEY,chat_jid,message_id,text,timestamp INTEGER,
            deleted DEFAULT 0,expires_at DEFAULT 0,from_me DEFAULT 0,sender_jid DEFAULT '123@lid',media_type DEFAULT '',reply_to TEXT);
          CREATE TABLE chats(jid,name);
          CREATE INDEX chat_time ON messages(chat_jid,timestamp,seq);
          INSERT INTO messages(chat_jid,message_id,text,timestamp) VALUES
            ('123@g.us','old','שָׁלוֹם חשבונית',1),('456@s.whatsapp.net','other','secret חשבונית',2),
            ('123@g.us','removed','חשבונית',3),('123@g.us','expired','חשבונית',4),
            ('status@broadcast','hidden','חשבונית',5),('123@g.us','future','חשבונית',9999999999);
          UPDATE messages SET deleted=1 WHERE message_id='removed';
          UPDATE messages SET expires_at=1 WHERE message_id='expired';
          UPDATE messages SET media_type='document' WHERE message_id='old';
        """)
        self.db.executemany("INSERT INTO messages(chat_jid,message_id,text,timestamp) VALUES (?,?,?,?)",
                            ((A,str(n),'Recent',5000) for n in range(3000)))
        self.db.execute("INSERT INTO messages(chat_jid,message_id,text,timestamp) VALUES (?,?,?,?)",
                        (A,'long','א'*5000+' needle',6))
        self.db.executescript("""CREATE VIRTUAL TABLE messages_fts USING fts5(text, content='messages',
            content_rowid='seq',tokenize='unicode61 remove_diacritics 2');
            INSERT INTO messages_fts(messages_fts) VALUES ('rebuild');""")
        self.alias = alias_for_chat('synthetic',self.ref,'gen',A)
        self.reader = self.enterContext(patch('archive_client.query',side_effect=self.read))

    def read(self, root, ref, args):
        self.assertEqual(ref,self.ref)
        result = subprocess.run([sys.executable,'-I',str(APP/'named_archive.py')],cwd=self.root,
                                input=json.dumps(args),text=True,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        return json.loads(result.stdout)

    def search(self, error=None, **args):
        reply = self.endpoint.call_tool('search_history',args)
        data = reply['structuredContent']
        self.assertEqual(json.loads(reply['content'][0]['text']),data)
        self.assertEqual(reply['isError'],bool(error),data)
        if error:
            self.assertEqual(data['error_code'],error)
            self.assertTrue(data['reason'])
            self.assertTrue(data['next_step'])
            self.assertNotIn('rows',data)
        return data

    def test_metadata_visibility_paging_and_revoke(self):
        self.db.executescript("""
            UPDATE messages SET from_me=1 WHERE message_id IN ('old','expired','removed','other');
            CREATE TABLE receipts(chat_jid,message_id,participant_jid,delivered_at,read_at,played_at);
            INSERT INTO receipts VALUES('123@g.us','old','321@lid',10,20,0);
            INSERT INTO receipts VALUES('456@s.whatsapp.net','old','222@lid',10,30,40);
        """)
        flags = dict(include_read_receipts=True, include_poll_results=True)
        self.search('INVALID_ARGUMENT',**flags)
        self.search('INVALID_ARGUMENT',chats=[A],include_read_receipts=1)
        self.search('INVALID_ARGUMENT',chats=[A],sql='SELECT COUNT(*) FROM messages',**flags)
        self.search('INVALID_ARGUMENT',chats=[A],sql='SELECT text FROM messages',**flags)
        page = self.search(chats=[A],limit=1,**flags)
        self.assertNotIn('read_receipts',page['rows'][0])
        self.search('INVALID_ARGUMENT',chats=[A],cursor=page['next_cursor'])
        rows = self.search(chats=[A],sql='SELECT chat_jid,id FROM messages WHERE from_me=1',**flags)['rows']
        self.assertEqual([r['id'] for r in rows],['old'])
        self.assertEqual(rows[0]['read_receipts']['played_count'],0)
        self.assertEqual(rows[0]['read_receipts']['read_count'],1)
        def revoke(*args):
            page = self.read(*args)
            with closing(self.accounts.connect()) as db, db:
                db.execute("INSERT INTO revoked_legacy_scopes VALUES(?, 'gen', 'message_receipts','chat_jid',?)",(self.ref,A))
            return page
        self.reader.side_effect = revoke
        self.search('READ_NOT_GRANTED',chats=[A],**flags)
        self.reader.side_effect = self.read
        self.search('READ_NOT_GRANTED',chats=[A],**flags)
        self.assertTrue(self.search(chats=[A])['rows'])

    def test_thread_from_middle(self):
        self.db.executemany('INSERT INTO messages(chat_jid,message_id,reply_to,text,timestamp) VALUES(?,?,?,?,9)',
            [(A,'child','old','תשובה'),(A,'nested','child','המשך'),(A,'sibling','old','עוד'),
             (B,'cross','child','secret'),(B,'old',None,'collision'),
             (A,'orphan','removed','missing'),(A,'other-orphan','removed','missing'),
             (A,'x','y','cycle'),(A,'y','x','cycle')])
        self.db.execute("UPDATE messages SET reply_to='old' WHERE message_id IN ('expired','removed','future')")
        self.db.commit()
        args = dict(chats=[self.alias],thread_id='child')
        page = self.search(**args,limit=2)
        self.assertEqual([r['id'] for r in page['rows']],['sibling','nested'])
        cursor = page['next_cursor']
        self.search('INVALID_ARGUMENT',chats=[A],thread_id='old',cursor=cursor)
        rest = self.search(**args,limit=2,cursor=cursor)
        self.assertEqual([(r['id'],r['reply_to']) for r in rest['rows']],[('child','old'),('old','')])
        self.assertIsNone(rest['next_cursor'])
        self.assertEqual(self.search(**args,query='המשך')['rows'][0]['id'],'nested')
        self.assertEqual(self.search(**args,sql="SELECT COUNT(*) FROM messages WHERE reply_to = 'old'")['rows'],[{'count':2}])
        self.assertEqual(self.search(chats=[A],reply_to='child')['rows'][0]['id'],'nested')
        for seed,count in [('removed',0),('orphan',1),('x',2),('missing',0),('old',4)]:
            self.assertEqual(len(self.search(chats=[A],thread_id=seed)['rows']),count)
        for bad in [dict(thread_id='old'),dict(thread_id='old',chats=[A,B]),dict(reply_to=''),dict(thread_id=2,chats=[A])]:
            self.search('INVALID_ARGUMENT',**bad)

    def test_deep_hebrew_and_full_text(self):
        for args in [dict(query='שלום'),dict(query='חשבונית',mode='words'),
                     dict(query='חשבונית שלום',mode='all'),dict(sql="SELECT id FROM messages WHERE text LIKE '%שלום%'")]:
            rows = self.search(chats=[self.alias],limit=1,**args)['rows']
            self.assertEqual([r['id'] for r in rows],['old'])
        self.assertTrue(self.search(query='needle')['rows'][0]['text_truncated'])
        self.assertEqual(self.search(query='חשבונית',exclude=['SECRET'],since=1,until=3,
                                     sender_jid='123@lid',media_type='document',from_me=False)['rows'][0]['id'],'old')
        self.assertEqual(self.search(query='חשבונית',until=1)['rows'],[])

    def test_scope_before_sql_aggregation(self):
        sql = "SELECT chat_jid,COUNT(*) FROM messages WHERE text LIKE '%חשבונית%' GROUP BY chat_jid"
        first = self.search(sql=sql,limit=1)
        self.assertEqual(first['rows'],[{'chat_jid':A,'count':1}])
        self.assertEqual(self.search(sql=sql,cursor=first['next_cursor'])['rows'],[{'chat_jid':B,'count':1}])
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)",(self.ref,'gen','list_messages','chat_jid',B))
        self.search('INVALID_ARGUMENT',sql=sql,cursor=first['next_cursor'])
        self.search('READ_NOT_GRANTED',chats=[A,B],query='secret')
        self.assertEqual(self.search(sql=sql)['rows'],first['rows'])
        self.assertEqual(self.search(sql="SELECT COUNT(*) FROM messages WHERE text='missing' OR text LIKE '%secret%'")['rows'],[{'count':0}])

    def test_ties_and_cursor(self):
        args = dict(sql='SELECT id FROM messages WHERE timestamp=5000 ORDER BY timestamp DESC LIMIT 5',limit=2)
        first = self.search(**args)
        self.db.execute("INSERT INTO messages(chat_jid,message_id,text,timestamp) VALUES (?,?,?,?)",(A,'later','Recent',5000))
        self.db.commit()
        second = self.search(**args,cursor=first['next_cursor'])
        third = self.search(**args,cursor=second['next_cursor'])
        self.assertEqual([r['id'] for p in [first,second,third] for r in p['rows']],list(map(str,range(2999,2994,-1))))
        self.assertIsNone(third['next_cursor'])
        self.search('INVALID_ARGUMENT',query='other',cursor=first['next_cursor'])
        self.search('INVALID_ARGUMENT',**args,cursor=first['next_cursor']+'x')

    def test_missing_index_never_claims_an_empty_page(self):
        self.db.execute('DROP TABLE messages_fts')
        self.search('SEARCH_UNAVAILABLE',query='חשבונית',mode='words')
        self.assertEqual(len(self.search(query='חשבונית')['rows']),2)

    def test_worker_change_discards_results(self):
        def stopped(*args):
            page = self.read(*args)
            self.worker.process.poll = lambda: 1
            return page
        self.reader.side_effect = stopped
        self.search('SEARCH_UNAVAILABLE',query='secret')

    def test_revoke_before_release(self):
        def revoke(*args):
            page = self.read(*args)
            chat_permissions.set_account_role(self.accounts,self.ref,'gen','individual')
            return page
        self.reader.side_effect = revoke
        self.search('READ_NOT_GRANTED',query='secret')

    def test_invalid_requests_do_not_read(self):
        for bad in [{},dict(chats=[],query='hello'),dict(query='שלום',sql='SELECT * FROM messages'),
                    dict(sql='DELETE FROM messages'),dict(sql='SELECT * FROM chats'),dict(query='   '),
                    dict(since=True),dict(query='x',limit=999)]:
            self.search('INVALID_ARGUMENT',**bad)
        self.reader.assert_not_called()
        self.reader.side_effect = subprocess.TimeoutExpired('fixture',30)
        self.search('SEARCH_UNAVAILABLE',query='hello')


if __name__ == '__main__':
    unittest.main()
