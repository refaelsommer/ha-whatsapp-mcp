# Cloud media — current contract and remaining acceptance

## Current status

**Bounded pilot installed, not general production access.** Person A/B **0.1.30**
and gateway **0.0.8** were installed under owner approval. Both exact 35-byte
cloud uploads passed independent Dot acceptance. Uploads are now disabled; the
receipt-bound download phase expired at **2026-12-04T14:02:47Z**.
Dot independently completed both receipt-bound downloads before expiry, with
matching hashes, retry/isolation checks and release. Physical HA payload-cleanup
inspection remains pending.
See [recorded evidence](cloud-media-results-2026-12-04.md) and
[the download handoff](dot-media-download-acceptance.md). These are fixed historical
window dates, not permission to run after expiry or renew access automatically.

The contracts below describe the implementation available in the bounded pilot.
Later changes explicitly labeled unshipped remain candidates. Neither installation,
discovery nor this document grants general media access.

The candidate's complete local path passes for Person A and Person B: real MCP
client → Go tool bridge → Python coordinator/ledger/worker → private Go provider
→ fake WhatsApp streaming implementation. Each account passed 512 KiB uploads,
identical chunk/begin/commit retries, success and lost-confirmation outcomes,
one dispatch, matching bytes, receipt checks and graceful payload/socket cleanup.
The single-use fix also rejects a different request key for the same file grant.

| Evidence | Proven scope |
| --- | --- |
| Current source-only candidate | 221 local Python tests passed at `79d1bce`, including retirement and retained reconciliation evidence. Native run 47374174942 passed all four architecture/PostgreSQL jobs for that source. Newer argument-parser changes are under separate validation. See the main plan for revision-specific coverage; newer source is not in published 0.1.31. |
| [Native run 47349198746](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47349198746), source `0e390cf` | ARM64 and AMD64 passed with reactions enabled: 151 Python tests each, patched Go suites, account/gateway candidate images and tunnel/TLS checks. Later account-TMPDIR inspector correction is covered only by four local audit tests. No publication or deployment. |
| [Native run 47330612157](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47330612157), source `b3f2425` | ARM64 and AMD64 passed, including both account images, gateway, real tunnel integration and TLS route checks. Predates the single-use fix. |
| [Native run 47331551494](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47331551494), source `19bd206` | ARM64 and AMD64 passed: single-use fix, both account images and media-sized/interrupted TLS upload checks. |
| Independent Dot media acceptance | Both 35-byte uploads and receipt-bound downloads passed, including independent SHA-256, retries, foreign-job rejection and double release. This does not establish physical HA cleanup. |
| Live delivery / large files / HA-wide cleanup | Two bounded uploads succeeded. Large files and HA-wide payload cleanup remain unverified. |

The following implementation checkpoints accumulate evidence from different
revisions. Any historical “pending” download statements refer to that checkpoint,
not the completed 35-byte pilot above. Newer candidate capabilities still need
independent acceptance and fresh approval; old grants remain expired.

## Account-local coordinator connection

Candidate storage reads now require the exact requested bytes from the private
spool. A short read or I/O failure closes and removes the payload from the pool
and raises terminal payload loss. Retry verification cannot misclassify a truncated
spool as a caller conflict; provider reads cannot return empty non-EOF chunks
indefinitely. A read exactly at the declared end remains a valid empty EOF.
Eight payload tests pass, including real-file truncation for retries and reads.
This change is uninstalled; it does not change the earlier live pilot evidence.

For an opt-in local storage-only size measurement, run
`python3 tests/integration/measure_media_payload.py --bytes 2000000000`.
It allocates real temporary disk space, uses bounded chunks, verifies bytes/hash,
retry behavior and release, and prints timings/peak process RSS. The Darwin run
passed at 2 GB with 18,333,696-byte peak RSS. This is not a tunnel, Pi, WhatsApp or
production transfer benchmark; those acceptance gates remain open.
The manual native workflow accepts `large_payload=true` to repeat this measurement
on both ARM64 and AMD64. It is off by default and never sends data to WhatsApp.

[Native run 47350076043](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47350076043)
passed at `3891779`, including 152 Python tests per architecture, both account
candidate images, gateway and tunnel/TLS checks. Its 2,000,000,000-byte storage
measurements used 262,144-byte chunks and matched the independently generated
fixture digest on both architectures:

| Linux runner | Upload seconds | Upload/read/release seconds | Peak process RSS bytes |
| --- | ---: | ---: | ---: |
| ARM64 | 3.550 | 7.870 | 17,883,136 |
| AMD64 | 3.778 | 8.171 | 18,833,408 |

