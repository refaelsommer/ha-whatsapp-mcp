# Cloud media — current contract and remaining acceptance

## Current status

**Candidate only; no live cloud media permission or deployment.** Both account
build contexts include the same opt-in implementation. Installed accounts remain
0.1.29 with gateway 0.0.7. The separately approved original-tool read window was
renewed by the owner for 2026-12-04T12:18:18Z–13:18:18Z. It grants no media access.
Do not infer media authorization from installation, discovery or this document.

The candidate's complete local path passes for Person A and Person B: real MCP
client → Go tool bridge → Python coordinator/ledger/worker → private Go provider
→ fake WhatsApp streaming implementation. Each account passed 512 KiB uploads,
identical chunk/begin/commit retries, success and lost-confirmation outcomes,
one dispatch, matching bytes, receipt checks and graceful payload/socket cleanup.
The single-use fix also rejects a different request key for the same file grant.

| Evidence | Proven scope |
| --- | --- |
| Current local tests | 144 Python tests; five pinned-source Go package suites. Fake WhatsApp only. |
| [Native run 47330612157](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47330612157), source `b3f2425` | ARM64 and AMD64 passed, including both account images, gateway, real tunnel integration and TLS route checks. Predates the single-use fix. |
| [Native run 47331551494](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47331551494), source `19bd206` | ARM64 and AMD64 passed: single-use fix, both account images and media-sized/interrupted TLS upload checks. |
| Independent Dot media acceptance | Not performed. Previous synthetic 31-byte/12,288-byte tests do not prove this media path. |
| Live delivery / large files / HA-wide cleanup | Not proved by local or native fake-provider tests. |

## Account-local coordinator connection (offline)

Each existing account container owns its Go WhatsApp process and one unprivileged
Python media process. The gateway continues supervising the existing private
tunnels. This adds **no container, public port or separate cloud connection**.

The account Go MCP server exposes job tools only on its explicitly configured
cloud server. It contacts `/data/cloud-media/rpc.sock`; the Python worker streams
to `/data/cloud-media/provider.sock`. Both sockets are owner-only under a 0700
directory. No tool caller supplies socket paths, URLs, credentials, accounts or
recipients. The media child receives no MCP or tunnel credentials.

Registration happens before full-catalog manifest validation. Adding these tools
changes the catalog digest and requires a matching reviewed cloud policy. A
read-only backend rejects activation. The legacy MCP server/catalog is separate.
Media startup failure disables the attempted cloud route rather than falling
back to a legacy credential. Ordinary WhatsApp and Slack invocation handling stay
separate from this candidate media lifecycle.

## Dot tool contract — available only after approved activation

Discover the actual account-qualified runtime names and schemas. Expected suffixes
are below; their presence is not permission to send an unspecified file. Never
fall back to the Mac or a different account when a cloud tool is unavailable.

| Suffix | Required arguments | Result / meaning |
| --- | --- | --- |
| `media_begin` | `request_key` string, 1–128 characters; use letters, digits, `_` or `-` | Returns `job`, `state`, `size`, `sha256`, `expires`, `receipt`. Saves the single job for the exact approved file. |
| `media_upload_chunk` | `job`, integer `offset`, canonical `data_base64`, lowercase 64-hex `sha256` for this chunk | Returns `received`, `size`, `ready`. At most 262,144 decoded bytes per call. |
| `media_commit` | `job` | Verifies complete size/hash and makes the job eligible for the worker. `verified` or `dispatching` is **not delivery**. |
| `media_status` | `job` | Returns the durable job fields above. `succeeded` includes a verified provider receipt; `unknown_outcome` does not assert delivery or failure. |
| `media_cancel` | `job` | Cancels only before dispatch. During dispatch it returns the current state; it cannot undo a WhatsApp send. |

Example upload arguments (placeholders must be filled from actual fixture bytes):

```json
{
  "job": "<job returned by this account>",
  "offset": 0,
  "data_base64": "<canonical base64 of this bounded chunk>",
  "sha256": "<SHA-256 of decoded chunk bytes>"
}
```

