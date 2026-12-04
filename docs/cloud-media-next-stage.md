# Cloud media next stage — source audit and acceptance gates

Status: offline candidates only. No live media access is approved or exposed
in the cloud plugins. The bounded text pilot passed and the original-tool read
cutover is installed; independent Dot acceptance of that cutover is pending.
This media work does not change the installed scope.

## What the current source actually supports

| Path | Source evidence | Cloud migration gap |
| --- | --- | --- |
| Outgoing `send_media` with `source_url` | HTTPS validation; document bound 2,000,000,000 bytes; other kinds 16 MiB; one streaming send/account; one-hour context; encrypted spool unlinked immediately and closed on return | Requires a URL the Pi can fetch. Dot has verified local file bytes, not an eligible HTTPS URL. Existing call is synchronous, without durable async outcome tracking. |
| Outgoing inline/path media | Separate existing limited path | Do not bypass payload/body caps or assume a cloud-local path exists in the Pi container. |
| Incoming `/media-download` | Authenticated POST; exact archived chat/message lookup; 800 MiB source limit; 20-minute context; one download/account; no-store response | No scoped cloud job wrapper. Bearer alone is not the new grant boundary. Current temporary download file has a name until completion. |
| Synthetic tunnel transfer | 4 KiB chunks, 64 KiB/job, memory-only, five-minute expiry | Independently tested only at 31 and 12,288 bytes. This protocol is a transport probe, not proof of practical 2 GB transfer. |
| Existing proxy | 1 MiB request-body cap; long upstream timeouts | Proxy buffering and temp-file behavior need explicit production tests. Raising the cap alone does not establish cleanup or usable throughput. |

Sources: identical account `large-media-send.patch`, `media-stream.patch`,
`run.py`, and gateway `synthetic.py`. These are code bounds, not verified live
maximums. The 2 GB outgoing and 800 MiB incoming limits are different; do not
advertise symmetric 2 GB support.

## Cleanup findings that affect the implementation

Outgoing streaming upload uses an immediately unlinked file containing encrypted
upload data. Closing the descriptor or process death releases that temporary
allocation. This avoids a surviving pathname; it is not a secure-erasure claim
about disk blocks, swap or unrelated system backups.

Incoming OpenMedia currently creates a named `wa-media-*` file. Normal paths close
and remove it, and account startup removes stale matching temporary files. A
crash can therefore leave a named payload until restart. Before cloud media is
accepted, change this lifecycle to immediate unlink where the upstream library
supports descriptor-only access, or another bounded ephemeral mechanism with
explicit process-death cleanup evidence. Keep unrelated filesystem data intact.

The gateway must never persist payload bytes, captions, signed URLs or credentials
in its job ledger or logs. Persist minimal account/operation/approval/size/hash/
outcome metadata separately. Metadata retention protects against duplicate sends;
payload expiry must not erase uncertain-send evidence.

## Proposed staged implementation

1. Add a production transfer registry independent of the synthetic probe. Bind
   each job to account, explicit media grant, operation, maximum bytes and expiry.
   Do not copy the text pilot's one-message grant into broad media authorization.
2. Implement account/job-authenticated bounded upload and download operations.
   Start with a small PDF and an explicitly approved destination/source. Hash
   each chunk and the complete file; retrying identical offsets must be harmless,
   while conflicting overlaps and total-size overflow fail closed.
3. Keep payloads ephemeral. On restart, receiving/verified payloads that no longer
   exist become interrupted and require a new explicit transfer attempt; do not
   pretend uploaded bytes survived. A send in progress becomes unknown_outcome.
4. Use short begin/status/cancel/release calls and a background worker. Once media
   has been handed to WhatsApp, cancellation must report possible delivery rather
   than claiming it undid the send. Apply recipient policy again before dispatch.
5. Measure actual Dot request/response ceilings and throughput through the existing
   private plugins. Use harmless fixtures and report measured limits. At 4 KiB,
   2 GB takes roughly 488,282 upload calls; do not scale this unchanged to production.
6. If a larger authenticated streaming data channel is necessary, first verify
   that Dot's cloud runtime can use it, how it authenticates and how it reaches HA.
   Do not assume a private Library URL is public or silently introduce a third-
   party file host/public listener. Any new exposure needs its own reviewed scope.
7. Increase sizes progressively only after small-file cloud round trips and cleanup
   pass. Check Pi disk headroom and concurrency before allocating temporary storage;
   two accounts must not exhaust shared storage with individually valid requests.

