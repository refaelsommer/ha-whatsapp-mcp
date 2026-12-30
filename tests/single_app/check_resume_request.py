"""One-shot owner recovery through hosted calls, synthetic source and fake group worker."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Barrier
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import check_group_members as groups
from check_group_creation import COMMAND as CREATE, NUMBERS as TEXT, SELF, quote_source
from check_group_members import COMMAND, GROUP, MEMBERS, NUMBERS, TITLE
from check_api_errors import post
from named_archive import query


class ResumeRequest(unittest.TestCase):
    def setUp(self):
        # Retain historical protocol tests with mocked workers only.
        from unittest.mock import patch
        self.enterContext(patch('runtime_config.GROUP_WRITES_ENABLED', True))

    fixture = groups.GroupMembers.fixture
    setup_account = groups.GroupMembers.setup_account
    receipt = groups.GroupMembers.receipt
    switch = groups.GroupMembers.switch
    created = groups.GroupMembers.created
    source = groups.GroupMembers.source
    create = groups.GroupMembers.create
    prepare = groups.GroupMembers.prepare
    call = groups.GroupMembers.call
    read_source = groups.GroupMembers.read_source
    worker_result = groups.GroupMembers.worker_result
    dispatch_once = groups.GroupMembers.dispatch_once

    def issue(self, *, creation=False, quoted=False, close=True, **options):
        self.prepare(**options)
        if creation:
            self.source(CREATE + '\n' + TEXT)
            self.created(TITLE, MEMBERS)
        if quoted:
            quote_source(self.messages, COMMAND + 'כל המספרים בקובץ', 'document')
        worker = self.api.workers.running[self.ref]
        with patch.object(worker.process, 'poll', return_value=1):
            data = self.create() if creation else self.call()
        self.assertEqual(data.get('error_code'), 'GROUP_WORKER_UNAVAILABLE', data)
        self.issued(data)
        if close:
            self.finish()

    def issued(self, data):
        self.assertTrue(data.get('request_id'), data)
        self.request_id = data['request_id']
        self.assertIs(data.get('dispatched'), False)
        self.assertIs(data.get('automatic_retry'), False)
        self.assertIn('resume_request', data['next_step'])
        stamp, = self.db.execute('SELECT unixepoch(source_time) FROM invocation_sources').fetchone()
        self.assertGreater(data['resume_until'], stamp)
        self.assertLessEqual(data['resume_until'], stamp + 1800)
        self.send.assert_not_called()
        self.assertFalse(self.db.execute('SELECT 1 FROM owner_request_jobs').fetchall())
        stored = self.db.execute('SELECT * FROM request_resumes').fetchall()
        self.assertEqual(len(stored), 1)
        for secret in [self.request_id, self.base['executor_token'], *(number[1:] for number in NUMBERS)]:
            self.assertNotIn(secret, str(stored))

    def finish(self):
        key, = self.db.execute('SELECT responder FROM invocation_queue').fetchone()
        with self.db:
            self.db.execute("UPDATE invocation_delivery SET state='confirmed', receipt='r'")
        result = self.library.finish_invocation_action(
            key, self.ref, 'gen', self.base['chat_jid'], self.base['message_id'],
            self.base['executor_token'], self.base['epoch'], {'receipt': 'r'}, 0, {}, True)
        self.assertTrue(result['lease_released'])
        with self.db:
            self.db.execute('DELETE FROM invocation_queue')

    def resume(self, *, server=None, **changes):
        args = dict(request_id=self.request_id, participants=NUMBERS) | changes
        if changes.get('status_only') and 'participants' not in changes:
            del args['participants']
        status, response, log = post(server or self.server, 'tools/call',
                                     dict(name='resume_request', arguments=args))
        self.assertEqual(status, 200)
        for secret in [self.request_id, *(number[1:] for number in NUMBERS)]:
            self.assertNotIn(secret, log)
        result = response['result']
        data = result['structuredContent']
        self.assertEqual(json.loads(result['content'][0]['text']), data)
        self.assertEqual(result['isError'], 'error_code' in data, data)
        if result['isError']:
            self.assertTrue(data.get('reason') and data.get('next_step'), data)
        return data

    def deny(self, **changes):
        self.assertIn('error_code', self.resume(**changes))
        self.send.assert_not_called()

    def defer(self, **fields):
        data = self.call('defer_request', default_alias=False, **fields)
        self.assertEqual(data.get('state'), 'deferred', data)
        self.issued(data)
        self.finish()

    def legacy(self, failed=True):
        from image_finish import fingerprint
        self.prepare()
        quote_source(self.messages, COMMAND + 'כל המספרים בקובץ', 'document')
        self.finish()
        self.messages.execute("INSERT INTO messages(chat_jid,message_id,timestamp,text,from_me) VALUES(?,'r',1,'failure',1)",(self.base['chat_jid'],))
        with self.db:
            self.db.execute('DELETE FROM request_intake')
            self.db.execute('UPDATE invocation_delivery SET final_hash=?',(fingerprint('failure',failed,None),))
        return self.db.execute('SELECT ref FROM invocation_event_refs').fetchone()[0]

    def test_admin_legacy_document_recovery(self):
        from request_resume import approve_document, resume
        event = self.legacy()
        args = dict(event_ref=event,status_only=True)
        self.assertTrue(resume(self.api,args)['isError'])
        self.assertFalse(approve_document(self.api,self.ref,event,'Other'))
        self.assertTrue(approve_document(self.api,self.ref,event,TITLE))
        self.assertFalse(approve_document(self.api,self.ref,event,TITLE))
        self.send.assert_not_called()
        self.request_id = resume(self.api,args)['structuredContent']['request_id']
        self.assertEqual(self.resume()['added_count'],2)
        self.assertTrue(resume(self.api,args)['isError'])
        self.dispatch_once(MEMBERS)

    def test_admin_never_reopens_success(self):
        from request_resume import approve_document
        event = self.legacy(False)
        self.assertFalse(approve_document(self.api,self.ref,event,TITLE))
        self.send.assert_not_called()

    def test_admin_never_reopens_prior_job(self):
        from request_resume import approve_document
        event = self.legacy()
        with self.db:
            self.db.execute("""INSERT INTO owner_request_jobs SELECT 'j','gen','chat',action,'','',0,NULL,NULL,'uncertain',NULL,0 FROM invocation_delivery""")
        self.assertFalse(approve_document(self.api,self.ref,event,TITLE))
        self.send.assert_not_called()

    def record_start(self):
        self.request_id = self.start_recovery['request_id']
        self.assertNotIn(self.request_id,str(self.db.execute('SELECT * FROM request_intake').fetchall()))
        self.assertFalse(self.resume(status_only=True)['eligible'])

    def test_intake_survives_mcp_validation_failure_and_restart(self):
        self.prepare()
        self.record_start()
        quote_source(self.messages, COMMAND + 'כל המספרים בקובץ', 'document')
        with patch('group_creation.explicit_numbers',side_effect=ValueError):
            data = self.call()
        self.assertEqual(data['error_code'],'INVALID_GROUP_REQUEST')
        self.assertEqual(data['request_id'],self.request_id)
        self.issued(data)
        self.assertFalse(self.resume(status_only=True)['eligible'])
        self.deny()
        self.finish()
        self.api.recover()
        for _ in range(2):
            self.assertTrue(self.resume(status_only=True)['eligible'])
        self.deny(participants=NUMBERS[::-1])
        self.assertEqual(self.resume()['added_count'],2)
        self.assertFalse(self.resume(status_only=True)['eligible'])
        self.dispatch_once(MEMBERS)

    def test_intake_survives_internal_error_before_dispatch(self):
        self.prepare()
        self.record_start()
        with patch('group_creation.explicit_numbers',side_effect=RuntimeError):
            self.assertIn('error_code',self.call())
        self.finish()
        self.assertTrue(self.resume(status_only=True)['eligible'])
        self.assertEqual(self.resume()['added_count'],2)
        self.dispatch_once(MEMBERS)

    def test_intake_never_allows_uncertain_dispatch(self):
        self.prepare()
        self.record_start()
        self.send.side_effect = TimeoutError
        self.assertEqual(self.call()['error_code'],'GROUP_ADDITION_UNCERTAIN')
        self.finish()
        self.assertFalse(self.resume(status_only=True)['eligible'])
        self.assertIn('error_code', self.resume())
        self.dispatch_once(MEMBERS)

    def test_intake_without_operation_has_no_replay_authority(self):
        self.prepare()
        self.record_start()
        self.finish()
        self.assertFalse(self.resume(status_only=True)['eligible'])
        self.deny()
        self.deny(status_only=True,participants=NUMBERS)

    def test_defer_quoted_document_then_resume(self):
        self.prepare()
        quote_source(self.messages, COMMAND + 'כל המספרים בקובץ', 'document')
        self.defer(group_name=TITLE)
        self.assertEqual(self.resume().get('added_count'), 2)
        self.dispatch_once(MEMBERS)

    def test_worker_recovery_binds_original_document_including_self(self):
        self.prepare()
        quote_source(self.messages, COMMAND + 'כל המספרים בקובץ', 'document')
        original = ['+' + SELF.split('@')[0], *NUMBERS]
        worker = self.api.workers.running[self.ref]
        with patch.object(worker.process, 'poll', return_value=1):
            self.issued(self.call(participants=original))
        self.finish()
        self.deny(participants=NUMBERS)
        result = self.resume(participants=original)
        self.assertEqual(result['excluded_positions'], [1])
        self.assertEqual(result['added_positions'], [2, 3])
        self.dispatch_once(MEMBERS)

    def test_defer_creation_then_resume(self):
        self.prepare(paired=False, bot='dot')
        self.source(CREATE + '\n' + TEXT)
        self.created(TITLE, MEMBERS)
        self.defer(name=TITLE)
        self.assertEqual(self.resume().get('state'), 'created')
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS)))

    def test_defer_cannot_substitute_roster(self):
        self.prepare()
        self.defer(alias=self.alias)
        self.deny(participants=[NUMBERS[0], '+15550000001'])

    def test_defer_after_dispatch_never_gets_reference(self):
        self.prepare()
        self.assertEqual(self.call().get('added_count'), 2)
        data = self.call('defer_request', group_jid=GROUP)
        self.assertNotIn('request_id', data)
        self.dispatch_once(MEMBERS)

    def test_failed_resume_does_not_extend_the_window(self):
        self.issue()
        worker = self.api.workers.running[self.ref]
        with patch.object(worker.process, 'poll', return_value=1):
            data = self.resume()
        self.assertIn('error_code', data)
        self.assertNotIn('request_id', data)
        self.deny()

    def test_defer_requires_exact_target_and_explicit_command(self):
        self.prepare()
        for fields in [dict(group_jid=self.other), dict(name=TITLE),
                       dict(group_jid=GROUP, participants=NUMBERS), {}]:
            with self.subTest(fields=list(fields)):
                data = self.call('defer_request', default_alias=False, **fields)
                self.assertIn('error_code', data)
                self.assertNotIn('request_id', data)
        self.source('רובי מה השעה?')
        data = self.call('defer_request', group_jid=GROUP)
        self.assertIn('error_code', data)
        self.assertNotIn('request_id', data)
        self.send.assert_not_called()

    def test_closed_invocation_points_to_resume(self):
        self.issue()
        data = self.call()
        self.assertIn('error_code', data)
        self.assertIn('resume_request', data['next_step'])
        self.send.assert_not_called()

    def test_paired_add_after_restart_once(self):
        self.issue(quoted=True)
        self.api.recover()
        result = self.resume()
        self.assertEqual(result.get('added_count'), 2, result)
        self.resume()
        self.dispatch_once(MEMBERS)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM owner_request_jobs').fetchone()[0], 1)
        self.assertFalse(self.db.execute('SELECT 1 FROM invocation_queue').fetchall())
        self.assertEqual(self.db.execute('SELECT state,receipt FROM invocation_delivery').fetchone(),
                         ('confirmed', 'r'))

    def test_direct_dot_create_once(self):
        self.issue(creation=True, paired=False, bot='dot')
        result = self.resume()
        self.assertEqual(result.get('state'), 'created', result)
        self.resume()
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS)))

    def test_previously_unsupported_owner_target_after_parser_fix(self):
        self.prepare()
        quote_source(self.messages, 'רובי תוסיף את כל המספרים בקובץ לקבוצה מיוחדת בשם: ' + TITLE,
                     'document')
        data = self.call(group_name=TITLE)
        self.assertEqual(data.get('error_code'), 'GROUP_TARGET_REQUIRED', data)
        self.issued(data)
        self.finish()
        # Simulate a deployment that now recognizes this exact owner phrasing.
        with patch('named_archive.addition_body', return_value='תוסיף את כל המספרים בקובץ'):
            result = self.resume()
        self.assertEqual(result.get('added_count'), 2, result)
        self.dispatch_once(MEMBERS)

    def test_unchanged_parser_still_rejects(self):
        self.prepare()
        quote_source(self.messages, 'רובי תוסיף את כל המספרים בקובץ לקבוצה מיוחדת בשם: ' + TITLE,
                     'document')
        data = self.call(group_name=TITLE)
        self.request_id = data['request_id']
        self.finish()
        self.deny()

    def test_quoted_title_alone_cannot_authorize_recovery(self):
        self.prepare()
        quote_source(self.messages, 'רובי תוסיף את כל המספרים בקובץ לקבוצה אחרת',
                     'document', COMMAND + TEXT)
        data = self.call(group_name=TITLE)
        self.assertIn('error_code', data)
        self.assertNotIn('request_id', data)
        self.send.assert_not_called()

    def test_missing_receipt(self):
        self.issue()
        with self.db:
            self.db.execute('UPDATE invocation_delivery SET receipt=NULL')
        self.deny()

    def test_generation_changed(self):
        self.issue()
        self.catalog.local_generations[self.ref] = 'new-generation'
        self.deny()

    def test_unfinished_parent(self):
        self.issue(close=False)
        self.deny()

    def test_cancelled_by_owner(self):
        self.issue()
        with self.db:
            self.db.execute('INSERT INTO invocation_user_stops(action,deadline) VALUES(?,unixepoch()+300)',
                            (self.action,))
        self.deny()

    def test_cancelled_parent_never_resumes(self):
        self.issue()
        with self.db:
            self.db.execute("UPDATE invocation_delivery SET state='cancelled', receipt=NULL")
        self.deny()

    def test_expiry(self):
        self.issue()
        with self.db:
            self.db.execute('UPDATE request_resumes SET expires=unixepoch()-1')
        self.deny()

    def test_wrong_responder_even_if_now_assigned(self):
        self.issue()
        with self.db:
            self.db.execute("UPDATE responder SET mode='dot'")
        other = SimpleNamespace(**(vars(self.server) | dict(dot=True, catalog=self.catalog,
            principals={b'Bearer synthetic':self.catalog})))
        self.deny(server=other)

    def test_assignment_changed_and_back(self):
        self.issue()
        with self.db:
            self.db.execute("UPDATE assignment_wakes SET revision=revision+2")
        self.deny()

    def test_no_changes_to_request(self):
        self.issue(quoted=True)
        for changes in [dict(request_id='0'*64), dict(participants=NUMBERS[::-1]),
                        dict(participants=NUMBERS[:1]), dict(participants=['+15550000001', NUMBERS[1]]),
                        dict(group_jid=self.other), dict(account_ref='person-b'), dict(operation='create_group'),
                        dict(executor_token=self.base['executor_token']), dict(text='other command')]:
            with self.subTest(fields=list(changes)):
                self.deny(**changes)

    def test_fresh_resubmission_owns_the_action(self):
        self.issue(close=False)
        groups.GroupMembers.followup(self, COMMAND + TEXT, expect_draft=False)
        self.deny()
        result = self.call()
        self.assertEqual(result.get('added_count'), 2, result)
        self.dispatch_once(MEMBERS)

    def test_newer_invocation_supersedes_original(self):
        self.issue()
        with self.db:
            self.db.execute("""INSERT INTO invocation_sources
                SELECT account,generation,chat,'other','new',strftime('%Y-%m-%dT%H:%M:%SZ','now'),unixepoch()
                FROM invocation_sources""")
        self.deny()

    def test_media_access_revoked(self):
        self.issue(quoted=True)
        with self.db:
            self.db.execute("INSERT INTO revoked_legacy_scopes VALUES (?, 'gen', 'get_media', 'chat_jid', ?)",
                            (self.ref, self.base['chat_jid']))
        self.deny()

    def test_participant_revoked(self):
        self.issue()
        with self.db:
            self.db.execute("INSERT INTO revoked_legacy_scopes VALUES (?, 'gen', 'send_message', 'recipient', ?)",
                            (self.ref, MEMBERS[0]))
        self.deny()

    def test_target_revoked(self):
        self.issue()
        with self.db:
            self.db.execute("INSERT INTO revoked_legacy_scopes VALUES (?, 'gen', 'update_group_members', 'chat_jid', ?)",
                            (self.ref, GROUP))
        self.deny()

    def test_cross_chat_disabled(self):
        self.issue()
        self.switch('cross_chat', False)
        self.deny()

    def test_edited_quote(self):
        self.issue(quoted=True)
        self.messages.execute("UPDATE messages SET edited_at=timestamp+1 WHERE message_id='roster'")
        self.deny()

    def test_missing_quote(self):
        self.issue(quoted=True)
        self.messages.execute("DELETE FROM messages WHERE message_id='roster'")
        self.deny()

    def test_edited_owner_command(self):
        self.issue()
        self.messages.execute('UPDATE messages SET edited_at=timestamp+1')
        self.deny()

    def test_ambiguous_target_gets_no_reference(self):
        self.prepare()
        self.messages.execute("UPDATE chats SET name=? WHERE jid=?", (TITLE, self.other))
        data = self.call(group_name=TITLE)
        self.assertIn('error_code', data)
        self.assertNotIn('request_id', data)
        self.send.assert_not_called()

    def test_uncertain_dispatch_gets_no_reference(self):
        self.prepare()
        self.send.side_effect = TimeoutError
        data = self.call()
        self.assertIn('error_code', data)
        self.assertNotIn('request_id', data)
        self.assertFalse(self.db.execute('SELECT 1 FROM request_resumes').fetchall())
        self.dispatch_once(MEMBERS)

    def test_uncertain_resume_cannot_dispatch_again(self):
        self.issue()
        self.send.side_effect = TimeoutError
        data = self.resume()
        self.assertIn('error_code', data)
        self.assertNotIn('request_id', data)
        self.api.recover()
        self.resume()
        self.dispatch_once(MEMBERS)

    def test_original_dispatch_before_closure_prevents_resume(self):
        self.issue(close=False)
        # Simulate the original invocation finishing the same step in a race.
        result = self.call()
        self.finish()
        self.resume()
        self.assertLessEqual(self.send.call_count, 1, result)

    def test_concurrent_redemption(self):
        self.issue()
        # Each thread gets the same immutable source fixture and independent SQLite handle.
        source = '\n'.join(self.messages.iterdump())

        def read(storage, ref, args):
            with closing(sqlite3.connect(':memory:')) as db:
                db.executescript(source)
                return query(db, args)

        self.archive.side_effect = read
        ready = Barrier(2)

        def redeem():
            ready.wait(timeout=5)
            return self.server.catalog.call_tool('resume_request',
                dict(request_id=self.request_id, participants=NUMBERS))['structuredContent']

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(redeem) for _ in range(2)]
            results = [f.result(timeout=10) for f in futures]
        self.assertTrue(any(r.get('added_count') == 2 for r in results), results)
        self.dispatch_once(MEMBERS)


if __name__ == '__main__':
    unittest.main()