Offsets count decoded bytes. Use the returned `received` after each upload. An
identical retry at an already received offset is accepted without adding bytes;
conflicting data, gaps and overflow are rejected. Never put a whole large file in
one base64 argument. The candidate JSON body bound is 384 KiB; the existing Nginx
route remains capped at 1 MiB. These are code limits, not measured Dot limits.

Save the **account, approval, request key and returned job ID** in durable task
state before uploading. On a timeout, query that same job; do not switch accounts,
create a new key or assume the send failed. One exact-file approval permits one
job. Even a cancelled/interrupted job requires a new explicit approval for a new
transfer attempt. This bounds acceptance testing; general-purpose production
media authorization is still a separate design/acceptance gate.

States are `receiving`, `verified`, `dispatching`, `succeeded`, `unknown_outcome`,
`cancelled`, `expired`, and `interrupted`. A restart loses ephemeral payloads:
receiving/verified jobs become interrupted; a dispatch claim becomes unknown.
Successful/unknown records survive payload cleanup. Do not replay an unknown send.
A reviewed reconciliation operation is still required before production use.
Cloud permission expiry may prevent status calls even though the ledger remains;
report expiry instead of renewing access or changing credentials yourself.

## Exact-file approval and HA configuration

Candidate-only options:

- `cloud_media_enabled`: defaults to `false`.
- `cloud_media_config`: defaults to an empty string; contains the exact version-1
  JSON envelope below. Keep private values out of prompts, logs and Git.

The envelope has exactly `version`, `grant`, `quota`, and `reserve`:

| Field | Required value |
| --- | --- |
| `version` | Integer `1`. |
| `grant.account` | Fixed supervisor account identity, e.g. `person-a` or `person-b`. |
| `grant.approval` | Unique owner-approved identifier. |
| `grant.recipient` | Exact canonical PN/group JID already eligible under server policy. |
| `grant.filename`, `grant.mime_type`, `grant.caption` | Exact approved ASCII basename, MIME type and UTF-8 caption. |
| `grant.size`, `grant.sha256` | Nonempty file size in bytes and full lowercase SHA-256. |
| `grant.starts`, `grant.expires` | Unix seconds; interval at most one hour. No automatic renewal. |
| `quota` | Integer per-process bytes, at least the file size, at most 2,000,000,000. |
| `reserve` | Integer free-disk reserve from 64 MiB through 2,000,000,000 bytes. |

The parent requires cloud readiness and existing `allow_send=true`, validates the
fixed account, and atomically provisions a regular 0600 `media.json` in the private
service directory. Go and Python reject unknown/duplicate/null/missing fields,
wrong accounts, symlinks, unsafe modes and invalid sizes. They derive the same
fingerprint over every approved file/destination field, including Unicode captions.
Both snapshot the immutable grant; editing its file is not hot authorization.
Provisioning does not change recipient lists, aliases, tokens or tunnel identities.

## Dispatch, shutdown and cleanup

Before claiming a send, the worker checks its grant and the provider's current
recipient policy. It durably records the dispatch claim before calling WhatsApp.
The Go provider repeats the exact-grant/recipient check, requires exact length,
checks SHA-256 while streaming, and verifies the receipt belongs to the intended
chat and is from this account. Network/deadline/integrity/receipt failures after
claim become unknown; they are not automatically replayed.

Payloads use immediately unlinked temporary descriptors. The ledger contains only
job/account/request/fingerprint/size/hash/expiry/state/receipt metadata—not payload
bytes, captions, tokens or URLs. The private approval file separately contains the
approved filename/caption/recipient and must have an explicit retirement policy.
The existing WhatsApp archive also retains normal message metadata.

Shutdown stops admission first, drains the media child, then stops WhatsApp and
releases supervisor ownership. An undrained send keeps its ledger claim. Process
exit releases payload descriptors, and restart reconciles the claim as unknown.
The supervisor holds an exclusive lock; startup removes only its owned 0600 socket
that demonstrably has no listener. Live listeners, symlinks and unexpected files
are preserved. A failed media child is reported without blind restart.

