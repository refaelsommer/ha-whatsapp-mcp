"""Exercise shared assignments and fencing using the public bot catalogs."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from assignments import Standby, select
from automation_library import AutomationLibrary
from cloud_catalog import CloudCatalog
from grok_runtime import GrokRuntime
from responder import save


class Ownership(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.accounts = Accounts(tmp.name)
        self.ref = self.accounts.add('Example','example-generation')
        self.dot = CloudCatalog([],self.accounts,[self.ref])
        self.dot.library = AutomationLibrary(self.accounts,[self.ref])
        self.grok = GrokRuntime(self.dot)
        self.shared = 'family-schedule-changes'
        self.solo = 'grok-routine-simplyinfra-whatsapp-answer-relay'
        for key in [self.shared,'grok-routine-'+self.shared,self.solo,'personal-whatsapp-assistant','grok-routine-personal-whatsapp-assistant','codex-whatsapp-answer-relay']:
            self.dot.call_tool('automation_save',dict(key=key,revision=0,definition=dict(
                schema_version=1,name=key,instructions='Example',accounts=[self.ref],dependencies=[],
                routes=[],triggers=[],extensions={},intended_enabled=False)))
        self.lease=dict(key=self.shared,executor_token='a'*32,epoch=0,operation='claim')

    def result(self,bot,name,args):
        return json.loads(bot.call_tool(name,args)['content'][0]['text'])

    def test_hosted_dispatch_restores_context_and_only_discovers_on_request(self):
        from unittest.mock import Mock
        from member_contract import RULES_NAME
        from responder_context import caller, include_verified_source

        catalog, member = Mock(), Mock()
        def observe(name, args):
            self.assertEqual(caller.get(), 'grok')
            self.assertEqual(include_verified_source.get(), name.endswith('__invocation_start'))
            if name.endswith('__invocation_start'):
                raise ValueError('Unavailable invocation')
            return {'content': []}
        catalog.call_tool.side_effect = observe
        hosted = GrokRuntime(catalog, member)
        with self.assertRaisesRegex(ValueError, 'Unavailable invocation'):
            hosted.call_tool('person_a__invocation_start', {})
        self.assertEqual(hosted.call_tool('list_accounts', {}), {'content': []})
        self.assertEqual(caller.get(), 'dot')
        self.assertFalse(include_verified_source.get())
        with self.assertRaises(ValueError):
            hosted.call_tool([], {})
        member.call_tool.return_value = {'content': []}
        hosted.call_tool(RULES_NAME, {})
        member.call_tool.assert_called_once_with(RULES_NAME, {})
        member.list_tools.assert_not_called()

    def test_settings_switch_preview_and_table_share_one_snapshot(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from assignments import inventory
        from responder_settings_views import panels
        with closing(self.accounts.connect()) as db:
            db.execute('PRAGMA journal_mode=WAL')
        server = SimpleNamespace(accounts=self.accounts, library=self.dot.library, form_token='form-token')
        def switch_while_reading(reader):
            with patch('responder.post_webhook'):
                save(self.accounts, 'grok', 'https://grok.com/example', 'private-credential')
            return inventory(reader)
        with patch('assignments.inventory', side_effect=switch_while_reading) as read:
            html = panels(server, str)
        read.assert_called_once()
        self.assertIn('WhatsApp responder · Dot', html)
        self.assertIn('Follows Default - <bdi>Dot</bdi>', html)
        self.assertNotIn('Follows Default - <bdi>GrokBot</bdi>', html)
        current = panels(server, str)
        self.assertIn('WhatsApp responder · GrokBot', current)
        self.assertIn('Follows Default - <bdi>GrokBot</bdi>', current)
        self.assertNotIn('private-credential', current)
        self.assertNotIn('https://grok.com/example', current)

    def test_snapshot_and_ack_on_default_switch(self):
        from unittest.mock import patch
        with patch('responder.post_webhook'):
            save(self.accounts,'grok','https://grok.com/example','example')
        for bot, desired in ((self.dot,'paused'),(self.grok,'enabled')):
            snapshot=self.result(bot,'automation_list',{})['assignment_snapshot']
            self.assertEqual(snapshot,self.result(bot,'automation_assignments',{}))
            by_key={r['key']:r for r in snapshot['automations']}
            self.assertEqual(by_key['personal-whatsapp-assistant']['desired_native_state'],desired)
            self.assertEqual(by_key['codex-whatsapp-answer-relay']['desired_native_state'],'preserve')
        self.assertTrue(self.result(self.grok,'automation_assignment_ack',{'revision':1})['acknowledged'])
        save(self.accounts,'dot','','')
        with self.assertRaisesRegex(ValueError,'revision changed'):
            self.dot.call_tool('automation_assignment_ack',{'revision':1})
        snapshot=self.result(self.dot,'automation_assignments',{})
        self.assertEqual(next(r for r in snapshot['automations'] if r['key']=='personal-whatsapp-assistant')['desired_native_state'],'enabled')

    def test_pin_changed_during_webhook_check_keeps_default_and_new_pin(self):
        from responder import ResponderStatus, SettingsChanged, settings
        from unittest.mock import patch
        with closing(self.accounts.connect()) as db:
            reviewed = ResponderStatus.read(db).review_stamp

        def change_pin(*args):
            select(self.accounts, self.shared, 'grok', '0')

        with patch('responder.post_webhook', side_effect=change_pin) as probe:
            with self.assertRaises(SettingsChanged):
                save(self.accounts, 'grok', 'https://grok.com/example', 'fixture', expected=reviewed)
            probe.assert_called_once()
            with self.assertRaises(SettingsChanged):
                save(self.accounts, 'grok', 'https://grok.com/example', 'fixture', expected=reviewed)
            probe.assert_called_once()
        self.assertEqual(settings(self.accounts), ('dot','',''))
        snapshot = self.result(self.dot, 'automation_assignments', {})
        self.assertEqual(snapshot['revision'], 1)
        self.assertEqual(next(r['owner'] for r in snapshot['automations'] if r['key']==self.shared), 'grok')

    def test_retry_until_native_readback_acknowledges_current_revision(self):
        from assignments import notify
        from unittest.mock import Mock, patch
        with patch('responder.post_webhook'):
            save(self.accounts,'grok','https://grok.com/example','example')
        profiles={'example':{'signal':{'webhook':'fixture'}}}
        def cycle():
            stop=Mock()
            stop.is_set.side_effect=[False,True]
            notify(self.accounts,profiles,stop)
        with patch('slack_signal.post_signal') as slack, patch('responder.post_webhook') as grok:
            cycle()
            cycle()
            self.assertEqual(slack.call_count,1)
            self.assertEqual(grok.call_count,1)
            self.result(self.grok,'automation_assignment_ack',{'revision':1})
            with closing(self.accounts.connect()) as db, db:
                db.execute('UPDATE assignment_sync SET next_notice=0')
            cycle()
            self.assertEqual(slack.call_count,2)
            self.assertEqual(grok.call_count,1)
            save(self.accounts,'dot','','')
            cycle()
            self.assertEqual(slack.call_args.kwargs['assignment_revision'],2)
            self.assertEqual(grok.call_args.args[2]['direct_replies']['role'],'standby')

    def test_switch_during_slack_notice_uses_current_grok_assignment(self):
        from assignments import notify
        from unittest.mock import Mock, patch
        with patch('responder.post_webhook'):
            save(self.accounts, 'grok', 'https://grok.com/example', 'fixture')
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        profiles = {'example': {'signal': {'webhook': 'fixture'}}}
        def switch_back(*args, **kwargs):
            save(self.accounts, 'dot', '', '')
        with patch('slack_signal.post_signal', side_effect=switch_back), patch('responder.post_webhook') as wake:
            notify(self.accounts, profiles, stop)
        wake.assert_called_once()
        payload = wake.call_args.args[2]
        self.assertEqual(payload['revision'], 2)
        self.assertEqual(payload['direct_replies']['role'], 'standby')
        with closing(self.accounts.connect()) as db:
            self.assertEqual(dict(db.execute('SELECT bot,delivered FROM assignment_wakes')), {'dot':0,'grok':2})

    def test_ack_before_first_notice_suppresses_delivery(self):
        from assignments import notify
        from unittest.mock import Mock, patch
        with patch('responder.post_webhook'):
            save(self.accounts, 'grok', 'https://grok.com/example', 'fixture')
        for bot in (self.dot,self.grok):
            self.result(bot,'automation_assignment_ack',{'revision':1})
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        with patch('slack_signal.post_signal') as slack, patch('responder.post_webhook') as wake:
            notify(self.accounts, {'example': {'signal': {'webhook': 'fixture'}}}, stop)
        slack.assert_not_called()
        wake.assert_not_called()

    def test_pin_and_drain(self):
        lease=self.result(self.dot,'automation_lease',self.lease)
        select(self.accounts,self.shared,'grok','0')
        with self.assertRaises(Standby): self.dot.call_tool('automation_lease',self.lease)
        with self.assertRaisesRegex(ValueError,'Lease unavailable'):
            self.grok.call_tool('automation_lease',dict(self.lease,executor_token='b'*32))
        self.dot.call_tool('automation_lease',dict(self.lease,operation='release',epoch=lease['epoch']))
        self.assertGreater(self.result(self.grok,'automation_lease',self.lease)['epoch'],lease['epoch'])
        with self.assertRaises(Standby):
            self.grok.call_tool('automation_lease',dict(self.lease,key='grok-routine-'+self.shared))
        with self.assertRaisesRegex(ValueError,'changed'): select(self.accounts,self.shared,'dot','0')

    def test_switch_and_single_host_jobs(self):
        from unittest.mock import patch
        with patch('responder.post_webhook'):
            save(self.accounts,'grok','https://grok.com/example','example')
        result=self.result(self.grok,'automation_assignments',{})
        rows={r['execution_key']:r for r in result['automations']}
        self.assertEqual(rows[self.shared]['owner'],'grok')
        self.assertEqual(rows[self.solo]['owner'],'grok')
        self.assertEqual(rows['codex-whatsapp-answer-relay']['owner'],'dot')
        with self.assertRaises(Standby): self.dot.call_tool('automation_lease',self.lease)
        save(self.accounts,'dot','','')
        self.grok.call_tool('automation_lease',dict(self.lease,key=self.solo))
        with closing(self.accounts.connect()) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM assignment_wakes WHERE revision=2 AND delivered=0').fetchone(),(2,))

    def test_direct_responder_name_and_pinned_wake(self):
        from unittest.mock import Mock, patch
        from assignments import RESPONDER, RESPONDER_TITLE
        from responder import publish
        state = self.result(self.dot,'automation_assignments',{})
        self.assertEqual(next(r for r in state['automations'] if r['key']==RESPONDER)['name'], RESPONDER_TITLE)
        with patch('responder.post_webhook') as hook:
            save(self.accounts,'grok','https://grok.com/example','example')
            select(self.accounts,RESPONDER,'dot','1')
            slack = Mock()
            publish(self.accounts,self.ref,'DOT-WA-INVOKE PERSONAL_A SELF','example',slack)
            slack.assert_called_once()
            self.assertEqual(hook.call_count,1)
            select(self.accounts,RESPONDER,'default','2')
            publish(self.accounts,self.ref,'DOT-WA-INVOKE PERSONAL_A SELF','example',slack)
            self.assertEqual(hook.call_args.args[2]['kind'],'whatsapp_invocation')
            from worker_signals import InvocationSourceSocket
            InvocationSourceSocket(None,self.accounts,self.ref,'example-generation')
            with closing(self.accounts.connect()) as db, db:
                db.execute("INSERT INTO invocation_event_refs VALUES(?,?,?,?,?,?,?,unixepoch())",
                           ('example',self.ref,'example-generation','fixture-chat','source','reaction','now'))
            for generation, expected in [('example-generation','Example'),('retired',None)]:
                publish(self.accounts,self.ref,'DOT-WA-INVOKE PERSONAL_A SELF','example',slack,generation=generation)
                payload = hook.call_args.args[2]
                self.assertEqual(payload.get('owner_name'),expected)
                if expected:
                    self.assertEqual((payload['chat_id'],payload['requester_name']),('fixture-chat',expected))
                    self.assertRegex(payload['requester_id'],r'^[0-9a-f]{64}$')
                else:
                    self.assertNotIn('requester_id',payload)


    def test_notice_delivery_retains_failed_destination(self):
        from unittest.mock import Mock, patch
        from assignments import notify
        stop = Mock()
        stop.is_set.side_effect = [False,True]
        with patch('responder.post_webhook'):
            save(self.accounts,'grok','https://grok.com/example','example')
        with patch('slack_signal.post_signal') as slack, patch('responder.post_webhook',side_effect=OSError()):
            notify(self.accounts,{'example':{'signal':{'webhook':'fixture'}}},stop)
            self.assertEqual(slack.call_args.args[1],'DOT-HA-ASSIGNMENTS')
            self.assertEqual(slack.call_args.kwargs['assignment_revision'],1)
        with closing(self.accounts.connect()) as db:
            self.assertEqual(dict(db.execute('SELECT bot,delivered FROM assignment_wakes')),{'dot':1,'grok':0})
        stop.is_set.side_effect = [False,True]
        with patch('slack_signal.post_signal') as slack, patch('responder.post_webhook') as webhook:
            notify(self.accounts,{},stop)
            slack.assert_not_called()
            self.assertEqual(webhook.call_args.args[2],dict(kind='automation_assignments_changed',revision=1,
                direct_replies=dict(key='personal-whatsapp-assistant',owner='grok',role='active')))


if __name__=='__main__':
    unittest.main()
