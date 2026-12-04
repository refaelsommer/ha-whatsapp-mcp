# Multi-file media coordinator candidate

Status: local candidate only. Not installed, not exposed to Dot, and not an
authorization to send. Person A and Person B use separate immutable policy
identities. Existing exact-file pilot clients retain their v1 contract.

## Implemented boundary

Explicit Python and Go v2 configuration parsers accept exactly `version: 2`,
`policy`, `quota` and `reserve`. The policy requires all nine fields: `account`,
`approval`, `recipients`, `starts`, `expires`, `max_file_bytes`,
`max_active_jobs`, `job_seconds`, `caption_prefix`. Empty caption prefix is allowed
but must be explicit. Configuration is UTF-8 JSON, bounded to 16 KiB, with no
duplicate/unknown/null fields. Account must match the supervisor's account.
Quota must cover one maximum-size file and be at most 2,000,000,000 bytes;
reserve must be 64 MiB–2,000,000,000 bytes. Policy timestamps are nonnegative
integer Unix seconds through year 9999; the policy window is at most seven days,
and each job lasts at most 24 hours when explicitly configured with
`job_seconds` (1–86400). This extended limit is published and registry-verified
in candidate 0.1.33 / 0.0.11, not installed. Earlier 0.1.32 / 0.0.10 images retain
the one-hour limit.
Existing v1 parsers reject v2 input and exact-file v1 grants remain capped at
one hour. No installed policy is changed by this implementation.
Candidate provisioning now selects the parser from the explicit version, writes
the protected configuration atomically, and sets `HA_DOT_MEDIA_PROTOCOL` from
the validated result. Disabled/failed provisioning resets protocol to v1 and
disables media. The coordinator loads the same protected file. Existing strict
v1 APIs still reject v2; there is no fallback after a v2 validation failure.

`MediaAdmissionPolicy` comes from trusted configuration. It fixes the account,
approved canonical recipients, policy interval, maximum file bytes, active-job
cap, per-job lifetime and optional caption prefix. The atomic ledger records the
first accepted time and policy fingerprint; retries cannot renew a deadline.
Each job expires at the earlier of that first acceptance plus `job_seconds`
and policy expiry. Longer staging does not extend a provider send request: each
provider operation remains bounded by the earlier of job expiry and one hour
from dispatch. The separate archive verification read window remains at most
one hour, even when the original job lasted longer.
`MediaManager` retains private file metadata only in memory and reuses the
existing exact-file controller for each admitted job.

Longer jobs reserve disk and active-job capacity for longer. Retain small
account-specific concurrency and measured free-space reserves; cancellation,
expiry, success and process exit still release payloads. Restart marks lost
staging interrupted and dispatched uncertain jobs unknown; it does not resume
bytes, extend the deadline or resend. Before downgrading to images limited to
one hour, drain/cancel jobs, retain uncertain-send evidence and restore an
explicitly reviewed compatible policy. Old parsers reject a longer policy;
never silently shorten or reinterpret it to make a rollback start.

See [transfer timing](media-transfer-budget.md) before selecting a job duration.
The 24-hour maximum is not proof of cloud throughput or 2 GB delivery.

The explicitly selected v2 Unix socket accepts `POST /v2/call`, with JSON:

```json
{
  "tool": "media_begin",
  "arguments": {
    "request_key": "stable-intent-key",
    "recipient": "31600000001@s.whatsapp.net",
    "filename": "fixture.txt",
    "mime_type": "text/plain",
    "caption": "fixture",
    "size": 35,
    "sha256": "<64 lowercase hexadecimal characters>"
  }
}
```

The number above is synthetic documentation data, not a configured recipient.
The recipient must already be in the trusted policy. AUTO alias resolution is not
implemented at this boundary. No account, approval, expiry, URL or filesystem
path is accepted from callers. Unknown fields and old v1 begin arguments fail.
The original v1 listener still uses `/call` and only accepts `request_key` for
begin; there is no implicit protocol upgrade or fallback.

Both protocols retain the short operations `media_upload_chunk` (job, offset,
canonical data_base64, sha256), `media_commit`, `media_status` and `media_cancel`
(job). A commit verifies and queues data; a background worker performs provider
I/O. A successful commit alone is not a delivery receipt. HTTP bodies remain
bounded to 384 KiB and decoded chunks to 256 KiB. Sockets require a private 0700
parent and use 0600 permissions. This is an internal interface, not a public
HTTP endpoint or a replacement for cloud authorization.

## Retry and cleanup behavior

- Reuse the same request key and identical metadata for one send intent. Changing
  metadata with the same key is denied. A different key declares a new intent;
  never create one merely because a committed request timed out.
- V2 also blocks a new key for the same account, recipient and file size/hash
  while an earlier result is unknown, including after a policy/caption/filename
  change. A queued matching job is cancelled before claim once uncertainty is
  known; while a matching dispatch is in progress it remains queued. Only a hash
  of that delivery binding is stored, not the recipient. Older uncertain records
  without this binding conservatively block new v2 admissions for that account.
  This guard does not resolve uncertainty or authorize replacement sends.
- Successful, cancelled, expired, interrupted and uncertain jobs retain durable
  outcome metadata but release payloads and in-memory private controllers.
- Restart does not reconstruct payloads or resend. Previously receiving/verified
  jobs become interrupted; dispatching jobs become unknown_outcome. Inspect and
  reconcile unknown outcomes before authorizing any replacement send.
