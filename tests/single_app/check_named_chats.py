import json
from pathlib import Path
from contextlib import closing
from dataclasses import replace
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from cloud_catalog import AccountEndpoint, CloudCatalog
from named_archive import query
from named_chats import bind, RESOLVE, STATUS


class NamedChatTest(unittest.TestCase):
    def test_discovery_returns_independent_schemas(self):
        with TemporaryDirectory() as directory:
            accounts = Accounts(Path(directory))
            ref = accounts.add('Example', 'generation')
            base = AccountEndpoint(ref, frozenset({RESOLVE, 'list_messages', 'send_message'}), list, None)
            endpoint = bind(base, {'token':'fixture'}, SimpleNamespace(accounts=accounts), object())
            first = {tool['name']: tool for tool in endpoint.list_tools()}
            for name in (RESOLVE, 'write_approved_chat', 'rank_outgoing_chats'):
                first[name]['inputSchema']['properties'].clear()
            second = {tool['name']: tool for tool in endpoint.list_tools()}
            for name, field in [(RESOLVE, 'name'), ('write_approved_chat', 'operation'), ('rank_outgoing_chats', 'since')]:
                self.assertIn(field, second[name]['inputSchema']['properties'])

    def test_archive_process_boundary_for_member_picker(self):
        import subprocess
        from member_roster import MemberRoster
        storage = Path('/example/workers')
        roster = MemberRoster(storage)
        with patch('archive_client.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='[]')) as run:
            self.assertEqual(roster.archive('person-b', query='example'), [])
        argv = run.call_args.args[0]
        opts = run.call_args.kwargs
        self.assertEqual(argv[1], '-I')
        self.assertEqual(Path(argv[2]).name, 'named_archive.py')
        self.assertEqual(opts['cwd'], storage / 'person-b')
        self.assertEqual((opts['user'], opts['group'], opts['extra_groups']), (63001, 63001, []))
        self.assertEqual(opts['env'], {'PATH': '/usr/bin:/bin'})
        self.assertEqual(opts['timeout'], 8)
        with patch('archive_client.subprocess.run', return_value=SimpleNamespace(returncode=1)):
            with self.assertRaises(subprocess.CalledProcessError):
                roster.archive('person-b', query='example')

    def test_rank_outgoing_is_scoped_and_marks_truncated_history(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript("CREATE TABLE chats(jid,name); CREATE TABLE messages(seq,chat_jid,from_me,timestamp,deleted,expires_at);")
            db.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?)', [
                (1,'a',1,10,0,0),(2,'a',1,11,0,0),(3,'a',0,12,0,0),
                (4,'b',1,12,1,0),(5,'b',1,12,0,1),(6,'hidden',1,12,0,0)])
            rows=query(db,dict(operation='rank_outgoing_chats',permitted_jids=['a','b'],
                               since=10,until=13,limit=2))
            self.assertEqual([(r['chat_jid'],r['count'],r['limited']) for r in rows],
                             [('a',1,True),('b',0,False)])

    def test_invocation_archive_requires_current_owner_source_and_hides_text(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE messages(seq,chat_jid,message_id,from_me,forwarded,deleted,expires_at,text,timestamp,edited_at,sender_jid)')
            db.execute("INSERT INTO messages VALUES (1,'chat','m',1,0,0,0,'Assistant hello',100,0,'owner')")
            args = dict(operation='verify_invocation', jid='chat', message_id='m', kind='new', source_seconds=100, names=['Assistant'])
            self.assertEqual(query(db,args), {'verified':True,'later_message':False})
            db.execute("INSERT INTO messages VALUES (2,'chat','other',0,0,0,0,'private',100,0,'other')")
            self.assertEqual(query(db,args), {'verified':True,'later_message':True})
            for field,value in [('deleted',1),('expires_at',1),('forwarded',1),('from_me',0),
                                ('text','Assistant CODEX-DOT-TEST'),('text','Edited away'),('edited_at',101)]:
                with self.subTest(field=field,value=value):
                    db.execute('SAVEPOINT mutate')
                    db.execute(f'UPDATE messages SET {field}=? WHERE seq=1',(value,))
                    expected = {'verified': False}
                    if field == 'deleted':
                        expected['deleted'] = True
                    if field == 'edited_at':
                        expected['superseded'] = True
                    self.assertEqual(query(db,args), expected)
                    db.execute('ROLLBACK TO mutate')
                    db.execute('RELEASE mutate')
            reaction = dict(args, kind='reaction', message_id='other', include_source_text=True)
            verified = query(db, reaction)
            self.assertEqual(verified['trigger_kind'], 'reaction')
            self.assertIn('private', verified['source_text'])
            self.assertTrue(verified['later_message'])
            self.assertFalse(query(db, dict(reaction, participant='other'))['verified'])
            db.execute("UPDATE messages SET deleted=1 WHERE seq=2")
            self.assertFalse(query(db, reaction)['verified'])
            db.execute("UPDATE messages SET deleted=0 WHERE seq=2")
            db.execute("UPDATE messages SET text='Assistant hello' WHERE seq=2")
            delegated = dict(args,message_id='other',participant='other')
            self.assertTrue(query(db,delegated)['verified'])
            self.assertFalse(query(db,dict(delegated,participant='someone-else'))['verified'])
            db.execute('UPDATE messages SET edited_at=105 WHERE seq=1')
            self.assertTrue(query(db,dict(args,kind='edit',source_seconds=105))['verified'])
            self.assertFalse(query(db,dict(args,kind='edit',source_seconds=104))['verified'])

    def test_standalone_invocation_names_for_owner_member_and_edit(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE messages(seq,chat_jid,message_id,from_me,forwarded,deleted,expires_at,text,timestamp,edited_at,sender_jid)')
            db.execute("INSERT INTO messages VALUES (1,'chat','m',1,0,0,0,'',100,0,'sender')")
            for owner in (True, False):
                for kind, edited in [('new', 0), ('edit', 105)]:
                    args = dict(operation='verify_invocation', jid='chat', message_id='m', kind=kind,
                                source_seconds=edited or 100, names=[' רובי ', '', 'RoBot', 'דוט שלי', 'a.b'])
                    if not owner:
                        args['participant'] = 'sender'
                    for valid, cases in [
                        (False, ['מרובים', 'מרובי', 'רובים', 'רובי2', 'xרובי', 'רובי_א', 'רובי\u05b4ם',
                                 'robotics', 'myRobot', 'דוט שליח', 'axb']),
                        (True, ['רובי', 'רובי, מה השעה?', 'שלום רובי!', '(רובי)', '👋רובי🙂',
                                'מרובים ואז רובי,', 'ROBOT?', 'דוט שלי:', 'a.b', 'שלום\nרובי']),
                    ]:
                        for text in cases:
                            with self.subTest(owner=owner, kind=kind, text=text):
                                db.execute('UPDATE messages SET from_me=?, edited_at=?, text=?', (owner, edited, text))
                                self.assertEqual(query(db, args)['verified'], valid)

    def test_group_name_only_for_verified_source_and_requested_scope(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE chats(jid,name)')
            db.execute("INSERT INTO chats VALUES ('123@g.us','Garden Club')")
            db.execute('CREATE TABLE messages(seq,chat_jid,message_id,from_me,forwarded,deleted,expires_at,text,timestamp,edited_at,sender_jid)')
            db.execute("INSERT INTO messages VALUES (1,'123@g.us','m',1,0,0,0,'Assistant hello',100,0,'owner')")
            args = dict(operation='verify_invocation', jid='123@g.us', message_id='m', kind='new',
                        source_seconds=100, names=['Assistant'], include_source_text=True)
            self.assertNotIn('source_group_name', query(db,args))
            self.assertEqual(query(db,dict(args,include_group_name=True))['source_group_name'],'Garden Club')
            self.assertNotIn('source_group_name',query(db,dict(args,include_group_name=True,message_id='other')))

    def test_listing_filters_before_matching_and_limiting(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE chats(jid,name)')
            db.executemany('INSERT INTO chats VALUES (?,?)', [('foreign','Café A'),('approved','Café B')])
            args = dict(operation='list_approved', permitted_jids=['approved'], query='CAFÉ', limit=1)
            self.assertEqual(query(db,args), [{'chat_jid':'approved','name':'Café B'}])
            self.assertEqual(query(db,dict(args,permitted_jids=[])), [])
            self.assertEqual(query(db,dict(args,query='%')), [])

    def test_contact_search_rebuilds_both_result_channels(self):
        with TemporaryDirectory() as tmp:
            accounts = Accounts(Path(tmp))
            ref = accounts.add('Example', 'generation')
            source = dict(tool='list_messages', argument_scope='constrained',
                          starts_at='2026-01-01T00:00:00Z', expires_at='2027-01-01T00:00:00Z',
                          arguments={'chat_jid':['1@lid','2@g.us'], 'limit':[5]})
            data = {'contacts':[{'jid':'1@lid','name':'Example','extra':'unrelated'},
                                {'jid':'2@g.us','name':'unrelated'}, {'jid':'3@lid','name':'unrelated'}]}
            native = AccountEndpoint(ref, {'search_contacts'}, lambda: [],
                lambda name,args: {'structuredContent':data, 'content':[{'type':'text','text':'unrelated'}]})
            gateway = bind(native, {'policy':json.dumps({'grants':[source]})}, SimpleNamespace(accounts=accounts))
            with patch('named_chats.time.time',return_value=1796000000):
                response = gateway.call_tool('search_contacts', {'query':'Example'})
                self.assertEqual(response['structuredContent'], {'contacts':[{'jid':'1@lid','name':'Example'}]})
                self.assertNotIn('unrelated',json.dumps(response))
                self.assertTrue(gateway.call_tool('search_contacts', {'query':''})['isError'])
                # The operator can revoke one of the reviewed chats while the worker is busy.
                def revoke_during_lookup(name, args):
                    with closing(accounts.connect()) as db, db:
                        db.execute('INSERT INTO revoked_legacy_scopes VALUES(?,?,?,?,?)',
                                   (ref, 'generation', 'list_messages', 'chat_jid', '1@lid'))
                    return {'structuredContent': data}
                gateway = bind(replace(native, call_tool=revoke_during_lookup),
                               {'policy': json.dumps({'grants': [source]})}, SimpleNamespace(accounts=accounts))
                response = gateway.call_tool('search_contacts', {'query': 'Example'})
                self.assertTrue(response['isError'])
                self.assertEqual(response['structuredContent'], {'error_code': 'READ_NOT_GRANTED'})

    def test_exact_resolution_and_independent_read(self):
        with TemporaryDirectory() as tmp, sqlite3.connect(':memory:') as archive:
            accounts=Accounts(Path(tmp))
            refs=[accounts.add(label,label) for label in ['Alpha','Beta']]
            archive.executescript("CREATE TABLE chats(jid,name); CREATE TABLE messages(chat_jid,text,timestamp,seq,deleted,expires_at);")
            archive.executemany('INSERT INTO chats VALUES(?,?)',[('1@g.us','Café 👍🏻!'),('2@lid','Café 👍🏻!')])
            archive.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?)',[
                ('1@g.us','address',20,1,0,0),('1@g.us','older',1,2,0,0),('2@lid','foreign',20,3,0,0)])
            profiles=[dict(token=ref,named_read_grants={}) for ref in refs]
            native = {'name':'list_messages','outputSchema':{'type':'object','required':['messages'],
                      '$defs':{'message':{'type':'object'}},'properties':{'messages':{'type':'array',
                      'items':{'$ref':'#/$defs/message'}}}}}
            endpoints=[bind(AccountEndpoint(ref,{RESOLVE,STATUS,'list_messages'},lambda:[native],None),
                            profile,SimpleNamespace(accounts=accounts,root=Path(tmp))) for ref,profile in zip(refs,profiles)]
            catalog=CloudCatalog(endpoints)
            routes = catalog.list_tools()
            for ref in refs:
                listed = next(tool for tool in routes if tool['name']==catalog.name(ref,'list_messages'))
                self.assertIn('$defs',listed['outputSchema'])
                self.assertEqual(listed['outputSchema']['anyOf'][1]['required'],['alias','messages'])
                fields = listed['outputSchema']['anyOf'][1]['properties']['messages']['items']['properties']
                self.assertEqual(fields['text']['maxLength'],4096)
                self.assertEqual(fields['text_truncated']['type'],'boolean')
                self.assertIn('search_history',listed['description'])
            self.assertNotIn('anyOf',native['outputSchema'])
            def call(index,name,args):
                return catalog.call_tool(catalog.name(refs[index],name),args)['structuredContent']
            def run(argv,**kw):
                self.assertIn(kw['user'],(63000,63001))
                if argv[-1] == '--paired-self':
                    return SimpleNamespace(returncode=0, stdout=f"{kw['user']}@s.whatsapp.net")
                return SimpleNamespace(returncode=0,stdout=json.dumps(query(archive,json.loads(kw['input']))))
            with patch('named_chats.subprocess.run',side_effect=run):
                own = dict(name='SELF', chat_type='contact')
                first = call(0, RESOLVE, own)['alias']
                second = call(1, RESOLVE, own)['alias']
                self.assertNotEqual(first, second)
                self.assertEqual(call(0, RESOLVE, own)['alias'], first)
                archive.execute('INSERT INTO chats VALUES(?,NULL)', ('99@lid',))
                args=dict(name='Cafe\u0301 👍🏻!')
                self.assertEqual(call(0,RESOLVE,args),dict(error_code='AMBIGUOUS'))
                self.assertEqual(call(0,RESOLVE,dict(name='Café 👍!')),dict(error_code='NOT_FOUND'))
                found=call(0,RESOLVE,dict(**args,chat_type='group'))
                self.assertEqual(set(found),{'alias'})
                alias=found['alias']
                archive.executemany('INSERT INTO chats VALUES(?,?)',[
                    ('3@lid','לימור קקון'),('4@lid','לימור כהן'),('5@lid','Unrelated')])
                smart = dict(match_mode='smart',chat_type='contact')
                reordered = call(0,RESOLVE,dict(smart,name='קקון לימור'))
                self.assertEqual(reordered['display_name'],'לימור קקון')
                options = call(0,RESOLVE,dict(smart,name='לימור'))
                self.assertEqual(options['status'],'needs_confirmation')
                self.assertEqual({c['display_name'] for c in options['choices']},{'לימור כהן','לימור קקון'})
                self.assertNotIn('@lid',json.dumps(options))
                self.assertEqual(call(0,STATUS,dict(alias=reordered['alias']))['error_code'],'READ_NOT_GRANTED')
                read=dict(chat_jid=alias,limit=1)
                self.assertEqual(call(0,'list_messages',read)['error_code'],'READ_NOT_GRANTED')
                profiles[0]['named_read_grants'][alias]=dict(since=10,until=30,expires_at=4102444800,max_messages=1)
                self.assertEqual(call(0,'list_messages',read)['messages'],[dict(timestamp=20,text='address')])
                archive.execute('ALTER TABLE messages ADD COLUMN from_me')
                archive.execute('ALTER TABLE messages ADD COLUMN sender_jid')
                archive.execute("UPDATE messages SET from_me=0,sender_jid='5@lid'")
                self.assertEqual(call(0,'list_messages',read)['messages'],[
                    dict(timestamp=20,text='address',from_me=False,sender_name='Unrelated')])
                preview = 'א🤖' * 2048
                for value, expected in ((preview,{}), (preview+'ב',{'text_truncated':True})):
                    archive.execute('UPDATE messages SET text=? WHERE timestamp=20',(value,))
                    self.assertEqual(call(0,'list_messages',read)['messages'],[
                        dict(timestamp=20,text=preview,from_me=False,sender_name='Unrelated',**expected)])
                self.assertEqual(call(0,'list_messages',dict(read,limit=2))['error_code'],'LIMIT_EXCEEDED')
                self.assertNotEqual(call(1,RESOLVE,dict(**args,chat_type='group'))['alias'],alias)
                profiles[1]['named_read_grants'][alias]=profiles[0]['named_read_grants'][alias]
                self.assertEqual(call(1,STATUS,dict(alias=alias))['error_code'],'READ_NOT_GRANTED')
                self.assertEqual(call(1,'list_messages',read)['error_code'],'READ_NOT_GRANTED')
                profiles[0]['named_read_grants'][alias]['expires_at']=31
                self.assertEqual(call(0,'list_messages',read)['error_code'],'READ_NOT_GRANTED')


if __name__=='__main__':
    unittest.main()
