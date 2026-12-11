"""Short-lived process locks for operations that must serialize only on the same key."""
from threading import Lock
from weakref import WeakValueDictionary


class KeyedLocks:
    def __init__(self):
        self._guard = Lock()
        self._locks = WeakValueDictionary()

    def for_key(self, key):
        with self._guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = self._locks[key] = Lock()
            return lock