## Required acceptance evidence, separately for both accounts

- Independent Dot upload and download hashes and sizes, using only cloud execution.
- Cross-account and wrong-job denial without byte/metadata leakage.
- Expired grants, revoked eligibility, missing/wrong credentials and TLS failure.
- Identical begin/chunk/commit retries and conflicting retry rejection.
- Loss of response after provider acceptance, with no blind send replay.
- Success, error, cancellation, expiry, network interruption and process-death
  cleanup; inspect gateway, account-container and HA storage plus proxy temp paths.
- Restart recovery of metadata while lost payloads remain clearly interrupted.
- Measured large-file ceiling and transfer duration, including the requested 2 GB
  outgoing document if the complete path supports it. Otherwise report the exact
  limiting layer and continue the implementation; a small-file pass is insufficient.
- Physical Mac-off invocation → Slack wake → Dot cloud tool → intended recipient,
  after separately approved live grants. Preserve one-time recipient confirmation.

Do not enable these routes merely because text acceptance passes. Prepare schemas,
fixtures, rollback and the exact owner approval proposal before live media testing.

## Offline cleanup candidate evidence

`candidates/media-download-cleanup.patch` unlinks incoming download storage before
any payload bytes are written. The pinned downloader's File interface requires
only descriptor operations, not a pathname. Tests verify successful descriptor
reads with no directory entry, oversize/provider failure cleanup, and abrupt child
process exit without deferred cleanup. Fresh pinned-source integration passed all
five Go package suites with this optional candidate applied. Reproduce using
`python3 tests/integration/run_cloud_read.py --media-cleanup --go /path/to/go`.

This patch is deliberately absent from both Dockerfiles and is not part of the
approved text release. Native/deployed media validation remains pending; the
currently installed download behavior has not changed.

## Offline chunk storage candidate

`candidates/media_payload.py` adds a bounded, account/job-keyed payload pool using
unlinked temporary file descriptors. It has no network endpoint, permission
grant, provider dispatch or persistent ledger and is not in a released image.

The caller must authorize every operation and supply server-bound account/job
identities. The pool checks SHA-256 per chunk and whole-file integrity, allows
identical offset retries without duplicate bytes, rejects conflicts/overflow,
and caps decoded chunks at 256 KiB. This chunk size is an offline candidate,
not an independently verified Dot/tunnel ceiling. Begin retries do not extend
TTL. One shared quota reserves declared bytes across both accounts, checks free
disk space, and limits the number of concurrent descriptors. A supervisor must
invoke periodic expiry sweeps; each operation also sweeps expired payloads.

Tests cover a 512 KiB round trip, retries, cross-account denial, conflicts,
overflow, global quota, expiry without renewal, hash-failure cleanup, release,
and abrupt child-process exit leaving no payload pathname. This establishes
descriptor lifecycle behavior locally, not secure disk-block erasure, native Pi
cleanup, throughput, or live WhatsApp transfer acceptance.

Before exposure, integrate durable metadata and dispatch reconciliation: payload
loss on restart must become interrupted, while an in-flight send becomes unknown
and cannot be blindly retried. The metadata ledger must prevent reusing a
released/expired job ID as a fresh send attempt. Payload storage itself deliberately
does not retain that ledger. Incoming transfer limits remain independently bound;
the generic pool's 2,000,000,000-byte ceiling does not enlarge incoming permissions.

## Offline outgoing-media ledger candidate

`candidates/media_ledger.py` persists account-bound request IDs, immutable policy
fingerprints, expected size/hash, expiry, lifecycle state and provider receipt IDs
in a private SQLite database. It accepts no payload bytes, captions, URLs,
recipient names or runtime credentials. A process ownership lock prevents two
workers from claiming the same ledger. A bounded row count fails closed rather
than silently pruning deduplication evidence.

The caller must authorize each operation; the fingerprint must bind the approved
account, operation, destination, media metadata and expiry. This internal class
does not itself constitute an authorization layer or a network API.

- `receiving` → `verified` only after the payload layer verifies size/hash.
- `verified` → `dispatching` commits durably before any external send, after the
  controller rechecks current grant/recipient eligibility.
- Dispatch completion becomes `succeeded` with a verified provider receipt, or
  `unknown_outcome` when no reliable outcome is available.
- Restart changes receiving/verified jobs to `interrupted`, because their payload
  descriptors are gone; dispatching jobs become `unknown_outcome`.
