"""Disposable managed contexts. Never open an installation database."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(APP))
from accounts import Accounts
from account_inventory import stamp
from automation_library import AutomationLibrary
from context_service import ContextService
from context_sync import Sync
import snapshot_history as history
import snapshot_restore as recovery


class Restore(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Example', 'gen')
        AutomationLibrary(self.accounts,[self.ref])
        self.sync = self.accounts.context_sync = Sync(self.accounts)
        generation = self.accounts.generation(self.ref)
        self.service = ContextService(self.sync, dict(managed=['dot'], dot_start_context=True,
            managed_grok_return=True, managed_accounts=[
            dict(account=self.ref, generation_stamp=stamp(self.ref,generation),self_only=True)]),
            catalog=SimpleNamespace(local_generations={self.ref:generation}),
            resolve_self=lambda ref: '123@s.whatsapp.net')
        self.db = self.accounts.connect()
        self.addCleanup(self.db.close)
        self.active = self.service.root/('a'*64)
        with self.db:
            self.db.execute("INSERT INTO responder VALUES(1,'grok','url','key','accepted')")
            self.db.execute("INSERT INTO context_active VALUES('grok',?,?)",(self.active.name,self.service.policy))
            self.db.execute("INSERT INTO context_host_selection VALUES('grok',?)",(self.active.name,))
        with closing(sqlite3.connect(self.active)) as db, db:
            db.executescript((APP/'context_v5.sql').read_text())
            db.execute("INSERT INTO schema_meta VALUES('schema_version','5')")
        self.add('b')
        with self.db:
            self.sid = self.sync._backup_job(self.db,'grok',notify=True)
        self.sync.tick({})
        self.sync.tick({})
        self.add('c')

    def add(self, letter):
        self.service.record(self.ref,self.accounts.generation(self.ref),'123@s.whatsapp.net',
                            'message-'+letter,letter*32,'synthetic-'+letter)

    def preview(self, sid=None):
        return recovery.preview(self.accounts,sid or self.sid,'secret')

    def restore(self, review, sid=None):
        recovery.restore(self.accounts,sid or self.sid,'secret',review)

    def rows(self):
        with closing(sqlite3.connect(self.active)) as db:
            return [row[0] for row in db.execute('SELECT text FROM turns ORDER BY text')]

    def test_restore_replay_and_undo(self):
        preview = self.preview()
        self.assertEqual((preview['added'],preview['removed']), (0,1))
        self.assertEqual((preview['current_messages'],preview['snapshot_messages']), (2,1))
        self.assertNotIn('synthetic',str(preview))
        self.assertNotIn('123@s',str(preview))
        self.restore(preview['review'])
        self.assertEqual(self.rows(),['synthetic-b'])
        with self.assertRaises(ValueError):
            self.restore(preview['review'])
        self.sync.tick({})
        undo, initial = history.entries(self.db)
        self.assertEqual(initial['sid'],self.sid)
        self.assertTrue(undo['safety'])
        preview = self.preview(undo['sid'])
        self.assertEqual((preview['added'],preview['removed']),(1,0))
        self.restore(preview['review'],undo['sid'])
        self.assertEqual(self.rows(),['synthetic-b','synthetic-c'])
        self.assertEqual(self.service.path(self.db,'grok'),self.active)
        self.add('d')
        self.assertEqual(len(self.rows()),3)

    def test_wrong_token_expiry_change(self):
        review = self.preview()['review']
        for token in (None, '', review+'0', '0'*10+review[10:]):
            with self.assertRaises(ValueError):
                self.restore(token)
        with self.assertRaises(ValueError):
            recovery.restore(self.accounts,self.sid,'changed',review)
        with patch.object(recovery,'REVIEW_SECONDS',0), self.assertRaises(ValueError):
            self.restore(review)
        self.add('d')
        with self.assertRaises(ValueError):
            self.restore(review)
        self.assertEqual(len(self.rows()),3)
        self.assertEqual(len(history.entries(self.db)),1)

    def test_failure_rolls_back(self):
        review = self.preview()['review']
        replace = recovery._replace
        def fail(*args):
            replace(*args)
            raise sqlite3.OperationalError('synthetic error')
        with patch.object(recovery,'_replace',side_effect=fail), self.assertRaises(ValueError):
            self.restore(review)
        self.sync.tick({})
        self.assertEqual(len(self.rows()),2)
        self.assertEqual(len(history.entries(self.db)),1)
        self.assertEqual({p.name for p in self.sync.root.iterdir()},{self.sid})

    def test_scope_and_fence(self):
        for statement in (
            "UPDATE context_snapshots SET policy=NULL",
            "UPDATE context_snapshots SET source='dot'",
            "UPDATE context_evidence SET version=4",
            "UPDATE context_switch SET phase='backup'",
            "UPDATE context_switch SET phase='complete',revision=0",
            "UPDATE context_host_selection SET sid='other'",
            "INSERT INTO automation_runtime(key,expires) VALUES('personal-whatsapp-assistant',unixepoch()+100)",
            "INSERT INTO automation_assignments VALUES('personal-whatsapp-assistant','dot')",
        ):
            with self.subTest(statement=statement):
                with self.db:
                    self.db.execute(statement)
                with self.assertRaises(ValueError):
                    self.preview()
                self.doCleanups()
                self.setUp()

    def test_modified_or_unbound_snapshot(self):
        path = self.sync.root/self.sid
        original = path.read_bytes()
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.preview()
        path.write_bytes(original)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TRIGGER bad AFTER INSERT ON turns BEGIN DELETE FROM chats; END')
        from hashlib import sha256
        with self.db:
            self.db.execute('UPDATE context_snapshots SET digest=?,bytes=?',
                            (sha256(path.read_bytes()).hexdigest(),path.stat().st_size))
        with self.assertRaises(ValueError):
            self.preview()

    def test_tombstones(self):
        for status in ('deleted','redacted'):
            with closing(sqlite3.connect(self.active)) as db, db:
                db.execute("UPDATE turns SET status=?,text=NULL WHERE message_id='message-b'",(status,))
            with self.assertRaises(ValueError):
                self.preview()

    def test_wal(self):
        with closing(sqlite3.connect(self.active)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            self.add('d')
            with self.assertRaises(ValueError):
                self.preview()
            self.assertEqual(len(self.rows()),3)


if __name__=='__main__':
    unittest.main()