Local tests show no payload pathname after success, uncertainty, cancellation,
expiry and abrupt payload-process death. They do not prove secure disk erasure,
swap behavior, HA backup exclusion, or native Supervisor shutdown timing. Native
cleanup must inspect account/gateway/HA storage and proxy temporary paths.

## Existing media paths and practical limits

| Path | Current source behavior | Remaining gap |
| --- | --- | --- |
| Legacy `send_media(source_url=...)` | Public HTTPS; documents up to 2,000,000,000 bytes, other kinds 16 MiB; synchronous, one stream/account, one-hour bound; encrypted spool immediately unlinked. | Dot has not verified an eligible direct HTTPS Library URL. No production async outcome tracking on this legacy call. |
| Legacy incoming `/media-download` | Authenticated exact archived message; up to 800 MiB, 20-minute bound, one download/account. | Existing deployed temporary download file has a name until completion/restart cleanup. |
| Incoming cleanup candidate | `candidates/media-download-cleanup.patch` immediately unlinks before writing; descriptor/failure/process-death tests pass. | Not packaged/deployed; no cloud download job API yet. |
| New outgoing job candidate | Bounded MCP chunks, durable jobs, single-use exact-file approval, private streaming provider. | Independent Dot transport, native storage checks and live delivery pending. |

Do not advertise symmetric 2 GB support. At 256 KiB, a 2 GB file needs roughly
7,630 upload calls, excluding retries/control calls. Tool overhead, model/runtime
handling and a one-hour approval window may make this impractical. Measure the
actual cloud path; do not assume passing 512 KiB locally establishes usability.
A separate authenticated streaming channel may be needed, but any new exposure
must be designed and approved rather than silently introducing a public file host.

Per-process quotas do not reserve shared Pi disk across accounts. Large-file
acceptance must account for source payload plus encrypted upload spool, concurrent
accounts, current free space and the configured reserve. This remains open.

## Next acceptance gates

1. Select and verify immutable release artifacts from the tested source before
   deployment. Native 256 KiB TLS chunk integrity, oversized declaration rejection
   and interrupted-upload temporary-file cleanup passed for both account images
   on ARM64 and AMD64; these are disposable-container tests, not live HA inspection.
2. Obtain the outstanding independent Dot original-tool read result (or explicitly
   approve a new bounded window if it expired). Do not reuse expired approval.
3. Before enabling live media, agree exact harmless fixture bytes/hash, account,
   recipient, caption, expiry and rollback. Verify Dot can produce and upload the
   bounded bytes through its actual cloud runtime. No personal document needed.
4. Under explicit owner approval, deploy tested images and matching catalog/file
   policies; discover the five exact runtime tools; test one small document per
   account, retries, isolation, receipts and cleanup. No broader recipients.
5. Implement and independently test incoming download jobs, authenticated chunks,
   release/expiry and hashes. Keep current 800 MiB incoming bound explicit.
6. Test restart, process/network interruption, revocation, expired grants and
   reconciliation. Inspect all native storage/temp paths, including proxy buffers.
7. Measure progressively larger files and the requested 2 GB outgoing document,
   shared-disk headroom and practical transfer duration. Record limiting layers.
8. Complete physical Mac-off invocation/edited-message → Slack wake → Dot → correct
   approved chat, full tool parity, emoji/quote/reaction acceptance and final docs.

Reproduce local Go media acceptance with:

```sh
python3 tests/integration/run_cloud_read.py --cloud-scope --media-bridge --go /path/to/go
python3 -m unittest discover -s tests -q
```

None of these offline/native checks authorizes a live send or marks the overall
migration complete. Earlier implementation history remains in Git.

## Incoming attachment fetcher candidate

`candidates/media-bridge/media_download.go` now provides an offline-tested
background fetcher bound to an account, exact archived chat/message, expiry and
size ceiling (at most the existing 800 MiB incoming limit). It validates the
source before and after fetching, computes SHA-256, and accepts only an unlinked
regular temporary file. Failures close the descriptor and clean an owned legacy
temporary pathname. Successful callers must close the descriptor on release or
expiry. This is not yet an exposed MCP download job API.

