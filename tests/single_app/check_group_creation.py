"""End-to-end owner request and archive checks with a synthetic worker only."""
from functools import partial
import hmac
import json
import sqlite3
import unittest
from unittest.mock import patch

import check_owner_requests as owner
import chat_permissions
from cloud_catalog import CloudCatalog
from codex_sends import WorkerTextClient
from named_archive import query
from owner_requests import schema


TITLE = 'וועדת תרבות'
COMMAND = 'רובי תיצור לי קבוצה חדשה בשם: ' + TITLE
NUMBERS = '0520000001\n+972520000002'
MEMBERS = ['972520000001@s.whatsapp.net', '972520000002@s.whatsapp.net']
GROUP = '120363000000000001@g.us'
SELF = '972520000003@s.whatsapp.net'


def quote_source(db, command, media_type, text=''):
    """One incoming roster followed by a fresh owner reply in the same chat."""
    db.execute("UPDATE messages SET text=?,reply_to='roster'", (command,))
    db.execute("""INSERT INTO messages(chat_jid,message_id,timestamp,text,seq,from_me,media_type)
                  SELECT chat_jid,'roster',timestamp-10,?,0,0,? FROM messages""", (text, media_type))


class GroupCreation(unittest.TestCase):
    def setUp(self):
        # Retain historical protocol tests with mocked workers only.
        from unittest.mock import patch
        self.enterContext(patch('runtime_config.GROUP_WRITES_ENABLED', True))

    fixture = owner.Requests.fixture
    setup_account = owner.Requests.setup_account
    receipt = owner.Requests.receipt
    switch = owner.Requests.switch

    def prepare(self, *, paired=True, bot='grok', enabled=True, origin=None):
        if origin:
            self.fixture = partial(self.fixture, origin=origin)
        self.setup_account(paired, bot)
        self.api.profiles[self.ref]['signal'] = dict(invocation_names='רובי,Ruby')
        identity = patch('archive_client.paired_identity', return_value=SELF)
        self.identity = identity.start()
        self.addCleanup(identity.stop)
        if enabled:
            self.switch('cross_chat')
        self.messages = sqlite3.connect(':memory:')
        self.addCleanup(self.messages.close)
        self.messages.execute('CREATE TABLE chats(jid PRIMARY KEY, name)')
        self.messages.execute("""CREATE TABLE messages(
            chat_jid, message_id, timestamp, text, seq DEFAULT 1, edited_at DEFAULT 0,
            from_me DEFAULT 1, sender_jid, forwarded DEFAULT 0, deleted DEFAULT 0,
            expires_at DEFAULT 0, media_type, reply_to)""")
        seconds, = self.db.execute('SELECT unixepoch(source_time) FROM invocation_sources').fetchone()
        self.messages.execute('INSERT INTO messages(chat_jid,message_id,timestamp,text) VALUES(?,?,?,?)',
                              (self.base['chat_jid'], self.base['message_id'], seconds, COMMAND+'\n'+NUMBERS))
        self.archive.side_effect = self.read_source
        self.created(TITLE, MEMBERS)

    def read_source(self, storage, ref, args, **kwargs):
        self.assertEqual((storage, ref), (self.api.workers.storage, self.ref))
        self.assertEqual(args['operation'], 'verify_invocation')
        self.assertTrue(args['plain_group'])
        return query(self.messages, args)

    def created(self, title, participants):
        self.send.return_value = dict(isError=False, structuredContent=dict(
            jid=GROUP, name=title, members=[dict(jid=jid, added=True) for jid in participants]))

    def source(self, text):
        self.messages.execute('UPDATE messages SET text=?', (text,))

    def create(self, **changes):
        args = dict(self.base, operation='create_group',name=TITLE) | changes
        if args['operation']=='group_source':
            del args['name']
        elif 'contact_names' not in changes and 'participants' not in changes:
            args['participants'] = ['+972520000001','+972520000002']
        result = CloudCatalog.call_tool(self.catalog, 'owner_chat_request', args)
        data = result['structuredContent']
        self.assertEqual(json.loads(result['content'][0]['text']), data)
        if result['isError']:
            for key in ('error_code', 'reason', 'next_step'):
                self.assertTrue(data.get(key))
        return data

    def test_discovery_distinguishes_group_title_from_lookup_name(self):
        self.prepare()
        field = schema()['inputSchema']['properties']['name']
        self.assertEqual(field['maxLength'], 160)
        self.assertIn('100 characters', field['description'])
        for op in ('resolve_group', 'create_group'):
            data = self.create(operation=op, contact_names=['דני'], name='א'*101)
            self.assertEqual(data.get('error_code'), 'INVALID_ARGUMENT')
            self.assertIn('100', data['reason'])
        self.send.assert_not_called()
        title = 'א'*100
        self.source('רובי תיצור לי קבוצה חדשה בשם: ' + title + '\n' + NUMBERS)
        self.created(title, MEMBERS)
        self.assertEqual(self.create(name=title)['state'], 'created')

    def test_current_hebrew_contact_disambiguates_without_numbers(self):
        self.prepare(origin=MEMBERS[0])
        self.messages.executemany('INSERT INTO chats VALUES(?,?)', [
            (MEMBERS[0], 'יעל חברה יקרה ❤️'), (MEMBERS[1], 'יעל')])
        text = 'רובי תיצור לי קבוצה עם יעל ותן לה שם: ' + TITLE
        self.source(text)
        self.assertIn('contact_names', schema()['inputSchema']['properties'])
        self.assertEqual(self.create(operation='group_source',offset=0)['source_text'],text)
        for _ in range(2):
            data = self.create(contact_names=['יעל'])
            self.assertEqual(data.get('state'),'created',data)
            self.assertEqual(data['added_count'],1)
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS[:1])))
        journal = self.db.execute('SELECT * FROM owner_request_jobs').fetchall()
        for private in ('יעל', MEMBERS[1].split('@')[0], MEMBERS[0].split('@')[0]):
            self.assertNotIn(private, str(data))
        # The journal retains the existing originating chat, never a new contact list.
        self.assertNotIn('יעל', str(journal))
        self.assertNotIn(MEMBERS[1].split('@')[0], str(journal))

    def test_current_chat_hebrew_affectionate_form_is_local_only(self):
        self.prepare(origin=MEMBERS[0])
        self.source('רובי תיצור לי קבוצה עם אפרת ותן לה שם: '+TITLE)
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[1],'אפרתי יקרה'))
        self.assertEqual(self.create(contact_names=['אפרת'])['error_code'],'GROUP_CONTACT_UNRESOLVED')
        self.send.assert_not_called()
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'אפרתי יקרה'))
        self.assertEqual(self.create(contact_names=['אפרת'])['added_count'],1)
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS[:1])

    def test_unique_english_name_and_number_preserve_result_positions(self):
        self.prepare(paired=False,bot='dot')
        self.messages.executemany('INSERT INTO chats VALUES(?,?)', [
            (MEMBERS[0], 'Ann Smith'), (MEMBERS[1], 'Joanne Smith'), (GROUP, 'Ann')])
        self.source('Ruby create a group named Culture with Ann and +972520000002')
        self.created('Culture', [MEMBERS[1]])
        data = self.create(name='Culture',contact_names=['Ann'],participants=['+972520000002'])
        self.assertEqual(data.get('state'),'created',data)
        self.assertEqual(data['unknown_positions'],[2])
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS[::-1])

    def test_two_hebrew_names_cannot_be_replaced_with_inferred_numbers(self):
        self.prepare()
        self.messages.executemany('INSERT INTO chats VALUES(?,?)', [
            (MEMBERS[0], 'יעל גפן'), (MEMBERS[1], 'דני')])
        self.source(COMMAND+' עם יעל גפן ודני')
        self.assertIn('error_code',self.create(contact_names=['דני'],participants=['+972520000001']))
        self.send.assert_not_called()
        data = self.create(contact_names=['יעל גפן','דני'])
        self.assertEqual(data.get('state'),'created',data)
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS)

    def test_at_least_one_nonempty_roster_required(self):
        self.prepare()
        for changes in ({}, {'contact_names':[]}, {'contact_names':[' ']},
                        {'contact_names':['A']*2}, {'contact_names':['A'],'participants':[]}):
            with self.subTest(changes=changes):
                data = owner.Requests.call(self,'create_group',name=TITLE,**changes)
                self.assertEqual(data['error_code'],'INVALID_ARGUMENT')
        self.archive.assert_not_called()
        self.send.assert_not_called()

    def test_contact_and_explicit_number_overlap(self):
        self.prepare()
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'גל'))
        self.source(COMMAND+' עם גל, 0520000001')
        data = self.create(contact_names=['גל'],participants=['+972520000001'])
        self.assertEqual(data.get('state'),'created',data)
        self.assertEqual(data['excluded_count'],1)
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS[:1])

    def test_saved_contact_without_chat_is_scoped_to_linked_phone(self):
        self.prepare()
        self.messages.execute('CREATE TABLE whatsmeow_contacts(our_jid,their_jid,first_name,full_name)')
        self.source(COMMAND+' עם אילה')
        self.messages.execute('INSERT INTO whatsmeow_contacts VALUES(?,?,?,?)',
                              (MEMBERS[1],MEMBERS[0],'אילה','אילה גפן'))
        self.assertEqual(self.create(contact_names=['אילה'])['error_code'],'GROUP_CONTACT_UNRESOLVED')
        self.send.assert_not_called()
        self.messages.execute('INSERT INTO whatsmeow_contacts VALUES(?,?,?,?)',
                              (SELF,MEMBERS[1],'אילה','אילה צבר'))
        data = self.create(contact_names=['אילה'])
        self.assertEqual(data.get('state'),'created',data)
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS[1:])
        journal = self.db.execute('SELECT * FROM owner_request_jobs').fetchall()
        for private in ('אילה', MEMBERS[1].split('@')[0]):
            self.assertNotIn(private, str(journal))
            self.assertNotIn(private, str(data))

    def test_lid_requires_verified_phone_mapping(self):
        lid = '15550000001'
        self.prepare(origin=lid+'@lid')
        self.source(COMMAND+' עם סיון')
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(lid+'@lid','סיון'))
        self.messages.execute('CREATE TABLE whatsmeow_lid_map(lid,pn)')
        self.assertEqual(self.create(contact_names=['סיון'])['error_code'],'GROUP_CONTACT_UNRESOLVED')
        self.send.assert_not_called()
        self.messages.execute('INSERT INTO whatsmeow_lid_map VALUES(?,?)',(lid,MEMBERS[0].split('@')[0]))
        data = self.create(contact_names=['סיון'])
        self.assertEqual(data.get('state'),'created',data)
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS[:1])

    def test_revocation_of_linked_lid_blocks_saved_phone(self):
        self.prepare()
        self.source(COMMAND+' עם סיון')
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'סיון'))
        self.messages.execute('CREATE TABLE whatsmeow_lid_map(lid,pn)')
        self.messages.execute('INSERT INTO whatsmeow_lid_map VALUES(?,?)',('15550000001','972520000001'))
        with self.db:
            self.db.execute("""INSERT INTO revoked_legacy_scopes
                VALUES (?, 'gen', 'send_message', 'recipient', '15550000001@lid')""", (self.ref,))
        self.assertIn('error_code',self.create(contact_names=['סיון']))
        self.send.assert_not_called()

    def test_combined_capacity_includes_named_contacts(self):
        self.prepare()
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'סיון'))
        numbers = [f'+1555000{i:04d}' for i in range(1023)]
        self.source(COMMAND+' עם סיון\n'+'\n'.join(numbers))
        self.assertIn('error_code',self.create(participants=numbers,contact_names=['סיון']))
        self.send.assert_not_called()

    def test_unknown_or_ambiguous_name_stops_entire_group(self):
        self.prepare()
        self.messages.executemany('INSERT INTO chats VALUES(?,?)', [
            (MEMBERS[0], 'יעל כהן'), (MEMBERS[1], 'יעל לוי'), (GROUP, 'עמית')])
        for name in ('יעל','ניר','עמית','יע'):
            with self.subTest(name=name):
                self.source(COMMAND+' עם '+name+'\n0520000004')
                data = self.create(contact_names=[name],participants=['+972520000004'])
                self.assertEqual(data['error_code'],'GROUP_CONTACT_UNRESOLVED')
                for private in ('כהן','לוי',*(member.split('@')[0] for member in MEMBERS)):
                    self.assertNotIn(private,str(data))
        self.send.assert_not_called()
        self.assertFalse(self.db.execute('SELECT 1 FROM owner_request_jobs').fetchone())

    def test_name_also_in_title_is_bound_to_separate_mention(self):
        self.prepare()
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'Ann Lee'))
        self.source('Ruby create a group with Ann named Ann Club')
        self.created('Ann Club', MEMBERS[:1])
        self.assertEqual(self.create(name='Ann Club',contact_names=['Ann'])['added_count'],1)

    def test_names_must_be_supplied_outside_title(self):
        self.prepare()
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'Ann'))
        for text,title in [('Ruby create a group named Ann Club','Ann Club'),
                           ('Ruby create a group named Culture with Joanne','Culture'),
                           ('Ruby create a group named Culture with Sue','Culture')]:
            with self.subTest(text=text):
                self.source(text)
                self.assertEqual(self.create(name=title,contact_names=['Ann'])['error_code'],
                                 'INVALID_GROUP_REQUEST')
        self.send.assert_not_called()

    def test_named_contacts_require_current_permissions_and_source(self):
        self.prepare(enabled=False)
        self.messages.execute('INSERT INTO chats VALUES(?,?)',(MEMBERS[0],'נועה'))
        self.source(COMMAND+' עם נועה')
        args = dict(contact_names=['נועה'])
        self.assertEqual(self.create(**args)['error_code'],'OWNER_REQUEST_DISABLED')
        self.switch('cross_chat')
        self.assertIn('error_code',self.create(**args,generation_stamp='a'*64))
        self.assertIn('error_code',self.create(**args,account_ref='person-b'))
        self.assertIn('error_code',self.create(**args,epoch=self.base['epoch']+1))
        chat_permissions.set_account_role(self.accounts,self.ref,'gen','read')
        self.assertEqual(self.create(**args)['error_code'],'GROUP_WRITE_REQUIRED')
        self.archive.assert_not_called()
        chat_permissions.set_account_role(self.accounts,self.ref,'gen','write')
        with self.db:
            self.db.execute("""INSERT INTO revoked_legacy_scopes
                VALUES (?, 'gen', 'send_message', 'recipient', ?)""", (self.ref, MEMBERS[0]))
        self.assertIn('error_code',self.create(**args))
        self.send.assert_not_called()

    def test_free_text_and_space_separated_numbers(self):
        self.prepare()
        self.source('רובי, תפתח בבקשה את הקבוצה '+TITLE+' עם 0520000001 0520000002')
        self.assertEqual(self.create()['added_count'],2)
        self.send.assert_called_once()

    def test_ai_review_and_order(self):
        self.prepare()
        self.source('רובי בבקשה להקים קבוצה בשם ״'+TITLE+'״ עם דני 052-000-0001, גל +972 52 000 0002')
        for fields in (dict(name='unrelated'),dict(participants=['+972520000001']),
                       dict(participants=['+972520000001','+972520000009'])):
            self.assertEqual(self.create(**fields)['error_code'],'GROUP_ROSTER_MISMATCH' if 'name' not in fields else 'INVALID_GROUP_REQUEST')
        self.send.assert_not_called()
        data=self.create(participants=['+972520000002','+972520000001'])
        self.assertEqual(data.get('state'),'created',data)
        self.assertEqual(self.send.call_args.args[1]['arguments']['participants'],MEMBERS[::-1])

    def test_native_header_matches_roster_contract(self):
        client = WorkerTextClient('person-a', 'fixture')
        args = dict(name='create_group', arguments=dict(name=TITLE, participants=MEMBERS))
        self.assertFalse(client._call_headers(args))
        key = bytes(range(32))
        client.standing_text_key = key.hex()
        header = client._call_headers(args)['X-HA-Standing-Action']
        stamp, nonce, mac = header.split('.')
        fields = ['create_group', 'person-a', stamp, nonce, MEMBERS[0], TITLE, MEMBERS[1]]
        self.assertEqual(mac, hmac.digest(key, '\0'.join(fields).encode(), 'sha256').hex())

    def test_exact_hebrew_and_durable_single_dispatch(self):
        self.prepare()
        self.assertIn('create_group', schema()['inputSchema']['properties']['operation']['enum'])
        self.source(COMMAND+'\r\n'+NUMBERS+'\n+972520000001\n0520000003')
        data = self.create()
        self.assertEqual(data.get('state'), 'created', data)
        self.assertEqual(data['jid'], GROUP)
        self.assertEqual(data['excluded_count'], 2)
        self.assertEqual(data['added_count'], 2)
        self.assertEqual(data['refused_count'] + data['unknown_count'], 0)
        journal = self.db.execute('SELECT * FROM owner_request_jobs').fetchall()
        self.assertEqual(len(journal), 1)
        for member in MEMBERS:
            self.assertNotIn(member.split('@')[0], str(journal))
            self.assertNotIn(member.split('@')[0], str(data))
        self.api.recover()
        self.assertEqual(self.create()['state'], 'created')
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
                                          arguments=dict(name=TITLE, participants=MEMBERS)))

    def test_native_owner_partial_results(self):
        self.prepare(paired=False, bot='dot')
        self.source('Ruby create a group named: Culture\n'+NUMBERS+'\n0520000004')
        self.created('Culture', [MEMBERS[0], SELF])
        self.send.return_value['structuredContent']['members'].append(
            dict(jid=MEMBERS[1], added=False, error='private provider details'))
        data = self.create(name='Culture',participants=['+972520000001','+972520000002','+972520000004'])
        self.assertEqual(data.get('state'), 'created', data)
        self.assertEqual([data[key] for key in ('added_count','refused_count','unknown_count')], [1,1,1])
        self.assertEqual(data['refused_positions'], [2])
        self.assertEqual(data['unknown_positions'], [3])
        self.assertNotIn('private provider details', str(data))
        self.send.assert_called_once()

    def test_capacity_includes_creator_without_truncation(self):
        self.prepare()
        title = 'x'*100
        numbers = [f'+1555000{i:04d}' for i in range(1024)]
        text = 'Ruby create a group named: '+title+'\n'+'\n'.join(numbers[:1023])
        self.source(text+'\n'+numbers[1023])
        self.assertEqual(self.create(name=title,participants=numbers[:1023])['error_code'], 'INVALID_GROUP_REQUEST')
        self.send.assert_not_called()
        self.source(text)
        members = [number[1:]+'@s.whatsapp.net' for number in numbers[:1023]]
        self.created(title, members)
        recorded = query(self.messages,dict(operation='verify_invocation',kind='new',
            jid=self.base['chat_jid'],message_id='mid',names=['Ruby'],
            source_seconds=self.messages.execute('SELECT timestamp FROM messages').fetchone()[0],
            include_group_command=True))
        self.assertEqual(recorded['source_text'],text)
        self.assertEqual(recorded['group_source_length'],len(text))
        pages = []
        offset = 0
        while offset is not None:
            page = self.create(operation='group_source',offset=offset)
            self.assertEqual(page['offset'],offset)
            pages.append(page['source_text'])
            offset = page['next_offset']
        self.assertEqual(''.join(pages),text)
        self.assertEqual(page['source_length'],len(text))
        self.send.assert_not_called()
        data = self.create(name=title,participants=numbers[:1023])
        self.assertEqual(data.get('state'), 'created', data)
        self.assertEqual(data['added_count'], 1023)
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
                                          arguments=dict(name=title, participants=members)))

    def test_malformed_or_ambiguous_text_never_creates_a_subset(self):
        self.prepare()
        for text in (COMMAND, COMMAND+'\n0520000003', COMMAND+'\n'+NUMBERS+'\n052456789', COMMAND+'\n'+NUMBERS+'\n052............',
                     COMMAND+'\n'+NUMBERS+'\n+15550000000', COMMAND+'\n1234', COMMAND+'\n0520000001x',
                     'Ruby create a group named: '+'א'*101+'\n'+NUMBERS,
                     'Ruby do not create a group named: Example\n'+NUMBERS,
                     'Example: '+COMMAND+'\n'+NUMBERS):
            with self.subTest(text=text):
                self.source(text)
                self.assertIn('error_code', self.create())
        self.send.assert_not_called()

    def test_create_from_document_reply_uses_owner_title_only(self):
        self.prepare(paired=False, bot='dot')
        command = 'רובי תיצור קבוצה עם כל המספרים מהקובץ בשם: ' + TITLE
        quote_source(self.messages, command, 'document', 'Ruby create a group named Other')
        seconds = self.messages.execute("SELECT timestamp FROM messages WHERE reply_to='roster'").fetchone()[0]
        start = query(self.messages, dict(operation='verify_invocation', kind='new',
            jid=self.base['chat_jid'], message_id=self.base['message_id'], names=['רובי'],
            source_seconds=seconds, include_group_command=True))
        self.assertEqual(start.get('group_source_length'), len(command), start)
        self.assertEqual(start['source_text'], command)
        self.assertIn('error_code', self.create(name='Other'))
        self.send.assert_not_called()
        result = self.create()
        self.assertEqual(result.get('state'), 'created', result)
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS)))

    def test_document_creation_omits_linked_owner_and_keeps_receipt_positions(self):
        self.prepare(paired=False, bot='dot')
        quote_source(self.messages, 'רובי תיצור קבוצה עם כל המספרים מהקובץ בשם: ' + TITLE, 'document')
        phones = ['+' + jid.split('@')[0] for jid in [SELF, *MEMBERS]]
        self.send.return_value['structuredContent']['members'] = [
            dict(jid=MEMBERS[0], added=False, error='refused')]
        result = self.create(participants=phones)
        self.assertEqual(result.get('state'), 'created', result)
        self.assertEqual(result['excluded_count'], 1)
        self.assertEqual(result['excluded_positions'], [1])
        self.assertEqual(result['refused_positions'], [2])
        self.assertEqual(result['unknown_positions'], [3])
        self.assertNotIn(SELF.split('@')[0], str(result))
        self.api.recover()
        self.assertEqual(self.create(participants=phones), result)
        self.send.assert_called_once_with('tools/call', dict(name='create_group',
            arguments=dict(name=TITLE, participants=MEMBERS)))

    def test_document_self_only_never_creates(self):
        self.prepare()
        quote_source(self.messages, 'רובי תיצור קבוצה עם כל המספרים מהקובץ בשם: ' + TITLE, 'document')
        self.assertIn('error_code', self.create(participants=['+' + SELF.split('@')[0]]))
        self.send.assert_not_called()

    def test_create_from_text_quote_checks_entire_roster(self):
        self.prepare()
        quote_source(self.messages, COMMAND + ' עם כל המספרים בהודעה המצוטטת', None, NUMBERS)
        self.assertIn('error_code', self.create(participants=['+972520000001']))
        self.assertIn('error_code', self.create(participants=['+15550000001', '+15550000002']))
        self.send.assert_not_called()
        result = self.create()
        self.assertEqual(result.get('state'), 'created', result)
        self.send.assert_called_once()

    def test_quoted_command_never_confers_creation_authority(self):
        self.prepare()
        quote_source(self.messages, 'רובי מה כתוב בקובץ של קבוצה ' + TITLE + '?',
                     'document', COMMAND + '\n' + NUMBERS)
        self.assertIn('error_code', self.create())
        self.send.assert_not_called()

    def test_requires_exact_outgoing_message(self):
        self.prepare()
        for change in ("reply_to='other'", "media_type='image'", 'forwarded=1', 'deleted=1',
                       'from_me=0', 'expires_at=1', 'edited_at=timestamp+1', 'timestamp=timestamp+1'):
            with self.subTest(change=change):
                self.messages.execute('SAVEPOINT source')
                self.messages.execute('UPDATE messages SET '+change)
                self.assertIn('error_code', self.create())
                self.messages.execute('ROLLBACK TO source')
                self.messages.execute('RELEASE source')
        self.send.assert_not_called()

    def test_permissions_and_fence_before_use(self):
        self.prepare(enabled=False)
        self.assertEqual(self.create()['error_code'], 'OWNER_REQUEST_DISABLED')
        self.switch('cross_chat')
        for changes in (dict(name=''), dict(participants=MEMBERS), dict(alias='CHAT_OTHER'),
                        dict(account_ref='person-b'), dict(generation_stamp='a'*64),
                        dict(epoch=self.base['epoch']+1), dict(executor_token='x'*48)):
            with self.subTest(changes=changes):
                self.assertIn('error_code', self.create(**changes))
        self.archive.assert_not_called()
        for role in ('individual', 'read'):
            chat_permissions.set_account_role(self.accounts,self.ref,'gen',role)
            self.assertEqual(self.create()['error_code'], 'GROUP_WRITE_REQUIRED')
        self.send.assert_not_called()

    def test_participant_revocation_stops_whole_group(self):
        self.prepare()
        with self.db:
            self.db.execute("""INSERT INTO revoked_legacy_scopes
                VALUES (?, 'gen', 'send_message', 'recipient', ?)""", (self.ref, MEMBERS[1]))
        self.assertIn('error_code', self.create())
        self.send.assert_not_called()

    def test_no_creation_without_verified_linked_account(self):
        self.prepare()
        self.identity.return_value = None
        self.assertIn('error_code', self.create())
        self.send.assert_not_called()

    def test_cancellation_during_source_read(self):
        self.prepare()
        def stop(*args, **kwargs):
            with self.db:
                self.db.execute('INSERT INTO invocation_user_stops(action,deadline) SELECT action,deadline FROM invocation_queue')
            return self.read_source(*args, **kwargs)
        self.archive.side_effect = stop
        self.assertIn('error_code', self.create())
        self.archive.assert_called_once()
        self.send.assert_not_called()

    def test_revocation_during_source_read(self):
        self.prepare()
        def revoke(*args, **kwargs):
            chat_permissions.set_account_role(self.accounts, self.ref, 'gen', 'read')
            return self.read_source(*args, **kwargs)
        self.archive.side_effect = revoke
        self.assertIn('error_code', self.create())
        self.archive.assert_called_once()
        self.send.assert_not_called()

    def test_unknown_delivery_never_retried(self):
        self.prepare()
        self.send.side_effect = TimeoutError('private provider details')
        data = self.create()
        self.assertEqual(data['error_code'], 'GROUP_CREATION_UNCERTAIN', data)
        self.assertFalse(data['automatic_retry'])
        self.assertNotIn('private provider details', str(data))
        self.api.recover()
        self.send.side_effect = None
        self.assertEqual(self.create()['error_code'], 'GROUP_CREATION_UNCERTAIN')
        self.send.assert_called_once()

    def test_invalid_group_receipt(self):
        self.prepare()
        self.created(TITLE, MEMBERS)
        self.send.return_value['structuredContent']['jid'] = MEMBERS[0]
        self.assertEqual(self.create()['error_code'], 'GROUP_CREATION_UNCERTAIN')
        self.send.assert_called_once()


if __name__ == '__main__':
    unittest.main()
