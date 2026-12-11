"""Shared freshness window for invocation events, replies and general automation leases."""

INVOCATION_WINDOW_SECONDS = 30 * 60

# Per-chat owner executions renew independently of source freshness.
CHAT_LEASE_SECONDS = 5 * 60

# Expired child bookings move from Queues to bell-only review after one day.
STALE_QUEUE_DISPLAY_SECONDS = 24 * 60 * 60

# A wake may repeat while the original invocation waits to be claimed.
QUEUE_REWAKE_SECONDS = 45

# Independent retry schedule for member delivery.
MEMBER_REWAKE_SECONDS = 60
MEMBER_WAKE_POLL_SECONDS = 1