Targeted pinned-upstream Go tests passed for both account configurations: fixture
bytes/hash, wrong-account rejection, missing/disappeared source, corrupt hash,
oversize payload, named-file rejection, deletion and grant expiry during fetch.
Each failure scenario uses its own store and verifies that it exercised the
backend and left neither an open descriptor nor a named payload. These are
synthetic tests, not live WhatsApp downloads or production disk-cleanup evidence.

The companion `media_download_jobs.go` now owns one in-memory job per exact-source
approval. Begin returns queued immediately; a background fetch verifies the
payload before ready. A repeated request key returns the same job; a different
key cannot reuse the approval. Trusted routing supplies the account identity.
Chunk reads are bounded to 256 KiB, include SHA-256, next offset and EOF, and
recheck source deletion, disappearing-message expiry and the fetched source
version before disclosing bytes. The private in-memory version binds the media
reference hash, edit timestamp, media kind and expiry; it is not serialized in
MCP metadata. A changed version revokes the job and closes its descriptor.
Retrying that job does not silently fetch a replacement attachment.
Release is idempotent and cancels a queued worker or closes a ready descriptor.
Grant expiry closes ready payloads automatically without requiring a polling
call. Shutdown closes admission, cancels work and waits up to its caller's deadline.
Terminal responses omit file metadata and never automatically fetch again.

Full pinned Go integration passed with the cleanup patch: both account round
trips, retry hashes, wrong-account begin/status/read/release rejection, source
revocation, edits between chunk reads, release during fetch, double release,
and automatic expiry cleanup.
These are direct candidate API tests; they do not prove authenticated remote MCP
exposure. Jobs are process-local and cannot be recovered after restart.

Pending: HA provisioning and native startup validation,
durable interruption reporting, packaging the incoming cleanup patch, native validation, and explicitly approved
independent Dot acceptance. No live download access was enabled.

## Storage-pressure handling (offline candidate)

Payload admission counts outstanding, not-yet-written bytes of other jobs in
the same pool against observed free disk space. Each new chunk also checks the
configured free-space reserve immediately before writing. Disk exhaustion or
full-file hash failure closes the temporary payload and cancels the durable job.
An identical begin retry returns that cancelled job; it does not allocate a new
payload or send anything. A malformed/conflicting chunk retry alone does not
destroy a valid upload.

The 140-test Python suite passed, including simulated space consumption after
begin, pending allocation admission, descriptor cleanup, terminal job state and
zero provider sends. These checks do not reserve disk blocks across separate
containers and cannot prevent another process from consuming space between the
check and write. Shared storage budgeting and encrypted upload spool headroom
remain production gates before large-file acceptance.

## Candidate MCP download interface (not live)

`RegisterDownloadJobTools` adds four tools only when explicitly passed an
approved job manager. A nil manager leaves the catalog unchanged. The future
startup path must register these only on the authenticated cloud server before
exact catalog/policy binding. Registration itself supplies no authentication.
`NewApprovedCloudEndpointWithDownloads` now constructs the source from the exact
endpoint backend/store and an account-matched grant, registers the tools before
catalog validation, and applies the existing scoped manifest and distinct cloud
bearer credential. It returns an owned job manager requiring shutdown by its
caller. The candidate managed startup now loads protected configuration and
mounts `/cloud/mcp` only after successful validation. The candidate main patch
opts in with `HA_DOT_DOWNLOAD_ENABLED=true` and uses the fixed directory
`/data/cloud-download`; it defers worker shutdown with a five-second deadline.
The environment flag is disabled by default. Generated HA candidates now expose
`cloud_download_enabled: false` and `cloud_download_config: ""` with account-bound
private provisioning. No live service uses this path.

| Tool | Required arguments | Result/use |
| --- | --- | --- |
| `media_download_begin` | `request_key`: 1–128 letters, digits, `_` or `-` | `{job, state:"queued"}`; keep key and job for retries |
| `media_download_status` | `job` | `{job,state}`; ready also includes `metadata` with size, SHA-256, filename and MIME type |
| `media_download_chunk` | `job`, integer `offset` ≥ 0, integer `limit` 1–262144 | `data_base64`, chunk `sha256`, `next_offset`, `eof` |
| `media_download_release` | `job` | Terminal job state; repeated release is safe |

