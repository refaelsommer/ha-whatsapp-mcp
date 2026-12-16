"""Offline upgrade, successful rotation, failure, and restore-safety invariants."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

APP = Path(__file__).resolve().parents[2] / 'whatsapp_mcp'
sys.path.insert(0, str(APP))
from accounts import Accounts
from automation_library import AutomationLibrary
from account_inventory import stamp
from context_service import ContextService
from context_sync import Sync
import context_repository
import snapshot_history as history


class Rotation(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Example', 'generation')
        AutomationLibrary(self.accounts, [self.ref])
        self.sync = self.accounts.context_sync = Sync(self.accounts)
        self.service = ContextService(self.sync, dict(managed=['dot'], scopes=[
            dict(account=self.ref, generation_stamp=stamp(self.ref, self.accounts.generation(self.ref)),
                 scope='owner-self')]), catalog=None, resolve_self=lambda ref: '123@s.whatsapp.net')
        self.db = self.accounts.connect()
        self.addCleanup(self.db.close)
        sid = 'f' * 64
        self.active = self.service.root / sid
        with self.db:
            self.db.execute('INSERT INTO context_active VALUES(?,?,?)', ('dot', sid, self.service.policy))
        with closing(sqlite3.connect(self.active)) as db, db:
            db.executescript((APP / 'context_v5.sql').read_text())
            db.execute("INSERT INTO schema_meta VALUES('schema_version','5')")

    def backup(self):
        with self.db:
            sid = self.sync._backup_job(self.db, 'dot', notify=True)
        self.sync.tick({})
        self.assertEqual(context_repository.current(self.db)['phase'], 'backed_up')
        self.sync.tick({})
        return sid

    def assertHistory(self, expected):
        self.assertEqual([row['sid'] for row in history.entries(self.db)], expected)
        self.assertEqual({p.name for p in self.sync.root.iterdir()}, set(expected))
        self.assertEqual({r[0] for r in self.db.execute('SELECT sid FROM context_evidence')}, set(expected))
        self.assertTrue(self.active.exists())

    def test_success_only_rotation_and_restart(self):
        self.assertEqual(history.limit(self.db), 1)
        history.save_limit(self.accounts, '5', '1')
        jobs = [self.backup() for _ in range(6)]
        self.assertHistory(list(reversed(jobs[-5:])))
        self.assertTrue(all(row['policy'] == history.policy_stamp(self.service)
                            for row in history.entries(self.db)))
        with self.db:
            context_repository.install(self.db)
        self.assertEqual(history.limit(self.db), 5)
        history.save_limit(self.accounts, '1', '5')
        with self.db:
            sid = self.sync._backup_job(self.db, 'dot', notify=True)
        context_repository.cancel(self.accounts, sid)
        self.sync.tick({})
        self.assertHistory(list(reversed(jobs[-5:])))
        latest = self.backup()
        self.assertHistory([latest])

    def test_existing_slot_and_external_copy_remain_unbound(self):
        old = self.backup()
        with self.db:
            self.db.execute('DROP TABLE context_snapshots')
            context_repository.install(self.db)
        self.assertIsNone(history.entries(self.db)[0]['policy'])
        history.save_limit(self.accounts, '3', '1')
        latest = self.backup()
        self.assertHistory([latest, old])
        with self.db:
            sid = self.sync._backup_job(self.db, 'dot', notify=True)
            self.db.execute("UPDATE context_switch SET transferred=1,bytes=2,digest='external'")
            self.db.execute('INSERT INTO context_evidence(sid,version) VALUES(?,5)', (sid,))
            self.sync.advance(self.db, 'backup')
        self.assertIsNone(history.entries(self.db)[0]['policy'])
        self.assertEqual([r['sid'] for r in history.entries(self.db)], [sid, latest, old])

    def test_safety_replacement_and_rollback(self):
        def stage(sid):
            (self.sync.root / sid).write_bytes(b'fixture')
            history.set_safety(self.db, sid, 'dot', 7, 'test', 10, history.policy_stamp(self.service))
        a, b, c = (x * 64 for x in 'abc')
        with self.db:
            stage(a)
        job = self.backup()
        self.assertHistory([job, a])
        self.assertTrue(history.entries(self.db)[1]['safety'])
        stage(b)
        self.db.rollback()
        self.sync.cleanup_needed = True
        self.sync.tick({})
        self.assertHistory([job, a])
        with self.db:
            stage(c)
        self.sync.cleanup_needed = True
        self.sync.tick({})
        self.assertHistory([c, job])
        self.assertEqual(self.db.execute('SELECT sid FROM context_slot').fetchone(), (job,))

    def test_handoff_prior_slot_protected(self):
        previous = self.backup()
        with self.db:
            self.db.execute('INSERT INTO context_prior_slot SELECT * FROM context_slot')
        latest = self.backup()
        self.assertEqual([r['sid'] for r in history.entries(self.db)], [latest])
        self.assertTrue((self.sync.root / previous).is_file())
        self.assertEqual(self.db.execute('SELECT version FROM context_evidence WHERE sid=?',
                                         (previous,)).fetchone(), (5,))

    def test_changed_generation_invalidates_restore_stamp(self):
        self.backup()
        policy = history.entries(self.db)[0]['policy']
        self.service.generations[self.ref] = 'replacement'
        self.assertNotEqual(history.policy_stamp(self.service), policy)

    def test_validation_and_lock(self):
        for raw in ('0','31','-1','1.0','１２', 'x', ''):
            with self.assertRaises(ValueError):
                history.save_limit(self.accounts, raw, '1')
        history.save_limit(self.accounts, '30', '1')
        with self.assertRaises(ValueError):
            history.save_limit(self.accounts, '2', '1')
        with self.db:
            self.sync._backup_job(self.db, 'dot', notify=True)
        with self.assertRaises(ValueError):
            history.save_limit(self.accounts, '2', '30')
        self.assertEqual(history.limit(self.db), 30)


if __name__ == '__main__':
    unittest.main()
