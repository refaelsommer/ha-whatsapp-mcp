"""End-to-end owner request and archive checks with a synthetic worker only."""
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


class GroupCreation(unittest.TestCase):
    fixture = owner.Requests.fixture
    setup_account = owner.Requests.setup_account
    receipt = owner.Requests.receipt
    switch = owner.Requests.switch

    def prepare(self, *, paired=True, bot='grok', enabled=True):
        self.setup_account(paired, bot)
        self.api.profiles[self.ref]['signal'] = dict(invocation_names='רובי,Ruby')
        identity = patch('archive_client.paired_identity', return_value=SELF)
        self.identity = identity.start()
        self.addCleanup(identity.stop)
        if enabled:
            self.switch('cross_chat')
        self.messages = sqlite3.connect(':memory:')
        self.addCleanup(self.messages.close)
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
        args = dict(self.base, operation='create_group',name=TITLE,
                    participants=['+972520000001','+972520000002']) | changes
        if args['operation']=='group_source':
            del args['name'],args['participants']
        result = CloudCatalog.call_tool(self.catalog, 'owner_chat_request', args)
        data = result['structuredContent']
        self.assertEqual(json.loads(result['content'][0]['text']), data)
        if result['isError']:
            for key in ('error_code', 'reason', 'next_step'):
                self.assertTrue(data.get(key))
        return data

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

    def test_requires_exact_plain_outgoing_message(self):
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
