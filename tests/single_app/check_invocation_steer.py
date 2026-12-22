"""Synthetic owner continuation checks against the real fenced history reader."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock

APP = Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(APP))
from automation_state import digest, StateStore
import finish_repository
from invocation_identity import invocation_action_key
from invocation_steer import attach_steer
from invocation_queue import install, lane_key


class Steer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        account, gen, chat = self.scope = ('person-a','gen','chat')
        previous, event = 'a'*32, 'b'*32
        self.accounts = Mock()
        self.accounts.connect.side_effect = lambda: sqlite3.connect(root / 'registry')
        self.history = Mock(accounts=self.accounts, generations={account:gen}, full_history=True, managed_return=True)
        self.history.selected.return_value = self.path = root / 'history'
        self.history.catalog.local_generations = self.history.generations
        endpoint = Mock()
        endpoint.call_tool.return_value = dict(structuredContent=dict(requesting_account=account))
        self.history.catalog.endpoints = {account:endpoint}
        self.value = dict(state='preparing',caller_kind='owner',trigger_kind='new',source_text='רובי הסט גם ביום שני',
                          account_ref=account,chat_jid=chat,message_id='second',event_ref=event,epoch=2,executor_token='token')
        lane = lane_key('bot',*self.scope)
        with closing(self.accounts.connect()) as db,db:
            install(db)
            finish_repository.install(db)
            StateStore().create_tables(db)
            db.executescript("""
                CREATE TABLE invocation_edit_fences(source,owner,epoch,action);
                CREATE TABLE accounts(ref,request_key);
                CREATE TABLE deleting(ref);
                CREATE TABLE context_switch(phase,target,revision);
                CREATE TABLE assignment_sync(bot,ack_revision);
                CREATE TABLE participant_sources(account,generation,chat,message_id);
                CREATE TABLE invocation_event_refs(ref PRIMARY KEY,account,generation,chat,message_id,kind,source_time,observed);
                INSERT INTO accounts VALUES('person-a','gen');
            """)
            db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',(lane,'bot',*self.scope))
            db.execute('INSERT INTO automation_runtime(key,epoch,owner,expires) VALUES(?,2,?,unixepoch()+300)',(lane,digest('token')))
            for mid, ev, state, receipt in [('first',previous,'confirmed','receipt'),('second',event,'preparing',None)]:
                action = invocation_action_key(*self.scope,mid)
                db.execute("INSERT INTO invocation_event_refs VALUES(?,?,?,?,?,'new',datetime(),unixepoch())",(ev,*self.scope,mid))
                db.execute("INSERT INTO invocation_delivery(action,automation,epoch,state,receipt) VALUES(?,?,2,?,?)",(action,lane,state,receipt))
                db.execute('INSERT INTO automation_actions VALUES(?,?,?,?)',(lane,action,'complete' if receipt else 'reserved','{"receipt":"receipt"}'))
        with closing(sqlite3.connect(self.path)) as db,db:
            db.executescript((APP / 'context_v5.sql').read_text())
            for i,(mid,ev,text,reply) in enumerate([('first',previous,'original',None),('receipt','c'*32,'reply',previous),
                                                       ('second',event,self.value['source_text'],None)]):
                db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,
                    local_time,caller_kind,text,status,updated_at_utc,source_bot,role,reply_to_event_ref)
                    VALUES('person-a','chat',?,?,'now',?,'today','now','owner',?,'ok','now','dot',?,?)""",
                    (ev,mid,i,text,'assistant' if reply else 'user',reply))

    def check(self, **changes):
        value = self.value | changes
        original = value.copy()
        attach_steer(self.accounts,self.history,['רובי','Rubi'],'gen','bot',value)
        result = value.pop('steer',None)
        self.assertEqual(original,value)
        return result

    def test_link(self):
        self.assertEqual(self.check(),dict(state='linked',previous_event_ref='a'*32,
                                            previous_source_text='original',instruction='גם ביום שני'))
        self.assertEqual(self.check(source_text='RUBI, StEer add this\nand that')['instruction'],'add this\nand that')

    def test_ignored(self):
        for text in ('מרובים הסט עוד','רובי, הסטה שוב','רובי steer','רובי steering test','quoted רובי steer test'):
            self.assertIsNone(self.check(source_text=text))
        for fields in [dict(caller_kind='member'),dict(trigger_kind='reaction'),dict(trigger_kind='edit'),
                       dict(owner_reply_scope='self'),dict(source_media_type='video'),dict(state='confirmed')]:
            self.assertIsNone(self.check(**fields))
        self.history.selected.assert_not_called()

    def test_guard(self):
        for change in [dict(executor_token='wrong'),dict(epoch=3),dict(event_ref='a'*32),dict(chat_jid='other')]:
            self.assertEqual(self.check(**change)['state'],'no_context')
        self.history.owner_reader.return_value = False
        self.assertEqual(self.check()['state'],'no_context')
        self.history.owner_reader.return_value = True
        self.history.catalog.endpoints['person-a'].call_tool.return_value = {}
        self.assertEqual(self.check()['state'],'no_context')

    def test_no_skipping(self):
        original = sqlite3.connect(':memory:')
        self.addCleanup(original.close)
        with closing(self.accounts.connect()) as db:
            db.backup(original)
        for sql in [
            "UPDATE invocation_delivery SET state='cancelled' WHERE state='confirmed'",
            "UPDATE automation_actions SET state='uncertain' WHERE state='complete'",
            "UPDATE invocation_delivery SET receipt='wrong' WHERE state='confirmed'",
            "UPDATE invocation_event_refs SET observed=unixepoch()-1810 WHERE message_id='first'",
            "UPDATE invocation_event_refs SET generation='old' WHERE message_id='first'",
            "UPDATE invocation_event_refs SET kind='reaction' WHERE message_id='first'",
            "INSERT INTO participant_sources VALUES('person-a','gen','chat','first')",
            "UPDATE invocation_event_refs SET rowid=3 WHERE message_id='second'; INSERT INTO invocation_event_refs VALUES('x','person-a','gen','chat','cancelled','new',datetime(),unixepoch()); UPDATE invocation_event_refs SET rowid=2 WHERE ref='x'",
        ]:
            with self.subTest(sql=sql):
                with closing(self.accounts.connect()) as db,db:
                    db.executescript(sql)
                self.assertEqual(self.check()['state'],'no_context')
                with closing(self.accounts.connect()) as db:
                    original.backup(db)

    def test_unrelated_lanes(self):
        with closing(self.accounts.connect()) as db,db:
            db.execute("UPDATE invocation_event_refs SET rowid=8 WHERE message_id='second'")
            for i,scope in enumerate([('person-b','gen','chat'),('person-a','gen','other'),
                                      ('person-a','old','chat')],2):
                db.execute('''INSERT INTO invocation_event_refs(rowid,ref,account,generation,chat,message_id,kind,source_time,observed)
                    VALUES(?,?,?,?,?,'foreign','new',datetime(),unixepoch())''',(i,str(i),*scope))
        self.assertEqual(self.check()['state'],'linked')

    def test_redacted(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("UPDATE turns SET status='redacted' WHERE message_id='first'")
        self.assertEqual(self.check(),dict(state='no_context',instruction='גם ביום שני'))


if __name__ == '__main__':
    unittest.main()