Both reported release success and zero named payload files. These are GitHub
runner measurements, not Raspberry Pi measurements. Fixture digest preparation
is excluded from the elapsed times; provider encryption, MCP/tunnel round trips,
network delivery and live WhatsApp are excluded entirely. No images were deployed.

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

Installed opt-in options (currently disabled for uploads):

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
| Legacy incoming `/media-download` | Authenticated exact archived message; up to 800 MiB, 20-minute bound, one download/account. Installed cleanup patch unlinks the payload before writing. | Physical HA storage verification remains pending. |
| Incoming cleanup patch | `candidates/media-download-cleanup.patch` is packaged in installed 0.1.30; descriptor/failure/process-death tests and independent receipt-bound cloud downloads pass. | Physical HA cleanup inspection pending. |
| Outgoing job path | Bounded MCP chunks, durable jobs, single-use exact-file approval, private streaming provider. Both approved small-file sends passed. | Native storage checks, larger files and production authorization/reconciliation pending. |

Do not advertise symmetric 2 GB support. At 256 KiB, a 2 GB file needs roughly
7,630 upload calls, excluding retries/control calls. Tool overhead, model/runtime
handling and a one-hour approval window may make this impractical. Measure the
actual cloud path; do not assume passing 512 KiB locally establishes usability.
Published candidate 0.1.33 / 0.0.11 supports an explicitly configured maximum 24-hour v2 job,
with the same fixed retry deadline, earlier policy expiry and one-hour provider
request bound. This does not change the installed pilots or prove throughput;
see [the timing gate](media-transfer-budget.md).
A separate authenticated streaming channel may be needed, but any new exposure
must be designed and approved rather than silently introducing a public file host.

Per-process quotas do not reserve shared Pi disk across accounts. Large-file
acceptance must account for source payload plus encrypted upload spool, concurrent
accounts, current free space and the configured reserve. This remains open.

## Next acceptance gates

1. Completed bounded deployment: immutable artifacts verified; A/B 0.1.30 and
   gateway 0.0.8 installed with approval. Disposable native TLS/chunk/cleanup tests
   passed; they do not substitute for live HA storage inspection.
2. Completed independent original-tool reads for both accounts, followed by
   independent exact-file uploads. Their prior grants do not authorize new calls.
3. Confirm Dot's runtime metadata identifies the current DOWNLOAD phase and exact
   receipts before execution. No additional publication or scope expansion is needed
   merely because this guide was corrected.
4. Complete [independent download acceptance](dot-media-download-acceptance.md)
   within the approved window, or obtain a fresh explicit approval if it expires.
   No new sends, alternative receipts or broader sources are authorized.
5. Inspect actual payload descriptors/temp paths after release and expiration.
   Implement durable interruption reporting for process-local download jobs before
   claiming restart-safe production transfers. Keep the 800 MiB incoming bound explicit.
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

## Incoming attachment fetcher

`candidates/media-bridge/media_download.go` now provides an offline-tested
background fetcher bound to an account, exact archived chat/message, expiry and
size ceiling (at most the existing 800 MiB incoming limit). It validates the
source before and after fetching, computes SHA-256, and accepts only an unlinked
regular temporary file. Failures close the descriptor and clean an owned legacy
temporary pathname. Successful callers must close the descriptor on release or
expiry. The installed bounded cloud job API owns these descriptors.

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

HA provisioning, cleanup-patch packaging and native startup validation were
completed for the installed bounded pilot. Durable interruption reporting,
independent Dot download acceptance and live storage inspection remain pending.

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

## Installed bounded MCP download interface

`RegisterDownloadJobTools` adds four tools only when explicitly passed an
approved job manager. A nil manager leaves the catalog unchanged. The managed
startup path registers these only on the authenticated cloud server before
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
private provisioning. The installed receipt-bound download pilot uses this path;
that does not grant general attachment access.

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
start a replacement silently. Codex subsequently verified these names in both private-plugin runtime catalogs.
Dot must still inspect its own inventory and scope before calling them.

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
Native deployment and remote discovery have since been verified for the bounded
pilot. Independent Dot download execution and restart reconciliation remain
unverified for this interface.

## Protected download configuration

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
Go integration suite. These tests alone establish configuration validation; the
separate deployment evidence records the two installed exact-receipt grants. `MountManagedCloudEndpoint` returns the job manager to its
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
Go suite passed before the native build/deployment recorded below. The installed
0.1.30 images include this patch; HA storage inspection remains pending.

## HA download provisioning and read milestone

