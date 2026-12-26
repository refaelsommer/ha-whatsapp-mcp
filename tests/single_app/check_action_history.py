"""Admin history joins exact owner versions and confirmed replies without retaining text."""
from hashlib import sha256
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
import check_first_invocation as fixture
from action_history import ActionHistoryRepository, ActionHistoryViewModel
from backup_repository import install, ACTION_HISTORY_LIMIT
import chat_permissions
from named_archive import query


class History(unittest.TestCase):
    def setUp(self):
        t = self.t = fixture.FirstInvocation()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.bind(True)
        self.db = t.accounts.connect()
        self.addCleanup(self.db.close)
        self.archive = sqlite3.connect(':memory:')
        self.addCleanup(self.archive.close)
        self.archive.execute('CREATE TABLE messages(chat_jid,message_id,text,timestamp,edited_at,deleted,expires_at,from_me,forwarded)')
        self.workers = SimpleNamespace(profiles={t.ref:dict(token='fixture')},storage=t.root,
            running={t.ref:SimpleNamespace(process=SimpleNamespace(poll=lambda:None))})
        self.repo = ActionHistoryRepository(t.accounts,self.workers)
        self.reads = []
        def read(storage,ref,args):
            if args['operation'] != 'action_messages':
                return t.query(storage,ref,args)
            self.reads.append(ref)
            return query(self.archive,args)
        mock = patch('archive_client.query',side_effect=read)
        self.reader = mock.start()
        self.addCleanup(mock.stop)

    def reserve(self, kind='new'):
        t = self.t
        self.archive.execute("INSERT INTO messages VALUES(?,?,?,?,?,0,0,1,0)",
                             (t.chat,'m','שאלה <x>',t.seconds,t.seconds if kind=='edit' else 0))
        result = t.start(t.admit(kind,'m',deliver=False))
        self.assertEqual(result['state'],'preparing')

    def complete(self):
        text = '🤖 Answer & reply'
        self.archive.execute("INSERT INTO messages VALUES(?,?,?,?,0,0,0,1,0)",
                             (self.t.chat,'sent',text,self.t.seconds))
        with self.db as db:
            db.execute("UPDATE invocation_delivery SET state='confirmed',receipt='sent',final_hash=?",
                       (sha256(text.encode()).hexdigest(),))
            db.execute("UPDATE automation_actions SET state='complete'")

    def test_async_completion_keeps_original_bot(self):
        from responder_context import caller
        token = caller.set('dot')
        try:
            self.reserve()
        finally:
            caller.reset(token)
        self.complete()
        self.assertEqual([e.executor for e in self.repo.latest_first()],['dot','dot'])

    def test_recover_only_unique_matching_receipt(self):
        import context_repository
        from action_history import recover_receipted_executors
        from context_service import digest
        self.reserve()
        self.complete()
        with self.db as db:
            context_repository.install(db)
        t = self.t
        path = t.root / 'fixture.db'
        service = SimpleNamespace(generations={t.ref:t.generation},
            path=lambda *args:path,selected=lambda *args:path)
        archive = sqlite3.connect(path)
        self.addCleanup(archive.close)
        archive.execute('CREATE TABLE turns(account,chat_id,message_id,event_ref,reply_to_event_ref,role,caller_kind,status,source_bot)')
        event = '1'*32
        reply = digest(f'reply:grok:{event}:0')[:32]
        def check(expected):
            archive.commit()
            recover_receipted_executors(t.accounts,service)
            self.assertEqual([e.executor for e in self.repo.latest_first()],[expected]*2)
        archive.execute("INSERT INTO turns VALUES(?,?, 'm',?,NULL,'user','owner','ok','grok')",(t.ref,t.chat,event))
        archive.execute("INSERT INTO turns VALUES(?,?, 'other',?,?,'assistant','owner','ok','grok')",(t.ref,t.chat,reply,event))
        check('')
        archive.execute("UPDATE turns SET message_id='sent',chat_id='wrong' WHERE role='assistant'")
        check('')
        archive.execute("UPDATE turns SET chat_id=?",(t.chat,))
        archive.execute("INSERT INTO turns SELECT * FROM turns WHERE role='assistant'")
        check('')
        archive.execute("DELETE FROM turns WHERE rowid=3")
        check('grok')
        archive.execute("DELETE FROM turns")
        check('grok')

    def test_request_and_receipted_reply_with_one_read(self):
        self.reserve('edit')
        self.complete()
        complete,reserved = self.repo.latest_first()
        self.assertEqual(self.reads,[self.t.ref])
        self.assertEqual((complete.request,complete.reply),('שאלה <x>','🤖 Answer & reply'))
        self.assertEqual((reserved.request,reserved.reply),('שאלה <x>',''))
        self.assertEqual(ActionHistoryViewModel.load(self.repo,True,'ANSWER',str).entries,(complete,))
        self.assertEqual(len(ActionHistoryViewModel.load(self.repo,True,'שאלה',str).entries),2)
        for row in self.db.execute('SELECT * FROM dashboard_action_sources'):
            self.assertNotIn('שאלה',str(row))
            self.assertNotIn('Answer',str(row))

    def test_no_stale_or_unrelated_text(self):
        self.reserve()
        self.complete()
        for update in ('deleted=1','expires_at=1','forwarded=1','from_me=0',"chat_jid='other'"):
            self.archive.execute('SAVEPOINT test')
            self.archive.execute('UPDATE messages SET '+update)
            self.assertFalse(any(r.request or r.reply for r in self.repo.latest_first()))
            self.archive.execute('ROLLBACK TO test')
            self.archive.execute('RELEASE test')
        self.archive.execute("UPDATE messages SET edited_at=1,text='replacement'")
        self.assertFalse(any(r.request or r.reply for r in self.repo.latest_first()))

    def test_reaction_target_never_a_request(self):
        self.reserve('reaction')
        self.complete()
        complete,reserved = self.repo.latest_first()
        self.assertFalse(complete.request or reserved.request)
        self.assertTrue(complete.reply)

    def test_unavailable_or_revoked(self):
        self.reserve()
        self.reader.side_effect = OSError()
        self.assertFalse(self.repo.latest_first()[0].request)
        def revoke(storage,ref,args):
            chat_permissions.set_account_role(self.t.accounts,ref,self.t.generation,'individual')
            return query(self.archive,args)
        self.reader.side_effect = revoke
        self.assertFalse(self.repo.latest_first()[0].request)
        self.reader.reset_mock()
        self.assertFalse(self.repo.latest_first()[0].request)
        self.reader.assert_not_called()

    def test_filter_before_archive_and_after_refresh(self):
        self.reserve()
        self.complete()
        other = self.t.accounts.add('Other','new-generation')
        with self.db as db:
            db.execute("INSERT INTO automation_actions VALUES('example','unlinked','complete','{}')")
        for ref in (other,'missing'):
            self.assertFalse(self.repo.latest_first(ref))
        self.assertEqual(len(self.repo.latest_first('unknown')),1)
        self.assertEqual(self.reads,[])
        ref = self.t.ref
        model = ActionHistoryViewModel.load(self.repo,True,'answer',str,ref)
        self.assertEqual([row.account_name for row in model.entries],['Person A'])
        self.assertEqual(self.reads,[ref])
        self.assertEqual(len(self.repo.latest_first()),3)
        def retire_account(storage,account,args):
            with self.db as db:
                db.execute("INSERT INTO deleting VALUES (?)",(ref,))
            return query(self.archive,args)
        self.reader.side_effect = retire_account
        self.assertFalse(self.repo.latest_first(ref))
        self.assertEqual(len(self.repo.latest_first('unknown')),3)

    def test_history_cutoff(self):
        self.reserve()
        self.complete()
        with self.db as db:
            db.executemany("INSERT INTO automation_actions VALUES('example',?,'complete','{}')",
                           [(str(n),) for n in range(ACTION_HISTORY_LIMIT)])
        self.assertEqual(len(self.repo.latest_first()),ACTION_HISTORY_LIMIT)
        self.assertEqual(self.db.execute('SELECT count(*) FROM dashboard_action_sources').fetchone()[0],0)

    def test_migrate_without_guessing(self):
        with self.db as db:
            db.execute('DROP TRIGGER dashboard_action_INSERT')
            db.execute('DROP TRIGGER dashboard_action_UPDATE')
            db.execute('DROP TABLE dashboard_action_history')
            db.execute('CREATE TABLE dashboard_action_history(id INTEGER PRIMARY KEY,key,state,stamp)')
            db.execute("INSERT INTO dashboard_action_history VALUES(1,'example','complete','yesterday')")
            db.execute("""CREATE TRIGGER dashboard_action_INSERT AFTER INSERT ON automation_actions BEGIN
                       INSERT INTO dashboard_action_history(key,state,stamp) VALUES(NEW.key,NEW.state,'now'); END""")
            install(db)
            install(db)
        self.reserve()
        new,old = self.repo.latest_first()
        self.assertTrue(new.request)
        self.assertFalse(old.request or old.reply)


if __name__ == '__main__':
    unittest.main()
