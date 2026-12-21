"""Keep public starter examples usable without production secrets, sockets or phones."""
from contextlib import closing
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'whatsapp_mcp'
sys.path.insert(0, str(APP))

from account_inventory import stamp
from accounts import Accounts
from automation_library import AutomationLibrary
from context_service import ContextService, search_schema
from context_sync import Sync
from owner_phone_policy import SELF_CATALOG_SHA256, route
from scoped_endpoint import configured_catalog
from worker_policy import parse_profiles, packaged_policy


class InstallDocs(unittest.TestCase):
    def test_starter_configuration(self):
        doc = (ROOT / 'docs/fresh-install.md').read_text(encoding='utf-8')
        manifest, profiles, routes, config = map(json.loads, re.findall(r'```json\n(.*?)\n```', doc, re.S))
        revision_pair = re.search(r'WA_PACKAGED_REVISION_PAIR=(\S+)', (APP / 'Dockerfile').read_text())[1]
        ref = 'person-a'
        chat = '15550100001@s.whatsapp.net'
        replacements = {
            '<self-jid>': chat, '<verified-worker-revision>': revision_pair.split(':')[1],
            '<verified-catalog-sha256>': SELF_CATALOG_SHA256, '<private-approval-reference>': 'fixture',
            '<start>': '2030-01-01T00:00:00Z', '<end>': '2030-01-02T00:00:00Z',
            '<unique-worker-token>': 'w' * 48, '<notice-key>': 'a' * 64,
            '<slack-bot-token>': 'xoxb-fixture', '<private-channel-id>': 'C0123456789',
        }
        self.assertEqual(profiles[ref]['policy'], '<serialized-inner-policy>')
        profiles[ref]['policy'] = json.dumps(manifest)
        raw = json.dumps(profiles)
        for key, value in replacements.items():
            raw = raw.replace(key, value)
        self.assertNotIn('<', raw)
        profiles = parse_profiles(raw)
        policy = json.loads(packaged_policy(profiles[ref], ref, revision_pair))
        self.assertEqual({g['tool'] for g in policy['grants']},
                         {'typing', 'send_message', 'message_context', 'check_text_send', 'set_invocation_reaction', 'edit_transfer_notice'})
        # Existing installations retain every grant when the native binary changes.
        for prior in revision_pair.split(':')[0].split(','):
            with self.subTest(prior=prior):
                previous = dict(profiles[ref], policy=profiles[ref]['policy'].replace(policy['backend_revision'], prior))
                self.assertEqual(json.loads(packaged_policy(previous, ref, revision_pair)), policy)
        self.assertEqual(routes, [route(ref)])
        with TemporaryDirectory() as folder:
            accounts = Accounts(folder)
            self.assertEqual(accounts.add('Fixture', 'sample-generation'), ref)
            library = AutomationLibrary(accounts, [ref])
            approvals = SimpleNamespace(root=Path(folder), accounts=accounts, profile=profiles.__getitem__)
            catalog = configured_catalog(routes, profiles, approvals, library)
            self.assertIn(ref, catalog.invocation_providers)
            generation = accounts.generation(ref)
            catalog.local_generations[ref] = generation
            config['managed_accounts'][0]['generation_stamp'] = stamp(ref, generation)
            service = ContextService(Sync(accounts), config, catalog=catalog, resolve_self=lambda _: chat)
            self.assertTrue(service.owner_reader('dot') and service.owner_reader('grok'))
            with closing(accounts.connect()) as db:
                self.assertIsNone(service.path(db, 'dot'))
            with self.assertRaisesRegex(ValueError, 'No active database'):
                service.stage({'sid': 'a' * 64, 'phase': 'backup'}, 'dot')

    def test_voice_examples_match_responder_schemas(self):
        from account_inventory import paired_tools
        from automation_schema import validate
        from paired_audio import direct_schema, schema, progress_schema
        from scoped_invocation import COMMON
        from voice_outcome import allowed

        guide = (ROOT / 'docs/message-fidelity.md').read_text(encoding='utf-8')
        section = guide.split('### Choose the tool by account and request\n', 1)[1].split('\n### ', 1)[0]
        common = json.loads(re.search(r'```json\n(.*?)\n```', section, re.S)[1])
        self.assertEqual(set(common), set(COMMON) | {'event_ref'})
        common.update(executor_token='x'*48, chat_jid='15550100001@s.whatsapp.net',
                      message_id='ABCDEF', event_ref='a'*32)
        examples = [json.loads(value) for value in re.findall(r'`(\{[^\n`]+\})`', section)]
        self.assertEqual(examples, [{'progress_action':'read','part':0,'byte_offset':0,'byte_limit':196608}, {'stage':'transcribing','percent':35}])
        enrolled = {t['name']:t for t in paired_tools()}
        for prefix in ('person_a__', 'person_b__', 'paired_phone__'):
            paired = prefix == 'paired_phone__'
            for dot, extra in [(True,examples[0]), (False,examples[0]), (False,examples[1])]:
                spec = progress_schema(COMMON) if 'stage' in extra else direct_schema(COMMON)
                name = prefix + spec['name']
                with self.subTest(name=name):
                    if 'stage' not in extra:
                        self.assertIn(f'`{name}`', section)
                    self.assertTrue(allowed(name, dot))
                    self.assertFalse(allowed(prefix+schema(COMMON,native=not paired)['name'],dot))
                    args = {**common, **extra}
                    if paired:
                        spec = enrolled[name]
                        args.update(account_ref='person-c', generation_stamp='b'*64)
                    validate(args, spec['inputSchema'], name)

    def test_dot_templates(self):
        guide = (ROOT / 'docs/fresh-dot.md').read_text(encoding='utf-8')
        shared, listener, responder = re.findall(r'```text\n(.*?)\n```', guide, re.S)
        self.assertIn('publisher', shared)
        self.assertIn('source_revision + 1', listener)
        self.assertIn('automation_assignment_ack({revision,switch_id})', listener)
        self.assertIn('transferred', listener)
        for field in search_schema()['inputSchema']['required']:
            self.assertIn(field, responder)

    def test_starter_links(self):
        for name in ('fresh-install.md', 'fresh-dot.md'):
            path = ROOT / 'docs' / name
            for href in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
                if href.startswith('https://'):
                    continue
                filename, _, anchor = href.partition('#')
                dest = path.parent / filename if filename else path
                self.assertTrue(dest.is_file(), href)
                if anchor:
                    body = dest.read_text(encoding='utf-8')
                    headings = re.findall(r'^#+ (.+)$', body, re.M)
                    anchors = {re.sub(r'[^\w -]', '', h.lower()).replace(' ', '-') for h in headings}
                    self.assertTrue(anchor in anchors or f'id="{anchor}"' in body, href)


if __name__ == '__main__':
    unittest.main()