Generated account options feed `configure_download` before media startup. Disabled
mode clears inherited download activation without writing files. Enabled mode
requires a ready cloud configuration and validates the versioned account-bound
grant before atomically writing the private file and enabling the child flag.
A requested invalid configuration clears cloud activation too; no fallback to a
different cloud catalog is allowed. Existing recipient/tunnel settings are not
modified, and download provisioning does not require or grant send permission.
144 Python tests pass, including A/B private files, disabled behavior, invalid
source/limits/intervals and symlink protection. Native builds subsequently passed
at the release revision recorded below.

Dot independently passed the separately approved original-tool read acceptance
at 12:43:53–12:44:22 UTC for both accounts, including emoji preservation and four
server-side scope denials. Media was subsequently approved as a separate bounded
stage; both uploads and receipt-bound downloads subsequently passed. Physical
HA storage cleanup remains pending.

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
was not part of this source snapshot; later validation is tracked in the main
implementation plan.

This run itself built disposable images. Subsequent publication run 47338125192
produced the verified artifacts installed as A/B 0.1.30 and gateway 0.0.8 under
explicit approval. The [acceptance proposal](cloud-media-acceptance-proposal.md)
records the bounded scope; [actual results](cloud-media-results-2026-12-04.md)
distinguish completed uploads from pending downloads and cleanup.

## Read-only runtime payload audit

`scripts/audit_media_payloads.py` is a metadata-only Linux-container inspector.
Run it independently in each account container after release, supplying the
actual Nginx client-body and proxy-body temp directories from its compiled/configured
settings via repeated `--proxy-dir` arguments. Do not guess those directories.
It checks coordinator storage, named upload/download temps in `/tmp` and the
account startup's configured `/data/store/media-tmp`, and open `/proc/*/fd` payload descriptors,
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

## Durable download reconciliation candidate (not installed)

For current multi-file upload wiring, native reservation evidence and remaining
gates, see [the v2 candidate contract](multi-file-media-candidate.md) and the latest
entries in the [implementation plan](ha-cloud-implementation-plan.md). Historical
measurements without `reserve_storage=true` do not measure v2 preallocation.

### Retention and maintenance policy

Payload bytes are temporary; retry/outcome metadata is intentionally retained.
The upload ledger retains all terminal records, including expired, cancelled,
interrupted, succeeded and unknown outcomes. Expiry does not make a request key
safe to reuse. At its configured record capacity (default 10,000) it rejects new
jobs rather than silently evicting deduplication history. Download reconciliation
files likewise must not be removed while an approval could be replayed.

An uninstalled trusted `MediaLedger.compact()` maintenance API runs SQLite VACUUM
only with no receiving, verified or dispatching transfers. It deletes no records,
exposes no account/job/receipt values, and does not increase the record limit.
Seven ledger tests pass, including preserved success/unknown/cancel/expiry records
and identical retries after compaction and reopen. It is not exposed as a Dot
tool or called automatically. Metadata retirement requires a separately designed
approval-epoch cutoff that permanently rejects retired intents; that is still a
production follow-up. Never delete the ledger or old job files to clear an error.

The newer managed startup enables `DownloadJobs.EnablePersistence` before mounting
its cloud route. A private account-directory lock permits one manager. Each
approval retains a separate 0600 JSON record containing only version, full-grant
fingerprint, hashed request key, job ID and state. The record filename hashes the
account/approval identity. No payload bytes, source JIDs/message IDs, filenames,
URLs, captions or credentials are recorded. Atomic replacement, file sync and
directory sync precede starting the fetch; persistence failure prevents dispatch.

On startup, queued/ready records become `interrupted`; terminal states survive.
The same request key returns the same job and terminal status without fetching.
A different key cannot reuse the approval, and changing any field under the same
approval ID rejects startup. New approvals have separate records; old records are
not silently deleted or overwritten. `interrupted` never means bytes were delivered
or that a transfer can resume. Payloads remain ephemeral and reads are unavailable
after recovery. A new transfer requires separate reviewed authorization.

The supervisor releases the ledger lock only after the download worker has drained,
including when the caller's shutdown deadline expires first. Invalid JSON, changed
grants, unsafe permissions and symlinks fail closed. Protected download configuration
also now checks relative symlinks explicitly before opening and verifies file identity.
The installed 0.1.30 pilot has not received these changes.

Local synthetic tests cover both account identities, normal shutdown/reopening,
restoration of a queued claim written before any fetch, same-key/job reconciliation,
replacement-key denial, foreign-account denial, no recovered payload metadata,
no refetch, exclusive manager ownership and malformed/unsafe record rejection.
These do not establish real process-kill/power-loss behavior, live provider recovery,
native image acceptance or retention/compaction policy for expired ledger metadata.
Those remain production gates before deployment of this candidate.

