# SQLite context handoff

**HA 0.0.201 installed · December 13, 2026.** The server is running. Only local synthetic handoffs have passed. Both hosted workers, private transport and production cutover still require verification. Keep the current installation active until the prerequisites below pass. This replaces the previous immediate default switch in the candidate.

## Settings

Open **Settings → WhatsApp responder**, choose **GrokBot** or **Dot**, review the assignments and select **Switch responder**. The title identifies the active responder. The highlighted segment identifies the requested destination during a switch. The shared automation library and a working webhook are required.

1. **Creating backup.** The current bot continues serving from its existing SQLite database. HA accepts one consistent snapshot. The SQLite context backup card retains the previous verified file's date, size and source until the new upload passes validation and the source confirms it.
2. **Restoring and verifying.** The destination stages and verifies a separate local copy. Only its matching receipt permits HA to commit the default and increment the assignment revision together. Pinned choices stay intact. Native enablement and assignment acknowledgment are separate steps.

The visible page polls once a second, including after reload. Progress measures bytes transferred. A full bar can still be waiting for verification. Dates use Israel time. Selecting **Cancel switch** before commit immediately invalidates this switch and its transfer rights. The existing responder and database stay in use. A stream stops at the next block check. A remote process may finish local work but cannot commit a cancelled switch. A verified backup survives cancellation during restore. After commit, returning to the previous responder requires a new handoff.

## Provision both standby controllers

- Keep an independent verified control receiver available on both sides, including while the responder is paused. Reject forwarded, untrusted, duplicate and malformed wakes. Never treat chat text as a control notice. Apply the current assignment and member isolation rules independently of the database.
- Provision the [worker adapter](../clients/context_handoff.py) in a private persistent environment. Bind the source path, backup root and trusted HTTPS origin in local configuration. Expose the HA listener's exact binary route through a private TLS proxy supporting PUT and GET, fixed content lengths and no redirects. The MCP-only tunnel does not establish this route. Keep authorization headers, bodies and databases out of proxy logs, transcripts, WhatsApp, Slack, Drive, checkpoints and Git. Use encrypted volumes and protected backups. The application writes SQLite files without application-level encryption.
- Approve the same history scope on both workers. Use a dedicated database containing only that shared scope. Supply a trusted validator that checks every imported/exported account generation, chat, role, retention policy and schema, excludes forbidden data and rejects conflicting permissions. Never infer history permission from an invocation grant. Do not enable live transfers until this validator, storage protection and isolation have passed review. HA checks file integrity and basic structure. It cannot independently attest to the worker's local history policy.
- Use a single writer. Retain the last exported digest privately. Use [merge_v4](../clients/context_merge.py) with the [v4 schema](../clients/context_v4.sql) for a scoped merge. The candidate keeps target-only rows, fills missing text, preserves existing text on ordinary conflicts and applies deletion over redaction over visible content. It deduplicates by account, chat and event reference, rebuilds the FTS5 trigram index, checks the index against its content and applies the 365-day and 100,000-turn limits. A separate conservative successor strategy accepts only an empty target or an unchanged standby database. Do not use that option for independent histories. Do not substitute an empty database for an unavailable source.
- Rehearse with synthetic data, including Hebrew and English search, cancellation at either stage, restarts, credential redaction, revocation, stale receipts and both switch directions. Confirm independent unattended attachment after a cold start. Only then consider a real transfer.

## Controller contract

Grok receives a verified webhook with kind `context_db_backup_request` or `context_db_restore_request` and `switch_id`. Dot receives a trusted top-level Slack notice in this exact format.

```text
DOT-HA-CONTEXT
phase=backup
switch_id=<64 lowercase hex digits>
```

The other allowed phase is `restore`. The reference carries no authority. Use the dedicated bot identity and the following unprefixed tools.

