"""Exercise both real Slack signal publishers with an in-memory delivery sink."""
import json
import os
from pathlib import Path
from queue import Queue
import socket
import sys
from unittest.mock import patch

sys.path.insert(0, '/app/single')
from worker_signals import SignalPublisher, validate_signal

signals = Queue()
publishers = []
try:
    with patch('slack_signal.post_signal', side_effect=lambda url, text, *args: signals.put(text)):
        for i, label in enumerate(('PERSONAL_A', 'PERSONAL_B')):
            slot = Path('/data/account-config') / ('person-a', 'person-b')[i]
            slot.mkdir(mode=0o710, parents=True, exist_ok=True)
            uid = 63000 + i
            os.chown(slot, 0, uid)
            config = dict(label=label, invocation_names='assistant',
                          webhook='https://hooks.slack.com/services/AAA/BBB/SYNTHETIC')
            validate_signal(config)
            publisher = SignalPublisher(config, slot, uid)
            publishers.append(publisher)
            assert signals.get(timeout=4) == 'DOT-HA-TEST'
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
                sender.sendto(b'INVOKE:123456789@g.us', str(publisher.path))
            signal = signals.get(timeout=8)
            registry = json.loads((slot / 'slack-watch-chats.json').read_text())
            alias, = registry
            assert registry[alias] == '123456789@g.us' and alias.startswith('AUTO_')
            assert signal == 'DOT-WA-INVOKE ' + label + ' ' + alias
        assert publishers[0].path != publishers[1].path
finally:
    for publisher in publishers:
        publisher.close()
