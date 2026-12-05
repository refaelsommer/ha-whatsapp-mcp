import concurrent.futures
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_consent import RolloutConsent
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import RolloutJournal, canonical
from cloud_standby_consent import StandbyConsentReader, StandbyConsentError
from cloud_standby_dispatch import StandbyDispatch
from cloud_standby_request import ParentStandbyRequests


class StandbyConsentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.directory=Path(self.temp.name).resolve()/'journal'
        bundles=json.loads(CATALOG.read_text())['bundles']
        snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
            installed_version=bundles[0]['components'][r]['version'],
            store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
        bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.journal=RolloutJournal(self.directory,snapshot,bindings,'arm64');self.addCleanup(self.journal.close)
        self.now=1000;self.approval=MaintenanceApproval('approval',self.journal.fingerprint,'recovery',900,1500,True)
        self.consent=RolloutConsent(self.journal,clock=lambda:self.now)
        self.consent.record(self.approval,actor_id='owner')
        self.body=dict(account='person-a',profile_digest='a'*64,runtime_id='b'*64,
            request_id='standby_fixture',approval_id='approval',plan_fingerprint=self.journal.fingerprint)
        StandbyDispatch(self.journal,self.approval,self.consent,'person-a','a'*64,'b'*64,lambda _:None)
        with self.journal.db:
            self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
                ('standby_fixture','person-a','b'*64,canonical(self.body),'claimed'))
        self.reader=self.make()

    def make(self,**kwargs):
        return StandbyConsentReader(self.directory,self.approval,'person-a','a'*64,'b'*64,
            clock=kwargs.pop('clock',lambda:self.now),**kwargs)

    def test_read_only_committed_claim_and_no_application_lock_dependency(self):
        original=self.journal.db.total_changes
        path=self.directory/'rollout.sqlite3';before=(path.read_bytes(),path.stat().st_mtime_ns)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            with self.journal.lock:
                future=pool.submit(self.reader,self.body)
                self.assertIs(future.result(timeout=1),True)
        self.assertEqual(self.journal.db.total_changes,original)
        self.assertEqual((path.read_bytes(),path.stat().st_mtime_ns),before)
        self.assertEqual(self.journal.db.execute('SELECT phase FROM standby_intents').fetchone()[0],'claimed')

    def test_real_dispatch_parent_callback_on_another_thread_does_not_deadlock(self):
        with self.journal.db:self.journal.db.execute('DELETE FROM standby_intents')
        reader=None
        parent=ParentStandbyRequests('person-a','a'*64,'c'*32,'o'*32,lambda body:reader(body))
        identity=json.loads(parent.call('c'*32,json.dumps(dict(operation='identity',nonce='0'*32,
            account='person-a',profile_digest='a'*64)).encode()))
        reader=StandbyConsentReader(self.directory,self.approval,'person-a','a'*64,identity['runtime_id'],clock=lambda:self.now)
        pool=concurrent.futures.ThreadPoolExecutor(max_workers=1)
        def exchange(body):
            future=pool.submit(parent.call,'c'*32,json.dumps(body).encode())
            return json.loads(future.result(timeout=1))
        try:
            sender=StandbyDispatch(self.journal,self.approval,self.consent,'person-a','a'*64,identity['runtime_id'],exchange)
            self.assertEqual(sender.dispatch()['phase'],'requested')
            self.assertTrue(parent.event.is_set())
            self.consent.revoke('approval',actor_id='owner')
            self.assertEqual(sender.reconcile()['phase'],'requested')
        finally:pool.shutdown(wait=True)

    def test_revocation_expiry_and_disabled_approval_do_not_reuse_previous_answer(self):
        self.assertIs(self.reader(self.body),True)
        self.now=1500;self.assertIs(self.reader(self.body),False);self.now=1000
        disabled=StandbyConsentReader(self.directory,replace(self.approval,enabled=False),'person-a','a'*64,'b'*64,clock=lambda:self.now)
        self.assertIs(disabled(self.body),False)
        self.consent.revoke('approval',actor_id='owner');self.assertIs(self.reader(self.body),False)

    def test_uncommitted_intent_is_invisible(self):
        with self.journal.db:self.journal.db.execute('DELETE FROM standby_intents')
        self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
                ('standby_fixture','person-a','b'*64,canonical(self.body),'claimed'))
        try:self.assertIs(self.reader(self.body),False)
        finally:self.journal.db.rollback()

    def test_uncertain_or_already_accepted_intent_and_busy_rollout_are_denied(self):
        for phase in ('unknown','requested','held','failed'):
            with self.journal.db:self.journal.db.execute('UPDATE standby_intents SET phase=?',(phase,))
            self.assertIs(self.reader(self.body),False)
        with self.journal.db:self.journal.db.execute("UPDATE standby_intents SET phase='claimed'")
        for state in ('claimed','waiting','unknown','failed'):
            with self.journal.db:self.journal.db.execute('UPDATE steps SET state=? WHERE role=?',(state,'gateway'))
            self.assertIs(self.reader(self.body),False)

    def test_foreign_and_extended_requests_are_rejected_before_sqlite(self):
        with patch('cloud_standby_consent.sqlite3.connect') as connect:
            for changes in ({'account':'person-b'},{'profile_digest':'f'*64},{'runtime_id':'f'*64},
                            {'approval_id':'other'},{'plan_fingerprint':'f'*64},{'operation':'standby'},{'request_id':None}):
                self.assertIs(self.reader(dict(self.body,**changes)),False)
            connect.assert_not_called()
        self.assertIs(self.reader(dict(self.body,request_id='other')),False)

    def test_missing_or_changed_stored_binding_and_consent_are_denied(self):
        with self.journal.db:self.journal.db.execute("UPDATE binding SET spec='other'")
        self.assertIs(self.reader(self.body),False)
        original=canonical(self.journal.spec)
        with self.journal.db:self.journal.db.execute('UPDATE binding SET spec=?',(original,))
        for column,value in [('actor_id',''),('recorded_at',899),('approval','{}')]:
            before=self.journal.db.execute('SELECT '+column+' FROM maintenance_consents').fetchone()[0]
            with self.journal.db:self.journal.db.execute('UPDATE maintenance_consents SET '+column+'=?',(value,))
            self.assertIs(self.reader(self.body),False)
            with self.journal.db:self.journal.db.execute('UPDATE maintenance_consents SET '+column+'=?',(before,))
        for column,value in [('document','{}'),('request_id','other')]:
            before=self.journal.db.execute('SELECT '+column+' FROM standby_intents').fetchone()[0]
            with self.journal.db:self.journal.db.execute('UPDATE standby_intents SET '+column+'=?',(value,))
            self.assertIs(self.reader(self.body),False)
            with self.journal.db:self.journal.db.execute('UPDATE standby_intents SET '+column+'=?',(before,))
        with self.journal.db:self.journal.db.execute("DELETE FROM steps WHERE role='gateway'")
        self.assertIs(self.reader(self.body),False)

    def test_database_lock_timeout_and_wallclock_or_deadline_changes_fail_closed(self):
        self.journal.db.execute('BEGIN EXCLUSIVE')
        started=time.monotonic()
        try:self.assertIs(self.reader(self.body),False)
        finally:self.journal.db.rollback()
        self.assertLess(time.monotonic()-started,1)
        times=iter([1000,1501]);self.assertIs(self.make(clock=lambda:next(times))(self.body),False)
        ticks=iter([0,1]);self.assertIs(self.make(monotonic=lambda:next(ticks))(self.body),False)

    def test_permissions_links_missing_and_replaced_database_fail_without_repair(self):
        path=self.directory/'rollout.sqlite3';path.chmod(0o644)
        self.assertIs(self.reader(self.body),False);self.assertEqual(path.stat().st_mode&0o777,0o644)
        path.chmod(0o600);link=self.directory/'linked';os.link(path,link)
        self.assertIs(self.reader(self.body),False);link.unlink()
        old=self.directory/'saved';path.rename(old)
        self.assertIs(self.reader(self.body),False);self.assertFalse(path.exists())
        path.symlink_to(old);self.assertIs(self.reader(self.body),False);path.unlink()
        shutil.copyfile(old,path);path.chmod(0o600);self.assertIs(self.reader(self.body),False)
        path.unlink();old.rename(path);self.assertIs(self.reader(self.body),True)

    def test_all_roles_require_their_exact_committed_request(self):
        with self.journal.db:self.journal.db.execute('DELETE FROM standby_intents')
        for index,role in enumerate(COMPONENTS):
            runtime='bcd'[index]*64
            body=dict(self.body,account=role,runtime_id=runtime,request_id='standby_'+role)
            with self.journal.db:self.journal.db.execute('INSERT INTO standby_intents VALUES (?,?,?,?,?)',
                (body['request_id'],role,runtime,canonical(body),'claimed'))
            reader=StandbyConsentReader(self.directory,self.approval,role,'a'*64,runtime,clock=lambda:self.now)
            self.assertIs(reader(body),True)
            other=next(value for value in COMPONENTS if value!=role)
            self.assertIs(reader(dict(body,account=other)),False)

    def test_missing_schema_and_oversized_storage_are_not_repaired(self):
        with self.journal.db:self.journal.db.execute('ALTER TABLE maintenance_consents RENAME TO saved_consents')
        self.assertIs(self.reader(self.body),False)
        self.assertIsNone(self.journal.db.execute("SELECT name FROM sqlite_master WHERE name='maintenance_consents'").fetchone())
        with self.journal.db:self.journal.db.execute('ALTER TABLE saved_consents RENAME TO maintenance_consents')
        path=self.directory/'rollout.sqlite3';size=path.stat().st_size
        with path.open('r+b') as stream:stream.truncate(self.reader.MAX_DATABASE+1)
        try:
            with patch('cloud_standby_consent.sqlite3.connect') as connect:
                self.assertIs(self.reader(self.body),False);connect.assert_not_called()
        finally:
            with path.open('r+b') as stream:stream.truncate(size)
        self.assertIs(self.reader(self.body),True)

    def test_closed_operator_and_replaced_owner_lock_do_not_authorize_orphaned_claim(self):
        path=self.directory/'owner.lock';saved=self.directory/'saved.lock'
        path.rename(saved);path.write_bytes(b'');path.chmod(0o600)
        self.assertIs(self.reader(self.body),False)
        path.unlink();saved.rename(path);self.assertIs(self.reader(self.body),True)
        self.journal.close();self.assertIs(self.reader(self.body),False)

    def test_constructor_rejects_unsafe_paths_without_creating_storage(self):
        for path in (Path(self.temp.name)/'missing',Path('relative')):
            with self.assertRaises(StandbyConsentError):StandbyConsentReader(path,self.approval,'person-a','a'*64,'b'*64)
        alias=Path(self.temp.name)/'alias';alias.symlink_to(self.directory,target_is_directory=True)
        with self.assertRaises(StandbyConsentError):StandbyConsentReader(alias,self.approval,'person-a','a'*64,'b'*64)
        self.assertFalse((Path(self.temp.name)/'missing').exists())
