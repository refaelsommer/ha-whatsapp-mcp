"""Queue inspection is read-only, active-row scoped and version-bound."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
import chat_permissions
import dashboard
from invocation_queue import enqueue, lane_key, queue_cards, queue_messages, QUEUE_PAGE_SIZE
from named_archive import query
from worker_signals import InvocationSourceSocket


class QueueMessages(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.accounts = Accounts(temp.name)
        self.ref = self.accounts.add('Example','g')
        chat_permissions.initialize(self.accounts)
        AutomationLibrary(self.accounts,[self.ref])
        self.chat = '101@g.us'
        self.archive = sqlite3.connect(':memory:')
        self.addCleanup(self.archive.close)
        self.archive.execute('CREATE TABLE messages(chat_jid,message_id,text,timestamp,edited_at,deleted,expires_at,from_me,forwarded)')
        self.workers = SimpleNamespace(profiles={self.ref:dict(token='fixture')},storage=temp.name,
            running={self.ref:SimpleNamespace(process=SimpleNamespace(poll=lambda:None))})
        self.sql = self.accounts.connect()
        self.addCleanup(self.sql.close)

    def get(self, anchor, after=0):
        return queue_messages(self.accounts,anchor,after,workers=self.workers)

    def add(self,action,chat=None, generation='g', responder='handler'):
        with self.sql as db:
            enqueue(db,responder,self.ref,generation,chat or self.chat,action,'ref-'+action,2**31)
            return db.execute('SELECT last_insert_rowid()').fetchone()[0]

    def test_active_fifo_statuses_and_read_only(self):
        lane = lane_key('handler',self.ref,'g',self.chat)
        self.sql.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',(lane,'handler',self.ref,'g',self.chat))
        expected = ['waiting','reserved','starting','preparing','queued','processing','dispatching','uncertain']
        for state in expected+['complete']:
            self.add(state)
            if state == 'waiting':
                continue
            with self.sql as db:
                journal = state if state in ('uncertain','complete') else 'reserved'
                db.execute('INSERT INTO automation_actions VALUES(?,?,?,?)',(lane,state,journal,'{}'))
                if state != 'reserved':
                    operation = {'dispatching':'finishing','queued':'preparing','processing':'preparing'}.get(state,state)
                    db.execute('INSERT INTO invocation_delivery(action,automation,epoch,state) VALUES(?,?,1,?)',
                               (state,lane,operation))
                if state in ('queued','processing'):
                    db.execute("""INSERT INTO invocation_outbox(job,account,generation,chat,epoch,action,runtime,state)
                        VALUES(?,?,'g',?,1,?,?,?)""",(state,self.ref,self.chat,state,lane,state))
        with self.sql as db:
            db.execute("UPDATE invocation_queue SET deadline=0 WHERE action IN ('processing','uncertain')")
        card, = queue_cards(self.accounts)
        self.assertEqual((card.waiting,card.total),(1,len(expected)))
        before = list(self.sql.iterdump())
        page = self.get(card.through)
        self.assertEqual([r.status for r in page.messages],expected)
        self.assertTrue(all(r.kind=='unknown' and not r.preview for r in page.messages))
        self.assertEqual(before,list(self.sql.iterdump()))

    def test_conflicting_legacy_and_lane_journal_is_one_uncertain_message(self):
        anchor = self.add('event')
        lane = lane_key('handler',self.ref,'g',self.chat)
        with self.sql as db:
            db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',(lane,'handler',self.ref,'g',self.chat))
            db.executemany("INSERT INTO automation_actions VALUES(?,'event',?,'{}')",
                           [('handler','reserved'),(lane,'uncertain')])
        self.assertEqual([m.status for m in self.get(anchor).messages],['uncertain'])

    def test_cursor_never_switches_chat_generation_or_responder(self):
        for n in range(QUEUE_PAGE_SIZE+2):
            anchor = self.add(str(n))
            self.add('elsewhere'+str(n),chat='102@g.us')
        self.add('later')
        self.add('other',responder='other')
        stale = self.add('stale',generation='old')
        first = self.get(anchor)
        self.assertEqual(len(first.messages),QUEUE_PAGE_SIZE)
        final = self.get(anchor,first.next_after)
        self.assertIsNone(final.next_after)
        self.assertEqual([m.seq for m in first.messages+final.messages],list(range(1,anchor+1,2)))
        self.assertFalse(self.get(stale).messages)
        with self.sql as db:
            db.execute('DELETE FROM invocation_queue WHERE seq=?',(anchor,))
        self.assertFalse(self.get(anchor).messages)

    def insert_event(self):
        sock = Mock()
        receiver = InvocationSourceSocket(sock,self.accounts,self.ref,'g',queue_routes={self.chat:'handler'})
        now = datetime.now(timezone.utc).replace(microsecond=0)
        stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {stamp} msg {self.chat}'.encode()
        receiver.recv(256)
        self.archive.execute('INSERT INTO messages VALUES(?,?,?,?,0,0,0,1,0)',
                             (self.chat,'msg','<script> hello\n'+'a'*300,int(now.timestamp())))
        return queue_cards(self.accounts)[0].through

    def route(self,params):
        handler = SimpleNamespace(path='/queue-messages?'+params,tr=lambda key:key,
            reply=lambda *args:args,server=SimpleNamespace(accounts=self.accounts,workers=self.workers))
        return dashboard.Handler.do_GET(handler)

    def test_exact_visible_preview_and_ingress_escaping(self):
        anchor = self.insert_event()
        with patch('archive_client.query',side_effect=lambda storage,ref,args:query(self.archive,args)) as read:
            self.assertFalse(self.get(anchor).messages[0].preview)
            read.assert_not_called()
            chat_permissions.set_account_role(self.accounts,self.ref,'g','read')
            status,body = self.route(f'through={anchor}&after=0')
            self.assertEqual(status,200)
            self.assertNotIn('<script>',body)
            self.assertIn('&lt;script&gt; hello ',body)
            self.assertIn('…',body)
            self.assertNotIn('a'*161,body)
            self.assertEqual(read.call_args.args[-1]['jid'],self.chat)
            read.assert_called_once()
            for change in ('deleted=1','from_me=0','edited_at=1','expires_at=1','forwarded=1'):
                self.archive.execute('UPDATE messages SET deleted=0,from_me=1,edited_at=0,expires_at=0,forwarded=0')
                self.archive.execute('UPDATE messages SET '+change)
                self.assertFalse(self.get(anchor).messages[0].preview)
            for invalid in ('','through=1','through=2&after=2','through=1&through=2&after=0',
                            'through=1&after=-1','through=1&after=0&chat=other'):
                self.assertEqual(self.route(invalid)[0],400)

    def test_revoke_while_reading_and_archive_outage(self):
        anchor = self.insert_event()
        chat_permissions.set_account_role(self.accounts,self.ref,'g','read')
        def revoke(storage,ref,args):
            rows = query(self.archive,args)
            chat_permissions.set_account_role(self.accounts,self.ref,'g','individual')
            return rows
        with patch('archive_client.query',side_effect=OSError()):
            self.assertFalse(self.get(anchor).messages[0].preview)
        with patch('archive_client.query',side_effect=revoke):
            self.assertFalse(self.get(anchor).messages[0].preview)


if __name__ == '__main__':
    unittest.main()
