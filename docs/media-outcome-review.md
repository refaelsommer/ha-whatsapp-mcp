# Reviewing uncertain media outcomes

Candidate-only operator workflow. It is not a Dot tool and does not grant live
WhatsApp access. Existing installations may not contain the review command.

## Preserve the original intent

Keep the account, request key and job ID from `media_begin`. After a timeout,
query the same job; do not replace the key, change the caption or switch accounts.
`verified` means queued, `dispatching` means a send may be in progress,
`succeeded` has a provider-validated receipt, and `unknown_outcome` means the
receipt is unavailable. Neither cancellation nor a missing archive entry proves
that an already-dispatched send failed.

V2 blocks a new key for the same recipient/file binding while an older delivery
is unknown. Changed filename, caption or policy does not clear that block. A
legacy unknown record without a target binding blocks new v2 admission for that
account conservatively. These records are retained across expiry, compaction and
restart. Never delete the ledger, companion tables or individual rows to retry.

## Read-only offline inspection

For an approved maintenance window, first stop/drain the account coordinator using
its normal lifecycle. This task does not authorize a live restart or outage.
Inspect only that account's private ledger directory:

```sh
python3 /media_review.py --directory /data/cloud-media/ledger --account person-a --limit 20
```

Use `person-b` for Person B's own container. For a local development fixture, run
`python3 candidates/media_review.py` with the fixture directory. Do not run this
against an unrelated account or publish its output in Git.

The command requires owner-only directory/file permissions and a released
coordinator ownership lock. It opens SQLite read-only, creates no missing files,
does not perform restart reconciliation, and reports only the selected account.
Output includes stored state counts and at most 100 unresolved job/request IDs,
sizes, expiries and whether delivery binding exists. `truncated=true` means the
review is incomplete. `recovery_required=true` identifies stored dispatch claims;
it does not rewrite them. Errors use fixed text instead of dumping database data.

The report explicitly states `automatic_resend_allowed=false` and
`permissions_changed=false`. It provides no recipient, payload, credentials or
proof of delivery. It cannot mark a job successful or unlock replacement sends.

## Evidence and next action

Within a separately authorized read scope, compare the original account and
recipient, exact provider receipt if available, send interval, sender ownership
and file metadata/hash against the WhatsApp archive. Matching content alone may
describe another identical file send. An absent entry, delayed synchronization,
or an expired/disappearing message cannot establish non-delivery.

Keep inconclusive cases unknown. Do not infer that a restart, lost HTTP response
or storage cleanup means it is safe to send again. A trusted outcome-recording
primitive, private provider and protected configuration now exist; HA entrypoint
activation remains unfinished. This inspection command cannot substitute for
that flow. Any proposed
replacement needs an explicit owner decision and appropriate current permissions,
without silently erasing the original uncertainty or its deduplication history.

Ordinary upstream write tools do not inherit the media job ledger. For a timed-out
poll, text, reaction or other upstream mutation, inspect authorized evidence first
and avoid automatic retries. This distinction must remain in Dot's instructions.

## Exact-attempt identity work in progress

The pinned WhatsApp library accepts a caller-chosen message ID through
`SendRequestExtra.ID`. The newer candidate v2 path now calculates a
`3EB0`-prefixed ID from the immutable grant fingerprint, checks provider support
in preflight, reserves that ID atomically with the dispatch claim, passes it
through the streamed WhatsApp send, and verifies the returned receipt in both
provider and coordinator. V1 continues using its original send behavior.

The companion ledger table preserves the existing transfer layout. Historical
jobs without a stored binding never gain one retroactively. Concurrent claims,
collision rejection, transaction rollback, restart/compaction preservation,
missing/duplicate/wrong provider IDs and wrong receipts are tested locally.
The lookup is a trusted internal API, not an MCP or RPC tool. These changes are
newer than the published 0.1.31 candidate and are not installed.

A v2 provider must acknowledge the exact ID in its preflight response; older
responses fail before dispatch. Older v2 clients omit the required header and
are rejected by the new provider. Upgrade coordinator and provider together.
V1 preflight and receipt schemas stay unchanged. Neither a planned ID nor a
successful preflight is evidence of delivery.

Before using this for reconciliation, implementation must:

1. Persist an account-bound ID before dispatch, atomically with the claim; reject
   collisions and preserve the binding through restart and compaction. The
   ledger and v2 controller/provider integration are implemented locally.
2. Make the media provider pass that exact ID to WhatsApp and verify the returned
   receipt. Implemented for v2; a calculated or stored ID alone is never evidence
   of a send.
