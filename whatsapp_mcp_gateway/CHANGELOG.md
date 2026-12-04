# Changelog

## Unreleased

- Wire optional per-account approved reads into startup, catalog and dispatch; defaults remain synthetic-only. Add exact activation/rollback documentation and four config tests.

- Prepare the opt-in upstream single-chat identity patch for both account builds; not enabled or released.

- Add offline bounded HTTPS read transport with JSON/SSE and local TLS tests; single-chat identity endpoint and startup integration remain pending.

- Add an offline read-policy module and nine tests. It is not wired into the pilot or included in the image; live access remains unavailable.

- Return a structured invalid-tool error for non-string tool names instead of disconnecting the HTTP request.
- Add real HTTP acceptance coverage for both account routes: multi-chunk integrity, retries, isolation, release, expiration and request-size limits.
- Not deployed; the active synthetic acceptance pilot remains 0.0.4.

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
