"""Keep each account's invocation socket, alias registry and Slack credentials together."""
import json
import os
from pathlib import Path
import re
import socket
from threading import Event, Thread


def validate_signal(config):
    from slack_signal import parse_watches, valid_webhook
    if not isinstance(config, dict) or config.keys() - {
            'webhook', 'bot_token', 'channel', 'label', 'invocation_names', 'watches'}:
        raise ValueError('Invalid account signal settings')
    fields = ('webhook', 'bot_token', 'channel', 'label', 'invocation_names')
    if not all(isinstance(config.get(k, ''), str) for k in fields):
        raise ValueError('Invalid account signal field')
    if not re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}', config.get('label', '')):
        raise ValueError('Account signal label required')
    if not config.get('invocation_names', '').strip():
        raise ValueError('Invocation names required')
    bot = config.get('bot_token')
    if bot:
        if not bot.startswith('xoxb-') or not re.fullmatch(r'[CG][A-Z0-9]+', config.get('channel', '')):
            raise ValueError('Invalid Slack bot configuration')
    elif not valid_webhook(config.get('webhook', '')):
        raise ValueError('Invalid Slack webhook configuration')
    parse_watches('', json.dumps(config.get('watches', {})))


class SignalPublisher:
    def __init__(self, config, slot, uid):
        from slack_signal import run
        self.stop = Event()
        self.path = Path(slot) / 'dot-events.sock'
        # The root-owned slot directory permits only its own worker to traverse.
        if self.path.is_socket():
            self.path.unlink()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            sock.bind(str(self.path))
            os.chown(self.path, uid, uid)
            self.path.chmod(0o600)
            def publish():
                with sock:
                    run('', config.get('webhook', ''), '', self.stop, config.get('bot_token', ''),
                        config.get('channel', ''), json.dumps(config.get('watches', {})), sock,
                        config['label'], self.path.parent / 'slack-watch-chats.json', (uid, uid))
            self.thread = Thread(target=publish, daemon=True)
            self.thread.start()
        except BaseException:
            sock.close()
            raise

    def close(self):
        self.stop.set()
        self.thread.join(timeout=10)
