"""Optional private Slack signal publisher. No WhatsApp message content leaves HA."""
from http.client import HTTPException
import time
import urllib.error
import re
import sqlite3
import socket

from slack_transport import OPENER, SlackRejected, post_signal, valid_webhook
from watch_registry import CHAT_PATTERN, MAX_SIGNAL_BATCH, WatchRegistry, parse_watches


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
    if not CHAT_PATTERN.fullmatch(chat):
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
            post_signal(url, text, bot_token, channel, event_ref)
            return "dot_accepted"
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
    queue_waits = {}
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
                and (event_socket.queue_dirty or time.monotonic() - last_queue_poll >= QUEUE_POLL_SECONDS)):
            event_socket.queue_dirty = False
            last_queue_poll = time.monotonic()
            from invocation_queue import accept_wake, log_wait_changes, next_wake, retry_transient, trace_wake
            for responder in set(event_socket.queue_routes.values()):
                try:
                    scope = (event_socket.accounts, responder, event_socket.ref, event_socket.generation)
                    ticket = {}
                    item = next_wake(*scope, ticket=ticket)
                    log_wait_changes(queue_waits.setdefault(responder, {}), ticket.get("waits", {}))
                    if item:
                        chat, ref = item
                        trace_wake(ref, 'dispatch', attempt=ticket['attempt'], queued_ms=ticket['queued_ms'])
                        try:
                            outcome = publish(invocation_marker(account_label, [registry.register(chat)]), ref)
                        except OSError as exc:
                            if getattr(exc, 'owner_transient', False):
                                retry_transient(*scope, ref, ticket=ticket)
                            raise
                        if outcome in ('grok_accepted', 'dot_accepted'):
                            recorded = accept_wake(*scope, ref, ticket=ticket)
                            trace_wake(ref, outcome, recorded=recorded)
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
