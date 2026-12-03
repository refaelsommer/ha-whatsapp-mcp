import json
import os
import socket
import sys
import threading
import time
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'whatsapp_mcp_refael'))
import slack_signal

class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.registry_path = Path(self.temp.name) / "watches.json"

    def test_watch_mapping(self):
        watches = {f'CHAT{i}': f'{1000+i}@g.us' for i in range(199)}
        self.assertEqual(len(slack_signal.parse_watches('123@s.whatsapp.net', json.dumps(watches))), 200)
        with self.assertRaises(ValueError):
            slack_signal.parse_watches('123@s.whatsapp.net', json.dumps({**watches, 'EXTRA':'999@g.us'}))
    def test_personal_edits_only(self):
        lookup = {"123@s.whatsapp.net":"SELF", "456@g.us":"SIMPLY", "789@g.us":"SCHEDULE"}
        self.assertEqual(slack_signal.route_activity(b"EDIT:123@s.whatsapp.net", lookup), "SELF")
        self.assertEqual(slack_signal.route_activity(b"EDIT:789@g.us", lookup), "SCHEDULE")
        self.assertIsNone(slack_signal.route_activity(b"EDIT:456@g.us", lookup))
        self.assertIsNone(slack_signal.route_activity(b"EDIT:999@g.us", lookup))
        self.assertEqual(slack_signal.route_activity(b"456@g.us", lookup), "SIMPLY")

    def test_invocation_scope(self):
        lookup = {"123@s.whatsapp.net":"SELF", "456@g.us":"SIMPLY", "789@g.us":"PARLIAMENT"}
        self.assertEqual(slack_signal.route_invocation(b"INVOKE:123@s.whatsapp.net", lookup), "SELF")
        self.assertEqual(slack_signal.route_invocation(b"INVOKE:789@g.us", lookup), "PARLIAMENT")
        self.assertEqual(slack_signal.route_invocation(b"INVOKE:456@g.us", lookup), "SIMPLY")
        self.assertIsNone(slack_signal.route_invocation(b"INVOKE:999@g.us", lookup))
        self.assertIsNone(slack_signal.route_invocation(b"123@s.whatsapp.net", lookup))

    def test_invocation_dispatch(self):
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        stop = threading.Event()
        sent = []
        with patch.object(slack_signal, "post_signal", side_effect=lambda _, text, *args: sent.append(text)):
            thread = threading.Thread(target=slack_signal.run, args=("", "", "", stop, "xoxb-test", "C123", '{"SELF":"123@s.whatsapp.net","SIMPLY":"456@g.us"}', a), kwargs={"registry_path": self.registry_path}, daemon=True)
            thread.start()
            try:
                time.sleep(.1)
                b.send(b"INVOKE:123@s.whatsapp.net")
                deadline = time.monotonic() + 2
                while len(sent) < 2 and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(sent, ["DOT-HA-TEST", "DOT-WA-INVOKE SELF"])
            finally:
                stop.set(); thread.join(2); b.close()

    def test_unlisted_invocation_webhook_without_watches(self):
        url = "https://hooks.slack.com/services/TEST/TEST/TEST"
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        stop = threading.Event()
        delivered = threading.Event()
        requests = []

        def accept(request, timeout):
            requests.append(json.loads(request.data))
            if requests[-1]["text"].startswith("DOT-WA-INVOKE"):
                # Mapping must exist before the HTTP request is made.
                self.assertEqual(list(json.loads(self.registry_path.read_text()).values()), ["999@g.us"])
                delivered.set()
            from unittest.mock import MagicMock
            response = MagicMock()
            response.__enter__.return_value = response
            response.status = 200
            response.read.return_value = b"ok"
            return response

        with patch.object(slack_signal.OPENER, "open", side_effect=accept):
            thread = threading.Thread(target=slack_signal.run,
                args=("", url, "", stop),
                kwargs={"event_socket": a, "account_label": "PERSONAL_A",
                        "registry_path": self.registry_path})
            thread.start()
            try:
                b.send(b"999@g.us")  # Unwatched ordinary activity stays silent.
                b.send(b"INVOKE:999@g.us")
                self.assertTrue(delivered.wait(2))
            finally:
                stop.set(); thread.join(2); b.close()
        saved = json.loads(self.registry_path.read_text())
        alias = next(iter(saved))
        self.assertRegex(alias, r"^AUTO_[A-F0-9]{24}$")
        self.assertEqual(requests, [{"text": "DOT-HA-TEST"},
            {"text": "DOT-WA-INVOKE PERSONAL_A " + alias}])
        self.assertNotIn("999@g.us", json.dumps(requests))

    def test_invalid_invocation_events(self):
        for value in (b"INVOKE:", b"INVOKE:message text", b"INVOKE:123@g.us\n",
                      b"INVOKE:status@broadcast", b"EDIT:123@g.us"):
            with self.subTest(value=value):
                self.assertIsNone(slack_signal.route_invocation(value, {}))
        self.assertEqual(slack_signal.route_invocation(b"INVOKE:123@s.whatsapp.net", {}, lambda chat: "NEW"), "NEW")
        self.assertEqual(slack_signal.route_invocation(b"INVOKE:123-456@g.us", {}, lambda chat: "NEW"), "NEW")

    def test_registration_persists_and_enables_activity(self):
        registry = slack_signal.WatchRegistry({"SELF": "123@s.whatsapp.net"}, self.registry_path)
        alias = slack_signal.route_invocation(b"INVOKE:999@g.us", registry.lookup, registry.register)
        self.assertEqual(slack_signal.route_activity(b"999@g.us", registry.lookup), alias)
        self.assertEqual(self.registry_path.stat().st_mode & 0o777, 0o600)
        restored = slack_signal.WatchRegistry({"SELF": "123@s.whatsapp.net"}, self.registry_path)
        restored.register("123@s.whatsapp.net")  # First invocation authorizes a manual watch too.
        with patch.object(slack_signal.os, "replace", side_effect=AssertionError("Unnecessary write")):
            self.assertEqual(restored.register("999@g.us"), alias)
            self.assertEqual(restored.register("123@s.whatsapp.net"), "SELF")
            self.assertEqual(slack_signal.route_invocation(b"INVOKE:999@g.us", restored.lookup,
                             lambda chat: self.fail("Already registered")), alias)
        renamed = slack_signal.WatchRegistry({"FAMILY": "999@g.us"}, self.registry_path)
        self.assertEqual(renamed.lookup["999@g.us"], "FAMILY")

    def test_registration_failure_does_not_activate_tag(self):
        registry = slack_signal.WatchRegistry({}, self.registry_path)
        with patch.object(slack_signal.os, "replace", side_effect=OSError("Disk failure")):
            with self.assertRaises(OSError):
                registry.register("999@g.us")
        self.assertEqual(registry.lookup, {})
        self.assertFalse(self.registry_path.exists())
        self.assertEqual(list(Path(self.temp.name).iterdir()), [])
        self.assertTrue(registry.register("999@g.us").startswith("AUTO_"))

    def test_corrupt_registry_is_not_overwritten(self):
        for content in ("broken", "", "[]"):
            with self.subTest(content=content):
                self.registry_path.write_text(content)
                with self.assertRaises(ValueError):
                    slack_signal.WatchRegistry({}, self.registry_path)
                self.assertEqual(self.registry_path.read_text(), content)

    def test_automatic_registry_can_extend_full_manual_map(self):
        watches = {f"CHAT{i}": f"{1000+i}@g.us" for i in range(200)}
        registry = slack_signal.WatchRegistry(watches, self.registry_path)
        alias = registry.register("999@g.us")
        restored = slack_signal.WatchRegistry(watches, self.registry_path)
        self.assertEqual(len(restored.lookup), 201)
        self.assertEqual(restored.lookup["999@g.us"], alias)

    def test_account_registries_are_independent(self):
        a = slack_signal.WatchRegistry({}, self.registry_path)
        b = slack_signal.WatchRegistry({}, Path(self.temp.name) / "b.json")
        a.register("999@g.us")
        self.assertEqual(b.lookup, {})

    def test_edit_invocation_retry_reuses_saved_tag(self):
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        stop = threading.Event()
        delivered = threading.Event()
        attempts = []
        writes = []
        real_replace = slack_signal.os.replace

        def save(*args):
            writes.append(args)
            return real_replace(*args)

        def send(url, text, *args):
            if text.startswith("DOT-WA-INVOKE"):
                self.assertTrue(self.registry_path.exists())
                attempts.append(text)
                if len(attempts) == 1:
                    raise OSError("Slack unavailable")
                delivered.set()

        from itertools import count
        clock = count(step=6)
        with patch.object(slack_signal, "post_signal", side_effect=send), \
             patch.object(slack_signal.os, "replace", side_effect=save), \
             patch.object(slack_signal.time, "monotonic", side_effect=lambda: next(clock)):
            thread = threading.Thread(target=slack_signal.run,
                args=("", "", "", stop, "xoxb-test", "C123"),
                kwargs={"event_socket": a, "account_label": "PERSONAL_B",
                        "registry_path": self.registry_path})
            thread.start()
            try:
                # The WhatsApp edit hook emits EDIT then INVOKE for a matching edit.
                b.send(b"EDIT:999@g.us")
                b.send(b"INVOKE:999@g.us")
                self.assertTrue(delivered.wait(2))
            finally:
                stop.set(); thread.join(2); b.close()
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])
        self.assertEqual(len(writes), 1)
        self.assertTrue(attempts[0].startswith("DOT-WA-INVOKE PERSONAL_B AUTO_"))

    def test_manual_watch_is_authorized_only_when_invoked(self):
        registry = slack_signal.WatchRegistry({"FAMILY": "999@g.us"}, self.registry_path)
        self.assertFalse(self.registry_path.exists())
        self.assertEqual(slack_signal.route_activity(b"999@g.us", registry.lookup), "FAMILY")
        self.assertNotIn("999@g.us", registry.invoked_chats)
        with patch.object(slack_signal.os, "replace", wraps=os.replace) as replace:
            self.assertEqual(registry.register("999@g.us"), "FAMILY")
            self.assertEqual(registry.register("999@g.us"), "FAMILY")
            self.assertEqual(replace.call_count, 1)
        self.assertEqual(json.loads(self.registry_path.read_text()), {"FAMILY": "999@g.us"})

    def test_registry_is_readable_by_mcp_owner(self):
        registry = slack_signal.WatchRegistry({}, self.registry_path, (os.getuid(), os.getgid()))
        with patch.object(slack_signal.os, "fchown", wraps=os.fchown) as chown:
            registry.register("999@g.us")
            self.assertEqual(chown.call_count, 1)
            self.assertEqual(chown.call_args.args[1:], (os.getuid(), os.getgid()))
            registry.register("999@g.us")
            self.assertEqual(chown.call_count, 1)
        self.assertEqual(self.registry_path.stat().st_mode & 0o777, 0o600)

    def test_account_signal_implementations_match(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("slack_signal.py", "chat-aliases.patch", "typing.patch", "media-limit-fix.patch", "Dockerfile"):
            a = (root / "whatsapp_mcp_refael" / name).read_text()
            b = (root / "whatsapp_mcp_ortal" / name).read_text()
            if name == "Dockerfile":
                import re
                a = re.sub(r"main.version=0\.6\.1-ha-0\.1\.\d+", "main.version=APP_VERSION", a)
                b = re.sub(r"main.version=0\.6\.1-ha-0\.1\.\d+", "main.version=APP_VERSION", b)
            self.assertEqual(a, b)

    def test_personal_b_requires_explicit_write_allowlist(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "whatsapp_mcp_ortal" / "run.py").read_text()
        self.assertIn('allow_send = cfg.get("allow_send", False) is True and bool(recipients)', source)
        self.assertIn('HA_DOT_INVOCATION_SEND="false"', source)

    def test_configured_account_label(self):
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        stop = threading.Event()
        sent = []
        with patch.object(slack_signal, "post_signal", side_effect=lambda _, text, *args: sent.append(text)):
            thread = threading.Thread(target=slack_signal.run, args=("", "", "", stop, "xoxb-test", "C123", '{"B_Y1":"123@g.us"}', a, "PERSONAL_B"), kwargs={"registry_path": self.registry_path}, daemon=True)
            thread.start()
            try:
                time.sleep(.1)
                b.send(b"INVOKE:123@g.us")
                deadline = time.monotonic() + 2
                while len(sent) < 2 and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(sent, ["DOT-HA-TEST", "DOT-WA-INVOKE PERSONAL_B B_Y1"])
            finally:
                stop.set(); thread.join(2); b.close()

    def test_routing_and_no_disclosure(self):
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        stop = threading.Event()
        sent = []
        with patch.object(slack_signal, 'post_signal', side_effect=lambda _, text, *args: sent.append(text)):
            thread = threading.Thread(target=slack_signal.run, args=('', '', '123@s.whatsapp.net', stop, 'xoxb-test', 'C123', '{"SIMPLY":"456@g.us"}', a), kwargs={"registry_path": self.registry_path}, daemon=True)
            thread.start()
            try:
                time.sleep(.1)
                b.send(b'999@s.whatsapp.net')
                time.sleep(.1)
                self.assertEqual(sent, ['DOT-HA-TEST'])
                b.send(b'456@g.us')
                deadline = time.monotonic() + 2
                while len(sent) < 2 and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(sent, ['DOT-HA-TEST','DOT-WA-ACTIVITY SIMPLY'])
            finally:
                stop.set(); thread.join(2); b.close()
        self.assertFalse(thread.is_alive())

if __name__ == '__main__':
    unittest.main()