- Expiry/cancellation stop pre-dispatch work only. They cannot undo a dispatch,
  erase a receipt, or make an uncertain send retryable.
- Identical begin requests retain the same terminal job after expiry. Conflicting
  reuse is rejected. Recovery never automatically resends.

Four focused tests pass for restart reconciliation, exact retry/receipt retention,
account isolation, conflicting retry, cancellation, expiry, private database mode
and exclusive process ownership. The ledger and payload pool are now joined by
the offline controller below; no production provider worker is wired. Download jobs, explicit uncertain-outcome
reconciliation, crash-injection at dispatch boundaries, a metadata retention
policy, native Pi tests and independent Dot media acceptance remain pending.

## Offline outgoing controller

`candidates/media_controller.py` binds one exact-file grant to an account,
destination, filename/MIME/caption, size/hash and activation interval. A job's
fingerprint covers all those fields; changing the policy prevents reusing the
job. Both account controllers share the bounded payload pool while their ledger
keys and grants remain separate.

Begin/upload/commit/status/cancel are bounded operations. `execute` is intended
for a future background worker: revalidate grant activity and current provider
recipient eligibility, confirm a verified payload is available, commit the ledger
claim, and only then dispatch. The injected provider reads bounded chunks and
must retain original WhatsApp authorization/size checks and return a verified
receipt for that exact send. Response loss becomes unknown, never an automatic
retry. Payload descriptors close on success, uncertainty and pre-dispatch
cancellation/expiry. Polling terminal status also releases any remaining payload.

Five controller tests pass with an in-memory fake provider: success and identical
retry, response loss without replay, revoked destination eligibility, independent
A/B jobs and changed-policy denial, and expiry without a send. All 17 matching
Python media tests pass. No WhatsApp account or cloud transport was used.

The exact-file grant is acceptance scaffolding, not the eventual full media API.
Still required: authenticated MCP schemas/routing, production worker wiring, actual
provider transport, cancellation/claim races and crash-injection, incoming media
jobs, cleanup checks on HA, measured tunnel ceilings and owner-approved Dot tests.

`candidates/media_workers.py` now provides the offline scheduler: one worker per
immutable account binding, bounded polling, periodic payload expiry sweeps, and
stop/drain reporting. Status calls do not wait for provider completion. A stop
request prevents new claims; an in-flight send must finish or be reconciled after
process death. A failed ledger/policy operation halts dispatch rather than retrying
uncertain work. Production providers must enforce network deadlines.

Two additional integration tests cover simultaneous executions producing one
provider call, and a blocked fake provider while status/cancel remain responsive.
Cancellation during dispatch does not claim the message was unsent; stop reports
an undrained worker until the provider completes. All 19 matching Python media
tests pass. Worker scheduling is not yet connected to any live MCP endpoint.

## Account-local coordinator connection (offline)

The selected placement is **inside each existing account container**. Its Go MCP
server continues to expose original WhatsApp tools through `/cloud/mcp`; a small
Go bridge will expose media job tools and call an account-local coordinator over
an owner-only Unix socket. The gateway remains the tunnel supervisor. This adds
no container, public port or separate cloud connection. Each coordinator binds
its own account/grant and rechecks policy before provider dispatch. The Python
pool can enforce a shared quota only within one process; account-local processes
must instead have conservative per-account quotas plus disk-headroom checks, with
an explicit shared-storage concurrency test before large-file acceptance.

`candidates/media_rpc.py` implements the private socket side. It accepts only
`media_begin(request_key)`, `media_upload_chunk(job, offset, data_base64, sha256)`,
`media_commit(job)`, `media_status(job)` and `media_cancel(job)`. Requests cannot
specify account, recipient, credentials, URLs or filesystem paths. JSON rejects
duplicate fields and nonfinite numbers; canonical base64 and a 384 KiB body bound
support the candidate 256 KiB raw chunk. The socket is mode 0600 under a verified
owner-only directory. Existing socket paths are refused, not blindly removed.
Responses use `no-store`; handlers do not log request bodies or exception details.
Provider dispatch remains asynchronous and is not an RPC operation.

All 23 matching Python media tests pass, including real Unix-socket HTTP calls:
maximum chunk/retry/commit/status/cancel, payload release, malformed and oversized
request rejection, unknown-job denial, and listener ownership checks. The oversized
request is rejected from its declared length before reading its body; callers must
handle early rejection/connection closure without replaying a committed send.