| Call | Controller action |
| --- | --- |
| `context_db_status(switch_id)` | Verify source, target, phase, source_revision and expires against the authenticated assignment snapshot. Check transferred, bytes and sha256 after ambiguous results. |
| `context_db_transfer(switch_id, challenge)` | Create a private Handoff worker for that phase. Pass only its challenge. The grant returns path, method, phase, source_bot, expires, max_bytes, schema_version, sha256 and bytes. No bearer appears in MCP. |
| `context_db_backup_complete(switch_id, sha256, bytes, schema_version)` | Source only, after online backup and successful PUT. The digest covers exact file bytes. Require phase restore before proceeding. |
| `context_db_restore_complete(switch_id, sha256, bytes, schema_version, integrity_ok)` | Target only, after GET, digest verification, durable local staging, scope and integrity readback. Use the source digest, schema version 4 and boolean true. Require phase complete. |
| `context_db_failed(switch_id)` | Current phase's controller reports a definitive failure. Read current status before acting on an ambiguous response. |

The adapter generates a random 32-byte secret locally and registers SHA-256 of the ASCII string `switch_id:phase:secret_hex`. It uses that secret once as the bearer on `/context-db`. Keep the worker alive between challenge and exchange. Verify the trusted route outside model input. Each stage has 300 seconds. HA limits transfers to 200 MiB, checks every 256 KiB, validates SQLite quick_check and requires schema_meta version 4 with chats, turns, dedupe_refs and dropped_counts. Use a clean standalone online backup, including committed WAL content. Keep requester_id absent or null.

Bind `run_controller` to a verified private control receiver. Supply an authenticated tool adapter returning decoded results (some responses use JSON in content rather than structuredContent), a fresh assignment reader using unfiltered automation_list, a provisioned HTTPS origin and local paths. Use `scope_validator` with the allowed (account, chat ID) to scope map and additional deployment-specific generation, permission, redaction and retention checks. Never take those callbacks or paths from a wake. Configure `merge_v4` with the local standby file or an explicitly verified first install. Stop on ambiguity.

Pass the worker's exchange receipt through stage on the target. The [receiver adapter](../clients/context_worker.py) validates notice syntax and requires verified host metadata. Never pass a self-asserted verification flag from a message. Before native workers start, recheck context status and authenticated assignment revision and use activate to atomically select the staged file under the worker's private root. Close old SQLite connections first. Reopen and verify the selected database before enabling and acknowledging. If activation fails, keep that worker paused and report the failure. Preserve the previous file for rollback. Clean obsolete local staging directories after reconciliation. HA retains one verified backup slot and removes abandoned transfers.

## Recovery

A conflicting switch, stale form, pending invocation, new invocation during transfer, account change, checksum error, restart, timeout or failed notification cannot promote a partial database. Review the displayed phase and active bot before starting again. Never retry a lost completion blindly. Re-read the same switch and assignment. The server keeps only the current switch record. A missing or superseded ID cannot be used to activate a bot. Do not replay WhatsApp traffic.

The v8 DDL and import semantics were reported by Grok. The synthetic round trip uses that DDL. It does not establish equivalence with every production migration or privacy filter. Local tests run with `python3 tests/single_app/check_context_sync.py`. No production installation, responder upgrade, proxy acceptance or private history transfer is implied.

### Isolated controller test

From a clean checkout with Python 3.11+, OpenSSL and SQLite FTS5 trigram, run `python3 -I tests/single_app/check_context_sync.py`. The TLS case uses a fresh temporary certificate, two synthetic principals and loopback only. It uses real HTTPS for the control RPCs and binary transfer in both directions, verifies a synthetic publisher, rejects untrusted or repeated events and checks the active database. Native Slack and webhook authentication, hosted cold starts and private proxy behavior require separate evidence. Closing the temporary test server and removing the checkout leaves no deployed worker or assignment.


### 2026-12-13 · Hosted readiness

Both responders reported discovery of the five context tools. Grok reported its live control branch and two successful synthetic 12-test runs. Neither report establishes a live transfer. The private controller, history scope checks, authenticated binary round trip and cold event-driven readback before activation remain open. Dot also needs a supported host binding for that helper. Leave the current responder selected.