All arguments are required as shown. Extra fields, nulls and duplicate JSON keys
are rejected. Account, chat, message, URL, path and credentials are never caller
arguments. The account and exact archived source are bound by trusted server
configuration. Job IDs have the form `download_` followed by 32 lowercase hex
characters. Chunk offset must not exceed the verified file size.

Dot should poll until ready, verify each decoded chunk hash, append in offset
order, follow `next_offset`, and verify full size/hash against ready metadata at
EOF. Release after verification, or on abandonment. Treat failed, revoked,
expired, released or missing jobs as unavailable; do not infer completion or
start a replacement silently. These names are candidate names, not a claim that
Dot can currently discover them in either private plugin.

Full pinned Go integration passed with SDK discovery of exactly these four tools
and a multi-chunk base64/hash round trip for both account configurations. Tests
also rejected injected account fields, nulls, duplicate keys and reads after
release. Local TLS tests now verify credential rejection, account/grant matching, stale
catalog rejection, status-only discovery and denial of ungranted begin without
a backend fetch, for both accounts. They also verify the default/legacy catalog
is unchanged. Authorized transfers now also pass through the candidate HTTPS
endpoint using the real MCP SDK and scoped manifest for both account
configurations: a 352,000-byte synthetic fixture, four-tool discovery, async
begin/status, identical begin/chunk retries, per-chunk and complete SHA-256,
double release, and descriptor cleanup with exactly one backend fetch.
The full pinned Go suite passed. This uses a local TLS server and fake WhatsApp
backend; it does not prove HA tunnel transport or independent Dot access.
Remote tunnel discovery, native deployment and restart reconciliation remain
unverified for this interface.

## Protected download configuration (offline candidate)

`LoadDownloadConfiguration(directory, account)` reads only `download.json` from
a process-owned directory with mode 0700. The file must be process-owned,
regular, mode 0600 and at most 16 KiB. Symlinks and other file types are rejected.
Errors are generic and do not echo private source identifiers. The candidate managed startup uses this loader; generated HA options now
provision the same protected file.

The strict version-1 envelope has exactly `version: 1` and `grant`. The grant
requires all eight fields: `account`, `approval`, `chat_jid`, `message_id`,
`max_bytes`, `expected_sha256`, `starts_at`, `expires_at`. Times are RFC3339 strings;
the interval must be positive and at most one hour. `max_bytes` must be positive
and no greater than the existing 800 MiB incoming limit. `expected_sha256` is an
empty string when unspecified or exactly 64 lowercase hexadecimal characters.
The account must match the server identity. Unknown, duplicate, missing and null
fields are rejected. Keep real source identifiers in protected runtime files,
not source control, logs or Dot prompts.

Both account parsers and protected-file checks passed, along with the full pinned
Go integration suite. This is configuration-validation evidence, not a deployed
download grant. `MountManagedCloudEndpoint` returns the job manager to its
caller for shutdown; the older unmanaged mount refuses enabled download
configuration to avoid dropping lifecycle ownership. Disabled startup does no
file or backend work. Missing/invalid download configuration exposes no cloud
route and preserves existing legacy routes.

The protected-file → managed startup → scoped HTTPS round trip passes for both
accounts, together with disabled/missing-config and lifecycle-ownership checks.
The patched main process compiles in the full pinned Go integration suite, and
all 140 Python tests pass. Native container shutdown, durable
restart reporting and independent Dot download acceptance remain pending.

## Cleanup patch packaging

Both generated account candidate contexts now include and apply the incoming
cleanup patch before the cloud main patch. The cloud-scope integration runner
automatically applies the same cleanup patch, so its default path matches this
packaging order. This unlinks the incoming temporary file before receiving its
bytes while retaining the readable descriptor. Tests for failure and abrupt
process exit are included by the patch. All 140 Python tests and the full pinned
Go suite pass. Native image rebuild and HA storage inspection remain pending;
existing deployed images were not changed.

## HA download provisioning and read milestone

