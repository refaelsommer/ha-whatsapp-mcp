"""Shared freshness window for invocation events, replies and general automation leases."""

INVOCATION_WINDOW_SECONDS = 30 * 60

# Per-chat owner executions renew independently of source freshness.
CHAT_LEASE_SECONDS = 5 * 60
