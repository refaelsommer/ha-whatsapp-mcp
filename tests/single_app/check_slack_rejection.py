"""A rejected invocation may be marked failed only with definitive delivery evidence."""
from http.client import BadStatusLine, HTTPResponse
from io import BytesIO
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "whatsapp_mcp"))
import slack_signal


class SlackOutcomeTests(TestCase):
    def exercise(self, outcomes):
        event = b'INVOKE:1@g.us'
        receiver = Mock()
        stop = Event()
        receiver.recv.side_effect = [event] + [socket.timeout()] * len(outcomes)
        attempts = iter(outcomes)

        def publish(url, text, *args):
            if text.startswith('DOT-WA-INVOKE'):
                result = next(attempts)
                if receiver.recv.call_count == len(outcomes):
                    stop.set()
                if result:
                    raise result

        with TemporaryDirectory() as directory, patch.object(slack_signal, 'post_signal', publish), \
                patch.object(slack_signal.time, 'monotonic', side_effect=range(0, 1000, 10)):
            slack_signal.run('', 'https://hooks.slack.com/services/A/B/C', '', stop,
                             extra='{"SELF":"1@g.us"}', event_socket=receiver,
                             account_label='PERSON_A', registry_path=Path(directory)/'registry.json')
        return [c.args for c in receiver.delivery_result.call_args_list if c.args[0]]

    def test_reference_keeps_marker_and_has_no_private_source_fields(self):
        import json
        marker = 'DOT-WA-INVOKE PERSONAL_A SELF'
        ref = 'a' * 32
        with patch.object(slack_signal.OPENER, 'open') as opened:
            opened.return_value.__enter__.return_value.status = 200
            opened.return_value.__enter__.return_value.length = None
            opened.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
            slack_signal.post_signal('', marker, 'xoxb-fixture', 'C123', ref)
            payload = json.loads(opened.call_args.args[0].data)
            self.assertEqual(payload['text'].splitlines(), [marker, 'event_ref='+ref])
            self.assertEqual(payload['blocks'][1]['elements'][0]['text'],'event_ref='+ref)
            with self.assertRaises(ValueError):
                slack_signal.post_signal('', marker, 'xoxb-fixture', 'C123', 'not-an-event-ref')

    @staticmethod
    def queued(*scope, ticket):
        ticket.update(attempt=1, queued_ms=1000, version=0, seq=1, due=46)
        return '1@g.us', 'a'*32

    def test_queue_wake_obeys_optional_account_label(self):
        from worker_signals import InvocationSourceSocket
        for label, expected in [('', 'DOT-WA-INVOKE SELF'), ('invalid label', None),
                                ('PERSON_A', 'DOT-WA-INVOKE PERSON_A SELF')]:
            with self.subTest(label=label), TemporaryDirectory() as directory:
                stop = Event()
                receiver = Mock(spec=InvocationSourceSocket)
                receiver.queue_dirty = False
                receiver.queue_routes = {'chat':'routine'}
                receiver.accounts = Mock()
                receiver.ref, receiver.generation = 'person-a', 'fixture'
                def receive(size):
                    stop.set()
                    raise socket.timeout()
                receiver.recv.side_effect = receive
                with patch.object(slack_signal, 'post_signal') as post, patch(
                        'invocation_queue.next_wake', side_effect=self.queued) as wake, patch('invocation_queue.accept_wake', return_value=True) as accepted:
                    slack_signal.run('', 'https://hooks.slack.com/services/A/B/C', '', stop,
                                     extra='{"SELF":"1@g.us"}', event_socket=receiver,
                                     account_label=label, registry_path=Path(directory)/'registry.json')
                markers = [call.args[1] for call in post.call_args_list]
                self.assertEqual(markers, ['DOT-HA-TEST', expected] if expected else ['DOT-HA-TEST'])
                self.assertEqual(accepted.call_count, int(expected is not None))
                self.assertEqual(wake.call_count, int(expected is not None))

    def test_only_complete_slack_acknowledgements_confirm_delivery(self):
        cases = [
            (b'ok', 2, False, None),
            (b'{"ok":true}', 11, True, None),
            (b'ok', 5, False, OSError),
            (b'ok' + b' ' * 31, 33, False, OSError),
            (b'{"ok":true}', 12, True, OSError),
            (b'{"ok":"false"}', None, True, RuntimeError),
            (b'[]', None, True, RuntimeError),
            (b'{"ok":false,"error":"invalid_auth"}', None, True, slack_signal.SlackRejected),
        ]
        for body, length, bot, expected in cases:
            with self.subTest(body=body, length=length):
                length_header = b'' if length is None else f'Content-Length: {length}\r\n'.encode()
                sock = Mock()
                sock.makefile.return_value = BytesIO(b'HTTP/1.1 200 OK\r\n' + length_header + b'\r\n' + body)
                reply = HTTPResponse(sock)
                reply.begin()
                with patch.object(slack_signal.OPENER, 'open', return_value=reply) as opened:
                    def publish():
                        slack_signal.post_signal('https://hooks.slack.com/services/A/B/C', 'DOT-HA-TEST',
                                                 'xoxb-fixture' if bot else '', 'C123')
                    if expected:
                        with self.assertRaises(expected):
                            publish()
                    else:
                        publish()
                    opened.assert_called_once()

    def test_activity_failure_does_not_sleep_through_a_new_invocation(self):
        stop = Mock()
        stop.is_set.side_effect = [False, False, False, False, True]
        receiver = Mock()
        events = iter([(0, b'1@g.us'), (1, b'INVOKE:1@g.us'),
                       (slack_signal.ACTIVITY_FAILURE_WAIT_SECONDS - 1, b'1@g.us'),
                       (slack_signal.ACTIVITY_FAILURE_WAIT_SECONDS, b'1@g.us')])
        now = 0
        def receive(size):
            nonlocal now
            now, data = next(events)
            return data
        receiver.recv.side_effect = receive
        markers = []
        def publish(url, text, *args):
            markers.append(text)
            if text.startswith('DOT-WA-ACTIVITY') and len(markers) == 2:
                raise TimeoutError()
        with TemporaryDirectory() as directory, patch.object(slack_signal, 'post_signal', publish), patch.object(
                slack_signal.time, 'monotonic', side_effect=lambda: now):
            slack_signal.run('', 'https://hooks.slack.com/services/A/B/C', '', stop,
                             extra='{"SELF":"1@g.us"}', event_socket=receiver,
                             registry_path=Path(directory)/'registry.json')
        self.assertEqual(markers, ['DOT-HA-TEST', 'DOT-WA-ACTIVITY SELF', 'DOT-WA-INVOKE SELF', 'DOT-WA-ACTIVITY SELF'])
        stop.wait.assert_not_called()

    def test_broken_webhook_status_keeps_queue_publisher_running(self):
        from worker_signals import InvocationSourceSocket
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        receiver = Mock(spec=InvocationSourceSocket)
        receiver.recv.side_effect = socket.timeout
        receiver.queue_dirty = False
        receiver.queue_routes = {'1@g.us': 'responder'}
        receiver.accounts = Mock()
        receiver.ref, receiver.generation = 'person-a', 'fixture'
        with TemporaryDirectory() as directory, patch.object(slack_signal.time, 'monotonic', side_effect=range(100)), patch(
                'invocation_queue.next_wake', side_effect=self.queued), patch('invocation_queue.accept_wake', return_value=True) as accepted, patch.object(
                slack_signal, 'post_signal', side_effect=[None, BadStatusLine('invalid'), None]) as post:
            slack_signal.run('', 'https://hooks.slack.com/services/A/B/C', '', stop,
                             extra='{"SELF":"1@g.us"}', event_socket=receiver,
                             registry_path=Path(directory)/'registry.json')
        self.assertEqual([c.args[1] for c in post.call_args_list],
                         ['DOT-HA-TEST', 'DOT-WA-INVOKE SELF', 'DOT-WA-INVOKE SELF'])
        accepted.assert_called_once()
        receiver.close.assert_called_once()

    def test_permanent_rejection(self):
        self.assertIn(([b'INVOKE:1@g.us'], True), self.exercise([slack_signal.SlackRejected()]))

    def test_rejection_after_uncertain_attempt(self):
        self.assertEqual(self.exercise([TimeoutError(), slack_signal.SlackRejected()]),
                         [([b'INVOKE:1@g.us'], False)])


if __name__ == '__main__':
    main()