Not yet implemented: Go bridge registration and integration tests, supervisor
startup/drain/crash-socket recovery, actual Go WhatsApp streaming provider,
account-local deployment packaging, and scoped download jobs. The socket is not
currently installed or exposed to Dot. No deployed tool catalog or live permission
changed. Socket permissions isolate processes by OS identity, not hostile code
already running as the same account-container user.

### Go MCP bridge tested against the real local coordinator

`candidates/media-bridge/media_jobs.go` now registers the five job tools on an
explicitly supplied MCP server. An empty socket setting registers nothing. The
bridge verifies owner-only socket/directory permissions, uses Unix transport only
(no proxy or TCP fallback), applies a five-second request deadline, rejects
redirects, and limits status responses to 16 KiB. Errors omit coordinator details
and advise checking status before retrying a committed job. Only `media_status`
is marked read-only; the other operations are mutations, even before dispatch.

A fresh pinned-source Go test used the actual MCP SDK client, the Go bridge and a
real Python coordinator subprocess. Discovery, upload, identical retry, commit,
status, cancellation, unknown-job denial and extra-account-field rejection pass.
A second test verifies disabled registration and rejection of relative paths and
regular files posing as sockets. Reproduce with:

```sh
python3 tests/integration/run_cloud_read.py --media-bridge --go /path/to/go --test-pattern '^TestMediaJobBridge'
```

This tests the local MCP-to-coordinator path, not Secure MCP Tunnel or WhatsApp.
The deployed server does not contain this bridge. The candidate startup
integration below attaches it only to the cloud server **before** full-catalog
policy binding; the legacy catalog stays unchanged. Supervisor wiring, provider
transport, review of media job grants, download jobs, deployment and independent
Dot acceptance remain open.

### Cloud-only startup integration

`CloudStartup.MediaSocket` now passes an explicit supervisor-owned socket into
`NewApprovedCloudEndpointWithMedia`. Empty remains the default; the production
entrypoint does not set it yet. The original constructor delegates with an empty
socket. Media registration occurs before catalog hashing and manifest validation,
so a previously approved original-tool catalog cannot silently gain media tools.
A read-only backend rejects nonempty media configuration. The separate legacy
server is never modified. Both account candidate assemblers copy the same Go
bridge source; no Python coordinator or provider is started by those images yet.

Pinned-source tests prove old-catalog rejection, acceptance of the matching media
catalog, read-only rejection and unchanged legacy/default catalogs. Existing
credential/session isolation and protected-startup tests also pass. All five
Python provisioning/build-context tests pass for both accounts. This integrates
startup plumbing only: an explicit media policy, supervisor lifecycle, provider
transport and owner-approved deployment are still required. Do not set a socket
or reuse an old manifest to activate an incomplete coordinator.

Full fresh pinned-source validation with `--cloud-scope --media-bridge` passes
all five Go package suites. This is local fake-provider evidence, not live media
acceptance.

## Private WhatsApp streaming provider candidate

`candidates/media-bridge/media_provider.go` provides an account-local HTTP handler
intended exclusively for an owner-only Unix listener. It is **not mounted** on
any listener or public route yet. `/preflight` checks the active exact-file grant
and original recipient policy without sending. `/send` repeats those checks,
requires exact content length, validates SHA-256 while streaming into the existing
`WhatsApp.SendMedia` reader path, and checks the returned receipt's chat and
`from_me` flag. One send runs at a time with a deadline bounded by grant expiry.
The Go grant recomputes the coordinator fingerprint over all approved fields;
a mismatched recipient/file configuration cannot reuse the supplied fingerprint.
The existing WhatsApp implementation retains its own media limits, encrypted
unlinked spool and archive behavior.

`candidates/media_provider.py` is the worker's matching client. It connects only
to an owner-only Unix socket, posts bounded chunks without creating a payload
file, verifies source offsets/chunk hashes/final hash and parses a small receipt.
An absolute grant deadline bounds the stream. Any uncertain response is left to
the durable controller's `unknown_outcome` handling, never blindly resent.

Tests exercise recipient denial, wrong grant, expiry, read-only mode, size/hash
mismatch, short source and wrong-chat receipt. A real Python client streamed a
512 KiB fixture through the Go handler into a fake WhatsApp implementation; bytes
and receipt matched. The fixture also uses Hebrew, an emoji and JSON-sensitive
caption characters to verify matching Python/Go grant fingerprints. This is local
provider-interface evidence, not a live WhatsApp send or cloud size benchmark.

