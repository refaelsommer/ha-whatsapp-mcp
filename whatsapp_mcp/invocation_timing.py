"""Shared freshness window for invocation events, replies and general automation leases."""

import time
from threading import Lock

INVOCATION_WINDOW_SECONDS = 30 * 60

# Per-chat owner executions renew independently of source freshness.
CHAT_LEASE_SECONDS = 5 * 60

# Expired child bookings move from Queues to bell-only review after one day.
STALE_QUEUE_DISPLAY_SECONDS = 24 * 60 * 60

# Recover an owner wake only while transport acceptance is unconfirmed.
QUEUE_REWAKE_SECONDS = 45
OWNER_TRANSIENT_RETRY_SECONDS = (3, 5)
MAX_WAKE_WAIT_TRACES = 64
ROUTE_ACTIVATION_REWAKE_SECONDS = 8

# Per-account limits on background reaction checks.
OWNER_RECEIPT_WORKERS = 8
APPROVAL_RECEIPT_WORKERS = 4

# WhatsApp presence and reaction timing.
TYPING_REFRESH_SECONDS = 4
TYPING_LIFETIME_SECONDS = 90
REACTION_PROOF_TTL_SECONDS = 15
READY_REACTION_GAP_SECONDS = 0.55

# Independent retry schedule for member delivery.
MEMBER_REWAKE_SECONDS = 60
MEMBER_WAKE_POLL_SECONDS = 1
# A stopped publisher must not hold a fresh event waiting for its eyes reaction.
MEMBER_FEEDBACK_WAIT_SECONDS = 60

# Queued owner replies and their private receipt lookup.
FINISH_STATUS_WAIT_MAX_SECONDS = 15
FINISH_STATUS_POLL_SECONDS = 0.25
FINISH_WORKER_POLL_SECONDS = 1
FINISH_RECEIPT_RETENTION_SECONDS = 7 * 24 * 60 * 60


def wait_after_reaction(completed=None):
    """Use the same minimum interval for owner replies and approved chat writes."""
    remaining = READY_REACTION_GAP_SECONDS
    if completed is not None:
        remaining -= time.monotonic() - completed
    if remaining > 0:
        time.sleep(remaining)


class ReactionTimes:
    """Share only recent dispatch times across endpoints in this gateway process."""
    def __init__(self):
        self.lock = Lock()
        self.recent = {}

    def record(self, binding):
        with self.lock:
            now = time.monotonic()
            self.recent = {key: stamp for key, stamp in self.recent.items()
                           if now - stamp < READY_REACTION_GAP_SECONDS}
            self.recent[binding] = now

    def before_reply(self, binding):
        with self.lock:
            stamp = self.recent.pop(binding, None)
        if stamp is not None:
            wait_after_reaction(stamp)


approved_reactions = ReactionTimes()
