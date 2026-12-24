"""Synthetic owner reaction lifecycle through source admission and scoped MCP dispatch."""
from contextlib import nullcontext
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
import hmac
import json
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from automation_library import AutomationLibrary
import chat_permissions
from cloud_catalog import AccountEndpoint, CloudCatalog
from runtime_config import LEGACY_SLOTS, SLOTS
from scoped_invocation import bind
from worker_policy import native_policy, parse_profiles, reaction_signing_key
from worker_signals import InvocationSourceSocket


class ReactionFixture(unittest.TestCase):
    chat = '15555555001@s.whatsapp.net'
    tools = {'invocation_start', 'invocation_finish', 'message_context', 'typing', 'send_message'}

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.accounts = Accounts(root)
        for ref in SLOTS:
            self.assertEqual(self.accounts.add(ref, 'generation-' + ref), ref)
        library = AutomationLibrary(self.accounts, SLOTS)
        chat_permissions.initialize(self.accounts)
        paired = {ref: self.chat for ref in SLOTS if ref not in LEGACY_SLOTS}
        approvals = SimpleNamespace(accounts=self.accounts, root=root,
            pairing=SimpleNamespace(managed=paired, sources=set()))
        self.handlers = {}
        self.visible = []
        self.keys = {}
        self.fail_eyes = False
        endpoints = []
        for i, ref in enumerate(SLOTS):
            key = 'owner-phone-' + ref
            library.call('automation_save', dict(key=key, revision=0, definition=dict(
                schema_version=1, name='Example', instructions='Reply once', accounts=[ref],
                triggers=[], dependencies=[], routes=[], extensions={}, intended_enabled=True)))
            endpoint = AccountEndpoint(ref, self.tools, lambda: [], partial(self.dispatch, ref))
            profile = dict(notice_edit_key=('%02x' % i) * 32, invocation_reactions=True,
                           cloud_write_preflight=True, invocation_source_events=True,
                           send_recipients=[self.chat], signal={'label': ref.upper(), 'invocation_names': 'Example'},
                           invocation_routes={self.chat: dict(automation=key, editable=False, quote_required=True)})
            # Exercise provisioning too. A reply-capable legacy worker can have
            # neither reaction reads nor notice edits and still needs signed feedback.
            grants = [dict(tool=tool, argument_scope='constrained', arguments={field: [self.chat]},
                           starts_at='2020-01-01T00:00:00Z', expires_at='2099-01-01T00:00:00Z')
                      for tool, field in [('send_message', 'recipient'), ('typing', 'chat_jid'),
                                          ('message_context', 'chat_jid')]]
            if i:
                del profile['notice_edit_key']
                if i % 2:
                    del profile['invocation_reactions']
                else:
                    profile['invocation_reactions'] = False
            profile.update(token=ref+'t'*48,
                           policy=json.dumps(dict(account=ref, grants=grants)))
            if not i:
                profile['invocation_voice_notices'] = False
            raw = json.dumps({ref: profile})
            profile = parse_profiles(raw)[ref]
            self.assertIs(profile['invocation_reactions'], True)
            self.assertIs(profile['invocation_voice_notices'], False)
            key = reaction_signing_key(profile)
            self.assertEqual(key, reaction_signing_key(parse_profiles(raw)[ref]))
            self.assertNotIn(key, self.keys.values())
            self.keys[ref] = key
            if not i:
                self.assertEqual(key, '00'*32)
            compiled = {g['tool']: g for g in json.loads(native_policy(profile))['grants']}
            self.assertEqual(compiled['set_invocation_reaction'], dict(
                grants[0], tool='set_invocation_reaction',
                arguments={'chat_jid': [self.chat], 'emoji': ['👀', '🤔', '✅', '❌']}))
            self.assertFalse({'react', 'message_reactions', 'edit_transfer_notice'} & compiled.keys())
            endpoints.append(bind(endpoint, profile, approvals, library, self.handlers))
        self.catalog = CloudCatalog(endpoints)
        for mock in (patch('scoped_invocation.archive_client.query', side_effect=self.verify),
                     patch('invocation_timing.READY_REACTION_GAP_SECONDS', 0)):
            mock.start()
            self.addCleanup(mock.stop)

    def verify(self, path, ref, args):
        if args['operation'] == 'source_deleted':
            return False
        self.assertEqual(args['operation'], 'verify_invocation')
        self.assertEqual(args['jid'], self.chat)
        return dict(verified=True, later_message=True, source_text='Example hello')

    def dispatch(self, ref, name, args):
        mid = args.get('message_id', args.get('reply_to'))
        if name == 'check_text_send':
            value = dict(jid=self.chat, reply_chat_jid=self.chat, reply_id=mid,
                         allow_send=True, recipient_allowed=True)
        elif name == 'set_invocation_reaction':
            payload = chr(0).join(('invocation-reaction-v1', ref, args['chat_jid'], mid, args['emoji'], str(args['expires'])))
            proof = hmac.digest(bytes.fromhex(self.keys[ref]), payload.encode(), 'sha256').hex()
            if not hmac.compare_digest(args['proof'], proof):
                return dict(isError=True)
            self.visible.append((ref, args['chat_jid'], mid, args['emoji']))
            if self.fail_eyes and args['emoji'] == '👀':
                raise TimeoutError('ambiguous receipt')
            value = dict(chat_jid=self.chat, message_id=mid, removed=False)
        elif name == 'send_message':
            self.visible.append((ref, args['recipient'], mid, 'reply'))
            value = dict(chat_jid=self.chat, id='sent', from_me=True)
        elif name == 'typing':
            value = {}
        else:
            self.assertEqual(name, 'message_context')
            value = dict(chat_jid=self.chat, target_index=0, messages=[
                dict(id=mid, chat_jid=self.chat, from_me=True, text='Example hello')])
        return dict(structuredContent=value)

    def exercise(self, ref, kind, *, delayed=False, unavailable=False, cancel=False):
        self.visible.clear()
        # Reuse the source ID and chat across accounts to catch cross-account deduplication.
        mid = 'source-' + kind
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        sock = Mock()
        sock.recv.return_value = f'SOURCE1 {kind} {stamp} {mid} {self.chat}'.encode()
        workers = []

        def launch(chat, source):
            workers.append(self.handlers[ref](chat, source))

        def drain():
            for thread in workers:
                if thread is not None:
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
            workers.clear()

        receiver = InvocationSourceSocket(sock, self.accounts, ref, self.accounts.generation(ref), launch)
        # Capture the actual background callback so we can release it deterministically
        # after the foreground invocation has shown thinking.
        deferred = []

        def schedule(slots, callback, *args):
            if delayed:
                deferred.append(partial(callback, *args))

        with patch('invocation_session.start_receipt_worker', schedule) if delayed or unavailable else nullcontext():
            receiver.recv(256)
            receiver.recv(256)
        self.assertEqual(len(workers), 1)
        drain()
        self.assertEqual(self.visible, [] if delayed or unavailable else [(ref, self.chat, mid, '👀')])
        event = receiver.reference_for([('INVOKE:' + self.chat).encode()])
        prefix = ref.replace('-', '_') + '__invocation_'
        start = self.catalog.call_tool(prefix + 'start', dict(event_ref=event, epoch=0, language='en'))['structuredContent']
        self.assertEqual(start['reactions']['🤔'], 'accepted')
        if delayed:
            callback, = deferred
            callback()
        if ref not in LEGACY_SLOTS:
            self.assertEqual(start['owner_reply_scope'], 'self')
        launch(self.chat, mid)
        drain()
        finish = {k: start[k] for k in ('chat_jid', 'message_id', 'executor_token', 'epoch',
                                       'checkpoint', 'checkpoint_revision')}
        if cancel:
            result = self.catalog.call_tool(prefix + 'finish', dict(finish, cancel=True, release_lease=True))['structuredContent']
            self.assertEqual(result['reactions'], {'❌': 'accepted'})
            self.assertEqual(self.visible, [(ref, self.chat, mid, phase) for phase in ('👀', '🤔', '❌')])
            return
        result = self.catalog.call_tool(prefix + 'finish', dict(finish, text='Done', release_lease=True))['structuredContent']
        self.assertEqual(result['reactions'], {'✅': 'accepted'})
        self.assertTrue(result['lease_released'])
        self.assertEqual(self.visible, [(ref, self.chat, mid, phase) for phase in ('👀', '🤔', '✅', 'reply')])


