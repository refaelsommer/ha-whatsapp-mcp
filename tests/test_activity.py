import json
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'whatsapp_mcp_refael'))
import slack_signal

class ActivityTests(unittest.TestCase):
    def test_watch_mapping(self):
        watches = {f'CHAT{i}': f'{1000+i}@g.us' for i in range(199)}
        self.assertEqual(len(slack_signal.parse_watches('123@s.whatsapp.net', json.dumps(watches))), 200)
        with self.assertRaises(ValueError):
            slack_signal.parse_watches('123@s.whatsapp.net', json.dumps({**watches, 'EXTRA':'999@g.us'}))
    def test_routing_and_no_disclosure(self):
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        stop = threading.Event()
        sent = []
        with patch.object(slack_signal, 'post_signal', side_effect=lambda _, text, *args: sent.append(text)):
            thread = threading.Thread(target=slack_signal.run, args=('', '', '123@s.whatsapp.net', stop, 'xoxb-test', 'C123', '{"SIMPLY":"456@g.us"}', a), daemon=True)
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
