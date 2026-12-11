"""Optional private Slack signal publisher. No WhatsApp message content leaves HA."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import re
import sqlite3
import socket
import os
import secrets
import tempfile
from pathlib import Path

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

def post_signal(url, text, bot_token="", channel="", event_ref=None, *, assignment=None):
    if text not in ("DOT-HA-TEST", "DOT-HA-ASSIGNMENTS", "DOT-WA-ACTIVITY","DOT-WA-MEMBER") and not re.fullmatch(r"DOT-WA-(?:ACTIVITY |INVOKE (?:[A-Z][A-Z0-9_-]{0,31} )?)[A-Z][A-Z0-9_-]{0,31}(?:,[A-Z][A-Z0-9_-]{0,31}){0,199}", text):
        raise ValueError("Signal text not permitted")
    payload = {"text": text}
    if assignment is not None:
        revision, owner = assignment
        if text != "DOT-HA-ASSIGNMENTS" or type(revision) is not int or revision < 0 or owner not in ("dot","grok"):
            raise ValueError("Invalid assignment notice")
        role = "active" if owner == "dot" else "standby"
        payload["text"] += (f"\nrevision={revision} key=personal-whatsapp-assistant owner={owner} role={role}")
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
        with OPENER.open(req, timeout=8) as response:
            result = json.loads(response.read(8192))
            if result.get("ok") is False and result.get("error") in {
                    "invalid_auth", "account_inactive", "token_revoked", "channel_not_found",
                    "not_in_channel", "is_archived", "missing_scope"}:
                raise SlackRejected()
            if response.status != 200 or not result.get("ok"):
                raise RuntimeError("Slack bot rejected signal")
        return
    if not valid_webhook(url):
        raise ValueError("Invalid Slack webhook")
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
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
            # Also settle a prior rename whose directory sync was interrupted.
            # Loaded aliases must be durable before the fast registration path.
            self._sync_parent()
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

    def _sync_parent(self):
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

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
            # The mapping must survive restart before its alias reaches Slack.
            self._sync_parent()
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

def run(token, url, jid, stop, bot_token="", channel="", extra="", event_socket=None, account_label="", registry_path="/data/slack-watch-chats.json", registry_owner=None, invocation_factory=None, routing=None):
    if not (url or bot_token or routing) or event_socket is None:
        return
    try:
        watches = parse_watches(jid, extra)
        registry = WatchRegistry(watches, registry_path, registry_owner)
        if (url or not routing) and not bot_token and not valid_webhook(url):
            return
    except (ValueError, TypeError, OSError):
        print("Slack signal disabled: invalid configuration", flush=True)
        return
    account_label = account_label.strip().upper()
    if account_label and not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", account_label):
        print("Invocation signals disabled: invalid account label", flush=True)
        account_label = None
    lookup = registry.lookup
    from worker_signals import InvocationSourceSocket
    def publish(text, event_ref=None):
        def slack():
            if event_ref is None:
                return post_signal(url, text, bot_token, channel)
            return post_signal(url, text, bot_token, channel, event_ref)
        if routing:
            import responder
            return responder.publish(*routing,text,event_ref,slack)
        return slack()
    dispatcher = None
    if invocation_factory is not None:
        try:
            dispatcher = invocation_factory(registry, account_label, publish)
            if any(not callable(getattr(dispatcher, name, None)) for name in ('accept','dispatch_once','publish_signal')):
                raise ValueError()
        except Exception:
            print("Durable invocation publisher unavailable; no fallback", flush=True)
            event_socket.close()
            return
    signal = dispatcher.publish_signal if dispatcher is not None else publish
    pending = set()
    invocations = set()
    uncertain = set()
    last_invocation = -float("inf")
    last_queue_poll = -float("inf")
    last_sent = -float("inf")
    event_socket.settimeout(0.5)
    try:
        signal("DOT-HA-TEST")
        print("Slack signal test accepted", flush=True)
    except Exception:
        print("Slack signal test failed; check webhook configuration", flush=True)
    while not stop.is_set():
        try:
            data = event_socket.recv(256)
            # Validate without registering until the durable dispatch below.
            invocation = route_invocation(data, lookup, lambda chat: chat)
            if invocation and account_label is not None:
                if dispatcher is None:
                    invocations.add(data)
                else:
                    try:
                        dispatcher.accept(data)
                    except Exception:
                        print("Durable invocation queue unavailable; publisher stopped", flush=True)
                        break
            alias = route_activity(data, lookup)
            if alias:
                pending.add(alias)
        except (socket.timeout, UnicodeDecodeError):
            pass
        except OSError:
            break
        from worker_signals import InvocationSourceSocket
        if isinstance(event_socket, InvocationSourceSocket) and time.monotonic() - last_queue_poll >= 1:
            last_queue_poll = time.monotonic()
            from invocation_queue import next_wake
            for responder in set(event_socket.queue_routes.values()):
                try:
                    item = next_wake(event_socket.accounts,responder,event_socket.ref,event_socket.generation)
                    if item:
                        chat, ref = item
                        publish("DOT-WA-INVOKE " + account_label + " " + registry.register(chat), ref)
                except (ValueError, RuntimeError, OSError, SlackRejected, sqlite3.Error):
                    print("Queued invocation wake pending", flush=True)
        if dispatcher is not None and time.monotonic() - last_invocation >= 5:
            try:
                dispatcher.dispatch_once()
            except Exception:
                print("Durable invocation dispatch pending or requires review", flush=True)
            last_invocation = time.monotonic()
        if dispatcher is None and invocations and time.monotonic() - last_invocation >= 5:
            try:
                batch = sorted(invocations)[:200]
                labels = sorted({registry.register(event.decode("ascii")[7:]) for event in batch})
                marker = "DOT-WA-INVOKE " + ((account_label + " ") if account_label else "") + ",".join(labels)
                from worker_signals import InvocationSourceSocket
                event_ref = event_socket.reference_for(batch) if isinstance(event_socket, InvocationSourceSocket) else None
                publish(marker, event_ref)
                if hasattr(event_socket, 'delivery_result'):
                    event_socket.delivery_result(batch, False)
                uncertain.difference_update(batch)
                invocations.difference_update(batch)
                last_invocation = time.monotonic()
            except (SlackRejected, urllib.error.HTTPError) as error:
                rejected = isinstance(error, SlackRejected) or error.code in (400, 401, 403, 404, 410)
                if rejected and hasattr(event_socket, 'delivery_result'):
                    event_socket.delivery_result([event for event in batch if event not in uncertain], True)
                    event_socket.delivery_result(batch, False)
                    invocations.difference_update(batch)
                    uncertain.difference_update(batch)
                else:
                    uncertain.update(batch)
                last_invocation = time.monotonic()
            except Exception:
                uncertain.update(batch)
                print("Invocation delivery pending: registration or Slack delivery failed", flush=True)
                last_invocation = time.monotonic()
        if pending and time.monotonic() - last_sent >= 60:
            try:
                batch = sorted(pending)[:200]
                signal("DOT-WA-ACTIVITY " + ",".join(batch))
                pending.difference_update(batch)
                last_sent = time.monotonic()
            except Exception:
                if dispatcher is not None:
                    # Keep accepting durable invocations during maintenance;
                    # throttle only this best-effort activity probe.
                    last_sent = time.monotonic()
                else:
                    stop.wait(15)
    event_socket.close()
