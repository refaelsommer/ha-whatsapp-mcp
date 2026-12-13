"""Synthetic-only regression checks for the v5 worker, merge and activation gate."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

CLIENTS = Path(__file__).resolve().parents[2] / 'clients'
sys.path.insert(0, str(CLIENTS))
from context_handoff import Handoff, check_file, run_controller, selected_database
from context_worker import Controller
from context_scope_review import review
from context_merge import merge_v4, merge_v5, scope_validator

POLICY = {('person-a','fixture'):'owner-self'}
TRIGGER = '1'*32
REPLY = '2'*32
SID = 'a'*64
CANARY = 'b'*64


def fixture(path, version=5):
    now = datetime.now(timezone.utc).isoformat()
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript((CLIENTS/f'context_v{version}.sql').read_text())
        db.execute("INSERT INTO schema_meta VALUES ('schema_version',?)",(str(version),))
        db.execute("""INSERT INTO chats(account,chat_id,created_at_utc,updated_at_utc)
                      VALUES ('person-a','fixture',?,?)""",(now,now))
        db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,
                      local_time,caller_kind,text,status,updated_at_utc,source_bot)
                      VALUES ('person-a','fixture',?,'user-id',?,1,?,'02:00','owner','בדיקה','ok',?,'grok')""",
                   (TRIGGER,now,now[:10],now))
        if version == 5:
            db.execute("""INSERT INTO turns(account,chat_id,event_ref,message_id,ts_utc,ts_epoch,israel_date,
                          local_time,caller_kind,text,status,updated_at_utc,source_bot,role,reply_to_event_ref)
                          VALUES ('person-a','fixture',?,'receipt',?,2,?,'02:01','owner','answer','ok',?,'grok','assistant',?)""",
                       (REPLY,now,now[:10],now,TRIGGER))
    return path


