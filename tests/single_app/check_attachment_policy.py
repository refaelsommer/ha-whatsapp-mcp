"""Attachment routing cannot broaden or change an existing archive or invocation grant."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from worker_entry import verify_self_fixture
from worker_policy import attachment_policy, native_policy, packaged_policy, parse_profiles, voice_notices_enabled


class AttachmentPolicy(unittest.TestCase):
    def setUp(self):
        self.source = dict(tool='list_messages', starts_at='start', expires_at='end',
                           argument_scope='constrained', arguments=dict(chat_jid=['one','two'],limit=[5]))
        self.profile = dict(policy=json.dumps(dict(grants=[self.source])))

    def test_explicit_subset_and_original_fingerprint(self):
        self.assertEqual(attachment_policy(self.profile), self.profile['policy'])
        grants = json.loads(attachment_policy(dict(self.profile, attachment_chats=['two'])))['grants']
        self.assertEqual(grants, [self.source, dict(self.source,tool='get_media',arguments=dict(chat_jid=['two']))])
        self.assertEqual(json.loads(self.profile['policy'])['grants'], [self.source])

    def test_archive_extensions_require_well_formed_parent_chat_and_limit_lists(self):
        extensions = [
            {'attachment_chats': ['one']},
            {'identity_reads': {'resolve_chat_reference': ['one']}},
            {'archive_queries': {'search_messages': {'chat_jid': ['one'], 'limit': [1], 'query': ['meeting']}}},
        ]
        for scope in ({'chat_jid': ['one'], 'limit': [True]},
                      {'chat_jid': ['one'], 'limit': []}, {'chat_jid': 'one', 'limit': [1]}):
            policy = json.dumps({'grants': [dict(self.source, arguments=scope)]})
            for extra in extensions:
                with self.subTest(scope=scope, extra=extra), self.assertRaises(ValueError):
                    native_policy(dict(policy=policy, **extra))

    def test_attachment_window_compares_absolute_times_and_includes_its_upper_bound(self):
        source = dict(self.source, starts_at='2026-12-06T09:00:00Z', expires_at='2026-12-06T10:01:00Z')
        profile = dict(policy=json.dumps(dict(grants=[source])))
        fixture = dict(chat_jid='one', message_id='receipt', starts_at='2026-12-06T11:00:00+02:00',
                       expires_at='2026-12-06T10:00:00Z')
        compiled = json.loads(attachment_policy(dict(profile, attachment_fixture=fixture)))
        self.assertEqual(compiled['grants'][-1]['expires_at'], fixture['expires_at'])
        for change in (dict(expires_at='2026-12-06T10:00:00.001Z'),
                       dict(expires_at=fixture['starts_at']),
                       dict(starts_at='2026-12-06T08:59:59Z', expires_at='2026-12-06T09:02:00Z'),
                       dict(starts_at='2026-12-06T09:00:00')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                attachment_policy(dict(profile, attachment_fixture=dict(fixture, **change)))
        # An incomplete parent policy must fail through the normal validation error.
        broken = dict(policy=json.dumps(dict(grants=[dict(source, starts_at=None)])))
        with self.assertRaises(ValueError):
            attachment_policy(dict(broken, attachment_fixture=fixture))

    def test_single_fixture(self):
        self.source.update(starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-07T00:00:00Z')
        profile = dict(policy=json.dumps(dict(grants=[self.source])))
        fixture = dict(chat_jid='one', message_id='fixture', starts_at='2026-12-06T12:00:00Z',
                       expires_at='2026-12-06T13:00:00Z')
        grant = json.loads(attachment_policy(dict(profile, attachment_fixture=fixture)))['grants'][-1]
        self.assertEqual(grant['arguments'], dict(chat_jid=['one'], message_id=['fixture']))
        self.assertEqual(grant['expires_at'], fixture['expires_at'])
        for overrides in [dict(chat_jid='three'), dict(message_id=''), dict(expires_at='2026-12-06T13:01:00Z')]:
            with self.assertRaises(ValueError):
                attachment_policy(dict(profile, attachment_fixture=dict(fixture, **overrides)))

    def test_poll_results_bind_one_archive_chat_and_message(self):
        source = dict(self.source, starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-06T01:00:00Z')
        profile = {'policy': json.dumps({'grants': [source]})}
        fixture = dict(chat_jid='one', message_id='poll', starts_at=source['starts_at'], expires_at=source['expires_at'])
        def compile_fixture(value):
            return json.loads(native_policy(dict(profile, poll_results_fixture=value)))['grants']
        grants = compile_fixture(fixture)
        self.assertEqual([g['tool'] for g in grants], ['list_messages', 'poll_results'])
        self.assertEqual(grants[-1]['arguments'], {'chat_jid': ['one'], 'message_id': ['poll']})
        for change in ({'chat_jid': 'other'}, {'message_id': ''}, {'expires_at': '2026-12-06T02:00:00Z'}):
            with self.assertRaises(ValueError):
                compile_fixture(dict(fixture, **change))

    def test_delete_requires_specific_person_a_recipient_and_archive_message(self):
        source = dict(self.source, starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-06T01:00:00Z')
        fixture = dict(chat_jid='one', message_id='approved', starts_at=source['starts_at'], expires_at=source['expires_at'])
        def compile_grant(account, recipients, target):
            policy = json.dumps(dict(account=account, grants=[source]))
            return json.loads(native_policy(dict(policy=policy, send_recipients=recipients, delete_fixture=target)))['grants'][-1]
        grant = compile_grant('person-a', ['one'], fixture)
        self.assertEqual(grant['tool'], 'delete_message')
        self.assertEqual(grant['arguments'], {'chat_jid':['one'], 'message_id':['approved']})
        for account, recipients, target in [('person-b', ['one'], fixture), ('person-a', [], fixture),
                                           ('person-a', ['other'], dict(fixture, chat_jid='other')),
                                           ('person-a', ['one'], dict(fixture, message_id=''))]:
            with self.assertRaises(ValueError):
                compile_grant(account, recipients, target)

    def test_forward_requires_exact_source_and_permitted_destination(self):
        source = dict(self.source, starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-06T01:00:00Z')
        profile = dict(policy=json.dumps({'grants':[source]}), send_recipients=['destination'])
        fixture = dict(from_chat_jid='one', message_id='approved', recipient='destination',
                       starts_at=source['starts_at'], expires_at=source['expires_at'])
        def compile_fixture(value):
            return json.loads(native_policy(dict(profile, forward_fixture=value)))['grants'][-1]
        self.assertEqual(compile_fixture(fixture)['arguments'],
                         {'from_chat_jid':['one'], 'message_id':['approved'], 'recipient':['destination']})
        for change in ({'from_chat_jid':'unknown'}, {'recipient':'one'}, {'message_id':''},
                       {'expires_at':'2026-12-06T02:00:00Z'}):
            with self.assertRaises(ValueError):
                compile_fixture(dict(fixture, **change))

    def test_archive_queries_preserve_source_limits_and_require_chat(self):
        search = dict(chat_jid=['one'], limit=[5], query=['meeting'])
        recent = dict(chat_jid=['one','two'], limit=[5], since=['2026-12-05T12:00:00Z'],
                      until=['2026-12-05T13:00:00Z'], include_from_me=[False])
        def compile_queries(**queries):
            return json.loads(native_policy(dict(self.profile, archive_queries=queries)))['grants']
        grants = compile_queries(search_messages=search, recent_messages=recent)
        self.assertEqual([g['arguments'] for g in grants[1:]], [search,recent])
        for change in ({'chat_jid':['foreign']}, {'limit':[50]}, {'query':['']}):
            with self.assertRaises(ValueError):
                compile_queries(search_messages=dict(search, **change))
        with self.assertRaises(ValueError):
            compile_queries(recent_messages=dict(recent, since=recent['until']))

    def test_fetch_older_requires_permitted_chat_count_and_wait(self):
        args = dict(chat_jid=['one'], count=[5], wait_seconds=[1])
        def compile_grant(value):
            return json.loads(native_policy(dict(self.profile, archive_queries={'fetch_older_messages':value})))['grants'][-1]
        self.assertEqual(compile_grant(args)['arguments'], args)
        for change in ({'count':[10]}, {'chat_jid':['other']}, {'wait_seconds':[31]}, {'wait_seconds':[True]}):
            with self.assertRaises(ValueError):
                compile_grant(dict(args, **change))

    def test_identity_reads_require_explicit_approved_targets(self):
        jid = '15550123@s.whatsapp.net'
        group = '123@g.us'
        source = dict(self.source, arguments=dict(chat_jid=[jid, group],limit=[5]))
        profile = dict(policy=json.dumps(dict(grants=[source])))
        def compile_grants(**reads):
            return json.loads(native_policy(dict(profile, identity_reads=reads)))['grants'][1:]
        grants = compile_grants(contact_info=[jid], check_number=[jid], get_profile_picture=[group],
                                resolve_chat_reference=[group])
        self.assertEqual([g['arguments'] for g in grants], [
            {'jid':[jid]}, {'phones':[['+15550123']]}, {'jid':[group], 'preview':[True]}, {'chat_ref':[group]}])
        for reads in ({'check_number':[group]}, {'contact_info':[group]}, {'get_profile_picture':['foreign']},
                      {'resolve_chat_reference':['unverified']}, {'unknown':[jid]}):
            with self.assertRaises(ValueError):
                compile_grants(**reads)

    def test_contact_and_location_payloads_are_bound(self):
        common = dict(recipient='one', name='Example', starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-06T01:00:00Z')
        card = dict(common, phone='+15550123')
        pin = dict(common, latitude=0, longitude=-1.25, address='')
        def grants(**opts):
            return json.loads(native_policy(dict(self.profile, send_recipients=['one'], send_fixtures=opts)))['grants']
        contact, location = grants(send_contact=card, send_location=pin)[1:]
        self.assertEqual(contact['arguments']['phone'], ['+15550123'])
        self.assertEqual(location['arguments']['longitude'], [-1.25])
        self.assertEqual(location['arguments']['address'], [''])
        for opts in [dict(send_contact=dict(card,recipient='foreign')), dict(send_contact=dict(card,phone='bad')),
                     dict(send_location=dict(pin,latitude=91)), dict(send_location=dict(pin,longitude=True))]:
            with self.assertRaises(ValueError):
                grants(**opts)

    def test_paired_fixtures_keep_one_chat_and_one_window(self):
        fixture = dict(chat_jid='one', message_ids=['photo','audio'], starts_at='2026-12-06T00:01:00Z',
                       expires_at='2026-12-06T00:30:00Z')
        source = dict(self.source, starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-06T01:00:00Z')
        profile = dict(policy=json.dumps(dict(grants=[source])))
        def policy(record):
            return json.loads(attachment_policy(dict(profile, attachment_fixture=record)))['grants']
        self.assertEqual(policy(fixture), [source, dict(source, tool='get_media', starts_at=fixture['starts_at'],
            expires_at=fixture['expires_at'], arguments=dict(chat_jid=['one'], message_id=['photo','audio']))])
        for changes in [dict(message_ids=[]),dict(message_ids=['photo']*2),dict(message_ids=['a','b','c']),
                        dict(message_ids='audio'),dict(message_id='extra'),dict(chat_jid='foreign')]:
            with self.assertRaises(ValueError):
                policy(dict(fixture, **changes))

    def test_self_chat_device_identity(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'whatsapp.db'
            expected = '100@s.whatsapp.net'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE whatsmeow_device(jid TEXT)')
                for devices in ([], ['200:2@s.whatsapp.net'], ['100@lid'],
                                ['100:2@s.whatsapp.net','100:3@s.whatsapp.net']):
                    db.execute('DELETE FROM whatsmeow_device')
                    db.executemany('INSERT INTO whatsmeow_device VALUES (?)', [(jid,) for jid in devices])
                    db.commit()
                    with self.assertRaises(ValueError):
                        verify_self_fixture(path, expected)
                db.execute('DELETE FROM whatsmeow_device')
                db.execute("INSERT INTO whatsmeow_device VALUES ('100:2@s.whatsapp.net')")
                db.commit()
                verify_self_fixture(path, expected)

    def test_self_attachment_fixture_adds_only_exact_receipts(self):
        source = dict(self.source, starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-06T02:00:00Z')
        fixture = dict(chat_jid='100@s.whatsapp.net', message_ids=['img','audio'],
                       starts_at=source['starts_at'], expires_at='2026-12-06T01:00:00Z')
        profile = dict(policy=json.dumps(dict(grants=[source])), self_attachment_fixture=fixture)
        grants = json.loads(native_policy(profile))['grants']
        self.assertEqual(grants, [source, dict(tool='get_media', argument_scope='constrained',
            starts_at=fixture['starts_at'], expires_at=fixture['expires_at'],
            arguments=dict(chat_jid=[fixture['chat_jid']], message_id=['img','audio']))])
        for override in (dict(chat_jid='100@g.us'), dict(message_ids=[]),
                         dict(expires_at=source['expires_at'])):
            with self.assertRaises(ValueError):
                native_policy(dict(profile,self_attachment_fixture=dict(fixture,**override)))

    def test_reaction_fixture_requires_exact_capture_and_source(self):
        self.source.update(starts_at='2026-12-06T00:00:00Z', expires_at='2026-12-07T00:00:00Z')
        fixture = dict(chat_jid='two', message_id='item', starts_at='2026-12-06T03:00:00Z',
                       expires_at='2026-12-06T04:00:00Z', catalog_sha256='a'*64)
        profile = dict(policy=json.dumps(dict(grants=[self.source])), reaction_chats=['two'], reaction_fixture=fixture)
        policy = json.loads(native_policy(profile))
        self.assertEqual(policy['grants'][-1]['arguments'], dict(chat_jid=['two'],message_id=['item'],limit=[10]))
        self.assertEqual(policy['grants'][-1]['tool'], 'message_reactions')
        for changes in [dict(reaction_chats=['one','two']), dict(reaction_fixture=dict(fixture, catalog_sha256='x')),
                        dict(reaction_fixture=dict(fixture, expires_at='2026-12-07T01:00:00Z'))]:
            with self.assertRaises(ValueError):
                native_policy(dict(profile, **changes))

    def test_ongoing_reactions_intersect_observation_and_existing_archive_scope(self):
        profile = dict(self.profile,reaction_chats=['one','two','outside'])
        self.assertEqual(native_policy(profile),self.profile['policy'])
        config = dict(chats=['two'],catalog_sha256='c'*64)
        grant = json.loads(native_policy(dict(profile,reaction_reads=config)))['grants'][-1]
        self.assertEqual(grant, dict(self.source,tool='message_reactions',arguments=dict(chat_jid=['two'],limit=[10])))
        for chats in [[], ['unknown'], ['outside'], ['two','two']]:
            with self.assertRaises(ValueError):
                native_policy(dict(profile,reaction_reads=dict(config,chats=chats)))
        with self.assertRaises(ValueError):
            native_policy(dict(profile,reaction_reads=config,reaction_fixture={}))

    def test_reaction_write_fixture_is_independent_and_add_only(self):
        fixture = dict(chat_jid='one', message_id='target', emoji='👍🏻',
                       starts_at='2026-12-06T03:00:00Z', expires_at='2026-12-06T04:00:00Z')
        base = dict(self.profile, send_recipients=['one'])
        self.assertEqual(native_policy(base), self.profile['policy'])
        grant = json.loads(native_policy(dict(base, reaction_write_fixture=fixture)))['grants'][-1]
        self.assertEqual(grant['tool'], 'react')
        self.assertEqual(grant['arguments'], {'chat_jid':['one'],'message_id':['target'],'emoji':['👍🏻']})
        for changes in [dict(chat_jid='other'),dict(message_id=''),dict(emoji=''),dict(emoji=' '),
                        dict(expires_at='2026-12-06T04:00:01Z')]:
            with self.assertRaises(ValueError):
                native_policy(dict(base, reaction_write_fixture=dict(fixture, **changes)))

    def test_notice_fixture_cannot_add_general_edit_or_new_recipient(self):
        send=dict(tool='send_message',argument_scope='constrained',arguments=dict(recipient=['chat']),
                  starts_at='2026-01-01T00:00:00Z',expires_at='2027-01-01T00:00:00Z')
        fixture=dict(chat_jid='chat',reply_to='source',request_key='one',catalog_sha256='a'*64,
                     starts_at='2026-12-06T01:00:00Z',expires_at='2026-12-06T02:00:00Z')
        profile=dict(policy=json.dumps(dict(grants=[send])),notice_fixture=fixture,
                     notice_edit_key='b'*64,send_recipients=['chat','other'])
        grant=json.loads(native_policy(profile))['grants'][-1]
        self.assertEqual(grant['tool'],'edit_transfer_notice')
        self.assertEqual(grant['arguments'],dict(chat_jid=['chat'],reply_to=['source']))
        for changes in [dict(chat_jid='other'),dict(expires_at='2026-12-06T02:01:00Z')]:
            with self.assertRaises(ValueError):
                native_policy(dict(profile,notice_fixture=dict(fixture,**changes)))

    def test_voice_notice_fixture_requires_separate_explicit_opt_in(self):
        from scoped_progress import active_fixture
        drive, voice = '123@g.us', '456@g.us'
        send = dict(tool='send_message', argument_scope='constrained', arguments=dict(recipient=[drive, voice]),
                    starts_at='2000-01-01T00:00:00Z', expires_at='2101-01-01T00:00:00Z')
        fixture = dict(chat_jid=drive, reply_to='source', request_key='one', catalog_sha256='a'*64,
                       starts_at='2001-01-01T01:00:00Z', expires_at='2001-01-01T02:00:00Z')
        base = dict(token='b'*48, policy=json.dumps(dict(account='person-a', grants=[send])),
                    notice_fixture=fixture.copy(), notice_edit_key='c'*64, send_recipients=[drive, voice],
                    cloud_write_preflight=True, invocation_source_events=True,
                    invocation_routes={voice:dict(automation='owner', editable=False, quote_required=True)})

        def parsed(**changes):
            return parse_profiles(json.dumps({'person-a':dict(base, **changes)}))['person-a']

        for profile in (parsed(), parsed(invocation_voice_notices=False)):
            self.assertFalse(voice_notices_enabled(profile))
            grant = json.loads(native_policy(profile))['grants'][-1]
            self.assertEqual(grant['expires_at'], fixture['expires_at'])
            self.assertEqual(grant['arguments'], dict(chat_jid=[drive], reply_to=['source']))
        profile = parsed(invocation_voice_notices=True)
        self.assertTrue(voice_notices_enabled(profile))
        manifest = json.loads(native_policy(profile))
        self.assertEqual(manifest['catalog_sha256'], fixture['catalog_sha256'])
        self.assertEqual(profile['notice_fixture'], fixture)
        self.assertFalse(active_fixture(profile['notice_fixture']))
        self.assertEqual([g for g in manifest['grants'] if g['tool'].startswith('edit')],
                         [dict(send, tool='edit_transfer_notice', arguments={'chat_jid':[voice]})])
        self.assertEqual(manifest['grants'][0], send)
        for bad in (dict(notice_fixture=dict(fixture, starts_at='2100-01-01T00:00:00Z',
                                              expires_at='2100-01-01T01:00:00Z')),
                    dict(notice_edit_key='bad'), dict(invocation_routes={}),
                    dict(invocation_routes={'777@g.us':dict(automation='owner')}),
                    dict(cloud_write_preflight=False), dict(invocation_voice_notices='true'),
                    dict(policy=json.dumps(dict(account='person-a', grants=[send,dict(send,tool='edit_transfer_notice')])))):
            with self.subTest(bad=list(bad)), self.assertRaises(ValueError):
                parsed(**dict({'invocation_voice_notices':True}, **bad))
        for field in ('invocation_routes','notice_edit_key'):
            missing = profile.copy()
            del missing[field]
            self.assertFalse(voice_notices_enabled(missing))
            with self.assertRaises(ValueError):
                native_policy(missing)

    def test_packaged_rebind_preserves_stored_approval_fingerprint(self):
        old, new = 'a'*40, 'b'*40
        raw = json.dumps(dict(account='person-b',backend_revision=old,catalog_sha256='c'*64,grants=[self.source]))
        profile = dict(policy=raw)
        self.assertEqual(packaged_policy(profile,'person-b',old+':'+new),raw.replace(old,new))
        self.assertEqual(packaged_policy(profile,'person-b','d'*40+','+old+':'+new),raw.replace(old,new))
        self.assertEqual(profile['policy'],raw)
        self.assertEqual(packaged_policy(profile,'person-b','d'*40+':'+new),raw)
        self.assertEqual(packaged_policy(profile,'person-b',None),raw)
        with self.assertRaises(ValueError):
            packaged_policy(profile,'person-a',old+':'+new)

    def test_outside_scope_or_unknown_constraints(self):
        with self.assertRaises(ValueError):
            attachment_policy(dict(self.profile, attachment_chats=['foreign']))
        self.source['arguments']['after'] = ['boundary']
        with self.assertRaises(ValueError):
            attachment_policy(dict(policy=json.dumps(dict(grants=[self.source])), attachment_chats=['one']))


if __name__ == '__main__':
    unittest.main()
