"""Optional private Slack signal publisher. No WhatsApp message content leaves HA."""
from http.client import HTTPException
import json
import time
import urllib.error
import re
import sqlite3
import socket
import os
import secrets
import tempfile
from pathlib import Path

from slack_transport import OPENER, SlackRejected, post_signal, valid_webhook


MAX_SIGNAL_BATCH = 200
SOCKET_POLL_SECONDS = 0.5
QUEUE_POLL_SECONDS = 1
INVOCATION_POLL_SECONDS = 5
ACTIVITY_INTERVAL_SECONDS = 60
ACTIVITY_FAILURE_WAIT_SECONDS = 15


def invocation_marker(account_label, aliases):
    fields = ['DOT-WA-INVOKE']
    if account_label:
        fields.append(account_label)
    fields.append(','.join(aliases))
    return ' '.join(fields)


def parse_watches(jid, extra, limit=MAX_SIGNAL_BATCH):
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
            return responder.publish(*routing,text,event_ref,slack,generation=getattr(event_socket,'generation',None))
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
    next_activity = -float("inf")
    event_socket.settimeout(SOCKET_POLL_SECONDS)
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
        if (account_label is not None and isinstance(event_socket, InvocationSourceSocket)
                and time.monotonic() - last_queue_poll >= QUEUE_POLL_SECONDS):
            last_queue_poll = time.monotonic()
            from invocation_queue import next_wake
            for responder in set(event_socket.queue_routes.values()):
                try:
                    item = next_wake(event_socket.accounts,responder,event_socket.ref,event_socket.generation)
                    if item:
                        chat, ref = item
                        publish(invocation_marker(account_label, [registry.register(chat)]), ref)
                except (ValueError, RuntimeError, OSError, HTTPException, SlackRejected, sqlite3.Error):
                    print("Queued invocation wake pending", flush=True)
        if dispatcher is not None and time.monotonic() - last_invocation >= INVOCATION_POLL_SECONDS:
            try:
                dispatcher.dispatch_once()
            except Exception:
                print("Durable invocation dispatch pending or requires review", flush=True)
            last_invocation = time.monotonic()
        if dispatcher is None and invocations and time.monotonic() - last_invocation >= INVOCATION_POLL_SECONDS:
            try:
                batch = sorted(invocations)[:MAX_SIGNAL_BATCH]
                labels = sorted({registry.register(event.decode("ascii")[7:]) for event in batch})
                marker = invocation_marker(account_label, labels)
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
        if pending and time.monotonic() >= next_activity:
            try:
                batch = sorted(pending)[:MAX_SIGNAL_BATCH]
                signal("DOT-WA-ACTIVITY " + ",".join(batch))
                pending.difference_update(batch)
                next_activity = time.monotonic() + ACTIVITY_INTERVAL_SECONDS
            except Exception:
                # Throttle only the activity signal. Source and queue wakes share this loop.
                delay = ACTIVITY_INTERVAL_SECONDS if dispatcher is not None else ACTIVITY_FAILURE_WAIT_SECONDS
                next_activity = time.monotonic() + delay
    event_socket.close()