class GroupReactions(ReactionFixture):
    chat = '120363000000000001@g.us'

    def test_secondary_owner_group(self):
        self.exercise('person-b', 'new')
        self.exercise('person-b', 'edit', cancel=True)


class LinkedReactions(ReactionFixture):
    def test_owner_terminal_cancel(self):
        for ref in SLOTS[:3]:
            with self.subTest(ref=ref):
                self.exercise(ref, 'new', cancel=True)

    def test_all_linked_accounts(self):
        for ref in SLOTS:
            for kind in ('new', 'edit', 'reaction'):
                with self.subTest(ref=ref, kind=kind):
                    self.exercise(ref, kind)

    def test_receipt_worker_unavailable_at_admission(self):
        for ref in SLOTS[:3]:
            for kind in ('new', 'edit', 'reaction'):
                with self.subTest(ref=ref, kind=kind):
                    self.exercise(ref, kind, unavailable=True)

    def test_late_receipt_cannot_replace_thinking(self):
        for kind in ('new', 'edit', 'reaction'):
            with self.subTest(kind=kind):
                self.exercise('person-b', kind, delayed=True)

    def test_uncertain_eyes_never_retried(self):
        self.fail_eyes = True
        self.exercise('person-b', 'new')


if __name__ == '__main__':
    unittest.main()
