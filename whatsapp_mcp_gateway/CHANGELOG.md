# 0.0.8

Bounded direct media tunnel transport, verified from source b2d9f03.
No automatic media permission changes. Account apps 0.1.30 add default-disabled
upload and exact-receipt download jobs with expiry and payload cleanup.

# 0.0.7

Add per-account direct tunnel routing to separately authenticated, scoped original
MCP endpoints. Default remains pilot; switching requires old write grants disabled.
Published native images use tested source f9b4b267017ec545ae8ff40152c26eab9ea8d53e.

# 0.0.6

Optional owner-approved, expiring self-chat text grants with durable account-scoped
jobs, background execution and conservative unknown-outcome recovery. Disabled by
default; no media access or automatic recipient expansion.

# Changelog

## 0.0.5

- Add optional per-account approved read scopes, disabled by default, with startup configuration, catalog/dispatch integration and exact activation/rollback documentation.
- Add bounded verified-TLS MCP transport, account/chat/time authorization and response validation. Include local TLS and real pinned Go MCP server integration tests.
- Prepare the opt-in upstream single-chat identity tool in both account builds; no live activation.
- Return a structured error for malformed tool names instead of disconnecting requests.
- Add HTTP synthetic acceptance coverage for both routes: multi-chunk integrity, retries, isolation, release, expiration and request-size limits.
- Read scopes require explicit owner approval; defaults remain synthetic-only.

## 0.0.4

- Add six account-isolated synthetic transfer tools; no WhatsApp access.
- Bound files to 64 KiB, chunks to 4 KiB and jobs to four per account.
- Add async SHA-256 verification, safe retries, expiration and memory-only cleanup.

## 0.0.3

- Disable OAuth discovery for the health-only loopback server and poll only the MCP channel. Tunnel runtime authentication remains required.

## 0.0.2

- Wait for local health readiness before launching either tunnel client.
- Fail closed and clean up if the local server exits or fails to become ready.

## 0.0.1

- Isolated Person A/B health-only connectivity pilot.
