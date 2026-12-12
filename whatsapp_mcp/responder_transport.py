"""Send a wake to the configured hosted responder without following redirects."""
from contextlib import closing
from http.client import HTTPSConnection
import json
from urllib.parse import urlsplit

WEBHOOK_TIMEOUT_SECONDS = 8


def post_webhook(url, secret, payload):
    post_prepared_webhook(url, secret, lambda: payload)


def post_prepared_webhook(url, secret, prepare):
    """Connect before preparing a wake that may claim its event."""
    parsed = urlsplit(url)
    with closing(HTTPSConnection(parsed.hostname, timeout=WEBHOOK_TIMEOUT_SECONDS)) as conn:
        conn.connect()
        payload = prepare()
        conn.request('POST',parsed.path + ('?' + parsed.query if parsed.query else ''),
                     body=json.dumps(payload).encode(),headers={'Content-Type':'application/json',
                     'Authorization':'Bearer '+secret})
        with closing(conn.getresponse()) as response:
            if response.status != 200:
                raise OSError('GrokBot webhook rejected the wake')
