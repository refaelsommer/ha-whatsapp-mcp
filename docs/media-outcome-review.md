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
sizes, expiries, whether delivery binding exists and any originally reserved
`planned_message_id`. A planned ID is not a receipt. `truncated=true` means the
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
primitive, private provider and protected configuration now exist. The candidate
HA entrypoint wires them behind default-off options. This inspection command
cannot substitute for that flow. Any proposed replacement needs an explicit owner decision and appropriate current permissions,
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
connection and protected read-scope configuration are locally tested; the candidate HA
entrypoint is wired behind default-off options. The earlier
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
or bypasses its ownership lock. The generated candidate HA entrypoint can invoke these helpers only with the
explicit options below. No public RPC accepts archive evidence. Installed apps
and published 0.1.31 images do not include this newer source.

Configured A/B synthetic round trips and Go/Python parser parity pass locally.
The shared Go loader now uses direct directory-relative no-follow opens rather
than a root wrapper that accepted a symlink in the new test. The existing media
configuration symlink test now uses a valid private target, so a permissions
failure cannot mask unintended symlink following.

## Candidate HA options and bounded recovery

The generated account candidate adds `cloud_archive_enabled` (default `false`)
and `cloud_archive_config` (default empty). The second option contains the exact
six-field configuration above. Enabling it requires a fresh owner-approved read
scope and the existing media coordinator's supervisor ownership. It does not
enable media sending, expand `allowed_recipients` or expose a new public tool.
Existing `cloud_media_enabled` provisioning must already succeed. The archive
flow cannot independently bypass that coordinator or open a competing ledger.

At startup the supervisor clears inherited archive activation, validates the
account and active read window, atomically writes private `archive.json`, and
recovers only a verified stale private socket while holding its existing owner
lock. The Go backend starts the private reader; the Python child receives only
an explicit `--archive-reconcile` switch, not the configuration or credentials
in environment variables. Disabled or invalid archive options retain existing
WhatsApp and media services.

The daemon polls local job state and never reads the archive while a send is
receiving, verified or dispatching. For a bound unknown outcome it makes at most
three archive attempts, at least five seconds apart. Success, expiry or final
failure stops further attempts for that process. Missing records remain unknown;
no payload is recreated and no send is issued. A process restart may repeat the
bounded read checks within the same still-active approved window, but a resolved
job needs no new archive read. Shutdown retains the existing bounded drain and
ledger ownership order.

Dot uses only currently authorized status tools to observe a resolved receipt;
archive configuration does not itself authorize any MCP status query or extend
a cloud grant. If evidence remains unavailable, keep the original job unknown
and request a separately reviewed recovery scope when the owner is available.
Do not clear audit records or use a new request key to bypass uncertainty.

## Review of retained identities and reconciliation history

The offline review now includes `reconciliations`, `reconciliation_count` and
`reconciliations_truncated`. At most the requested limit (maximum 100) of the
selected account's newest reconciliation records is returned, separately from
the bounded unresolved list. Each entry contains job ID, original unknown state,
current succeeded state, receipt and send/observation/recording timestamps. It
does not return approval text, original declaration, recipient, filenames,
captions, private media references or another account's records.

These are stored audit records, not a fresh WhatsApp verification. The review
uses a read-only transaction, checks stored identity consistency, never migrates
older databases and does not perform restart recovery. Older schemas lacking
identity/audit tables report no planned identity and an empty reconciliation
list. Tests verify unchanged database bytes, account isolation, output limits
and retained audit evidence after compaction.

Payload release and metadata retention are separate. The candidate ledger retains
retry keys, fingerprints, reserved IDs, receipts and audit evidence beyond expiry.
Completed jobs whose grant expired at least 30 days ago are marked in a separate
retirement table on new admission. They stop counting against the default 10,000
admission records, but remain readable and preserve exact retry protection.
Unknown and in-flight outcomes never retire. The separate default 100,000 total
retained-record cap still fails closed; retries are checked before either cap.
Both limits are global to that ledger, not per account.

This is accounting retirement, not deletion or disk-space recovery. Compaction
preserves all records. Older binaries ignore the retirement table and enforce
their original total-row admission cap, failing closed. Tests cover the age
boundary, unknown outcomes, successful retry receipts, restart, compaction,
single-use approval protection and the hard retained cap. Automatic deletion
remains unsupported: it would require durable replacement tombstones. Never
remove the ledger or companion tables to recover capacity. This source change
is not in the published 0.1.31 images and has not been deployed to HA.
