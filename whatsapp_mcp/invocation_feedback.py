"""Transient typing and bounded reaction workers for owner invocation feedback."""
from threading import Event, Thread
import time

from keyed_locks import KeyedLocks
from invocation_timing import TYPING_LIFETIME_SECONDS, TYPING_REFRESH_SECONDS


def start_receipt_worker(slots, callback, *args):
    if not slots.acquire(blocking=False):
        return None

    def run():
        try:
            callback(*args)
        finally:
            slots.release()

    try:
        thread = Thread(target=run, daemon=True)
        thread.start()
    except RuntimeError:
        slots.release()
        print('Invocation receipt worker unavailable', flush=True)
        return None
    return thread


class InvocationTyping:
    """Refresh only while the exact preparation remains owned and authorized."""
    def __init__(self, provider, interval=TYPING_REFRESH_SECONDS, lifetime=TYPING_LIFETIME_SECONDS):
        self.provider = provider
        self.interval = interval
        self.lifetime = lifetime
        self.chat_locks = KeyedLocks()
        self.active = {}

    def start(self, chat, action, valid):
        stop = Event()
        deadline = time.monotonic() + self.lifetime
        with self.chat_locks.for_key(chat):
            previous = self.active.get(chat)
            if previous:
                previous[1].set()
            self.active[chat] = (action, stop)
            try:
                self.provider.typing(chat, True)
            except Exception:
                self.active.pop(chat, None)
                self._stop_typing(chat)
                raise
        def refresh():
            try:
                while not stop.wait(min(self.interval, max(0, deadline - time.monotonic()))):
                    with self.chat_locks.for_key(chat):
                        if self.active.get(chat) != (action, stop) or time.monotonic() >= deadline:
                            break
                        status = valid()
                        if not status or isinstance(status, dict) and not status['verified']:
                            if isinstance(status, dict) and status.get('deleted'):
                                del self.active[chat]
                            break
                        self.provider.typing(chat, True)
            except Exception:
                # Losing the registry or the provider ends this presence refresh.
                print('Invocation typing refresh unavailable', flush=True)
            finally:
                self.finish(chat, action, expected_stop=stop)
        Thread(target=refresh, daemon=True).start()

    def finish(self, chat, action, *, silent=False, expected_stop=None):
        with self.chat_locks.for_key(chat):
            current = self.active.get(chat)
            if current and current[0] == action and (expected_stop is None or current[1] is expected_stop):
                current[1].set()
                del self.active[chat]
                if not silent:
                    self._stop_typing(chat)

    def _stop_typing(self, chat):
        # Presence cleanup cannot invalidate a receipt or hide a delivery error.
        try:
            self.provider.typing(chat, False)
        except Exception:
            print('Invocation typing cleanup unconfirmed', flush=True)
