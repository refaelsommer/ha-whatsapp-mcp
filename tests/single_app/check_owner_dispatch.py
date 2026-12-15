"""Offline owner dispatch tests with a virtual queue clock and real SQLite."""
from contextlib import closing
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts
from assignments import RESPONDER
from automation_library import AutomationLibrary
import invocation_queue as queue
from invocation_timing import QUEUE_REWAKE_SECONDS
import slack_signal
from worker_signals import InvocationSourceSocket


class QueueClock(Accounts):
    def connect(self):
        db = super().connect()
        db.create_function('unixepoch', 0, lambda: self.now)
        return db


class OwnerDispatch(unittest.TestCase):
    chat = '100@g.us'
    event = 'a' * 32

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = QueueClock(self.root)
        self.store.now = int(time.time())
        self.a = self.store.add('A', 'ga')
        self.b = self.store.add('B', 'gb')
        AutomationLibrary(self.store, [self.a, self.b])
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO responder(id,mode,url,secret) VALUES(1,'grok','https://fixture.invalid/hook','fixture')")
        self.enqueue(self.a, 'ga', self.event)

    def enqueue(self, account, generation, ref):
        with closing(self.store.connect()) as db, db:
            queue.enqueue(db, RESPONDER, account, generation, self.chat, 'action-'+ref, ref,
                          self.store.now + 1200)

    def publish(self, outcome):
        # One queue poll, then stop. The boot probe is separate from the owner POST.
        sock = Mock()
        sock.recv.side_effect = TimeoutError()
        receiver = InvocationSourceSocket(sock, self.store, self.a, 'ga', queue_routes={self.chat: RESPONDER})
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        with patch('responder_transport.HTTPSConnection') as connection:
            client = connection.return_value
            client.getresponse.side_effect = [Mock(status=200),
                outcome if isinstance(outcome, Exception) else Mock(status=outcome)]
            slack_signal.run('', '', '', stop, extra=json.dumps({'GROUP': self.chat}),
                             account_label='PERSON_A', event_socket=receiver,
                             registry_path=self.root / 'watches.json', routing=(self.store, self.a))
        return [json.loads(c.kwargs['body'])['event_ref'] for c in client.request.call_args_list
                if 'event_ref' in json.loads(c.kwargs['body'])]

    def test_new_source_bypasses_poll_delay(self):
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM invocation_queue")
            db.execute("UPDATE responder SET mode='dot'")
        stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        sock = Mock()
        sock.recv.side_effect = [TimeoutError(), f'SOURCE1 new {stamp} TEST {self.chat}'.encode()]
        receiver = InvocationSourceSocket(sock, self.store, self.a, 'ga', queue_routes={self.chat: RESPONDER})
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        with patch('slack_signal.post_signal') as slack, patch('slack_signal.time.monotonic', return_value=42):
            slack_signal.run('', '', '', stop, extra=json.dumps({'GROUP': self.chat}),
                             account_label='PERSONAL_A', event_socket=receiver,
                             registry_path=self.root / 'watches.json', routing=(self.store, self.a))
        self.assertEqual(len([c for c in slack.call_args_list if len(c.args) == 5]), 1)

    def test_accepted_is_durable_and_keeps_fifo(self):
        self.enqueue(self.a, 'ga', 'c'*32)
        self.assertEqual(self.publish(200), [self.event])
        self.store.now += 4 * QUEUE_REWAKE_SECONDS
        reopened = QueueClock(self.root)
        reopened.now = self.store.now
        self.assertIsNone(queue.next_wake(reopened, RESPONDER, self.a, 'ga'))
        with closing(reopened.connect()) as db, db:
            db.execute("INSERT INTO automation_actions VALUES(?,?,'complete','{}')",
                       (RESPONDER, 'action-'+self.event))
        self.assertEqual(queue.next_wake(reopened, RESPONDER, self.a, 'ga'), (self.chat, 'c'*32))

    def test_transient_retries_are_fast_but_bounded(self):
        for outcome, delay in [(TimeoutError(), 3), (503, 5), (503, 45)]:
            self.assertEqual(self.publish(outcome), [self.event])
            self.store.now += delay - 1
            self.assertEqual(self.publish(200), [])
            self.store.now += 1
        self.assertEqual(self.publish(200), [self.event])
        self.store.now += 90
        self.assertEqual(self.publish(200), [])

    def test_throttled_wake_is_not_accelerated(self):
        self.assertEqual(self.publish(429), [self.event])
        self.store.now += 10
        self.assertEqual(self.publish(200), [])

    def test_wait_diagnostics_distinguish_fifo_and_claim(self):
        self.enqueue(self.a, 'ga', 'c'*32)
        self.assertEqual(self.publish(200), [self.event])
        ticket = {}
        self.assertIsNone(queue.next_wake(self.store, RESPONDER, self.a, 'ga', ticket=ticket))
        self.assertEqual(ticket['waits'], {self.event: 'awaiting_claim', 'c'*32: 'predecessor'})

    def test_failed_transport_reuses_reference_until_accepted(self):
        for outcome in (TimeoutError(), 503, 202):
            self.assertEqual(self.publish(outcome), [self.event])
            self.assertIsNone(queue.next_wake(self.store, RESPONDER, self.a, 'ga'))
            self.store.now += 2 * QUEUE_REWAKE_SECONDS
        self.assertEqual(self.publish(200), [])

    def test_duplicate_enqueue_after_success_is_not_an_operator_resend(self):
        self.assertEqual(self.publish(204), [self.event])
        self.enqueue(self.a, 'ga', self.event)
        self.store.now += 2 * QUEUE_REWAKE_SECONDS
        self.assertEqual(self.publish(200), [])

    def test_late_ack_does_not_suppress_replacement_event(self):
        ticket = {}
        self.assertEqual(queue.next_wake(self.store, RESPONDER, self.a, 'ga', ticket=ticket), (self.chat, self.event))
        replacement = 'e' * 32
        with closing(self.store.connect()) as db, db:
            queue.enqueue(db, RESPONDER, self.a, 'ga', self.chat, 'action-'+self.event,
                          replacement, self.store.now + 1200)
        queue.accept_wake(self.store, RESPONDER, self.a, 'ga', self.event, ticket=ticket)
        self.assertEqual(self.publish(200), [replacement])

    def test_explicit_resend_can_reopen_only_once(self):
        self.assertEqual(self.publish(200), [self.event])
        with closing(self.store.connect()) as db:
            seq, = db.execute('SELECT seq FROM invocation_queue').fetchone()
        target = queue.resend_target(self.store, seq)
        self.assertTrue(queue.resend_trigger(self.store, *target))
        self.assertFalse(queue.resend_trigger(self.store, *target))
        self.assertEqual(self.publish(200), [self.event])
        self.store.now += 2 * QUEUE_REWAKE_SECONDS
        self.assertEqual(self.publish(200), [])

    def test_manual_resend_survives_late_ack_for_same_event(self):
        scope = (self.store, RESPONDER, self.a, 'ga')
        old, new = {}, {}
        self.assertEqual(queue.next_wake(*scope, ticket=old), (self.chat, self.event))
        target = queue.resend_target(self.store, old['seq'])
        self.assertTrue(queue.resend_trigger(self.store, *target))
        self.assertEqual(queue.next_wake(*scope, ticket=new), (self.chat, self.event))
        self.assertFalse(queue.accept_wake(*scope, self.event, ticket=old))
        self.assertTrue(queue.accept_wake(*scope, self.event, ticket=new))
        self.store.now += 2 * QUEUE_REWAKE_SECONDS
        self.assertIsNone(queue.next_wake(*scope))

    def test_dot_slack_acceptance_suppresses_automatic_rewake(self):
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE responder SET mode='dot'")
        with patch('slack_signal.post_signal') as slack:
            self.assertEqual(self.publish(200), [])
            self.store.now += 2 * QUEUE_REWAKE_SECONDS
            self.assertEqual(self.publish(200), [])
        self.assertEqual([c.args[4] for c in slack.call_args_list if len(c.args) == 5], [self.event])

    def test_expired_acceptance_does_not_block_successor(self):
        self.assertEqual(self.publish(200), [self.event])
        self.store.now += 1190
        self.enqueue(self.a, 'ga', 'd'*32)
        self.store.now += 11
        self.assertEqual(self.publish(200), ['d'*32])

    def test_wrong_scope_cannot_acknowledge_another_owner(self):
        self.enqueue(self.b, 'gb', 'b'*32)
        ticket = {}
        self.assertEqual(queue.next_wake(self.store, RESPONDER, self.a, 'ga', ticket=ticket), (self.chat, self.event))
        for responder, ref, generation in [(RESPONDER, self.b, 'gb'), (RESPONDER, self.a, 'old'),
                                            ('other', self.a, 'ga')]:
            queue.accept_wake(self.store, responder, ref, generation, self.event, ticket=ticket)
        self.store.now += 2 * QUEUE_REWAKE_SECONDS
        self.assertEqual(self.publish(200), [self.event])
        self.assertEqual(queue.next_wake(self.store, RESPONDER, self.b, 'gb'), (self.chat, 'b'*32))

    def test_journal_stops_wakes_after_lost_http_response(self):
        self.assertEqual(self.publish(TimeoutError()), [self.event])
        with closing(self.store.connect()) as db, db:
            lane = queue.lane_key(RESPONDER, self.a, 'ga', self.chat)
            db.execute('INSERT INTO invocation_lanes VALUES(?,?,?,?,?)',
                       (lane, RESPONDER, self.a, 'ga', self.chat))
            db.execute("INSERT INTO automation_actions VALUES(?,?,'reserved','{}')",
                       (lane, 'action-'+self.event))
        self.store.now += 2 * QUEUE_REWAKE_SECONDS
        self.assertEqual(self.publish(200), [])


if __name__ == '__main__':
    unittest.main()