class ContextV5(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.v4 = fixture(self.root/'v4',4)
        self.v5 = fixture(self.root/'v5')
        self.validate = scope_validator(POLICY)

    def test_private_scope_review(self):
        for path in (self.v4, self.v5):
            self.assertEqual(review(path, lambda a,c,s: POLICY.get((a,c)) == s), review(path, POLICY))
            self.assertEqual(review(path, lambda *_: False)['outside_map'], 1)
            self.assertEqual(review(path, POLICY), dict(
                chats={'owner-self': 1, 'dm': 0, 'group': 0, 'member': 0},
                outside_map=0, unsupported=0, unbound=False))
            with closing(sqlite3.connect(path)) as db:
                db.execute('PRAGMA journal_mode=WAL')
                with db:
                    db.execute("""INSERT INTO chats(account,chat_id,chat_scope,created_at_utc,updated_at_utc)
                        VALUES ('person-b','private-id','group','t','t')""")
                    db.execute("""INSERT INTO dedupe_refs VALUES ('person-a','missing','ref','t')""")
                db.execute("UPDATE chats SET chat_scope='private-label' WHERE chat_id='private-id'")
                self.assertEqual(review(path, POLICY), dict(
                    chats={'owner-self': 1, 'dm': 0, 'group': 1, 'member': 0},
                    outside_map=1, unsupported=0, unbound=True))
                db.commit()
                self.assertEqual(review(path), dict(
                    chats={'owner-self': 1, 'dm': 0, 'group': 0, 'member': 0},
                    outside_map=1, unsupported=1, unbound=True))
                with db:
                    db.execute("UPDATE chats SET chat_scope='member' WHERE chat_id='private-id'")
                self.assertEqual(review(path, POLICY), dict(
                    chats={'owner-self': 1, 'dm': 0, 'group': 0, 'member': 1},
                    outside_map=1, unsupported=0, unbound=True))
        missing = self.root/'missing'
        with self.assertRaises(FileNotFoundError):
            review(missing)
        self.assertFalse(missing.exists())

    def test_legacy_and_current_merge_both_directions(self):
        for legacy, incoming in ((self.v4,self.v5),(self.v5,self.v4)):
            output = self.root / (legacy.name+'-merged')
            merge_v4(legacy,'dot',self.validate)(incoming,output)
            self.assertEqual(check_file(output)['schema_version'],5)
            self.validate(output)
            with closing(sqlite3.connect(output)) as db:
                self.assertEqual(db.execute('SELECT role,reply_to_event_ref FROM turns ORDER BY ts_epoch').fetchall(),
                                 [('user',None),('assistant',TRIGGER)])
                self.assertEqual(db.execute('SELECT count(*) FROM dedupe_refs').fetchone(),(2,))
                for text in ('בדיקה','answer'):
                    self.assertEqual(db.execute('SELECT count(*) FROM turns_fts WHERE turns_fts MATCH ?', (text,)).fetchone(),(1,))
        self.assertEqual(check_file(self.v4)['schema_version'],4)

    def test_redaction_and_tombstone_survive_reimport(self):
        removed = fixture(self.root/'filtered')
        with closing(sqlite3.connect(removed)) as db, db:
            db.execute("UPDATE turns SET text=NULL,status=CASE role WHEN 'assistant' THEN 'deleted' ELSE 'redacted' END")
        first = self.root/'first'
        merge_v5(self.v5,'dot',self.validate)(removed, first)
        second = self.root/'second'
        merge_v5(first,'grok',self.validate)(self.v5, second)
        with closing(sqlite3.connect(second)) as db:
            self.assertEqual(db.execute('SELECT role,status,text FROM turns ORDER BY ts_epoch').fetchall(),
                             [('user','redacted',None),('assistant','deleted',None)])
            self.assertEqual(db.execute("SELECT count(*) FROM turns_fts WHERE turns_fts MATCH 'answer'").fetchone(),(0,))

    def test_old_tombstones_and_dedupe_survive_both_directions(self):
        with closing(sqlite3.connect(self.v5)) as db, db:
            db.execute("UPDATE turns SET israel_date='2001-01-01',status='deleted',text=NULL")
            db.execute("INSERT INTO dedupe_refs VALUES ('person-a','fixture','retired','2001-01-01')")
        first,second = self.root/'dot',self.root/'back'
        merge_v5(None,'dot',self.validate)(self.v5,first)
        merge_v5(self.v4,'grok',self.validate)(first,second)
        with closing(sqlite3.connect(second)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM turns WHERE text IS NULL AND status='deleted'").fetchone(),(2,))
            self.assertEqual(db.execute("SELECT count(*) FROM dedupe_refs WHERE event_ref='retired'").fetchone(),(1,))
            self.assertEqual(db.execute("SELECT count(*) FROM turns_fts WHERE turns_fts MATCH 'answer'").fetchone(),(0,))

    def test_invalid_link_or_role(self):
        for sql in ("UPDATE turns SET caller_kind='member' WHERE role='assistant'",
                    "UPDATE turns SET role='system'",
                    "UPDATE turns SET reply_to_event_ref='bad'",
                    "UPDATE turns SET reply_to_event_ref=NULL",
                    "UPDATE turns SET reply_to_event_ref=event_ref",
                    "UPDATE turns SET requester_name='test' WHERE role='assistant'",
                    "UPDATE schema_meta SET value='4'",
                    "UPDATE schema_meta SET value='6'"):
            with self.subTest(sql=sql):
                with closing(sqlite3.connect(self.v5)) as db, db:
                    db.execute(sql)
                with self.assertRaises(ValueError):
                    check_file(self.v5)
                self.v5.unlink()
                fixture(self.v5)

    def test_external_scope_callback(self):
        seen = []
        def check(account,chat,scope):
            seen.append((account,chat,scope))
            return account=='person-a' and scope=='owner-self'
        scope_validator(check)(self.v5)
        self.assertEqual(seen,[('person-a','fixture','owner-self')])
        with self.assertRaises(ValueError):
            scope_validator(lambda *k:'unverified')(self.v5)

    def test_untrusted_scope(self):
        for sql in ("UPDATE turns SET requester_id='test'",
                    "UPDATE turns SET chat_id='other'",
                    "UPDATE turns SET status='deleted'"):
            with self.subTest(sql=sql):
                with closing(sqlite3.connect(self.v5)) as db, db:
                    db.execute(sql)
                with self.assertRaises(ValueError):
                    self.validate(self.v5)
                self.v5.unlink()
                fixture(self.v5)

    def test_conflicting_identity(self):
        with closing(sqlite3.connect(self.v4)) as db, db:
            db.execute('UPDATE turns SET event_ref=?',(REPLY,))
        with self.assertRaises(sqlite3.IntegrityError):
            merge_v5(self.v4,'dot',self.validate)(self.v5,self.root/'rejected')

    def test_upload_refuses_lossy_grant(self):
        worker = Handoff(self.root,'https://example.invalid',SID,'backup')
        grant = dict(phase='backup',method='PUT',path='/context-db',expires=time.time()+60,schema_version=4)
        with patch('context_handoff.HTTPSConnection') as conn:
            with self.assertRaises(ValueError):
                worker.exchange(grant,source=self.v5,validate_scope=self.validate)
            conn.assert_not_called()

    def test_separate_target_preflight_and_activation(self):
        transfer = check_file(self.v5)
        state = dict(transfer,phase='restore',switch_id=SID,target='dot',source='grok',
                     source_revision=1,expires=time.time()+60,transferred=False)
        assignment = dict(default='grok',revision=1,caller='dot')
        issued = []
        def call(name, args):
            if name=='context_db_transfer':
                return dict(source_bot='grok',expires=state['expires'])
            if name=='context_db_restore_complete':
                state['phase']='verify'
                raise TimeoutError('ambiguous restore completion')
            if name=='context_db_status':
                return state.copy()
            if name=='automation_list':
                return dict(assignment_snapshot=assignment.copy())
            if name=='context_db_ready':
                issued.append(args)
                self.assertEqual(args,dict(switch_id=SID,source_revision=1,sha256=transfer['sha256'],canary=CANARY))
                state['phase']='complete'
                assignment.update(default='dot',revision=2)
                raise TimeoutError('ambiguous readiness response')
            self.fail(name)
        def exchange(worker,*a,**kw):
            worker.file.write_bytes(self.v5.read_bytes())
            state['transferred']=True
            return dict(switch_id=SID,**transfer)
        with patch.object(Handoff,'exchange',exchange):
            result=run_controller(bot='dot',sid=SID,phase='restore',root=self.root,
                origin='https://example.invalid',call=call,assignment=assignment.copy,
                validate_scope=self.validate,merge=merge_v5(None,'dot',self.validate))
        pointer=self.root/'active.sqlite'
        self.assertEqual(result['phase'],'verify')
        self.assertFalse(pointer.exists())
        self.assertEqual(issued,[])
        controller=Controller('dot',self.root,'https://example.invalid',
                              lambda n,a:dict(structuredContent=call(n,a)),POLICY,lambda p:True,None)
        notice = f'DOT-HA-CONTEXT\nphase=verify\nswitch_id={SID}'
        self.assertEqual(controller.handle(notice,verified=True)['phase'],'verify')
        with self.assertRaises(ValueError):
            controller.handle(notice+'\ncanary='+CANARY,verified=True)
        self.assertFalse(pointer.exists())
        self.assertEqual(issued,[])
        with self.assertRaises(ValueError):
            controller.activate(SID)
        with self.assertRaises(ValueError):
            controller.preflight(SID,'invalid')
        with self.assertRaises(ValueError):
            controller.preflight(SID,CANARY)
        self.assertEqual(issued,[])
        self.assertEqual(controller.preflight(SID,CANARY,responder_call=call)['phase'],'complete')
        self.assertEqual(len(issued),1)
        self.assertFalse(pointer.exists())
        with self.assertRaises(ValueError):
            controller.preflight(SID,CANARY,responder_call=call)
        self.assertEqual(selected_database(self.root,self.v5),self.v5.resolve())
        pointer.write_bytes(b'original')
        with self.assertRaises(ValueError):
            controller.activate(SID)
        self.assertEqual(pointer.read_bytes(),b'original')
        pointer.rename(self.root/'prior.sqlite')
        pointer.symlink_to('prior.sqlite')
        with patch.object(Controller,'_scope',side_effect=[None,ValueError('Readback failed')]):
            with self.assertRaises(ValueError):
                controller.activate(SID)
        self.assertEqual(pointer.read_bytes(),b'original')
        controller.activate(SID)
        self.assertTrue(pointer.is_symlink())
        controller.activate(SID)
        # The old file is deliberately not SQLite. A fresh process must open the selected one.
        subprocess.run([sys.executable,'-I','-c',"""
import sys, sqlite3
sys.path.insert(0,sys.argv[1])
from context_handoff import selected_database
path = selected_database(sys.argv[2],sys.argv[3])
with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
    assert db.execute('PRAGMA quick_check').fetchone()==('ok',)
    assert db.execute('SELECT count(*) FROM turns').fetchone()[0]>0
""",str(CLIENTS),str(self.root),str(self.root/'prior.sqlite')],check=True)
        pointer.unlink()
        with self.assertRaises(ValueError):
            selected_database(self.root,self.v5)
        marker = self.root/'active.switch'
        marker.unlink()
        with self.assertRaises(ValueError):
            selected_database(self.root,self.v5)
        with self.assertRaises(ValueError):
            controller.activate(SID)
        # A trusted host can retain the expected switch outside the entire worker root.
        with TemporaryDirectory() as replaced, self.assertRaises(ValueError):
            selected_database(Path(replaced),self.v5,expected_switch=SID)
        marker.write_text(SID)
        pointer.symlink_to(self.v5)
        with self.assertRaises(ValueError):
            selected_database(self.root,self.v5)
        pointer.unlink()
        pointer.symlink_to((self.root/SID/'ready.sqlite').resolve())
        (self.root/SID/'ready.sha256').write_text('0'*64)
        with self.assertRaises(ValueError):
            controller.activate(SID)


if __name__=='__main__':
    unittest.main()
