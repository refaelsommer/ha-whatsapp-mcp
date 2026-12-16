"""Exercise the dashboard health probe with disposable local SQLite files."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(APP))
from account_inventory import stamp
from accounts import Accounts
from assignments import RESPONDER
from context_service import ContextService
from types import SimpleNamespace
import context_health as probe


class Health(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        ref = self.accounts.add('Example', 'generation')
        sync = self.accounts.context_sync = SimpleNamespace(accounts=self.accounts)
        self.service = ContextService(sync, dict(managed=['dot'], scopes=[
            dict(account=ref, generation_stamp=stamp(ref, self.accounts.generation(ref)), scope='owner-self')
        ]), catalog=None, resolve_self=lambda ref: '123@s.whatsapp.net')
        sid = 'a'*64
        self.path = self.service.root / sid
        with closing(self.accounts.connect()) as db, db:
            db.execute('INSERT INTO context_active VALUES(?,?,?)', ('dot', sid, self.service.policy))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript((APP / 'context_v5.sql').read_text())
            db.execute("INSERT INTO schema_meta VALUES('schema_version','5')")
            db.execute("INSERT INTO chats(account,chat_id,created_at_utc,updated_at_utc) VALUES('A','chat','x','x')")
        self.now = int(time())

    def populate(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,
                local_time,caller_kind,text,status,updated_at_utc,source_bot,role,reply_to_event_ref)
                VALUES('A','chat',?,'secret-id','x',?,'x','x','owner','sensitive','ok','x','dot',?,?)""",
                [('a'*32,self.now-86460,'user',None),('b'*32,self.now-60,'assistant','a'*32)])

    def test_aggregates_only(self):
        empty = probe.health(self.accounts)
        self.assertEqual(empty['state'], 'ok')
        self.assertEqual((empty['messages'],empty['latest']), (0,None))
        self.populate()
        before = self.path.read_bytes()
        result = probe.health(self.accounts)
        self.assertGreater(result.pop('elapsed_ms'), 0)
        self.assertGreaterEqual(result.pop('checked'), self.now)
        self.assertEqual(result, dict(state='ok', bot='dot', bytes=len(before), messages=2,
                         users=1, replies=1, chats=1, recent=1, latest=self.now-60))
        self.assertEqual(self.path.read_bytes(), before)

    def test_live_panel_and_snapshot_alerts(self):
        from responder_settings_views import context_health_panel
        from sync_views import health_panel
        from translation import translate
        self.populate()
        html = context_health_panel(self.accounts, translate)
        self.assertIn('No recovery copy',html)
        self.assertNotIn('sensitive',html)
        self.assertNotIn('secret-id',html)
        report = dict(probe.health(self.accounts),bot='grok',bytes=201*1024*1024)
        html = health_panel(report, ('grok',100,self.now-90000,5),24,translate)
        self.assertIn('older than',html)
        self.assertIn('200 MiB',html)
        self.assertIn('Size change',html)
        html = health_panel(report, ('dot',100,self.now-90000,5),0,translate)
        self.assertNotIn('older than',html)
        self.assertNotIn('Size change',html)

    def test_no_backups_or_external(self):
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO context_switch(id,phase) VALUES(1,'backup')")
        with patch.object(probe, '_measure', side_effect=AssertionError):
            self.assertEqual(probe.health(self.accounts), dict(state='pending'))
            self.service.managed.clear()
            with closing(self.accounts.connect()) as db, db:
                db.execute('DELETE FROM context_switch')
            self.assertEqual(probe.health(self.accounts), dict(state='external'))

    def test_managed_grok_wal_and_anchor(self):
        self.service.managed_return = True
        with closing(self.accounts.connect()) as db, db:
            db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','','')")
            db.execute("UPDATE context_active SET bot='grok'")
            db.execute("INSERT INTO context_host_selection VALUES('grok', ?)", (self.path.name,))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA journal_mode=WAL')
            self.populate()
            result = probe.health(self.accounts)
            self.assertEqual((result['bot'],result['messages']), ('grok',2))
            self.assertEqual(result['bytes'], db.execute('PRAGMA page_count').fetchone()[0] *
                             db.execute('PRAGMA page_size').fetchone()[0])
        with closing(self.accounts.connect()) as db, db:
            db.execute('UPDATE context_host_selection SET sid=?', ('f'*64,))
        self.assertEqual(probe.health(self.accounts), dict(state='unavailable'))

    def test_changed_selection(self):
        measure = probe._measure
        def change(path):
            result = measure(path)
            with closing(self.accounts.connect()) as db, db:
                db.execute("INSERT INTO automation_assignments VALUES(?, 'grok')", (RESPONDER,))
            return result
        with patch.object(probe, '_measure', change):
            self.assertEqual(probe.health(self.accounts), dict(state='pending'))
        self.assertEqual(probe.health(self.accounts), dict(state='unavailable'))

    def test_invalid_and_missing(self):
        self.path.write_bytes(b'corrupted private bytes')
        self.assertEqual(probe.health(self.accounts), dict(state='invalid'))
        self.path.unlink()
        self.assertEqual(probe.health(self.accounts), dict(state='unavailable'))
        self.assertFalse(self.path.exists())
        self.path.symlink_to(self.accounts.database)
        self.assertEqual(probe.health(self.accounts), dict(state='unavailable'))

    def test_busy_and_timeout(self):
        with probe._scanning:
            self.assertEqual(probe.health(self.accounts), dict(state='busy'))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('BEGIN EXCLUSIVE')
            self.assertEqual(probe.health(self.accounts), dict(state='busy'))
        with patch.object(probe, 'CHECK_SECONDS', 0):
            self.assertEqual(probe.health(self.accounts), dict(state='timeout'))
        self.assertEqual(probe.health(self.accounts)['state'], 'ok')


if __name__ == '__main__':
    unittest.main()
