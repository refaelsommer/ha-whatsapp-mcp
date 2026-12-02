"""Optional private Slack signal publisher. No WhatsApp message content leaves HA."""
import datetime as dt
import json
import time
import urllib.parse
import urllib.request
import re

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

OPENER = urllib.request.build_opener(NoRedirect())

def valid_webhook(url):
    u = urllib.parse.urlsplit(url)
    return (u.scheme == "https" and u.netloc == "hooks.slack.com"
            and re.fullmatch(r"/services/[A-Za-z0-9]+/[A-Za-z0-9]+/[A-Za-z0-9_-]+", u.path)
            and not u.query and not u.fragment)

def post_signal(url, text, bot_token="", channel=""):
    if text not in ("DOT-HA-TEST", "DOT-WA-ACTIVITY"):
        raise ValueError("Signal text not permitted")
    if bot_token:
        if not bot_token.startswith("xoxb-") or not re.fullmatch(r"[CG][A-Z0-9]+", channel):
            raise ValueError("Invalid bot configuration")
        req = urllib.request.Request("https://slack.com/api/chat.postMessage",
            data=json.dumps({"channel": channel, "text": text}).encode(),
            headers={"Content-Type":"application/json", "Authorization":"Bearer "+bot_token})
        with OPENER.open(req, timeout=8) as response:
            if response.status != 200 or not json.loads(response.read(8192)).get("ok"):
                raise RuntimeError("Slack bot rejected signal")
        return
    if not valid_webhook(url):
        raise ValueError("Invalid Slack webhook")
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"})
    with OPENER.open(req, timeout=8) as response:
        if response.status != 200 or response.read(32).strip() != b"ok":
            raise RuntimeError("Slack rejected signal")

def rpc(token, method, params, request_id=None, session=None):
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        body["id"] = request_id
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "Authorization": "Bearer " + token}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request("http://127.0.0.1:8080/mcp", data=json.dumps(body).encode(), headers=headers)
    with OPENER.open(req, timeout=8) as response:
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("MCP response too large")
        if "event-stream" in response.headers.get("Content-Type", ""):
            data = next((line[6:] for line in data.splitlines() if line.startswith(b"data: ")), b"{}")
        result = json.loads(data) if data else {}
        if "error" in result:
            raise RuntimeError("MCP request failed")
        return result, response.headers.get("Mcp-Session-Id")

def begin_session(token):
    _, session = rpc(token, "initialize", {"protocolVersion":"2025-03-26", "capabilities": {},
        "clientInfo": {"name":"local-slack-signal", "version":"1"}}, 1)
    rpc(token, "notifications/initialized", {}, session=session)
    return session

def recent(token, jid, since, session):
    result, _ = rpc(token, "tools/call", {"name":"recent_messages",
        "arguments":{"chat_jid":jid,"since":since.isoformat().replace("+00:00","Z"),
                     "include_from_me":False,"limit":20}}, 2, session)
    r = result.get("result", {})
    if r.get("isError") or not isinstance(r.get("structuredContent"), dict):
        raise RuntimeError("MCP recent-message query failed")
    messages = [m for c in r["structuredContent"].get("chats", []) if c.get("jid") == jid
                for m in c.get("messages", []) if m.get("chat_jid") == jid and m.get("from_me") is False]
    return {(m.get("id"), m.get("timestamp")) for m in messages if m.get("id") and m.get("timestamp")}

def run(token, url, jid, stop, bot_token="", channel=""):
    # Pilot intentionally fixed to a single explicitly approved spouse conversation.
    if not (url or bot_token) or not jid:
        return
    if (not bot_token and not valid_webhook(url)) or not re.fullmatch(r"[0-9]+@s\.whatsapp\.net", jid):
        print("Slack signal disabled: invalid configuration", flush=True)
        return
    since = dt.datetime.now(dt.timezone.utc)
    pending = False
    last_sent = 0.0
    seen = set()
    session = None
    initialized = False
    try:
        post_signal(url, "DOT-HA-TEST", bot_token, channel)
        print("Slack signal test accepted", flush=True)
    except Exception:
        print("Slack signal test failed; check webhook configuration", flush=True)
    while not stop.wait(5):
        try:
            if not initialized:
                session = begin_session(token)
                initialized = True
            ids = recent(token, jid, since, session)
            if ids - seen:
                pending = True
                seen.update(ids)
            # Send generic marker only, no names, JIDs, identifiers, timestamps or text.
            # Coalesce activity and avoid flooding the private channel.
            if pending and time.monotonic() - last_sent >= 60:
                post_signal(url, "DOT-WA-ACTIVITY", bot_token, channel)
                last_sent = time.monotonic()
                pending = False
            # Overlap the scan window; prune old dedup entries.
            since = max(since, dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=60))
            seen = {(i,t) for i,t in seen if t >= since.isoformat().replace("+00:00","Z")}
        except Exception:
            # Never print URLs, tokens or message content; keep periodic fallback active.
            initialized = False
            session = None
            stop.wait(15)
