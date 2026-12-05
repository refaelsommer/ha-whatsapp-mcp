import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'whatsapp_mcp'))
from invoked_approval import approved_profile


class ApprovalTest(unittest.TestCase):
    def test_scoped_retry_and_rebinding(self):
        alias = 'AUTO_' + 'A' * 24
        jid = '123@s.whatsapp.net'
        record = dict(account='person-a', generation='one', alias=alias, jid=jid)
        grants = [dict(tool=t, arguments={k: ['456@s.whatsapp.net']})
                  for t, k in [('list_messages', 'chat_jid'), ('message_context', 'chat_jid'),
                               ('send_message', 'recipient'), ('send_media', 'recipient')]]
        grants[0]['arguments']['limit'] = [1, 2]
        profile = dict(policy=json.dumps(dict(account='person-a', grants=grants)),
                       send_recipients=['456@s.whatsapp.net'])
        def apply(p, account='person-a', mapped=jid, generation='one'):
            return approved_profile(p, account, alias, {alias: mapped}, record, generation)
        result = apply(profile)
        self.assertEqual(result, apply(result))
        changes = json.loads(result['policy'])['grants']
        self.assertEqual(changes[0]['arguments']['limit'], [1, 2])
        self.assertEqual(changes[-1], grants[-1])
        self.assertEqual(result['send_recipients'], [*profile['send_recipients'], jid])
        for args in [dict(account='person-b'), dict(mapped='999@lid'), dict(generation='two')]:
            with self.assertRaises(ValueError):
                apply(profile, **args)

    def test_activation_survives_restart_and_requires_exact_owner_record(self):
        import tempfile
        from accounts import Accounts
        from invoked_approval import InvokedApprovals
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            accounts = Accounts(root / 'registry')
            generation = 'a' * 32
            ref = accounts.add('Example', generation)
            alias, jid, receipt = 'AUTO_' + 'B' * 24, '123@lid', 'r' * 32
            record = dict(account=ref, generation=generation, alias=alias, jid=jid)
            slot = root / 'account-config' / ref
            slot.mkdir(parents=True)
            registry = slot / 'slack-watch-chats.json'
            registry.write_text(json.dumps({alias: jid}))
            grants = [dict(tool=t, arguments={k: ['456@lid']}) for t, k in
                      [('list_messages', 'chat_jid'), ('message_context', 'chat_jid'),
                       ('send_message', 'recipient')]]
            profiles = {ref: dict(policy=json.dumps(dict(account=ref, grants=grants)),
                                  send_recipients=['456@lid'])}
            def service():
                return InvokedApprovals(accounts, root, profiles, {receipt: record})
            args = dict(alias=alias, approval_ref=receipt)
            self.assertNotIn(jid, service().profile(ref)['send_recipients'])
            for wrong in [dict(args, approval_ref='x'*32), dict(args, alias='AUTO_'+'C'*24)]:
                with self.assertRaises(ValueError):
                    service().activate(ref, wrong)
            with self.assertRaises(ValueError):
                service().activate('person-b', args)
            dashboard = InvokedApprovals(accounts, root, profiles, {})
            with self.assertRaises(ValueError):
                dashboard.issue(ref, generation, alias, '999@lid')
            issued = dashboard.issue(ref, generation, alias, jid)
            self.assertEqual(issued, dashboard.issue(ref, generation, alias, jid))
            dashboard.activate(ref, dict(args, approval_ref=issued))
            self.assertIn(jid, dashboard.profile(ref)['send_recipients'])
            service().activate(ref, args)
            service().activate(ref, args)
            self.assertEqual(service().profile(ref)['send_recipients'].count(jid), 1)
            registry.write_text(json.dumps({alias: '999@lid'}))
            self.assertEqual(service().profile(ref), profiles[ref])
