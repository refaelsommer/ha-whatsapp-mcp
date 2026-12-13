"""Post validated responder signals to the configured Slack destination."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request


from http_response import read_bounded_body


POST_TIMEOUT_SECONDS = 8
MAX_API_RESPONSE_BYTES = 8192
MAX_WEBHOOK_RESPONSE_BYTES = 32


class SlackRejected(Exception):
    """Slack definitively rejected this publisher or destination."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

OPENER = urllib.request.build_opener(NoRedirect())

def valid_webhook(url):
    u = urllib.parse.urlsplit(url)
    return (u.scheme == "https" and u.netloc == "hooks.slack.com"
            and re.fullmatch(r"/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9_-]+", u.path)
            and not u.query and not u.fragment)

def post_signal(url, text, bot_token="", channel="", event_ref=None, *, assignment_revision=None, context_notice=None):
    if context_notice is not None:
        phase,sid = context_notice
        if text!='DOT-HA-CONTEXT' or phase not in ('backup','restore','verify') or not re.fullmatch('[0-9a-f]{64}',sid):
            raise ValueError('Invalid context notice')
    if context_notice is None and text not in ("DOT-HA-TEST", "DOT-HA-ASSIGNMENTS", "DOT-WA-ACTIVITY","DOT-WA-MEMBER") and not re.fullmatch(r"DOT-WA-(?:ACTIVITY |INVOKE (?:[A-Z][A-Z0-9_-]{0,31} )?)[A-Z][A-Z0-9_-]{0,31}(?:,[A-Z][A-Z0-9_-]{0,31}){0,199}", text):
        raise ValueError("Signal text not permitted")
    payload = {"text": text}
    if context_notice:
        payload['text'] += f"\nphase={phase}\nswitch_id={sid}"
    if assignment_revision is not None:
        revision = assignment_revision
        if text != "DOT-HA-ASSIGNMENTS" or type(revision) is not int or revision < 0:
            raise ValueError("Invalid assignment notice")
        payload["text"] += f"\nrevision={revision}"
    if event_ref is not None:
        if (text != "DOT-WA-MEMBER" and not text.startswith("DOT-WA-INVOKE ")) or not re.fullmatch(r'[a-f0-9]{32}', event_ref):
            raise ValueError("Invalid invocation reference")
        payload["text"] = text + "\nevent_ref=" + event_ref
        payload["blocks"] = [
            {"type":"section","text":{"type":"plain_text","text":text}},
            {"type":"context","elements":[{"type":"plain_text","text":"event_ref="+event_ref}]}]
    if bot_token:
        if not bot_token.startswith("xoxb-") or not re.fullmatch(r"[CG][A-Z0-9]+", channel):
            raise ValueError("Invalid bot configuration")
        req = urllib.request.Request("https://slack.com/api/chat.postMessage",
            data=json.dumps(dict(payload, channel=channel)).encode(),
            headers={"Content-Type":"application/json", "Authorization":"Bearer "+bot_token})
        with OPENER.open(req, timeout=POST_TIMEOUT_SECONDS) as response:
            try:
                result = json.loads(read_bounded_body(response, MAX_API_RESPONSE_BYTES))
            except (ValueError, RecursionError):
                raise RuntimeError("Invalid Slack acknowledgement") from None
            if not isinstance(result, dict):
                raise RuntimeError("Invalid Slack acknowledgement")
            if result.get("ok") is False and result.get("error") in (
                    "invalid_auth", "account_inactive", "token_revoked", "channel_not_found",
                    "not_in_channel", "is_archived", "missing_scope"):
                raise SlackRejected()
            if response.status != 200 or result.get("ok") is not True:
                raise RuntimeError("Slack bot rejected signal")
        return
    if not valid_webhook(url):
        raise ValueError("Invalid Slack webhook")
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with OPENER.open(req, timeout=POST_TIMEOUT_SECONDS) as response:
        if response.status != 200 or read_bounded_body(response, MAX_WEBHOOK_RESPONSE_BYTES).strip() != b"ok":
            raise RuntimeError("Slack rejected signal")