Remaining integration: private listener/supervisor lifecycle, immutable grant
provisioning, full MCP-to-worker-to-provider test, crash/response-loss injection,
account-specific deployment and owner-approved cloud media acceptance. No live
socket, media grant, recipient change or WhatsApp message was created by this work.

## Combined local coordinator acceptance

`candidates/media_service.py` owns an account's ledger, ephemeral pool, worker and
MCP-facing socket. Shutdown closes admission first. If a send has not drained, it
returns false and keeps the ledger/payload handles alive; a later close can finish.
It cannot restart in place. `StartMediaProvider` creates the separate Go provider
socket only inside a private owner directory, refuses existing paths, and removes
only its own socket on successful shutdown. No TCP listener is created. The Go
HTTP server also bounds headers and body reads; upload reads use the grant expiry
as their deadline.

The complete local test now runs for **Person A and Person B**: real MCP SDK client
→ Go media tools → Python Unix coordinator → durable job/controller/worker → Go
private provider → fake WhatsApp `SendMedia`. Each uploads 512 KiB in two chunks,
retries each chunk, commits, polls to success, verifies the exact receipt, and
retries begin/commit. The fake provider receives identical bytes exactly once.
After graceful shutdown the fixture directory contains only the metadata ledger;
no payload pathname or socket remains.

A Python lifecycle test blocks a send during shutdown: admission stops, close
reports undrained, and active ledger/payload state remains accessible. After the
send completes, close releases payloads, the receipt survives reopening the
ledger, and restart-in-place is rejected. All 24 Python media tests and the full
five-package pinned-source Go suite pass.

Still unshipped: production grant loading, account entrypoint/supervisor wiring,
crash-socket recovery, service-health monitoring, release images, native Pi cleanup
checks and independent Dot upload/download acceptance. The combined local result
uses a fake WhatsApp backend and does not establish delivery, tunnel throughput,
2 GB capacity or cleanup elsewhere on Home Assistant.

## Private immutable media configuration

Both implementations now load the same owner-only `media.json` from a private
0700 service directory. The file must be a regular, nonsymlink 0600 file owned by
the process user and at most 16 KiB. The account expected by the loader comes from
the supervisor's fixed account identity, not the file or a tool caller. Invalid
configuration returns a generic error without reproducing private values.

The exact version-1 envelope has four fields:

| Field | Meaning |
| --- | --- |
| `version` | Integer `1`. |
| `grant` | All ten fields: `account`, `approval`, `recipient`, `filename`, `mime_type`, `caption`, `size`, `sha256`, `starts`, `expires`. |
| `quota` | Integer bytes, at least the approved file size, at most 2,000,000,000. This is a per-process limit, not a Pi-wide reservation. |
| `reserve` | Integer free-disk reserve, 64 MiB through 2,000,000,000 bytes. |

The grant requires an exact canonical PN/group recipient, ASCII basename, MIME
type, UTF-8 caption, nonempty file size/full SHA-256 and Unix-second interval no
longer than one hour. It is an exact-file acceptance approval, not unrestricted
production sending. Unknown/duplicate keys, null grant fields, missing fields,
wrong accounts and unsafe capacity settings are rejected. Each process snapshots
the grant; changing the file is not hot authorization or a renewal mechanism.
The Go side derives and checks the same complete fingerprint as Python.

The combined 512 KiB tests for both accounts now load this actual private file
on both sides before transferring. Protected-mode, symlink, duplicate, missing,
null and wrong-account tests pass. All 27 Python media tests and all five pinned
Go package suites pass. The synthetic test removes its grant file explicitly;
its payload/socket cleanup assertion does not imply automatic configuration
removal. Production grant provisioning/retirement and supervisor wiring remain
pending. No private grant file is committed or installed by this change.

## HA provisioning and daemon candidates

`candidates/media_provision.py` implements the opt-in supervisor preparation step.
It requires cloud readiness and the existing `allow_send=true`, validates the
exact-account configuration, writes it atomically with private ownership/mode,
and resets inherited media activation to false on every disabled/failed path.
It does not alter recipient lists, aliases, tunnels or legacy credentials. The
returned supervisor lock must remain held until both children exit.

Restart recovery probes only `provider.sock` and `rpc.sock`: a live connection,
wrong owner/mode/type or uncertain error prevents recovery. Only an owned 0600
socket returning connection-refused is removed, after confirming its inode did
not change. Regular files/symlinks are preserved. An exclusive supervisor lock
prevents two compliant supervisors from provisioning the same service at once.
Tests cover both accounts, duplicate supervision, disabled/cross-account/no-cloud
configuration, symlink directories and live versus stale socket recovery.

