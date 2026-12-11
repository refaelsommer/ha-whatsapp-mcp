"""Listener ports and polling intervals for the single-app runtime."""

DASHBOARD_PORT = 8100
SHARED_MCP_PORT = 18120
CODEX_MCP_PORT = 18121
GROK_MCP_PORT = 18122

POLICY_REFRESH_SECONDS = 5
WORKER_POLL_SECONDS = 0.5


# Slot order is persistent: both process isolation and worker routing depend on it.
SLOTS = tuple('person-' + key for key in 'abcdefghij')
FIRST_WORKER_PORT = 18100
FIRST_WORKER_UID = 63000
TUNNEL_UID = 62999


def worker_uid(ref):
    return FIRST_WORKER_UID + SLOTS.index(ref)


def worker_port(ref):
    return FIRST_WORKER_PORT + SLOTS.index(ref)
