from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import unittest

import test_cloud_resume_intent as fixtures
from cloud_parent_resume import FIELDS
from cloud_resume_reader import ResumeConsentReader


class ResumeReaderTests(unittest.TestCase):
    setUp=fixtures.ResumeIntentTests.setUp
    open=fixtures.ResumeIntentTests.open
    prepare=fixtures.ResumeIntentTests.prepare

    def configured(self):
        approval,consent,intents=self.prepare();consent.record(approval,actor_id='admin')
        claim=intents.claim(approval)
        request={key:getattr(approval,key) for key in FIELDS-{'request_id'}}
        request['request_id']=claim['request_id']
        path=(Path(self.temp.name)/'journal').resolve()
        reader=ResumeConsentReader(path,approval,clock=lambda:self.now[0])
        return approval,consent,intents,request,path,reader

    def test_independent_reader_does_not_wait_for_dispatch_lock_or_write(self):
        _,_,_,request,path,reader=self.configured()
        before=(path/'rollout.sqlite3').read_bytes()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.journal.lock:
                self.assertTrue(pool.submit(reader,request).result(timeout=2))
        self.assertEqual((path/'rollout.sqlite3').read_bytes(),before)

    def test_foreign_scope_missing_claim_and_terminal_intent_denied(self):
        approval,_,intents,request,_,reader=self.configured()
        for changes in (dict(account='person-b'),dict(runtime_id='f'*64),dict(maintenance_id='other'),
                        dict(evidence_digest='e'*64),dict(request_id='missing'),dict(extra=True)):
            self.assertFalse(reader(dict(request,**changes)))
        intents.record_outcome(approval,request['request_id'],'reserved')
        self.assertFalse(reader(request))

    def test_revocation_expiry_and_closed_owner_deny(self):
        approval,consent,_,request,_,reader=self.configured()
        self.now[0]=1500;self.assertFalse(reader(request))
        self.now[0]=1100;consent.revoke(approval.approval_id,actor_id='admin')
        self.assertFalse(reader(request))
        self.journal.close();self.assertFalse(reader(request))

    def test_changed_file_privacy_denies_without_repair(self):
        _,_,_,request,path,reader=self.configured()
        database=path/'rollout.sqlite3';database.chmod(0o644)
        self.assertFalse(reader(request));self.assertEqual(database.stat().st_mode&0o777,0o644)
        database.chmod(0o600)

    def test_orphan_claim_denies_even_with_unexpired_consent(self):
        _,_,_,request,_,reader=self.configured()
        self.assertTrue(reader(request));self.journal.close()
        self.assertFalse(reader(request))
