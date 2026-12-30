"""Synthetic owner contact review and creation through the shared MCP catalog."""
import unittest

import check_group_creation as creation
from check_group_creation import COMMAND, MEMBERS, TITLE
import chat_permissions
from owner_requests import schema


NUMBERS = ['+' + jid.split('@')[0] for jid in MEMBERS]


class GroupResolution(unittest.TestCase):
    def setUp(self):
        # Retain historical protocol tests with mocked workers only.
        from unittest.mock import patch
        self.enterContext(patch('runtime_config.GROUP_WRITES_ENABLED', True))

    fixture = creation.GroupCreation.fixture
    setup_account = creation.GroupCreation.setup_account
    receipt = creation.GroupCreation.receipt
    switch = creation.GroupCreation.switch
    prepare = creation.GroupCreation.prepare
    read_source = creation.GroupCreation.read_source
    created = creation.GroupCreation.created
    source = creation.GroupCreation.source
    create = creation.GroupCreation.create

    def contacts(self, *labels):
        self.messages.executemany('INSERT INTO chats VALUES(?,?)', zip(MEMBERS, labels))

    def resolve(self, names, **extra):
        data = self.create(operation='resolve_group', contact_names=names, **extra)
        self.send.assert_not_called()
        return data

    def ready(self, names, expected, **extra):
        data = self.resolve(names, **extra)
        self.assertEqual(data.get('state'), 'ready', data)
        self.assertEqual(data['participants'], expected)
        self.assertTrue(data['draft_id'])
        return dict(draft_id=data['draft_id'], participants=data['participants'])

    def test_batch_review_and_exactly_one_dispatch(self):
        self.prepare()
        props = schema()['inputSchema']['properties']
        self.assertIn('resolve_group', props['operation']['enum'])
        self.assertIn('contact_hints', props)
        self.assertIn('draft_id', props)
        self.contacts('דני גפן', 'רוני צבר')
        self.source(COMMAND+' עם רוני ודני')
        reviewed = self.ready(['רוני','דני'], NUMBERS[::-1])
        journal = self.db.execute('SELECT * FROM group_reviews').fetchall()
        self.assertEqual(len(journal), 1)
        for private in ('דני', 'רוני', *(phone[1:] for phone in NUMBERS)):
            self.assertNotIn(private, str(journal))
        self.assertIn('error_code', self.create(**(reviewed | dict(participants=NUMBERS))))
        self.assertIn('error_code', self.create(**reviewed, name='Changed'))
        self.send.assert_not_called()
        result = self.create(**reviewed)
        self.assertEqual(result.get('state'), 'created', result)
        self.assertEqual(result['added_count'], 2)
        for phone in NUMBERS:
            self.assertNotIn(phone[1:], str(result))
        self.api.recover()
        self.create(**reviewed)
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS[::-1])))

    def test_current_private_chat_wins_for_short_hebrew_mention(self):
        self.prepare(origin=MEMBERS[0])
        self.contacts('אפרתי יקרה', 'אפרת')
        self.source('רובי תיצור לי קבוצה עם אפרת ותן לה שם: '+TITLE)
        self.ready(['אפרת'], NUMBERS[:1])

    def test_ask_only_for_ambiguous_member_and_accept_reviewed_choice(self):
        self.prepare()
        self.contacts('Ann Green', 'Ann West')
        self.messages.execute('INSERT INTO chats VALUES(?,?)',('15550000001@s.whatsapp.net','Max Dean'))
        self.source('Ruby create a group named Culture with Max and Ann')
        names = ['Max','Ann']
        data = self.resolve(names, name='Culture')
        self.assertEqual(data.get('state'), 'needs_clarification', data)
        self.assertEqual(len(data['unresolved']), 1)
        item, = data['unresolved']
        self.assertEqual(item['index'], 2)
        self.assertCountEqual(item['options'], ['Ann Green','Ann West'])
        for private in ('Max Dean','15550000001','@s.whatsapp.net',*(phone[1:] for phone in NUMBERS)):
            self.assertNotIn(private, str(data))
        self.assertNotIn('participants', data)
        self.assertIn('error_code', self.create(name='Culture', draft_id=data['draft_id'],
                                                participants=['+15550000001']))
        self.assertIn('error_code', self.resolve(['Max','Ann West'], name='Culture',
                                                 draft_id=data['draft_id']))
        reviewed = self.ready(names, ['+15550000001',NUMBERS[1]], name='Culture',
                              draft_id=data['draft_id'], contact_hints=['','Ann West'])
        self.created('Culture', ['15550000001@s.whatsapp.net',MEMBERS[1]])
        self.assertEqual(self.create(name='Culture',**reviewed)['added_count'], 2)
        self.send.assert_called_once()

    def test_ambiguity_reports_all_indices_and_hides_numbers_in_labels(self):
        self.prepare()
        self.contacts('Ann 052-000-0001', 'Ann +972520000002')
        self.source('Ruby create a group named Culture with Ann and Alex')
        data = self.resolve(['Ann','Alex'], name='Culture')
        self.assertEqual(data.get('state'), 'needs_clarification', data)
        self.assertEqual([item['index'] for item in data['unresolved']], [1,2])
        for item in data['unresolved']:
            self.assertFalse(item.get('options'))
        for private in ('052-000-0001', '972520000002', '@s.whatsapp.net'):
            self.assertNotIn(private, str(data))

    def test_known_relationship_must_match_saved_identity(self):
        self.prepare(paired=False, bot='dot')
        self.contacts('יעל גפן', 'יעל צבר')
        self.source(COMMAND+' עם אשתי')
        self.ready(['אשתי'], NUMBERS[:1], contact_hints=['יעל גפן'])

    def test_mixed_numbers_first_and_no_duplicate_contacts(self):
        self.prepare()
        self.contacts('דני גפן', 'רות צבר')
        self.source(COMMAND+' עם דני ורות\n0520000002\n+972520000002')
        reviewed = self.ready(['דני','רות'], NUMBERS[::-1], contact_hints=[NUMBERS[0],''])
        self.assertEqual(self.create(**reviewed)['excluded_count'], 2)
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS[::-1])))

    def test_unverified_number_hint_cannot_add_a_stranger(self):
        self.prepare()
        self.contacts('יעל גפן')
        self.source(COMMAND+' עם אשתי')
        for hint in ('+15550000099', '123', 'not a contact'):
            with self.subTest(hint=hint):
                data = self.resolve(['אשתי'], contact_hints=[hint])
                self.assertNotEqual(data.get('state'), 'ready', data)
                self.assertNotIn('participants', data)
                self.assertNotIn('15550000099', str(data))

    def test_hint_must_not_override_literal_contact(self):
        self.prepare()
        self.contacts('דני גפן', 'רות צבר')
        self.source(COMMAND+' עם דני')
        for hint in ('רות צבר', NUMBERS[1]):
            with self.subTest(hint=hint):
                data = self.resolve(['דני'], contact_hints=[hint])
                self.assertEqual(data.get('state'), 'needs_clarification', data)
                self.assertNotIn('participants', data)

    def test_hints_cannot_replace_source_mentions_or_shift_between_people(self):
        self.prepare()
        self.contacts('דני גפן', 'רות צבר')
        self.source(COMMAND+' עם דני ורות')
        for names, hints in [(['דני','רות'],['דני גפן']), (['רון'],['רות צבר'])]:
            with self.subTest(names=names):
                data = self.resolve(names,contact_hints=hints)
                self.assertIn('error_code', data)
                self.assertNotIn('participants', data)

    def test_scope_checked_before_disclosing_contacts(self):
        self.prepare(enabled=False)
        self.contacts('דני גפן')
        self.source(COMMAND+' עם דני')
        self.assertEqual(self.resolve(['דני'])['error_code'], 'OWNER_REQUEST_DISABLED')
        self.switch('cross_chat')
        for fields in (dict(epoch=self.base['epoch']+1), dict(generation_stamp='a'*64),
                       dict(account_ref='person-b'), dict(executor_token='x'*48)):
            self.assertIn('error_code', self.resolve(['דני'], **fields))
        chat_permissions.set_account_role(self.accounts, self.ref, 'gen', 'read')
        self.assertEqual(self.resolve(['דני'])['error_code'], 'GROUP_WRITE_REQUIRED')
        self.archive.assert_not_called()

    def test_revocation_between_review_and_create(self):
        self.prepare()
        self.contacts('דני גפן')
        self.source(COMMAND+' עם דני')
        reviewed = self.ready(['דני'], NUMBERS[:1])
        with self.db:
            self.db.execute("""INSERT INTO revoked_legacy_scopes
                VALUES (?, 'gen', 'send_message', 'recipient', ?)""", (self.ref, MEMBERS[0]))
        self.assertIn('error_code', self.create(**reviewed))
        self.send.assert_not_called()

    def test_switching_cross_chat_off_invalidates_review_after_reenable(self):
        self.prepare()
        self.contacts('דני גפן')
        self.source(COMMAND+' עם דני')
        reviewed = self.ready(['דני'], NUMBERS[:1])
        self.switch('cross_chat', False)
        self.assertFalse(self.db.execute('SELECT 1 FROM group_reviews').fetchone())
        self.switch('cross_chat')
        self.assertIn('error_code', self.create(**reviewed))
        self.send.assert_not_called()

    def test_missing_or_changed_draft_never_dispatches(self):
        self.prepare()
        self.contacts('דני גפן')
        self.source(COMMAND+' עם דני')
        reviewed = self.ready(['דני'], NUMBERS[:1])
        stale = '0'*len(reviewed['draft_id'])
        self.assertIn('error_code', self.create(draft_id=stale, participants=NUMBERS[:1]))
        self.assertIn('error_code', self.resolve(['דני'], draft_id=stale, contact_hints=['דני גפן']))
        self.messages.execute('UPDATE chats SET jid=?', (MEMBERS[1],))
        self.assertIn('error_code', self.create(**reviewed))
        self.send.assert_not_called()


    def followup(self, body, *, expect_draft=True):
        from datetime import datetime, timezone
        from unittest.mock import Mock
        from worker_signals import InvocationSourceSocket
        from group_creation import pending_review
        library = self.library
        key = 'owner-phone-'+self.ref
        chat = self.base['chat_jid']
        with self.db:
            self.db.execute("UPDATE invocation_delivery SET state='confirmed',receipt='fixture'")
        library.finish_invocation_action(key,self.ref,'gen',chat,'mid',self.base['executor_token'],
                                         self.base['epoch'],dict(receipt='fixture'),0,{},release=True)
        draft = pending_review(self.db,'gen',chat)
        self.assertEqual(bool(draft), expect_draft)
        sock = Mock()
        recv = InvocationSourceSocket(sock,self.accounts,self.ref,'gen',queue_routes={chat:key})
        now = datetime.now(timezone.utc)
        stamp = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        sock.recv.return_value = f'SOURCE1 new {stamp} later {chat}'.encode()
        recv.recv(256)
        event, = self.db.execute("SELECT ref FROM invocation_event_refs WHERE message_id='later'").fetchone()
        token = 'w'*48
        result = library.reserve_verified_invocation(key,self.ref,'gen',chat,'later',token,0,
                                                       source_event=('new',stamp),event_ref=event)
        self.base.update(message_id='later',executor_token=token,epoch=result['lease']['epoch'])
        with self.db:
            self.db.execute("UPDATE invocation_delivery SET state='preparing' WHERE action=?",(result['action_key'],))
        self.messages.execute("INSERT INTO messages(chat_jid,message_id,timestamp,text) VALUES(?,'later',?,?)",
                              (chat,int(now.timestamp()),body))
        return draft

    def test_fresh_owner_clarification_resumes_original_once(self):
        self.prepare()
        self.contacts('Ann Green','Ann West')
        self.source(COMMAND+' with Ann')
        review = self.resolve(['Ann'])
        draft = self.followup('Ruby Ann West')
        self.assertEqual(draft,review['draft_id'])
        page = self.create(operation='group_source',draft_id=draft,offset=0)
        self.assertEqual(page.get('source_text'),COMMAND+' with Ann',page)
        ready = self.ready(['Ann'],NUMBERS[1:],draft_id=draft,contact_hints=['Ann West'])
        self.assertEqual(self.create(**ready)['state'],'created')
        self.send.assert_called_once()

    def test_missing_contact_can_be_clarified_with_new_owner_number(self):
        self.prepare()
        self.source(COMMAND+' עם נעמה')
        self.assertEqual(self.resolve(['נעמה'])['state'],'needs_clarification')
        draft = self.followup('רובי נעמה 0520000002')
        ready = self.ready(['נעמה'],NUMBERS[1:],draft_id=draft,contact_hints=NUMBERS[1:])
        self.assertEqual(self.create(**ready)['state'],'created')
        self.send.assert_called_once()

    def test_expired_review_is_terminal(self):
        self.prepare()
        self.contacts('Avi')
        self.source(COMMAND+' with Avi')
        ready = self.ready(['Avi'],NUMBERS[:1])
        with self.db:
            self.db.execute('UPDATE group_reviews SET expires=0')
        self.assertEqual(self.create(**ready)['error_code'],'GROUP_REVIEW_STALE')
        self.send.assert_not_called()


if __name__ == '__main__':
    unittest.main()
