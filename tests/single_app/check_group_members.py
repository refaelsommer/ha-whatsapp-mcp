"""Existing-group additions via the owner catalog, real reservations, and a fake worker."""
import hmac
import json
import unittest
from functools import partial
from types import SimpleNamespace

import check_group_resolution as review
from check_group_creation import GROUP, TITLE, MEMBERS, SELF, NUMBERS as SOURCE_NUMBERS, quote_source
from check_group_resolution import NUMBERS
import chat_permissions
from check_api_errors import post
from cloud_catalog import CloudCatalog
from grok_runtime import GrokRuntime
from codex_sends import WorkerTextClient
from named_archive import query
from owner_requests import schema


COMMAND = 'רובי תוסיף לקבוצה ' + TITLE + ' את '
ADD = 'add_group_members'


class GroupMembers(unittest.TestCase):
    def setUp(self):
        # Retain historical protocol tests with mocked workers only.
        from unittest.mock import patch
        self.enterContext(patch('runtime_config.GROUP_WRITES_ENABLED', True))

    fixture = review.GroupResolution.fixture
    setup_account = review.GroupResolution.setup_account
    receipt = review.GroupResolution.receipt
    switch = review.GroupResolution.switch
    created = review.GroupResolution.created
    source = review.GroupResolution.source
    create = review.GroupResolution.create
    contacts = review.GroupResolution.contacts
    followup = review.GroupResolution.followup

    def prepare(self, **options):
        review.GroupResolution.prepare(self, **options)
        self.catalog.call_tool = partial(CloudCatalog.call_tool, self.catalog)
        dot = options.get('bot') == 'dot'
        endpoint = self.catalog if dot else GrokRuntime(self.catalog)
        self.server = SimpleNamespace(server_port=0, dot=dot, catalog=endpoint, extra_principal=None,
                                      principals={b'Bearer synthetic': endpoint})
        self.messages.executemany('INSERT INTO chats VALUES(?,?)', [(GROUP, TITLE), (self.other, 'Other')])
        self.alias = self.call('resolve', name=TITLE, chat_type='group')['alias']
        self.other_alias = self.call('resolve', name='Other', chat_type='group')['alias']
        self.archive.reset_mock()
        self.source(COMMAND + SOURCE_NUMBERS)
        self.worker_result()

    def read_source(self, storage, ref, args, **kwargs):
        self.assertEqual((storage, ref), (self.api.workers.storage, self.ref))
        return query(self.messages, args)

    def worker_result(self, state='processed', statuses=('added', 'added'), jid=GROUP):
        members = [dict(jid=member, status=status) for member, status in zip(MEMBERS, statuses)]
        self.send.return_value = dict(isError=False, structuredContent=dict(jid=jid, state=state, members=members))

    def call(self, operation=ADD, *, default_alias=True, **fields):
        if default_alias and operation != 'resolve' and not {'group_name', 'group_jid'} & fields.keys():
            fields.setdefault('alias', self.alias)
        if operation == ADD:
            fields.setdefault('participants', NUMBERS)
        args = dict(self.base, operation=operation) | fields
        status, reply, log = post(self.server, 'tools/call', dict(name='owner_chat_request', arguments=args))
        self.assertEqual(status, 200)
        for phone in NUMBERS:
            self.assertNotIn(phone[1:], log)
        response = reply['result']
        data = response['structuredContent']
        self.assertEqual(json.loads(response['content'][0]['text']), data)
        self.assertEqual(response['isError'], 'error_code' in data)
        if response['isError']:
            self.assertTrue(data.get('reason') and data.get('next_step'), data)
        return data

    def resolve(self, *names, **fields):
        result = self.call('resolve_group', contact_names=list(names), **fields)
        self.send.assert_not_called()
        return result

    def ready(self, *names, **fields):
        data = self.resolve(*names, **fields)
        self.assertEqual(data.get('state'), 'ready', data)
        self.assertEqual(data['group_jid'], GROUP)
        return dict(draft_id=data['draft_id'], participants=data['participants'])

    def dispatch_once(self, members):
        self.send.assert_called_once_with('tools/call', dict(name=ADD,
            arguments=dict(chat_jid=GROUP, participants=members)))

    def test_numbers_only_signed_route_and_one_dispatch_after_restart(self):
        self.prepare()
        self.assertIn(ADD, schema()['inputSchema']['properties']['operation']['enum'])
        self.source(COMMAND + SOURCE_NUMBERS + '\n0520000001')
        result = self.call()
        self.assertEqual(result.get('state'), 'processed', result)
        self.assertEqual(result['added_count'], 2)
        self.assertEqual(result['excluded_count'], 1)
        self.api.recover()
        self.assertEqual(self.call(), result)
        self.dispatch_once(MEMBERS)
        saved = self.db.execute('SELECT * FROM owner_request_jobs').fetchall()
        self.assertEqual(len(saved), 1)
        for phone in NUMBERS:
            self.assertNotIn(phone[1:], str((result, saved)))

    def test_maximum_batch_and_no_silent_truncation(self):
        self.prepare()
        phones = [f'+1555000{i:04d}' for i in range(1023)]
        roster = [phone[1:] + '@s.whatsapp.net' for phone in phones]
        self.source(COMMAND + '\n'.join(phones))
        self.assertEqual(self.call(participants=phones + ['+15550009999'])['error_code'], 'INVALID_ARGUMENT')
        self.send.assert_not_called()
        self.send.return_value['structuredContent']['members'] = [dict(jid=jid, status='added') for jid in roster]
        self.assertEqual(self.call(participants=phones)['added_count'], 1023)
        self.dispatch_once(roster)

    def test_worker_authorization_binds_group_and_full_ordered_roster(self):
        client = WorkerTextClient('person-a', 'fixture')
        command = dict(name=ADD, arguments=dict(chat_jid=GROUP, participants=MEMBERS))
        self.assertFalse(client._call_headers(command))
        key = bytes(range(32))
        client.standing_text_key = key.hex()
        stamp, nonce, mac = client._call_headers(command)['X-HA-Standing-Action'].split('.')
        fields = [ADD, 'person-a', stamp, nonce, GROUP, *MEMBERS]
        self.assertEqual(mac, hmac.digest(key, '\0'.join(fields).encode(), 'sha256').hex())

    def test_mixed_hebrew_names_and_numbers_use_one_exact_review(self):
        self.prepare()
        self.contacts('דני גפן', 'רות צבר')
        self.source(COMMAND + 'דני ורות\n0520000002')
        reviewed = self.ready('דני', 'רות', contact_hints=['דני גפן', ''])
        self.assertEqual(reviewed['participants'], NUMBERS[::-1])
        self.assertIn('error_code', self.call(participants=NUMBERS[1:]))
        self.assertIn('error_code', self.call(**(reviewed | dict(participants=NUMBERS))))
        self.assertIn('error_code', self.call(alias=self.other_alias, **reviewed))
        self.assertIn('error_code', self.create(**reviewed))
        self.send.assert_not_called()
        self.worker_result(statuses=['existing', 'added'])
        result = self.call(**reviewed)
        self.assertEqual(result.get('state'), 'processed', result)
        self.assertEqual((result['added_count'], result['existing_count']), (1, 1))
        self.assertEqual(result['existing_positions'], [2])
        self.dispatch_once(MEMBERS[::-1])

    def test_ambiguous_name_requires_fresh_clarification_then_complete_submission(self):
        self.prepare()
        self.contacts('נועם גפן', 'נועם צבר')
        text = COMMAND + 'נועם'
        self.source(text)
        data = self.resolve('נועם')
        self.assertEqual(data.get('state'), 'needs_clarification', data)
        self.assertEqual([row['index'] for row in data['unresolved']], [1])
        self.assertNotIn('participants', data)
        self.assertIn('error_code', self.call(draft_id=data['draft_id'], participants=NUMBERS[:1]))
        draft = self.followup('רובי התכוונתי לנועם צבר')
        self.assertEqual(draft, data['draft_id'])
        page = self.call('group_source', draft_id=draft, offset=0,default_alias=False)
        self.assertEqual(page.get('group_jid'),GROUP,page)
        self.assertEqual(page.get('source_text'), text, page)
        reviewed = self.ready('נועם', contact_hints=['נועם צבר'], draft_id=draft)
        self.assertEqual(reviewed['participants'], NUMBERS[1:])
        self.assertEqual(self.call(**reviewed)['added_count'], 1)
        self.dispatch_once(MEMBERS[1:])

    def test_current_group_without_title(self):
        self.prepare(origin=GROUP, paired=False, bot='dot')
        self.source('Ruby add Ann to this group')
        self.contacts('Ann Lee')
        reviewed = self.ready('Ann', group_jid=self.base['chat_jid'])
        self.assertEqual(self.call(group_jid=GROUP, **reviewed)['added_count'], 1)
        self.dispatch_once(MEMBERS[:1])

    def after_create(self, text):
        self.prepare()
        # The new group may not have reached the contacts archive yet.
        self.messages.execute('DELETE FROM chats WHERE jid=?', (GROUP,))
        self.forget_alias()
        self.source(review.COMMAND + '\n0520000001')
        self.created(TITLE, MEMBERS[:1])
        created = self.create(participants=NUMBERS[:1])
        self.assertEqual(created.get('state'), 'created', created)
        self.assertEqual(created['alias'], self.alias)
        self.send.reset_mock()
        self.worker_result()
        self.followup(text, expect_draft=False)

    def test_prior_creation_same_origin_resolves_implicit_group(self):
        self.after_create('רובי תוסיף לקבוצה גם את דני')
        self.contacts('גל', 'דני לוי')
        self.assertIn('error_code', self.resolve('דני', alias=self.other_alias))
        reviewed = self.ready('דני')
        self.assertEqual(self.call(group_jid=GROUP, **reviewed)['added_count'], 1)
        self.dispatch_once(MEMBERS[1:])

    def test_implicit_does_not_swallow_named_group(self):
        self.after_create('Ruby add +972520000002 to the group: Another Group')
        self.assertIn('error_code', self.call(participants=NUMBERS[1:]))
        self.send.assert_not_called()

    def test_multiple_recent_groups_need_explicit_target(self):
        self.after_create('רובי תוסיף לקבוצה גם את דני')
        with self.db:
            self.db.execute("""INSERT INTO owner_request_jobs SELECT 'other', generation,origin,parent,?,
                                alias,due,body,quote,state,receipt,created FROM owner_request_jobs WHERE state='created'""",
                            (self.other,))
        self.assertIn('error_code',self.resolve('דני'))
        self.send.assert_not_called()

    def test_old_creation_is_not_an_implicit_target(self):
        self.after_create('Ruby add +972520000002 to the group too')
        with self.db:
            self.db.execute('UPDATE owner_request_jobs SET created=unixepoch()-86401')
        self.assertIn('error_code', self.call(participants=NUMBERS[1:]))
        self.send.assert_not_called()

    def test_duplicate_or_changed_title_stops_before_add(self):
        self.prepare()
        self.messages.execute('UPDATE chats SET name=? WHERE jid=?', (TITLE, self.other))
        self.assertIn('error_code', self.call(group_name=TITLE))
        self.assertIn('error_code', self.call(group_jid=GROUP))
        self.assertIn('error_code', self.call())
        self.messages.execute('UPDATE chats SET name=? WHERE jid=?', ('Changed', GROUP))
        self.assertIn('error_code', self.call())
        self.send.assert_not_called()

    def test_wrong_group_and_unverified_context_never_dispatch(self):
        self.prepare()
        self.assertIn('error_code', self.call(alias=self.other_alias))
        self.contacts('דני לוי')
        private = self.call('resolve', name='דני לוי', chat_type='contact')['alias']
        self.assertIn('error_code', self.call(alias=private))
        self.source('רובי תוסיף לקבוצה גם את דני')
        self.assertIn('error_code', self.resolve('דני'))
        self.source(review.COMMAND + '\n' + SOURCE_NUMBERS)
        self.assertIn('error_code', self.call())
        self.send.assert_not_called()

    def forget_alias(self):
        with self.db:
            self.db.execute('DELETE FROM named_read_labels WHERE alias=?', (self.alias,))
            self.db.execute('DELETE FROM named_aliases WHERE alias=?', (self.alias,))

    def test_group_name_batch_returns_exact_group_jid_for_final_submission(self):
        self.prepare()
        self.forget_alias()
        self.contacts('דני גפן')
        text = COMMAND + 'דני'
        self.source(text)
        page = self.call('group_source', group_name=TITLE, offset=0)
        self.assertEqual(page.get('source_text'), text, page)
        reviewed = self.ready('דני', group_name=TITLE)
        self.assertEqual(reviewed['participants'], NUMBERS[:1])
        self.assertIn('error_code', self.call(group_jid=self.other, **reviewed))
        self.send.assert_not_called()
        result = self.call(group_jid=GROUP, **reviewed)
        self.assertEqual(result.get('state'), 'processed', result)
        self.dispatch_once(MEMBERS[:1])

    def test_group_name_accepts_direct_numbers_without_pre_resolving_alias(self):
        self.prepare()
        self.forget_alias()
        result = self.call(group_name=TITLE)
        self.assertEqual(result.get('state'), 'processed', result)
        self.assertEqual(self.call(group_jid=GROUP), result)
        self.dispatch_once(MEMBERS)

    def test_group_id_in_message_never_becomes_a_phone_number(self):
        self.prepare()
        self.forget_alias()
        self.contacts('Ann Green')
        text = f'Ruby add Ann to group {GROUP}'
        self.source(text)
        self.assertIn('error_code', self.resolve('Ann', group_jid=self.other))
        page = self.call('group_source', group_jid=GROUP, offset=0)
        self.assertEqual(page.get('source_text'), text, page)
        reviewed = self.ready('Ann', group_jid=GROUP)
        self.assertEqual(reviewed['participants'], NUMBERS[:1])
        self.assertEqual(self.call(group_jid=GROUP, **reviewed)['added_count'], 1)
        self.dispatch_once(MEMBERS[:1])

    def test_group_jid_requires_exact_matching_title_when_named_in_source(self):
        self.prepare()
        self.forget_alias()
        for bad in (self.other, MEMBERS[0], GROUP + 'extra', GROUP.split('@')[0]):
            self.assertIn('error_code', self.call(group_jid=bad))
        self.send.assert_not_called()
        result = self.call(group_jid=GROUP)
        self.assertEqual(result.get('state'), 'processed', result)
        self.dispatch_once(MEMBERS)

    def test_real_shorter_group_title_cannot_replace_requested_full_title(self):
        self.prepare()
        self.messages.execute('UPDATE chats SET name=? WHERE jid=?', ('Garden Club', GROUP))
        self.messages.execute('UPDATE chats SET name=? WHERE jid=?', ('Garden', self.other))
        self.contacts('Ann Lee')
        self.source('Ruby add Ann to the Garden Club group')
        for target in (dict(group_name='Garden'), dict(group_jid=self.other), dict(alias=self.other_alias)):
            with self.subTest(target=target):
                self.assertIn('error_code', self.resolve('Ann', **target))
        reviewed = self.ready('Ann', group_name='Garden Club')
        self.assertEqual(self.call(group_jid=GROUP, **reviewed)['added_count'], 1)
        self.dispatch_once(MEMBERS[:1])

    def test_conflicting_and_missing_selectors_rejected_before_lookup(self):
        self.prepare()
        for target in (dict(alias=self.alias, group_name=TITLE), dict(alias=self.alias, group_jid=GROUP),
                       dict(group_name=TITLE, group_jid=GROUP)):
            with self.subTest(target=target):
                self.assertEqual(self.call(**target)['error_code'], 'INVALID_ARGUMENT')
                self.assertEqual(self.resolve('Ann', **target)['error_code'], 'INVALID_ARGUMENT')
                self.assertEqual(self.call('group_source', offset=0, **target)['error_code'], 'INVALID_ARGUMENT')
        self.assertEqual(self.call(default_alias=False)['error_code'], 'INVALID_ARGUMENT')
        self.assertEqual(self.call(group_name=GROUP)['error_code'], 'INVALID_ARGUMENT')
        self.assertEqual(self.resolve('Ann', default_alias=False)['error_code'], 'INVALID_ARGUMENT')
        self.assertEqual(self.resolve('Ann', name=TITLE, group_name=TITLE)['error_code'], 'INVALID_ARGUMENT')
        self.archive.assert_not_called()
        self.send.assert_not_called()
        source = self.call('group_source', offset=0, default_alias=False)
        self.assertEqual(source.get('source_text'), COMMAND + SOURCE_NUMBERS, source)

    def test_invalid_input_never_reaches_worker(self):
        self.prepare()
        for fields in [dict(participants=[]), dict(participants=MEMBERS), dict(participants=NUMBERS[:1] * 2),
                       dict(contact_names=['דני']), dict(name=TITLE), dict(action='remove'),
                       dict(participants=['+15550009999']), dict(participants=NUMBERS[:1])]:
            with self.subTest(fields=fields):
                self.assertIn('error_code', self.call(**fields))
        self.send.assert_not_called()

    def test_document_reply_adds_reviewed_batch_once_by_full_hebrew_title(self):
        self.prepare()
        phones = [f'+1555000{i:04d}' for i in range(178)]
        roster = [phone[1:] + '@s.whatsapp.net' for phone in phones]
        command = 'רובי, תוסיף את כל 178 המספרים שיש בקובץ לקבוצה קיימת בשם:\n' + TITLE
        quote_source(self.messages, command, 'document', 'Ruby add to group Other')
        self.assertIn('error_code', self.call(group_name='Other', participants=phones))
        self.send.assert_not_called()
        self.send.return_value['structuredContent']['members'] = [dict(jid=jid, status='added') for jid in roster]
        result = self.call(group_name=TITLE, participants=phones)
        self.assertEqual(result.get('added_count'), 178, result)
        self.api.recover()
        self.assertEqual(self.call(group_name=TITLE, participants=phones), result)
        self.dispatch_once(roster)

    def test_document_179_including_owner_preserves_original_positions(self):
        self.prepare()
        phones = [f'+1555000{i:04d}' for i in range(178)]
        roster = [phone[1:] + '@s.whatsapp.net' for phone in phones]
        phones.insert(88, '+' + SELF.split('@')[0])
        command = 'רובי, תוסיף את כל 179 המספרים שיש בקובץ לקבוצה קיימת בשם:\n' + TITLE
        quote_source(self.messages, command, 'document')
        statuses = {87: 'existing', 88: 'refused', 177: 'unknown'}
        self.send.return_value['structuredContent']['members'] = [
            dict(jid=jid, status=statuses.get(i, 'added')) for i, jid in enumerate(roster)]
        result = self.call(group_name=TITLE, participants=phones)
        self.assertEqual(result.get('state'), 'processed', result)
        self.assertEqual(result['excluded_count'], 1)
        self.assertEqual(result['excluded_positions'], [89])
        self.assertEqual(result['added_count'], 175)
        self.assertEqual(result['added_positions'], list(range(1, 88)) + list(range(91, 179)))
        self.assertEqual(result['existing_positions'], [88])
        self.assertEqual(result['refused_positions'], [90])
        self.assertEqual(result['unknown_positions'], [179])
        self.assertNotIn(SELF.split('@')[0], str(result))
        self.api.recover()
        self.assertEqual(self.call(group_name=TITLE, participants=phones), result)
        self.dispatch_once(roster)

    def test_document_self_only_never_adds(self):
        self.prepare()
        quote_source(self.messages, COMMAND + 'כל המספרים מהקובץ', 'document')
        self.assertIn('error_code', self.call(participants=['+' + SELF.split('@')[0]]))
        self.send.assert_not_called()

    def test_contact_reply_is_roster_data(self):
        self.prepare()
        quote_source(self.messages, COMMAND + 'אנשי הקשר המצורפים', 'contact', SOURCE_NUMBERS)
        result = self.call()
        self.assertEqual(result.get('added_count'), 2, result)
        self.dispatch_once(MEMBERS)

    def test_document_requires_origin_media_access_and_explicit_reference(self):
        self.prepare()
        quote_source(self.messages, COMMAND + 'דני', 'document')
        self.assertIn('error_code', self.call())
        self.messages.execute("UPDATE messages SET text=? WHERE reply_to='roster'", (COMMAND+'כל המספרים בקובץ',))
        with self.db:
            self.db.execute("INSERT INTO revoked_legacy_scopes VALUES (?, 'gen', 'get_media', 'chat_jid', ?)",
                            (self.ref, self.base['chat_jid']))
        self.assertIn('error_code', self.call())
        self.send.assert_not_called()

    def test_quoted_roster_must_remain_visible_in_same_chat(self):
        self.prepare()
        quote_source(self.messages, COMMAND + 'כל המספרים מהקובץ', 'document')
        for change in ("chat_jid='elsewhere@g.us'", 'deleted=1', 'expires_at=1'):
            with self.subTest(change=change):
                self.messages.execute('SAVEPOINT roster')
                self.messages.execute("UPDATE messages SET " + change + " WHERE message_id='roster'")
                self.assertIn('error_code', self.call())
                self.messages.execute('ROLLBACK TO roster')
                self.messages.execute('RELEASE roster')
        self.send.assert_not_called()

    def test_only_new_owner_invocation_can_add(self):
        self.prepare()
        for change in ("reply_to='other'", "media_type='image'", 'forwarded=1', 'deleted=1',
                       'from_me=0', 'expires_at=1', 'edited_at=timestamp+1', 'timestamp=timestamp+1'):
            with self.subTest(change=change):
                self.messages.execute('SAVEPOINT source')
                self.messages.execute('UPDATE messages SET ' + change)
                self.assertIn('error_code', self.call())
                self.messages.execute('ROLLBACK TO source')
                self.messages.execute('RELEASE source')
        self.send.assert_not_called()

    def test_fence_and_access_required_for_lookup_and_add(self):
        self.prepare()
        self.switch('cross_chat', False)
        self.assertEqual(self.call()['error_code'], 'OWNER_REQUEST_DISABLED')
        self.assertEqual(self.resolve('דני')['error_code'], 'OWNER_REQUEST_DISABLED')
        self.switch('cross_chat')
        for fields in [dict(account_ref='person-b'), dict(generation_stamp='a'*64),
                       dict(epoch=self.base['epoch']+1), dict(executor_token='x'*48)]:
            with self.subTest(fields=fields):
                self.assertIn('error_code', self.call(**fields))
                self.assertIn('error_code', self.resolve('דני', **fields))
        chat_permissions.set_account_role(self.accounts, self.ref, 'gen', 'read')
        self.assertIn('error_code', self.call())
        self.assertIn('error_code', self.resolve('דני'))
        self.send.assert_not_called()

    def test_identity_change_and_revocation_after_review(self):
        self.prepare()
        self.contacts('דני לוי')
        self.source(COMMAND + 'דני')
        reviewed = self.ready('דני')
        self.messages.execute('UPDATE chats SET jid=? WHERE jid=?', (MEMBERS[1], MEMBERS[0]))
        self.assertIn('error_code', self.call(**reviewed))
        self.messages.execute('UPDATE chats SET jid=? WHERE jid=?', (MEMBERS[0], MEMBERS[1]))
        for op, field, jid in [('send_message', 'recipient', GROUP), ('send_message', 'recipient', MEMBERS[0]),
                               ('update_group_members', 'chat_jid', GROUP), ('list_messages', 'chat_jid', GROUP)]:
            with self.subTest(op=op, jid=jid):
                with self.db:
                    self.db.execute("INSERT INTO revoked_legacy_scopes VALUES (?, 'gen', ?, ?, ?)",
                                    (self.ref, op, field, jid))
                self.assertIn('error_code', self.call(**reviewed))
                with self.db:
                    self.db.execute('DELETE FROM revoked_legacy_scopes')
        self.send.assert_not_called()

    def test_cancelled_while_reviewing_numbers_stops_dispatch(self):
        self.prepare()

        def cancel_on_read(*args, **kwargs):
            with self.db:
                self.db.execute('INSERT INTO invocation_user_stops(action,deadline) SELECT action,deadline FROM invocation_queue')
            return self.read_source(*args, **kwargs)

        self.archive.side_effect = cancel_on_read
        self.assertIn('error_code', self.call())
        self.archive.assert_called_once()
        self.send.assert_not_called()

    def test_not_admin(self):
        self.check_refusal('not_admin', 'GROUP_ADMIN_REQUIRED')

    def test_unknown_admin(self):
        self.check_refusal('admin_unverified', 'GROUP_ADMIN_UNVERIFIED')

    def test_capacity(self):
        self.check_refusal('capacity_exceeded', 'GROUP_CAPACITY_EXCEEDED')

    def check_refusal(self, state, code):
        self.prepare()
        self.worker_result(state=state, statuses=[])
        result = self.call()
        self.assertEqual(result.get('error_code'), code, result)
        self.assertFalse(result['automatic_retry'])
        self.assertEqual(self.call(), result)
        self.dispatch_once(MEMBERS)

    def test_partial_result_unknown_and_refused_not_replayed(self):
        self.prepare()
        self.worker_result(statuses=['refused'])
        self.send.return_value['structuredContent']['members'][0]['error'] = 'private provider details'
        result = self.call()
        self.assertEqual(result.get('state'), 'processed', result)
        self.assertEqual((result['added_count'], result['refused_positions'], result['unknown_positions']),
                         (0, [1], [2]))
        self.assertNotIn('private provider details', str(result))
        self.assertEqual(self.call(), result)
        self.dispatch_once(MEMBERS)

    def test_timeout_is_terminal(self):
        self.prepare()
        self.send.side_effect = TimeoutError('private details')
        result = self.call()
        self.assertEqual(result.get('error_code'), 'GROUP_ADDITION_UNCERTAIN', result)
        self.assertNotIn('private details', str(result))
        self.assertFalse(result['automatic_retry'])
        self.send.side_effect = None
        self.api.recover()
        self.assertEqual(self.call()['error_code'], 'GROUP_ADDITION_UNCERTAIN')
        self.dispatch_once(MEMBERS)

    def test_receipt_for_wrong_group_is_terminal(self):
        self.prepare()
        self.worker_result(jid=self.other)
        self.assertEqual(self.call()['error_code'], 'GROUP_ADDITION_UNCERTAIN')
        self.api.recover()
        self.assertEqual(self.call()['error_code'], 'GROUP_ADDITION_UNCERTAIN')
        self.dispatch_once(MEMBERS)


if __name__ == '__main__':
    unittest.main()