3. Keep historical jobs without this binding distinguishable. Never assign a
   calculated ID retroactively to an attempt sent by older code.
4. Use a separately approved read scope to verify the exact account, recipient,
   message ID, sender ownership and attachment metadata. Expired send permission
   does not authorize an archive read.
5. Record verified evidence without erasing the original uncertain outcome. An
   absent archive entry must leave the case unresolved, with no automatic resend.

The existing replacement-intent guard remains necessary until these steps are
implemented and tested. Ordinary upstream writes remain outside this mechanism.

## Unexposed archive reconciliation candidate

A Go verifier now accepts a separate exact-message read grant and original send
declaration. It checks only the account's bound recipient/message ID, sender
ownership, original send interval, document metadata and deletion/edit/expiry.
It requires matching archived size, SHA-256, filename, MIME type and caption.
Missing or mismatched records return no evidence. A separate read window is
required even when the original send grant has expired.

Evidence means an archived outgoing attempt, not recipient delivery/read status
or independently downloaded file integrity. Output contains account, approval,
grant fingerprint, message ID and send/observation times; no recipient, media
keys, URLs or payload. Local tests cover 19 scenarios per account.

The internal `record_archive_send` ledger operation atomically records matching
fresh evidence and the previous unknown state in an audit table, then records
success with the original reserved ID. Identical retries survive restart and
compaction. Foreign, conflicting, stale and historical unbound results fail.
First recording requires evidence observed within the preceding 60 seconds.

These primitives are not exposed through MCP or RPC. Never accept their evidence
dictionary from Dot, pasted reports or tool arguments. The private provider
connection and protected read-scope configuration are locally tested; HA
entrypoint activation is still pending. The earlier
read-only review command cannot perform this mutation; neither primitive is
enabled by a live listener.

The private archive interface accepts only an empty POST to `/archive-send`,
with the exact approved read identifier and original grant fingerprint. Query
parameters, bodies, duplicate headers and alternate routes are rejected. It
returns bounded metadata through an owner-only Unix socket; there is no public
HTTP or MCP route. The Python adapter checks socket ownership/mode, a fresh read
window, account/approval/fingerprint response binding and the original durable
send identity before recording evidence. It never accepts caller-supplied
evidence or reconstructs payloads.

Synthetic Python-to-Go tests cover both accounts with matching and missing
archive records, original send grants already expired, wrong/expired fresh read
approvals, preserved unknown outcomes, exact receipts, durable audit records
and retry without a second archive read. These tests use synthetic local
archives and grant configuration; they do not approve or access live WhatsApp.

## Protected configuration and explicit lifecycle helpers

Both languages load only `archive.json` in the configured account's private
media directory. The directory must be owned by the process user with mode 0700;
the regular file must have mode 0600. Directory-relative opens reject symlinks.
Maximum file size is 16 KiB, UTF-8 only; duplicate/unknown/null fields, malformed
Unicode and mismatched accounts are rejected. Configuration contains exactly:

| Field | Meaning |
| --- | --- |
| `version` | Integer 1 |
| `job` | Original `media_` job ID followed by 32 lowercase hex digits |
| `approval` | Fresh owner-approved archive-read identifier |
| `grant` | Original ten-field immutable MediaGrant, including its account, recipient, file metadata and send window |
| `read_starts` | Fresh read-window Unix timestamp |
| `read_expires` | Exclusive expiry, at most one hour after `read_starts` |

Do not invent or reconstruct a different original grant. Its fingerprint must
match the durable job and reserved message identity. A new read approval does
not authorize a replacement send. Configuration may refer to an expired original
send grant while its separate read window is active.

`StartConfiguredArchiveRead(..., enabled)` reads this file and owns the private
`archive.sock` listener only when explicitly enabled; disabled mode touches no
configuration and inactive windows cannot start a listener. Its returned
listener must be shut down through the existing bounded lifecycle helper.
`reconcile_configured_archive(directory, account, ledger)` uses the coordinator's
already-open ledger and exact configured job; it never opens a second ledger
or bypasses its ownership lock. No existing HA entrypoint or public RPC invokes
these helpers automatically. Production activation/provisioning remains pending.

Configured A/B synthetic round trips and Go/Python parser parity pass locally.
The shared Go loader now uses direct directory-relative no-follow opens rather
than a root wrapper that accepted a symlink in the new test. The existing media
configuration symlink test now uses a valid private target, so a permissions
failure cannot mask unintended symlink following.