Generated account options feed `configure_download` before media startup. Disabled
mode clears inherited download activation without writing files. Enabled mode
requires a ready cloud configuration and validates the versioned account-bound
grant before atomically writing the private file and enabling the child flag.
A requested invalid configuration clears cloud activation too; no fallback to a
different cloud catalog is allowed. Existing recipient/tunnel settings are not
modified, and download provisioning does not require or grant send permission.
144 Python tests pass, including A/B private files, disabled behavior, invalid
source/limits/intervals and symlink protection. Native builds remain pending.

Dot independently passed the separately approved original-tool read acceptance
at 12:43:53–12:44:22 UTC for both accounts, including emoji preservation and four
server-side scope denials. This closes the read handoff only; media remains
unshipped and requires its own explicit owner-approved acceptance stage.

## Abrupt outgoing-worker exit evidence

A subprocess test now bypasses Python cleanup using `os._exit(0)` with an open
payload descriptor and live SQLite ledger, for each account at four boundaries:
receiving, verified, dispatching and succeeded. On reopening the ledger, the
first two are interrupted, dispatching is unknown_outcome, and succeeded retains
its receipt. Same-key retries preserve the job/state; a new key cannot reuse the
exact-file grant, no recovered job can be claimed for dispatch, and wrong-account
lookup is denied. All eight scenarios leave no payload pathname. The five-test
ledger suite passes. This proves process-exit behavior with synthetic local
files, not host power-loss durability or a live provider receipt.

Native run 47337364666 tests the previously pushed b2d9f03 snapshot; this new
subprocess regression test was added afterward and is not part of that run.

## Native validation of bidirectional candidate — PASS

[Run 47337364666](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47337364666)
completed successfully on ARM64 and AMD64 at exact source
`b2d9f0370b7edecd0642759c582eba74d34c911d`. Logs verify 144 Python tests, the
pinned Go/direct-tunnel integration suite, both generated account image builds,
packaged provisioning imports, gateway builds and all four account/architecture
Nginx TLS checks (256 KiB chunk integrity, oversized requests and interrupted
upload temporary-file cleanup). The later abrupt-process ledger regression test
is local-only and not part of this source snapshot.

This run built disposable images; it did not publish immutable release artifacts
or deploy HA. The proposed live fixture/recipient scope is in
[the acceptance proposal](cloud-media-acceptance-proposal.md) and is not approved.

## Read-only runtime payload audit

`scripts/audit_media_payloads.py` is a metadata-only Linux-container inspector.
Run it independently in each account container after release, supplying the
actual Nginx client-body and proxy-body temp directories from its compiled/configured
settings via repeated `--proxy-dir` arguments. Do not guess those directories.
It checks named upload/download temps and open `/proc/*/fd` payload descriptors,
including unlinked files. It never reads file contents, databases, configuration,
process command lines or credentials and reports counts, not private paths.

Missing paths, unreadable process descriptors or unspecified proxy paths yield
`inconclusive`, not a clean result. A zero report is point-in-time evidence for
the inspected container paths only; it does not prove all HA storage, backups,
WhatsApp or recipient devices are empty. Record observation time and account,
then inspect the gateway/host storage separately using its actual temp paths.
A terminal error means cleanup has not yet been physically verified.

At the current pilot, HA reports its installed SSH/Web Terminal app in `error`
state, so direct container inspection is not yet available through that app.
No permission weakening, shell repair or additional app startup has been performed.

## Candidate media error taxonomy (not installed)

The Go upload bridge now returns structured `REQUEST_DENIED` for bounded HTTP 400
responses from the private coordinator, and `COORDINATOR_UNAVAILABLE` for transport,
server, malformed or oversized response failures. Both set `isError=true` and
`automatic_retry=false`; coordinator bodies are never forwarded. Unknown and
foreign-job lookups deliberately share the same denial, preventing an existence
oracle. Neither code settles the outcome of an earlier commit. Keep the same
account/job/key, reconcile status and never send again with a replacement key.

Real Python-coordinator rejection tests and private Unix HTTP fixtures cover
400/503/malformed/oversized responses, sensitive error-body suppression and retry
flags. Current installed 0.1.30 still uses the generic error seen during the
independent media upload test. Deployment requires a later reviewed release.