### Abrupt-process recovery evidence

A new synthetic subprocess regression now covers both account identities at
queued, ready and released boundaries. The parent force-kills the child while it
owns the ledger lock (and an open unlinked payload at queued/ready). A fresh manager
then reacquires the lock, returns the same job ID as interrupted/released, rejects
replacement keys and byte reads, and starts no fetch worker. All six scenarios
pass and leave no named payload in the inspected fixture directory. Child test
storage is contained under the parent's temporary directory and removed afterward.
This establishes local process-death recovery, not host power-loss, native HA
shutdown, physical disk erasure or production transfer acceptance.

### Native validation of durable download recovery — PASS

[Run 47346886095](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47346886095)
passed on ARM64 and AMD64 at source `83fc965`, with reactions enabled. Both
architectures passed 149 Python tests and the Go suites containing the six
force-kill recovery scenarios; both account images and the gateway built, and
all four Nginx chunk-integrity/oversized/interrupted-upload checks passed. These
are disposable native tests. No image was published or installed, and installed
0.1.30 still uses process-local download jobs. Host power loss, ledger retirement,
large-file practicality, live acceptance and HA storage inspection remain open.

The payload audit now counts underlying files by device/inode when calculating
`unique_payload_files` and `payload_bytes`, while retaining separate pathname and
open-descriptor counts. One named file with two open descriptors therefore reports
one unique payload and one payload size, not three copies. A regression test verifies
this without reading file contents during the audit. Counts remain a non-atomic,
point-in-time observation; run after jobs have stopped and do not infer host-wide
cleanup or physical erasure from these selected container paths.


### Payload audit scope consistency

The metadata-only audit now recognizes open deleted payload descriptors below
nested payload directories, matching its existing recursive named-file scan.
This applies to non-metadata children of `/data/cloud-media` and descendants of
`wa-media-*` / `wa-upload-*` entries in both temporary directories. Retained ledger
metadata remains excluded. Device/inode deduplication still counts bytes once.

Media, temporary and proxy audit directory entries must be actual directories;
a symlink at an inspected directory entry makes the report inconclusive rather
than following an alternate empty tree. These checks improve point-in-time audit
coverage; they do not prove no future writes, absence outside declared paths,
complete process visibility or physical erasure. Actual Pi inspection with the
correct runtime/proxy directories remains required. No payload bytes are read or
removed by this audit.


### Real Linux descriptor acceptance fixture

A Linux-only fixture now creates actual unlinked temporary payloads in each
account's isolated test tree, duplicates the real file descriptor, and inspects
kernel `/proc/self/fd` links/stats through the audit. It checks top-level and
nested payload storage, zero named files, two handles counted as one inode/byte
allocation, one remaining handle after closing the duplicate, and zero bytes
and handles after the final close. Payload contents are never inspected by the
audit. The fixture restricts process inventory to itself, so it is not proof of
complete HA namespace visibility or Pi cleanup. On macOS it is explicitly skipped;
ARM64/AMD64 native CI must execute it before claiming Linux acceptance.


### Process inspection coverage

The audit reports `processes_inspected`, `processes_disappeared` and
`descriptors_disappeared`. An existing process whose fd directory is missing is
inconclusive, not assumed to have no payloads. A run that inspects no process fd
surface is also inconclusive. Normal descriptor-close races are counted rather
than treated as payload leaks; Linux's own `/proc/self/fd` enumeration can produce
one. A clean point-in-time report with these races still does not establish a
held maintenance barrier, complete host visibility or absence of later writes.
Counters contain no process IDs, paths or private content.


## Payload audit exact exclusions — source correction

The metadata-only auditor now retains exact known coordinator configuration and
ledger filenames, including `archive.json`, `ledger/owner.lock`, the media SQLite
database and its sidecars. It traverses the ledger directory instead of ignoring
its entire subtree. An unexpected regular file or deleted-open payload under the
ledger therefore counts as payload presence. Recognized socket paths must really
be sockets; metadata symlinks and unexpected special objects make inspection
inconclusive. Socket pathnames do not exempt regular deleted-open descriptors.

No contents, private filenames or credentials are read or emitted, and the audit
never deletes or repairs anything. Ten local tests pass with one Linux-only skip.
The real Linux duplicated/unlinked descriptor test now includes ledger storage and
passed in native CI `47515969873` at `b1034ac` under UID/GID 65532 on
both architectures. These are synthetic fixtures, not physical Pi/HA cleanup evidence.