- Multiple managers in one process may share one payload pool and its combined
  quota. V2 additionally reserves real filesystem blocks before accepting bytes,
  using Linux `posix_fallocate` (or Darwin's all-or-none preallocation in local
  tests). Independent containers on the same filesystem therefore contend for
  kernel-accounted space, without sharing private account metadata. Sparse-only
  or unsupported reservations fail admission. The free-space reserve is checked
  again after allocation, and failed admission closes the descriptor.
- This is not a global quota for unrelated HA applications. Other writers,
  filesystem faults and copy-on-write behavior can still cause later failure;
  existing terminal payload-loss handling remains required. V1's allocation
  behavior is unchanged. Descriptor closure releases the reserved blocks.
- The provider must recheck its own current permissions. Admission is not proof
  of delivery authorization at dispatch time.

## Validation and remaining integration

The v2 private provider uses `/v2/preflight` and `/v2/send`, with a bounded
Base64 declaration header, the exact grant fingerprint and a separately checked
policy fingerprint. It independently checks account, allowed recipient, file
size, caption prefix and the derived deadline, then reuses the original provider
integrity and receipt validation. The backend's recipient allowlist remains an
additional requirement. One account-wide dispatch lock covers all file grants.
The provider does not implement durable idempotency: only the coordinator may
dispatch, after claiming its ledger job. Never call this private provider as a
retry shortcut.
The explicit v2 Unix listener allows headers up to 24 KiB to carry the bounded
declaration, while the v1 limit remains 8 KiB. Integration tests use the actual
listener with a maximum UTF-8 caption whose JSON escapes exceed the old limit.

`MediaService(..., protocol='v2')` now explicitly binds an admission policy,
manager, v2 socket, background worker and v2 provider client. Protocol/scope
mismatches are rejected; the default is still v1. This lifecycle is tested with
a fake Go WhatsApp backend through the candidate provisioning, configured Go
provider startup and Python daemon. The installed HA images do not contain this
activation path yet.

The cloud endpoint registers the matching MCP `media_begin` schema. V1 accepts
only `request_key`; v2 requires the seven declaration fields shown above and
enumerates the policy's recipient set. Other job tool arguments stay the same.
Dot must inspect the discovered schema instead of guessing a protocol or
calling Unix endpoints itself. A caption is limited to 2048 UTF-8 bytes, even
though JSON Schema's character limit is only a preliminary check. The coordinator
enforces all final constraints. AUTO aliases must first be resolved through an
authorized identity tool; begin accepts the resulting canonical recipient only
when it appears in the configured scope.

Changing v1 to v2 changes the catalog digest. The approved cloud manifest must
bind the new catalog and explicitly grant the requested tools; an old v1 catalog
digest fails before endpoint exposure. Read-only backend configuration cannot
activate either write-job protocol. The legacy/default server catalog remains
unchanged. Configuration selection does not grant tools or change recipients.

Local tests exercise A/B socket requests, same-key/chunk retries, simultaneous
file admission caps, shared pool limits, foreign-job rejection, policy changes,
hash failure, expiry, lost responses, restart reconciliation and status calls
while provider I/O is blocked. RPC tests inject a provider that must never run
synchronously. Existing v1 socket tests also pass.
Cross-language tests run for A/B and check Python/Go policy and Unicode grant
fingerprints, two file streams with same-key retries, a third file through the
service socket and worker, release of payload handles and socket shutdown.
Go tests also deny malformed declarations, policy mismatch, wrong protocol,
foreign account, unauthorized recipient, excessive size/deadline, wrong caption
prefix and simultaneous dispatch across different grants.

The eight configured-flow cases (A/B × v1/v2 × successful/lost receipt) exercise
the real Python daemon and MCP SDK. Same-key/chunk/commit retries preserve one
send; lost receipt remains `unknown_outcome`. V2 can admit a separate new intent,
which the fixture cancels without sending. Shutdown leaves only the ledger.

The native workflow now includes a dedicated 12 MiB tmpfs contention fixture:
two separate processes each request 8 MiB, at most one may succeed, and both
normal release and forced death must restore free space. An uncontended retry
must succeed, so an always-deny implementation cannot pass. The first native run
denied both contenders and failed an overly strict exactly-one assertion; the
revised acceptance subsequently passed on both architectures in run 47361167499
at `68aac9a`, including uncontended admission and forced-death space restoration.
Local configured-flow tests also passed. It does
not inspect actual Pi storage or establish 2 GB transfer performance.

Still required: uncertainty reconciliation,
native validation of this revision, and
owner-approved rollout followed by independent Dot acceptance. Do not configure
the installed older images to use this contract.

## Newer source: exact-attempt send binding

The source after published 0.1.31 adds a durable v2 dispatch ID, acknowledged
in provider preflight, reserved with the send claim and passed to WhatsApp.
Both provider and coordinator verify the returned receipt against that ID.
Old/new v2 provider pairs fail preflight instead of silently sending without
this contract; upgrade the account coordinator and provider together. V1 stays
compatible. A missing receipt still means unknown outcome, with no automatic
resend. Historical jobs without bindings remain distinguishable.

Local acceptance passes 203 Python tests and all five patched Go package suites,
including A/B private provider and configured service cases. Native validation
is pending. This is not deployed or included in published 0.1.31/0.0.9.
[Recovery evidence and remaining reconciliation work](media-outcome-review.md)
explain why an ID alone does not establish delivery.
