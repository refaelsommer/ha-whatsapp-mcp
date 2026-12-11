"""A rejected invocation may be marked failed only with definitive delivery evidence."""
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
            opened.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
            slack_signal.post_signal('', marker, 'xoxb-fixture', 'C123', ref)
            payload = json.loads(opened.call_args.args[0].data)
            self.assertEqual(payload['text'].splitlines(), [marker, 'event_ref='+ref])
            self.assertEqual(payload['blocks'][1]['elements'][0]['text'],'event_ref='+ref)
            with self.assertRaises(ValueError):
                slack_signal.post_signal('', marker, 'xoxb-fixture', 'C123', 'not-an-event-ref')

    def test_queue_wake_obeys_optional_account_label(self):
        from worker_signals import InvocationSourceSocket
        for label, expected in [('', 'DOT-WA-INVOKE SELF'), ('invalid label', None),
                                ('PERSON_A', 'DOT-WA-INVOKE PERSON_A SELF')]:
            with self.subTest(label=label), TemporaryDirectory() as directory:
                stop = Event()
                receiver = Mock(spec=InvocationSourceSocket)
                receiver.queue_routes = {'chat':'routine'}
                receiver.accounts = Mock()
                receiver.ref, receiver.generation = 'person-a', 'fixture'
                def receive(size):
                    stop.set()
                    raise socket.timeout()
                receiver.recv.side_effect = receive
                with patch.object(slack_signal, 'post_signal') as post, patch(
                        'invocation_queue.next_wake', return_value=('1@g.us','a'*32)) as wake:
                    slack_signal.run('', 'https://hooks.slack.com/services/A/B/C', '', stop,
                                     extra='{"SELF":"1@g.us"}', event_socket=receiver,
                                     account_label=label, registry_path=Path(directory)/'registry.json')
                markers = [call.args[1] for call in post.call_args_list]
                self.assertEqual(markers, ['DOT-HA-TEST', expected] if expected else ['DOT-HA-TEST'])
                self.assertEqual(wake.call_count, int(expected is not None))

    def test_permanent_rejection(self):
        self.assertIn(([b'INVOKE:1@g.us'], True), self.exercise([slack_signal.SlackRejected()]))

    def test_rejection_after_uncertain_attempt(self):
        self.assertEqual(self.exercise([TimeoutError(), slack_signal.SlackRejected()]),
                         [([b'INVOKE:1@g.us'], False)])


if __name__ == '__main__':
    main()
