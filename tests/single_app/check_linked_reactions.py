"""Synthetic owner reaction lifecycle through source admission and scoped MCP dispatch."""
from contextlib import nullcontext
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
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
from worker_signals import InvocationSourceSocket


class LinkedReactions(unittest.TestCase):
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
                           send_recipients=[self.chat], signal={'invocation_names': 'Example'},
                           invocation_routes={self.chat: dict(automation=key, editable=False, quote_required=True)})
            endpoints.append(bind(endpoint, profile, approvals, library, self.handlers))
        self.catalog = CloudCatalog(endpoints)
        for mock in (patch('scoped_invocation.archive_client.query', side_effect=self.verify),
                     patch('invocation_provider.READY_REACTION_GAP_SECONDS', 0),
                     patch('invocation_session.READY_REACTION_GAP_SECONDS', 0, create=True)):
            mock.start()
            self.addCleanup(mock.stop)

    def verify(self, path, ref, args):
        self.assertEqual(args['operation'], 'verify_invocation')
        self.assertEqual(args['jid'], self.chat)
        return dict(verified=True, later_message=True, source_text='Example hello')

    def dispatch(self, ref, name, args):
        mid = args.get('message_id', args.get('reply_to'))
        if name == 'check_text_send':
            value = dict(jid=self.chat, reply_chat_jid=self.chat, reply_id=mid,
                         allow_send=True, recipient_allowed=True)
        elif name == 'set_invocation_reaction':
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

    def exercise(self, ref, kind, *, delayed=False, unavailable=False):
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
        result = self.catalog.call_tool(prefix + 'finish', dict(finish, text='Done', release_lease=True))['structuredContent']
        self.assertEqual(result['reactions'], {'✅': 'accepted'})
        self.assertTrue(result['lease_released'])
        self.assertEqual(self.visible, [(ref, self.chat, mid, phase) for phase in ('👀', '🤔', '✅', 'reply')])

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
