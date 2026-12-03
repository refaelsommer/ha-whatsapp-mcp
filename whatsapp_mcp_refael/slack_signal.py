"""Optional private Slack signal publisher. No WhatsApp message content leaves HA."""
import json
import time
import urllib.parse
import urllib.request
import re
import socket
import os
import secrets
import tempfile
from pathlib import Path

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
    if text not in ("DOT-HA-TEST", "DOT-WA-ACTIVITY") and not re.fullmatch(r"DOT-WA-(?:ACTIVITY |INVOKE (?:[A-Z][A-Z0-9_-]{0,31} )?)[A-Z][A-Z0-9_-]{0,31}(?:,[A-Z][A-Z0-9_-]{0,31}){0,199}", text):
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

def parse_watches(jid, extra, limit=200):
    watches = {"ORTAL": jid} if jid else {}
    if extra:
        parsed = json.loads(extra)
        if not isinstance(parsed, dict) or (limit is not None and len(parsed) + len(watches) > limit):
            raise ValueError("Invalid watch map")
        for alias, chat in parsed.items():
            if alias in watches or not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", alias):
                raise ValueError("Invalid watch alias")
            watches[alias] = chat
    if any(not isinstance(chat, str) or not re.fullmatch(r"[0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|g\.us)", chat) for chat in watches.values()):
        raise ValueError("Invalid watch chat")
    if len(set(watches.values())) != len(watches):
        raise ValueError("Duplicate watch chat")
    return watches


class WatchRegistry:
    """Manual watches plus durable automatic watches, private to this account."""
    def __init__(self, watches, path, owner=None):
        self.path = Path(path)
        self.owner = owner
        try:
            stored = json.loads(self.path.read_text())
            self.automatic = parse_watches("", json.dumps(stored), limit=None)
        except FileNotFoundError:
            self.automatic = {}
        # A manually configured alias for the same chat takes precedence.
        self.invoked_chats = set(self.automatic.values())
        manual_chats = set(watches.values())
        merged = {alias: chat for alias, chat in self.automatic.items()
                  if chat not in manual_chats}
        if set(merged) & set(watches):
            raise ValueError("Automatic watch alias conflicts with manual configuration")
        merged.update(watches)
        self.lookup = {chat: alias for alias, chat in merged.items()}

    def register(self, chat):
        if chat in self.invoked_chats:
            return self.lookup[chat]
        if not re.fullmatch(r"[0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|g\.us)", chat):
            raise ValueError("Invalid watch chat")
        used = set(self.lookup.values()) | set(self.automatic)
        alias = self.lookup.get(chat)
        if alias is None:
            alias = "AUTO_" + secrets.token_hex(12).upper()
            while alias in used:
                alias = "AUTO_" + secrets.token_hex(12).upper()
        updated = {**self.automatic, alias: chat}
        # Commit to persistent /data before publishing or activating the new tag.
        fd, temporary = tempfile.mkstemp(prefix=".slack-watches-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w") as stream:
                if self.owner is not None:
                    os.fchown(stream.fileno(), *self.owner)
                json.dump(updated, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        self.automatic = updated
        self.invoked_chats.add(chat)
        self.lookup[chat] = alias
        return alias


# Edits are intentionally limited to personal/family routes. No work routes.
EDIT_LABELS = frozenset({
    "SELF", "SELF_GROUP", "ORTAL", "COUPLE", "SHOPPING", "SCHEDULE",
    "INSURANCE", "HALLEL", "REUVEN_ZOMER", "ZOMER_FAMILY",
    "EXTENDED_FAMILY", "FAMILY", "MCKAYS_PARENTS", "ZOMER_PARENTS",
    "VOUCHERS", "B_Y1", "B_YA1", "B_D2", "B_D1", "B_Z4", "B_Z_GRADE",
    "B_GAN_PARENTS", "B_GAN_STAFF", "B_TZAHARON", "B_LAVI", "B_OROT",
    "B_MINI_NOAR", "B_NOAR_Y", "B_NOAR_UPDATES", "B_TALMUD_TORAH",
})

def route_invocation(data, lookup, register=None):
    value = data.decode("ascii")
    if not value.startswith("INVOKE:"):
        return None
    chat = value[7:]
    if not re.fullmatch(r"[0-9]+(?:-[0-9]+)?@(?:s\.whatsapp\.net|g\.us)", chat):
        return None
    if chat in lookup:
        return lookup[chat]
    return register(chat) if register else None

def route_activity(data, lookup):
    value = data.decode("ascii")
    if value.startswith("EDIT:"):
        alias = lookup.get(value[5:])
        return alias if alias in EDIT_LABELS else None
    return lookup.get(value)

def run(token, url, jid, stop, bot_token="", channel="", extra="", event_socket=None, account_label="", registry_path="/data/slack-watch-chats.json", registry_owner=None):
    if not (url or bot_token) or event_socket is None:
        return
    try:
        watches = parse_watches(jid, extra)
        registry = WatchRegistry(watches, registry_path, registry_owner)
        if not bot_token and not valid_webhook(url):
            return
    except (ValueError, TypeError, OSError):
        print("Slack signal disabled: invalid configuration", flush=True)
        return
    account_label = account_label.strip().upper()
    if account_label and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", account_label):
        print("Invocation signals disabled: invalid account label", flush=True)
        account_label = None
    lookup = registry.lookup
    pending = set()
    invocations = set()
    last_invocation = -float("inf")
    last_sent = -float("inf")
    event_socket.settimeout(0.5)
    try:
        post_signal(url, "DOT-HA-TEST", bot_token, channel)
        print("Slack signal test accepted", flush=True)
    except Exception:
        print("Slack signal test failed; check webhook configuration", flush=True)
    while not stop.is_set():
        try:
            data = event_socket.recv(256)
            # Validate without registering until the durable dispatch below.
            invocation = route_invocation(data, lookup, lambda chat: chat)
            if invocation and account_label is not None:
                invocations.add(data)
            alias = route_activity(data, lookup)
            if alias:
                pending.add(alias)
        except (socket.timeout, UnicodeDecodeError):
            pass
        except OSError:
            break
        if invocations and time.monotonic() - last_invocation >= 5:
            try:
                batch = sorted(invocations)[:200]
                labels = sorted({registry.register(event.decode("ascii")[7:]) for event in batch})
                post_signal(url, "DOT-WA-INVOKE " + ((account_label + " ") if account_label else "") + ",".join(labels), bot_token, channel)
                invocations.difference_update(batch)
                last_invocation = time.monotonic()
            except Exception:
                print("Invocation delivery pending: registration or Slack delivery failed", flush=True)
                last_invocation = time.monotonic()
        if pending and time.monotonic() - last_sent >= 60:
            try:
                batch = sorted(pending)[:200]
                post_signal(url, "DOT-WA-ACTIVITY " + ",".join(batch), bot_token, channel)
                pending.difference_update(batch)
                last_sent = time.monotonic()
            except Exception:
                stop.wait(15)
    event_socket.close()
