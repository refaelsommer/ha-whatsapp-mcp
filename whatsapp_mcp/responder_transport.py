"""Send a wake to the configured hosted responder without following redirects."""
from contextlib import closing
from http.client import HTTPSConnection
from hashlib import sha256
import json
import time
from urllib.parse import urlsplit

WEBHOOK_TIMEOUT_SECONDS = 8


def post_webhook(url, secret, payload):
    owner = (payload.get('kind') == 'whatsapp_invocation' and payload.get('caller_kind') == 'owner'
             and payload.get('event_ref'))
    if not owner:
        return post_prepared_webhook(url, secret, lambda: payload)
    started = time.monotonic_ns()
    trace = dict(event='owner_webhook', event_hash=sha256(owner.encode()).hexdigest()[:16],
                 started_at_ms=time.time_ns() // 1_000_000, sent_at_ms=None, http_status=None,
                 outcome='transport_error', phase='connect')
    try:
        post_prepared_webhook(url, secret, lambda: payload, owner_trace=trace)
    except OSError as exc:
        if isinstance(exc, TimeoutError):
            trace['outcome'] = 'timeout'
        # Do not accelerate credential failures, throttling, or an accepted POST.
        status = trace['http_status']
        if status is None or status in (408, 500, 502, 503, 504):
            exc.owner_transient = True
        raise
    finally:
        trace['duration_ms'] = (time.monotonic_ns() - started) // 1_000_000
        try:
            print(json.dumps(trace, separators=(',', ':')), flush=True)
        except (OSError, ValueError):
            pass  # Lost diagnostics must never turn acceptance into a retry.


def post_prepared_webhook(url, secret, prepare, *, owner_trace=None):
    """Connect before preparing a wake that may claim its event."""
    parsed = urlsplit(url)
    with closing(HTTPSConnection(parsed.hostname, timeout=WEBHOOK_TIMEOUT_SECONDS)) as conn:
        conn.connect()
        payload = prepare()
        if owner_trace is not None:
            owner_trace.update(phase='send', sent_at_ms=time.time_ns() // 1_000_000)
        conn.request('POST',parsed.path + ('?' + parsed.query if parsed.query else ''),
                     body=json.dumps(payload).encode(),headers={'Content-Type':'application/json',
                     'Authorization':'Bearer '+secret})
        if owner_trace is not None:
            owner_trace['phase'] = 'response'
        with closing(conn.getresponse()) as response:
            if owner_trace is not None:
                accepted = 200 <= response.status < 300
                owner_trace.update(http_status=response.status, outcome='accepted' if accepted else 'rejected')
            else:
                accepted = response.status == 200
            if not accepted:
                raise OSError('GrokBot webhook rejected the wake')
