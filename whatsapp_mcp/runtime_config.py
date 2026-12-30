"""Process, routing and timing configuration for the single-app runtime."""

from pathlib import Path
import re


def installed_version():
    manifest = Path(__file__).with_name("config.yaml").read_text(encoding="utf-8")
    return re.search(r'^version: "(\d+\.\d+\.\d+)"$', manifest, re.MULTILINE).group(1)


# Release policy. No dashboard, environment or caller override.
GROUP_WRITES_ENABLED = False
GROUP_WRITE_OPS = ('create_group', 'add_group_members', 'defer_request', 'resolve_group', 'group_source')
GROUP_STOP = 'Group creation and participant additions are disabled for every account. Do not retry, resume or use another route.'


def group_writes_disabled():
    from tool_failures import failure
    return failure('GROUP_WRITES_DISABLED', GROUP_STOP, next_step=GROUP_STOP, automatic_retry=False)


DASHBOARD_PORT = 8100
SHARED_MCP_PORT = 18120
CODEX_MCP_PORT = 18121
GROK_MCP_PORT = 18122

MAX_WORKER_POLICY_BYTES = 64 * 1024
MAX_DYNAMIC_OWNER_CHATS = 64  # Warm invocation routes per account, independent of directory size.
POLICY_REFRESH_SECONDS = 5
WORKER_POLL_SECONDS = 0.5
ADMIN_STDIN_STOP_POLL_SECONDS = 0.5
PROCESS_SHUTDOWN_SECONDS = 10
MEDIA_DRAIN_SECONDS = 35
POLICY_RELOAD_SHUTDOWN_SECONDS = 15
UNPAIRED_CHECK_SECONDS = 5
PROCESS_STABLE_SECONDS = 60
WORKER_MAX_BACKOFF_EXPONENT = 6
TUNNEL_INITIAL_RETRY_SECONDS = 1
TUNNEL_MAX_RETRY_SECONDS = 60

WORKER_IDENTITY_TIMEOUT_SECONDS = 0.5
WORKER_IDENTITY_POLL_SECONDS = 0.02


# Slot order is persistent: both process isolation and worker routing depend on it.
SLOTS = tuple('person-' + key for key in 'abcdefghij')
LEGACY_SLOTS = SLOTS[:2]
FIRST_WORKER_PORT = 18100
FIRST_WORKER_UID = 63000
TUNNEL_UID = 62999


def worker_uid(ref):
    return FIRST_WORKER_UID + SLOTS.index(ref)


def worker_port(ref):
    return FIRST_WORKER_PORT + SLOTS.index(ref)

# SQLite context handoff and dashboard polling.
CONTEXT_PHASE_SECONDS = 5 * 60
CONTEXT_BACKUP_POLL_SECONDS = 60
MAX_BACKUP_HOURS = 365 * 24
CONTEXT_REQUEST_RETENTION_SECONDS = 30 * 86400
CONTEXT_IO_TIMEOUT_SECONDS = 15
CONTEXT_PROGRESS_BYTES = 1024 * 1024
CONTEXT_HEALTH_POLL_MS = 30_000
CONTEXT_POLL_MS = 1000
CONTEXT_POLL_TIMEOUT_MS = 5000