`candidates/media_daemon.py` is the unprivileged coordinator process. It loads the
protected grant, waits up to 15 seconds for the private Go provider socket, starts
the service and monitors worker/listener health. SIGTERM/SIGINT stop admission and
drain; an undrained send keeps its durable dispatch record for restart recovery.
Errors are generic and never echo file content or private provider exceptions.
The both-account complete-flow tests now run through this daemon lifecycle.

All 31 Python media tests and five pinned Go package suites pass. These modules
are still not called by either HA entrypoint. Remaining assembly work is to start
the Go provider, start/drain the unprivileged daemon in the right order, pass its
ready RPC socket into cloud catalog binding, and supervise child failure without
interrupting legacy integrations. No new container is required.

## Candidate image wiring (not deployed)

Both isolated account assemblers now include the same media Python modules and
Go implementation. New HA candidate options are `cloud_media_enabled: false` and
`cloud_media_config: ""`, with optional bool/string schemas. Existing published
account metadata is unchanged apart from these default-disabled additions inside
the generated build contexts; gateway metadata is unchanged.

The parent provisions/locks configuration and starts an unprivileged media child
with only PATH and unbuffered-output settings, **no MCP/tunnel credentials**. The
Go process loads the same configuration, starts its private provider, waits up to
20 seconds for the coordinator socket, and binds media tools into the cloud
catalog. Failed media startup skips that cloud route rather than falling back to
a legacy credential or unrestricted catalog. The ordinary WhatsApp handler and
existing Slack signal path remain separate.

On stop, the parent drains the media child before terminating WhatsApp. A stuck
child is killed after its bounded grace period; durable dispatch claims then need
reconciliation. Startup exceptions also clean up children before releasing the
supervisor lock. Media-child failure is reported generically and is not blindly
restarted. Native HA shutdown timing must still be tested: a Supervisor forced
kill may interrupt this grace period, in which case the restart ledger applies.

Both-account complete local tests now exercise `StartConfiguredMedia` and the
real Python daemon startup sequence. Go package suites, Python media tests (34),
provisioning/build-context tests and metadata-preservation tests pass. CI imports
all packaged media startup modules in each native image to catch packaging gaps.
Native image builds, deployment, scoped media approval and independent Dot tests
remain pending. This is a source candidate, not a claim of live media availability.

## Ambiguous delivery and single-use acceptance approval

The complete local test now runs success **and** lost-confirmation scenarios for
both accounts. The fake WhatsApp backend accepts the bytes but fails to return a
receipt in the latter case. The controller reports `unknown_outcome`, returns no
invented receipt, and repeated begin/commit calls do not dispatch another send.
Both scenarios retain exactly one fake delivery and release payloads on shutdown.

An exact-file acceptance grant now permits only one job per account/fingerprint.
Changing the request key cannot create another copy, including after an uncertain
outcome. The ledger applies this rule atomically when the controller begins a job;
identical retries return the original job. A new intended transfer after a failed,
cancelled or interrupted job requires a separately approved grant, rather than
circumventing the one-file acceptance bound with a new key. This is the bounded
pilot contract; the eventual general media API still needs explicit operation
scope and reconciliation semantics.

All 35 Python media tests and five pinned Go package suites pass locally with
this change. It is newer than native run `47330612157`, which tests pushed commit
`b3f2425`: ARM64 completed successfully while AMD64 was still building account
images at the last check. That run cannot prove native validation of this newer
single-use change; a new exact-revision run is required before release.

## Native candidate and proxy evidence

Native CI [47330612157](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47330612157)
completed successfully on **ARM64 and AMD64** for source `b3f2425`. It built both
account images and the gateway candidate, ran Python/Go tests, checked real tunnel
integration and exercised the candidate TLS routes. It did not deploy those images.
The later single-use approval fix still requires native validation at its own SHA.

The Nginx container fixture has now been extended to forward a full 256 KiB raw
media chunk encoded as a realistic MCP JSON request, verify decoded size/SHA-256,
reject a body declaration above 1 MiB, interrupt a partial upload, and inspect
explicit writable client/proxy temp directories for retained payload files.
It uses the actual generated account entrypoint template, with temp paths isolated
inside the disposable test container. This new check is **pending native execution**;
Python syntax validation alone does not prove Nginx behavior. Existing cloud proxy
configuration already disables request/response buffering; no production proxy
settings or limits were changed for this fixture.
