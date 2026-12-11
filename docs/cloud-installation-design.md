# Unified HA installation and upgrade design

Status: supported-API research, offline rollout planning, durable operation
journaling and an adapter-based coordinator are implemented. The installer UI
and live HA adapter remain unfinished. This does not authorize an
installation, restart, backup restore, permission change or cloud access.

## Supported platform boundaries

Checked against official documentation on December 4, 2026:

- Supervisor's app install/update endpoints operate on the store's latest
  version. Adding a version suffix does not pin the operation. They support
  background jobs, and an app cannot update itself. A three-app rollout must
  inspect each offered version and track each operation independently; it cannot
  be described as one atomic transaction. See the [store API](https://contributors.home-assistant.io/apps/supervisor-api/store/).
- Managing other apps through Supervisor requires broader access than the
  gateway currently needs. The documented `manager` role includes store/app
  operations and many other system operations. Keep the running gateway's
  privileges unchanged. Use the existing authorized HA administration interface
  for installation until a separately reviewed installer is implemented. See
  [Supervisor permissions](https://contributors.home-assistant.io/apps/supervisor-api/).
- HA ingress can provide one authenticated setup panel without a public host
  port. The server must accept the Supervisor ingress source only and use
  relative paths. Ingress authentication does not itself grant permission to
  manage other apps. See the [ingress guide](https://contributors.home-assistant.io/apps/guides/ingress/).

These are platform facts, not proof that the current HA instance has a particular
API version or that any proposed update has been exercised on it.

## Product flow

One setup entry point should present Person A, Person B and Gateway together.
Account pairing, private tunnel provisioning and initial recipient approvals
remain explicit owner steps. The setup panel must distinguish missing, installed,
configured, independently tested and active; a running process is not readiness.
Never copy account options or credentials to make status indicators green.

The existing offline combined report is available now. Before any approved
maintenance, prepare a rollout using `scripts/cloud_rollout_plan.py`, with the
reviewed target bundle and observations for all three roles. The input contains
no credentials or private options:

```json
{
  "target_bundle": "accounts-0.1.32_gateway-0.0.10",
  "components": {
    "person-a": {"installed_version": "0.1.30", "store_version": "0.1.32", "available": true},
    "person-b": {"installed_version": "0.1.30", "store_version": "0.1.32", "available": true},
    "gateway": {"installed_version": "0.0.8", "store_version": "0.0.10", "available": true}
  }
}
```

This is an example, not an observation of the live store. Root HA metadata still
advertises the older installed releases. Use `null` for an uninstalled component;
obtain `store_version` and availability from the actual store. Run:

```sh
python3 scripts/cloud_rollout_plan.py < /private/path/rollout-snapshot.json
```

The command returns proposed install/update/verify-existing steps in account A,
account B, gateway order, with exact reviewed source/platform expectations. It
runs no network calls or mutations. Exit 0 means a plan was prepared from the
supplied observations; it never means execution is authorized. Exit 2 suppresses
all steps when an update offer mismatches, an app is unavailable, an installed
version is unreviewed or a downgrade is requested. Already-targeted components
require verification and are not reinstalled merely to repeat the workflow.

## Durable coordination core

`scripts/cloud_rollout_journal.py` supplies the internal `RolloutJournal` library.
It has no CLI, HA connection, credentials or ability to install an app. The
future trusted executor must authorize the exact maintenance operation and
obtain current observations before using it. Its returned
`execution_authorized` field is always false: recording an intent is not approval.

The journal binds one reviewed rollout, platform and three distinct app slugs.
Each role also binds an HMAC-SHA256 fingerprint of the preserved configuration,
including account-specific options and tunnel identity. The canonical format is
implemented in `scripts/cloud_configuration_digest.py`; a future authenticated
collector must obtain the complete private snapshot. The journal stores only
supplied fingerprints, not options, credentials or the fingerprint key.
Never include the mutable message database in this configuration digest.

The snapshot has exactly six fields: `component`, `slug`, `repository`, `options`,
`system_options` and `protected_state`. The first three are stable identifiers.
The last three are nonempty JSON objects containing the complete observed app
options, system settings and relevant protected state respectively. The collector
must include recipient rules, account routing, tunnel identities and protected
runtime configuration, including secrets only in its private in-memory snapshot.
It must explicitly represent verified absence rather than silently omit a
managed file or setting. Empty maps are rejected because they can reflect a
permission-redacted response. A nonempty map alone does not prove completeness.

Object key order and whitespace do not affect the fingerprint. Array order and
JSON value types are preserved; the helper never sorts an allowlist or guesses
that changed values are equivalent. Duplicate keys, invalid UTF-8, non-finite
numbers and oversized/deep snapshots fail. The canonical bytes are prefixed
with a versioned domain and authenticated with a dedicated 32–64-byte random
key supplied by trusted operator code. There is no default key, CLI, file write,
network call or automatic credential loading.

Use the same protected key across pre/post observations and journal restart.
Keep it outside source control, reports and the journal; do not reuse a tunnel
or Supervisor token. `scripts/cloud_preservation_key.py` now supplies separate
`initialize_key(directory)` and `load_key(directory)` functions. Initialization
requires explicit first-setup handling by trusted operator code; it refuses any
existing key. Loading never regenerates a missing or invalid key. The caller must
provide an existing owned mode-0700 directory outside source control, with trusted
parent directories. The key and lock require owned regular mode-0600 files;
symlinks and multiply linked files are rejected. A nonblocking process lock
prevents concurrent publication/loading, and an fsynced temporary file is linked
atomically without overwriting an existing destination. Failure after publication
is uncertain: inspect/load the existing key, never blindly initialize again.

Keep the directory in protected persistent installer storage. A process crash
before publication can leave a private temporary file; it is not a usable baseline
key and must not be selected automatically. Protected recovery/export and actual
installer provisioning still require integration. Six fixture tests cover restart,
key/digest continuity, existing/corrupt keys, link/permission/lock checks and errors
before and after publication. Verified live snapshot collection remains missing. Loss/rotation changes the fingerprint and requires explicit
reconciliation and a newly approved baseline, never silent regeneration or
rewriting an existing journal binding. Snapshot fingerprints do not attest the
installed image, backup usability or current authorization.

The adapter must supply observations with exactly `slug`,
`configuration_digest`, `artifact`, `healthy`, `store_version` and `available`.
`artifact` is the observed `version`, `revision` and platform `manifest_digest`,
or null for a fresh installation. These must come from authenticated inspection,
not a version tag, model inference or untrusted MCP caller. Equality with supplied
observations is not independent attestation of the live system.

The intended integration sequence is:

1. Inspect fresh state and call `claim(role, observation)` before the approved
   Supervisor mutation. A full SQLite commit records the claim first.
2. Submit the operation once, then persist its exact job ID using `record_job`.
   A timeout without a receipt calls `record_unknown`; a crash while claimed
   also becomes unknown on reopening. Neither path permits another submission.
3. Poll that same known ID and use `record_result` with `running`, `succeeded`
   or `failed`. A failed operation stops progression. Conflicting receipts or
   terminal results are rejected.
4. On successful completion, inspect the installed artifact, configuration
   preservation and health, then call `verify`. Only then may the next role
   advance. Already-targeted apps take only this verification path.

The journal has an exclusive process lock and a private database. Reopening it
with a different plan, platform or binding fails. Unknown operations with no
receipt require an independently reviewed reconciliation procedure; no unsafe
"reset and retry" method is supplied. A target image observed after a lost
receipt is insufficient to prove the old operation is no longer running.
No automatic restore, uninstall, tunnel recreation or WhatsApp retry exists.

Eight local tests cover ordered completion, receipt loss/restart, known-job
recovery, observation mismatch, failure, no-op verification, immutable binding,
exclusive ownership, abrupt process exit without closing the journal and fresh installation. They use supplied fixture
observations only. A live Supervisor adapter, actual owner-consent integration,
recovery-point verification, supported job-state translation and HA acceptance
remain to implement and verify.

## Bounded coordinator

`scripts/cloud_rollout_executor.py` supplies `RolloutExecutor`, an internal
library with an injected adapter, no CLI, MCP registration or HA connection.
Its `MaintenanceApproval` is disabled by default. Trusted operator code may
construct an enabled approval only after actual owner consent for the exact
journal fingerprint, named recovery reference and UTC Unix-second maintenance
window (at most one hour). Constructing a Python object is not evidence of that
consent. The grant does not enable any WhatsApp tool or recipient.

Each `advance()` performs one submission, status poll, verification step or final
read-only installation audit.
There is no retry loop or sleep. The shared journal lock serializes coordinators
using that journal; the journal's owner lock excludes another process. The next
component remains blocked until the previous component verifies. Finished
installation observations never imply cloud acceptance.

The injected adapter contract is deliberately small:

| Method | Required result | Obligation of the future live adapter |
| --- | --- | --- |
| `preflight(slug, recovery_reference)` | `observed_at`, matching `recovery_reference`, `recovery_verified: true`, `jobs_quiescent: true` | Verify the actual recovery point and active jobs; implement any necessary maintenance barrier to avoid new work racing an app restart. |
| `observe(slug)` | `observed_at`, `observation` in the journal schema above | Inspect current store offer, installed artifact, configuration preservation and health through authenticated interfaces. |
| `submit(slug, action)` | Exactly `job_id` | Submit one approved install/update with a bounded transport timeout; never internally retry a request after a timeout. |
| `poll(job_id)` | Matching `job_id`, `state` equal to `running`, `succeeded` or `failed` | Read that exact Supervisor operation and translate verified job state without guessing from app version. |

Preflight and observation timestamps must be whole UTC Unix seconds, not in the
future and at most 30 seconds old. Approval and preflight freshness are rechecked
after inspection and again after the durable claim, before submission. If a
check fails after claiming, the journal remains non-retryable for review even
though this coordinator did not submit. A lost/invalid submission receipt is
unknown; a poll failure preserves the known job for a later poll. Backend error
strings and response bodies are not included in user-facing coordinator results.

After expiry, a new `advance()` makes no adapter call. An already-started poll or
submission may finish recording its returned job/outcome after expiry; recording
that evidence does not authorize another operation. Fresh approval is needed
for further execution. No automatic approval renewal exists.

Ten local fixture tests exercise ordered A/B/gateway completion, receipt loss
with a simulated app mutation followed by restart, repeated polling of the same
job, disabled/mismatched/expired grants, expiry during inspection, stale job
checks, configuration drift, missing recovery evidence and failed operations.
This does not prove live Supervisor behavior, backup usability, atomic job
quiescence, physical Pi restart recovery or owner-consent UI enforcement.

The [Supervisor protocol adapter](supervisor-rollout-contract.md) now translates
actual documented response shapes through injected I/O. It handles complete job
trees and missing background receipts without repeating mutations. An optional
explicitly credentialed, fixed-internal-origin transport now passes six loopback
HTTP tests, including deadlines and no resend after a lost response. Its live
wiring and verified observation/preflight providers remain unfinished;
the ordinary app-info response is insufficient to prove an immutable image.

## Executor requirements still to implement and accept

1. Bind all three observed app slugs to the intended repository/account roles.
   Confirm the actual installed image provenance, not only version strings.
2. Obtain exact owner approval and a maintenance window, inspect active jobs and
   preserve account-specific options/data, tunnels and a usable recovery point.
3. Immediately before each approved install/update, refresh its store offer.
   Abort a mismatch. A plan cannot pin Supervisor's choice through a version URL.
4. Record the returned operation/job ID durably. On a timeout, inspect that same
   operation and installed state; do not issue another update blindly.
5. Verify the installed image and account health before advancing to the next
   component. Preserve unknown send outcomes across all restarts.
6. Stop on partial failure. Never auto-uninstall, delete data, restore backups,
   recreate tunnels or invent an old-version endpoint for rollback. A downgrade
   needs its own supported recovery procedure and explicit approval.
7. Keep new live scopes disabled until the approved acceptance stage. Refresh
   plugin metadata, then obtain independent Dot evidence for both accounts.

A guided user experience can coordinate these stages; the current
planner/journal/coordinator has no live HA adapter and is neither an atomic
installation nor proof of a safe rollback.
The remaining UI, operation tracking, approved HA failure/retry tests and physical
Mac-off acceptance stay in the main plan.


## Lost update receipt reconciliation

`advance()` still stops on an unknown update outcome. A separately invoked
`reconcile_current()` can inspect that component under an active, matching
maintenance approval. It requires fresh recovery and quiescence evidence and an
independent observation of the exact reviewed target image, healthy runtime and
unchanged configuration fingerprint. The preflight provider must hold a genuine
maintenance barrier: include active Supervisor install/update operations as well
as media jobs, and prevent new work until verification completes. A one-time
empty queue check is not sufficient. That live provider remains unimplemented.

On matching evidence the journal atomically records an audit row containing the
component, inspection timestamp, approval/recovery references and observation
hash, and changes `unknown` to `verify`. It keeps the missing job ID null. It does
not claim Supervisor reported success, reset the step to pending, or repeat an
install/update. The next `advance()` must freshly verify the component before
moving to the next one. Audit evidence survives restart.

Baseline/foreign images, configuration drift, stale checks, missing recovery,
busy jobs and expired approvals cannot reconcile the step. Known failed jobs
cannot use this path. If the target is not independently verified, the operation
remains unknown and needs separately authorized recovery; there is no automatic
rollback or resend. Four additional fixture tests cover these paths, restart,
no duplicate submission and configuration drift after reconciliation. This is
operator-library coverage, not approved live HA recovery or Dot acceptance.


## Recheck earlier components during a partial rollout

A journal entry marked verified is historical evidence. Before submitting,
verifying or explicitly reconciling a later component, the coordinator now
re-observes every earlier verified component and checks its reviewed target
image, preserved configuration and health. Drift stops that action without
resubmitting any completed update. Freshness and active maintenance approval
are checked across the sequence; slow observations cannot reuse an expired
preflight or complete a verification chain lasting more than 30 seconds.

Five regression fixtures cover image/configuration/health drift, stale checks,
and a blocked later-account reconciliation. These are sequential observations,
not an atomic snapshot or lock against outside HA administrators. The required
live maintenance barrier must still prevent conflicting operations throughout
the rollout. Restoring a matching observed state allows progress under the same
still-active approval; this does not authorize an automatic repair or downgrade.


## Image configuration evidence

The registry verifier now emits verified configuration blob digests per platform,
in addition to the index and platform manifests. The reviewed 0.1.33 / 0.0.11
bundle includes these records following fresh full anonymous registry verification.
The baseline and both earlier reviewed candidates now carry them as well. Missing configuration evidence must
remain missing; never derive it from a version label or substitute a platform
manifest digest. A live authenticated collector, exact container/image binding
and runtime health verification remain required before installed provenance can
be reported. No Docker socket access or HA privileges were added by this work.


## Parse installed image observations without exposing private inspection data

`scripts/cloud_image_observation.py` accepts bounded raw JSON objects from a
container inspection and an image inspection, plus independently bound container
ID/name, component and platform. It follows Docker's documented relationship:
container `Image` references the image ID; image `Id` is the configuration digest,
not an index or platform manifest digest. See the official
[container schema](https://docs.docker.com/reference/api/engine/version/v1.57/schemas/ContainerInspectResponse/)
and [image schema](https://docs.docker.com/reference/api/engine/version/v1.57/schemas/ImageInspect/).
These references do not establish the API version installed on the user's Pi.

The parser matches the exact supplied container ID/name, image ID, Linux platform,
reviewed configuration digest and corresponding source/version labels. It rejects
missing or ambiguous catalog evidence instead of using a tag. The result maps
that observed configuration identity to the reviewed platform manifest. Seven
fixture tests cover all four bundles, three components and both architectures, swapped identities,
forged labels, digest-type confusion, missing records, malformed input and Docker
state reporting. Environment variables, mounts and health-log output never appear
in the result or error message.

This is an offline parser, not a Docker client or evidence collector. Callers must
still authenticate the inspection source, independently bind the container to the
HA app, collect fresh observations and prevent races. `source_authenticated`,
`runtime_health_verified` and `configuration_preservation_verified` remain false.
A running container or Docker health result alone cannot set the coordinator's
`healthy` field. The parser has no socket access, CLI or permission configuration.
All four reviewed bundles now have configuration-digest records after registry
verification. Future bundles without those records remain ineligible for a match.


## Final verification requires current maintenance evidence

The coordinator now requires fresh recovery/quiescence preflight before verifying
an updated component or an already-installed target (`verify_existing`). It checks
preflight age again after observation. Losing the recovery point or maintenance
barrier leaves the step unverified; it never repeats an install to compensate.

When all journal rows are verified, a later `advance()` no longer reports
completion solely from those saved rows. It freshly preflights and observes all
three components, checking target images, configuration fingerprints and health
within a 30-second total observation chain and the active approval window.
Failure leaves historical verification records intact but does not return
`installation_observations_complete`. Successful audit is current installation
evidence only, never independent Dot/cloud acceptance. If approval has expired,
no adapter calls occur and no new successful completion report is issued.

Six additional fixture tests cover lost recovery/quiescence, already-target
installations, image/configuration drift after completion, stale preflight,
slow final chains and expiry during inspection. This closes a coordinator gap;
it does not implement or attest the still-missing live maintenance barrier or
recovery verifier. The adapter must keep that barrier throughout the rollout.


## Read-only inventory collection core

The first supported collection layer is now implemented in
`supervisor_inventory.py` and `SupervisorInventoryTransport`. It reads only the
three explicitly bound store/app-info pairs, distinguishes uninstalled store
entries from app-info defaults, and emits no private configuration. See the
[protocol and evidence limits](supervisor-rollout-contract.md#read-only-installedstore-inventory).
It does not supply the complete coordinator observation: immutable image,
configuration preservation, real health, backup verification and a held
maintenance barrier are still required. It has no live credentials/startup
wiring and cannot install, update, restart or expand cloud permissions.


`collect_rollout_plan` now composes the inventory collector and reviewed planner
without manual snapshot reconstruction. It validates a known target before
network I/O, maps exact role observations into install/update/verify-existing
steps, checks freshness before returning and preserves all planner refusal
conditions. Five fixtures cover three-role updates, mixed missing/already-target
components, offer mismatch, unknown target before requests, redacted failures
and stale inventory. This remains read-only preparation with no live startup
wiring, owner-consent UI or execution authorization.


## Maintenance barrier implementation obligations

The remaining barrier must cover more than the media-job queue. Before connecting
the executor to live mutations, its implementation and tests must establish:

1. **Admission closes before draining.** Stop admission of new affected original
   MCP calls, media jobs and background dispatch. Include legacy connections;
   closing only the cloud route cannot protect an account used by a Mac client.
   Return a clear temporary maintenance response without leaking credentials.
2. **Accepted work is accounted for.** Track active original calls and async
   upload/download/provider/reconciliation workers separately. An accepted job
   must not disappear because a polling request ended. Do not cancel an uncertain
   send and report it as safely unsent; preserve its durable outcome and send ID.
3. **Drain evidence is live and held.** Only the process that owns the admission
   barrier can attest quiescence. A sampled empty list, caller-supplied boolean or
   expired lease is insufficient. Include active Supervisor update/install jobs
   through a supported authenticated observation path.
4. **Failures do not reopen work during an unknown update.** Loss of the operator,
   barrier owner, network or response must preserve review-required state. A
   time-based lease expiry alone must not resume sends while a Supervisor update
   may still be running. Persist maintenance ownership/recovery evidence without
   storing runtime credentials in reports.
5. **Invocation events remain reconcilable.** Preserve owner new/edited invocation
   records and existing account-qualified aliases while work is deferred. Resume
   routing without duplicate registration or Slack wakes; do not drop events or
   mark Dot execution successful merely because a webhook was queued.
6. **Release follows verified recovery.** Reopen only after exact image,
   configuration, account health and known/unknown operation checks pass under
   the approved recovery procedure. A restart, matching version or healthy
   process alone is insufficient. Keep an explicit path for owner-reviewed
   recovery when the normal coordinator cannot prove a safe state.

Required acceptance includes an original call racing admission closure, a queued
media dispatch, an already-running send losing confirmation, deferred invocation
edits, operator/barrier restart, a lost Supervisor receipt and release after
partial rollout. Use synthetic fixtures first, then separately approved Pi fault
tests. This is the contract for unfinished implementation, not evidence that the
current gateway or account apps already have this barrier. No new management
endpoint, filesystem mount or administration permission is enabled by this plan.


## Durable admission/drain core

`scripts/cloud_maintenance_gate.py` implements the first maintenance component,
not a live barrier. `MaintenanceGate` has one exclusively locked controller
process, a private SQLite database with full synchronous commits, and serialized
thread-safe operations. Every future participant must call that controller; the
library does not independently detect network calls, processes or Supervisor jobs.

Explicit initialization creates a **held** gate owned by `initial_setup`.
Ordinary reopen never creates a missing database or silently reinitializes it.
An existing database is account-bound. After trusted initial review, explicit
`release_after_review` opens admission. Neither a Python call nor its evidence
digest proves owner consent; actual approval/evidence verification belongs in
the future trusted controller integration.

`admit(work_id, kind)` commits before the caller may start work. Work IDs cannot
be reused, even after completion. Kinds distinguish original calls, upload,
download, provider, reconciliation, invocation and Supervisor work. A ticket
must span the full accepted operation, not just the lifetime of a status poll.
The default retained-work cap is 100,000; completed records are not deleted to
make room or permit replay. Maintenance cycle identities are also retained and
bounded, preventing a stale release from matching a reused cycle.

`drain(maintenance_id)` closes admission atomically with respect to concurrent
admission; an operation racing it is either rejected or included in the drain.
`hold` requires no active or unknown tickets. `finish(..., unknown=True)` retains
an uncertain outcome, and ordinary finish cannot turn it into a known result.
Explicit reconciliation records a review-evidence digest before clearing that
unknown ticket. It does not modify the media/send ledger or prove delivery.

On controller restart, active tickets become unknown. If the gate had been open,
it enters draining with a fresh recovery-cycle identity. Draining/held states stay
closed across restart and have no automatic timeout/release. An explicit held
release requires the matching cycle and review digest. Existing work and cycle
records remain. A lost controller never provides proof that work safely stopped.

Eight fixtures cover initial closure, racing admission, unknown outcomes,
restart persistence, stale-cycle rejection, account/owner/storage isolation,
capacity, and a real child process exiting abruptly after admission. These tests
establish the local state machine only. Required next implementation remains:
controller IPC/authentication, participation by both original/legacy MCP and
async workers, actual Supervisor observation, invocation deferral/replay, trusted
recovery/approval checks and safe release integration. No HA mount, management
endpoint, privilege, runtime image or deployment includes this library yet.


## Private participant IPC candidate

`cloud_maintenance_rpc.py` adds an unconnected Unix-domain socket interface for
workers to participate in the gate. It uses an existing owner-only mode-0700
parent and a mode-0600 socket, refuses an existing listener, and removes only its
own socket inode on close. The listener has no TCP port or runtime startup hook.
A two-second whole-connection deadline covers headers and body; JSON requests
are limited to 4 KiB with one Content-Length, no transfer encoding, duplicate-key
rejection and no request logging or backend-error disclosure.

Trusted controller configuration assigns each participant a distinct credential,
immutable name and allowed work kinds. Bearer credentials are matched in constant
time. Request input cannot choose an account, participant name or storage path.
The server derives a ticket from its participant identity plus the local work ID,
so two participants using the same ID cannot finish each other's work. Separate
account sockets require separate credentials; existing account/cloud/tunnel
credentials must not be reused as participant credentials.

Only `POST /participant` with JSON and one Bearer header is supported:

```json
{"operation":"admit","work_id":"stable_operation_id","kind":"original_call"}
```

A successful result is `{"result":{"admitted":true}}`. The participant must
receive this success before starting the work. On error or lost response, do not
start or retry admission under another ID: the committed ticket may already exist
and must remain accounted for. This is admission control, not WhatsApp permission.

```json
{"operation":"finish","work_id":"stable_operation_id","outcome":"known"}
```

Use `unknown` for an uncertain outcome. A successful response is
`{"result":{"outcome_recorded":true}}`, not a delivery or update receipt.
Only finish after the entire accepted operation terminates, never when a status
poll or queued response finishes. Unknown work cannot be changed to known through
this participant API. No drain, hold, release, reconciliation, aggregate status
or approval operation is exposed. These remain trusted controller duties.

Eight real-socket fixtures cover admission/drain, per-participant identity,
foreign account credentials, restricted kinds/admin methods, malformed bodies,
duplicate work, retained unknown outcomes, private socket ownership and slow
headers. Caller wiring, credential provisioning, controller lifecycle/admin
review, invocation deferral and actual job coverage remain unfinished. This socket
is not installed or exposed by the current account/gateway images.


## Maintenance participant client candidate

`cloud_maintenance_client.py` supplies the worker-side `MaintenanceClient` for an
explicit absolute Unix-socket path and participant credential. It checks private
owned parent/socket permissions, refuses symlinks at those entries, checks socket
identity across connection and never falls back to TCP, DNS, proxies or redirects.
The caller must provision trusted parent paths and distinct account/participant
credentials; the client does not discover or load them automatically.

`admit(work_id, kind)` returns normally only after the exact successful admission
response. `finish(work_id, unknown=...)` records a terminal known/uncertain outcome.
There is no execution decorator that might mistakenly finish a queued async job
when its initial HTTP request returns. Future callers must retain the ticket for
the complete operation and perform their ordinary WhatsApp authorization checks
separately. Neither admission nor this client grants recipient/tool permission.

The client performs one request per explicit call, with no internal retry. A
whole-request deadline (default 1.5 seconds, maximum 2) and bounded strict response
parsing reject duplicate/ambiguous headers and JSON, oversized/truncated bodies,
redirects, non-boolean confirmations and unexpected fields. Errors disclose no
socket paths, credentials or backend bodies. A timeout/parser error can follow a
committed ticket; do not start work, create a replacement ID or infer absence.
Lost finish confirmation likewise must not cause the underlying action to repeat.

Nine real-socket fixtures cover success/unknown outcomes, closed admission,
wrong credentials/kinds, lost admission/finish replies, malformed and ambiguous
responses, private-path checks and delayed confirmation. No live caller uses this
client yet. Original Go MCP participation, async worker ticket lifetimes,
controller provisioning/recovery and invocation deferral remain unfinished.


## Optional media-provider worker participation

`MediaWorkers(..., maintenance={account: participant_client})` now supports an
explicit per-account participant map. If supplied, it must cover exactly the
worker accounts and provide admit/finish methods for every account. There is no
automatic discovery or partial fallback. The default `None` preserves existing
worker behavior; the installed daemon/service does not supply this option.

For each pending verified job, the worker admits the stable job ID as `provider`
before provider preflight or dispatch. The ticket spans the complete
`controller.execute` call and its payload cleanup. Known terminal ledger states
(succeeded, cancelled, expired, interrupted) record a known finish. Exceptions,
unknown outcomes or nonterminal returns record unknown where possible and halt
the worker. Lost admission confirmation prevents dispatch; failed finish recording
leaves the ticket active. Neither path automatically creates a new ticket or
repeats the send. Existing durable media claims remain the send-idempotency
boundary; the maintenance ticket is additional lifecycle accounting.

A stop occurring after admission but before claim can leave a verified media job
and an unknown maintenance ticket. This deliberately requires review rather than
silently recycling its ID. The controller supervisor must distinguish planned
maintenance from service failure and resume only through the approved procedure;
that lifecycle integration is not implemented by this hook.

Eight fixtures combine the real ledger/payload/controller, background worker,
Unix-socket server/client and fake provider. They cover both account labels,
closed admission before preflight, drain during a blocked provider call, uncertain
send, lost admission/outcome recording, nonterminal stop and incorrect bindings.
The gate is held only after the known outcome is recorded in the successful drain
case. None sends to WhatsApp or measures physical Pi cleanup.

This is **provider dispatch participation only**. Receiving uploads, download
jobs, original/legacy Go MCP calls, reconciliation workers, invocation deferral
and Supervisor operations are not all covered. It cannot support a true live
quiescence claim yet. No daemon option, credential provisioning or startup wiring
activates the hook; published 0.1.33 images predate this optional source change.


## Optional archive-reconciliation participation

`ArchiveReconciliationAttempts(..., maintenance=participant_client)` now supports
an explicit reconciliation participant. The existing validated account/read grant
and ledger-state checks still run first. Receiving, verified or dispatching jobs
are not read; already-resolved jobs and expired scopes do not acquire tickets.

For an eligible unknown send, the worker admits a stable ticket bound to account,
job and read-approval identity before constructing/calling the archive verifier.
The ticket remains active through the verifier's archive query and durable ledger
reconciliation. Normal completion records known. A verifier exception records
unknown where possible; unavailable admission or finish confirmation leaves the
committed ticket unresolved. In guarded mode all such failures stop further tick
attempts rather than use a new ticket or blindly repeat an archive read.

The default `maintenance=None` retains the prior bounded three-attempt policy;
installed daemon configuration is unchanged. Guarded reconciliation needs trusted
controller review before resuming after uncertainty. This ticket accounting does
not prove that a read grant is valid or that a delivery occurred; those checks
remain in the original archive verifier and approval configuration.

Six fixture tests use the real maintenance socket/client/gate with a synthetic
archive verifier, covering A/B completion, closed admission, in-flight drain,
uncertain read, lost confirmations and skipped in-flight/completed/expired jobs.
Existing unguarded lifecycle tests also pass. Live archive access was not used.
Receiving uploads, download lifetimes, original MCP calls, invocation deferral,
Supervisor work and controller provisioning/release remain integration gaps.


## Go participant client candidate

Downloads and original MCP calls execute in Go rather than the Python worker.
The unconnected cloud-scope candidate now includes a `maintenanceParticipant`
interface and `maintenanceClient` implementing the same private admit/finish
protocol. This is an internal dependency, not a new MCP tool or HA option.

Configuration supplies an absolute socket path and credential. Each operation
checks owned mode-0700 parent/mode-0600 socket entries, rejects symlinks at those
entries, and verifies socket identity across connection. The HTTP transport dials
only that Unix socket; proxies, redirects and keep-alive reuse are disabled.
Calls have a two-second maximum context deadline, honor an earlier caller
deadline, bound responses to 4 KiB, and require exact boolean result shapes with
no duplicate keys or trailing JSON. Errors and debug formatting omit credentials.
No automatic request retry exists, including after a lost admission reply.

Real Unix HTTP fixtures cover A/B-labeled requests, exact input/output shapes,
lost confirmations, malformed results, private paths, invalid arguments, deadlines
and redirects. These tests are separate from Python-server interoperability and
actual download lifecycle integration, which remain to complete. The client is
not provisioned or used by any installed service. It does not establish full
maintenance coverage or authorize a read/send.

The Go/Python protocol is now exercised together: a Go test launches the actual
Python controller in a temporary private directory, uses the real Unix HTTP
endpoint, and checks admission/drain/known/unknown state against SQLite. It also
checks cross-account credentials and participant isolation. The inherited stdin
control pipe belongs only to this test fixture; it is not an admin API or runtime
configuration path. Lifecycle wiring remains required before deployment.

### Optional Go download lifecycle accounting

`DownloadJobs.enableMaintenance` is an internal startup-only dependency hook; it
cannot be called after a job exists and is not a public MCP action or a new HA
option. Existing startup does not enable it yet. When supplied, Begin records its
stable job identity and obtains admission before fetching any bytes. Missing
admission confirmation makes that approval interrupted; an identical request
cannot dispatch again and a different key cannot replace it.

An admitted ticket remains active through fetch and the entire ready-payload
lifetime. Release, expiry or shutdown can cancel a worker but cannot finish its
ticket until that worker actually exits and any returned descriptor is closed.
Successful cleanup finishes once. Fetch errors, cleanup errors or uncertain
persistence produce an unknown outcome, requiring review; a missing finish
acknowledgement is never automatically retried. The controller therefore retains
an active or unknown ticket rather than assuming the container can be stopped.

The file close helper now reports cleanup errors while retaining exact-inode
pathname checks. Existing callers still close files as before; maintenance uses
the error to avoid claiming a safe stop. No physical Pi cleanup is proven by this
hook. Controller provisioning, recovery reconciliation and full startup wiring
remain required, alongside original MCP calls and other participants.

### Optional ordinary MCP call accounting

Internal `maintenanceCalls` middleware obtains a unique `original_call` ticket
before invoking a tool handler. It does not alter schemas or arguments, grant
permission, or register itself. A composition test places existing CloudScope
outside it, so unauthorized requests never enter accounting or the provider.
Legacy routes will still require the same hook plus their existing authorization.

The ticket spans actual handler execution, not the caller's cancellation signal.
Success records a known outcome. Handler errors, tool errors, panics, malformed
results and cancellation after dispatch record unknown outcomes conservatively.
Cancellation after admission but before dispatch is known to have no effect.
Missing admission acknowledgement prevents dispatch; missing finish confirmation
never changes the original successful receipt or triggers a repeat write. Neither
credentials nor request content are recorded by this middleware.

This tracks handler lifetime only. Detached/background work must enlist its own
ticket before the handler returns. Discovery and protocol metadata are passed
through; they are not WhatsApp operations. The middleware is not wired into either
live or candidate startup yet. Full stop safety additionally needs all legacy
routes, invocation events, direct HTTP media paths, asynchronous workers and
controller provisioning/recovery. It must not be marketed as a complete barrier.

### Optional upload staging lifetime

`MaintainedUploads` wraps a fresh account-bound MediaController before exposure.
It admits the stable ledger job as `upload` before payload allocation and retains
that ticket through receiving and verified staging. A counter spans concurrent
controller operations; status, cancellation or expiry cannot finish the ticket
while an execute/provider call remains active. Terminal state plus successful
payload release finishes the ticket. Uncertain provider or cleanup results stay
unknown; lost acknowledgements are not retried. Completed commit/execute retries
return the existing terminal status without sending again. Unadmitted nonterminal
jobs cannot upload, commit or dispatch through the wrapper.

Ten fixtures use the actual SQLite maintenance gate and authenticated Unix client
with synthetic payload/provider data, including both accounts, draining, lost
admission/finish replies, cleanup failure, cancellation, expiry and concurrent
provider work. The wrapper preserves existing controller concurrency rather than
holding a lock across provider sends. It is included by the candidate's existing
media module copy rule but is not enabled by daemon startup. Trusted periodic
`settle()` calls are needed for idle expired uploads; complete shutdown, recovery,
v2 factory wiring and controller provisioning remain unfinished. No automatic
release of uncertain work or new permission is implied.

### Coordinator integration of upload/provider accounting

MediaService now accepts an optional trusted `maintenance` dependency mapping
with exactly distinct `upload` and `provider` participants. This is a Python
construction dependency, not an HA option or caller-supplied MCP argument. None
preserves existing behavior. Both v1 exact-file controllers and v2 per-job
controllers receive upload tracking; the provider worker receives its separate
participant. V2 begin retries reuse the existing controller/ticket rather than
constructing a new wrapper. Multiple jobs retain independent tickets.

The existing worker loop now reaches upload expiry settlement through pending:
v1 explicitly settles before listing jobs, while v2 checks each controller's
terminal state. Shutdown still closes the socket first and waits for workers.
Only after drain does it close staging admission, cancel receiving/verified jobs,
release payloads and record their outcomes. A timed-out send retains both upload
and provider tickets and the payload. Repeating close may finish a later drain;
it never reopens admission. Unknown tickets still require controller review.

Six service fixtures cover both accounts/protocols, idle expiry, staging shutdown,
in-flight sends, multiple v2 jobs and invalid participant mappings. All use real
maintenance SQLite/Unix IPC and a synthetic provider. Daemon credential loading
and trusted participant provisioning remain unwired, so no deployed service has
been switched to this dependency. Whole-system stop safety still needs the Go,
invocation, recovery and operator integrations.

### Protected media-daemon participant configuration

Trusted Python startup can now pass `maintenance_directory` to `media_daemon.run`.
Omission preserves the existing behavior; there is no new CLI/HA flag or automatic
file discovery. When explicitly supplied, configuration loads before provider
readiness or service construction. Invalid or missing requested configuration
stops startup, rather than silently reverting to untracked work.

The directory must be absolute/canonical, owned by the process and mode 0700.
The fixed `participants.json` file must be an owned 0600 regular file with exactly
one link, no symlink, bounded to 8 KiB. Reads use directory-relative descriptors,
nonblocking/no-follow flags and metadata consistency checks. Schema is exactly
`version` (integer 1), `account` (matching trusted startup identity), and
`participants` (role-to-token mapping). JSON duplicate keys, extra fields,
nonfinite values and repeated or invalid tokens are rejected. The exact media
roles are `upload` and `provider`, plus `reconciliation` only when the archive
worker is enabled. Socket location is fixed to `controller.sock` in that same
directory; the document cannot select URLs or other paths. Errors and normal
representations do not include tokens.

Loaded clients reach both media protocols and the optional archive worker.
Account candidate preparation packages the three required maintenance modules;
A/B generated contexts are import-checked in isolated Python processes. These
checks do not start a live controller, provision credentials, create a private
socket or activate an HA option. Trusted provisioning must still create unique
credentials across accounts/participants and corresponding server-side roles.
Go startup needs its own matching protected loader, and the controller lifecycle,
operator ownership and invocation integration remain outstanding.

### Protected Go configuration and managed cloud construction

Go now loads the same fixed `participants.json` schema with exact trusted account
and role matching, unique tokens, private owned 0700 directory / 0600 single-link
regular file, bounded nonblocking/no-follow reads and strict JSON. The socket
remains `controller.sock` beside the configuration; no URL or socket path comes
from JSON. Wrong account, missing/extra roles, duplicate keys, symlinks, hardlinks,
FIFOs and unsafe modes fail with a generic error.

Optional `CloudStartup.MaintenanceDirectory` loads `original`, plus `download`
when downloads are configured, before cloud endpoint construction. The existing
scope check wraps ordinary-call accounting, keeping authorization before admission.
Downloads receive their separate participant before the handler is exposed or
persistence enabled. Invalid requested configuration prevents mounting /cloud/mcp.
Empty maintenance directory retains existing behavior; disabled cloud mode still
performs no file I/O. Existing public constructors retain their prior signatures.

Both account fixtures exercise managed construction through TLS with real MCP SDK
calls and synthetic Unix maintenance responses: discovery does not enroll work,
approved calls do, scope rejection precedes enrollment, and unavailable admission
prevents the handler. Download construction also checks the separate dependency
and denial before fetching when its controller is unavailable. The main process
still does not supply this field: HA options/provisioning, legacy-route hooks,
controller supervision and invocation integration remain incomplete. These tests
are not live cloud or WhatsApp acceptance.

### Legacy MCP construction with maintenance accounting

`NewMaintainedLegacyServer` is an optional trusted Go constructor. With an empty
directory it delegates directly to the existing New constructor. When requested,
it loads an exact account-bound `original` participant before constructing the
server, then attaches the same handler-lifetime accounting used by cloud calls.
Invalid configuration returns no server and never falls back to untracked legacy
access. Existing options, catalog, aliases and provider authorization stay in New.

A/B fixtures run the original mark_read tool through authenticated loopback TLS
and the MCP SDK with a synthetic WhatsApp backend. They compare the complete tool
catalog to ordinary construction and check permitted writes, recipient denial,
read-only mode, maintenance denial and lost finish acknowledgements. Successful
effects occur once; denied effects do not reach the provider. These fixtures do
not cover a live Mac session or establish full protocol parity by themselves.

The command entrypoint still uses the original constructor. Selecting the new
constructor, private participant provisioning, direct HTTP media/pairing routes,
background work, invocation buffering and controller supervision remain open.
No HA flag or live legacy route has been changed by adding this dependency.

### Direct media HTTP handler accounting

`NewMaintainedMediaHTTPHandler` is an optional constructor for a direct streaming
handler. It loads only an account-bound `download` participant; empty directory
preserves the original handler and invalid requested configuration returns no
handler. Authentication must wrap this layer, as verified by a configured fixture.
No route is mounted or activated by this constructor.

Admission precedes the handler. Its ticket remains active until ServeHTTP returns,
including deferred work; client cancellation alone never records a drained
handler. Write errors, short writes, failed flushes, HTTP error status, panic,
cancellation and declared-length mismatch produce an unknown outcome. A lost
finish acknowledgement cannot change delivered bytes/status or repeat the stream.
ResponseController deadlines/flushes delegate to the underlying writer. Connection
hijacking is denied because its lifetime would escape this ticket.

A/B loopback TLS fixtures verify exact synthetic bytes with streaming flushes.
Other fixtures check cancellation, denied admission, incomplete/error responses,
write/flush faults and authenticated configuration. This tracks handler lifetime
and observable transport errors; it does not independently prove physical payload
cleanup inside the existing handler or on the Pi. The real /media-download route
still needs startup wiring, and pairing/background/invocation paths remain open.

### Durable invocation deferral foundation

The current Slack publisher still holds pending invocation datagrams in memory.
New/edited invocation events use the same chat-level signal; neither includes a
message/version ID. `candidates/invocation_queue.py` adds an account-bound private
SQLite journal for future publisher integration, with no network, registration
or permission-changing code. It stores chat identities privately, never message
text or credentials, and returns batch objects without private representations.

A per-chat generation coalesces arrivals before claim. A claimed batch captures
the generation: successful acknowledgement retires only that snapshot, leaving
new arrivals pending. Claims and outcomes commit synchronously. A verified
not-dispatched batch can return to pending; uncertain delivery cannot automatically
replay. On restart, pending entries survive and claimed entries become unknown.
Additional signals cannot bypass an unknown batch for the same chat. This avoids
claiming exactly-once Slack delivery or message-level edit deduplication.

The directory/file are owner-only; explicit initialization cannot overwrite an
existing queue, a process lock prevents competing owners, and ordinary loading
never recreates missing state. Queued chats and retained batch receipts have
bounded capacity and no automatic tombstone deletion. Ten fixtures cover A/B,
arrival during delivery, process exit, uncertain outcomes, capacity and unsafe
files. Publisher integration, maintenance admission/defer semantics, recovery
review and provisioning are still required. The existing account scripts have
not been changed, and this module is not yet packaged into their runtime.

### Optional invocation dispatch ordering

`InvocationDispatcher` connects the journal to injected registration, publishing
and maintenance dependencies. It requires an exact queue account and generic
account label. Only bounded validated INVOKE datagrams enqueue chats. Existing
new/edited invocation events use this same format; ordinary activity/edit notices
are not promoted into invocation events by this dispatcher.

When pending work exists, maintenance admission precedes a durable queue claim,
registration and Slack publishing. The queue batch uses the same opaque ticket ID
for recovery correlation. Closed admission therefore does not consume retained
queue-batch capacity, register a chat or send a trigger. A lost admission reply
leaves pending data intact and any accepted controller ticket unresolved.

Registration reuses the existing WatchRegistry mapping; labels are validated and
only the generic account label and aliases reach the injected publisher. Slack
acknowledgement commits delivered state before maintenance finish. A missing
finish acknowledgement cannot repeat that delivery. An uncertain Slack response
quarantines the claimed chat batch. Registration failure leaves pending work but
records uncertainty for maintenance review. No automatic unknown reconciliation
or recipient permission expansion is provided.

Eight dispatcher fixtures use the actual private SQLite/Unix maintenance stack
and existing WatchRegistry with a synthetic publisher. A/B registry scripts were
confirmed identical. Queue identifiers cannot be reused and stored chat lengths
are bounded. The original publisher loop, startup queue ownership, activity/test
signals and operational recovery still need integration; these modules remain
unwired and are not shipped by candidate preparation yet.

### Optional durable mode in both publisher loops

Both account copies of slack_signal.run now accept an optional injected
`invocation_factory`. It receives the existing WatchRegistry, configured generic
account label and existing publisher callback. Returned dispatchers must provide
accept, dispatch_once and publish_signal. A requested factory failure closes the
publisher socket and returns without legacy fallback. No factory preserves the
existing publisher behavior, including existing routing and retry rules.

Maintained mode queues validated invocation datagrams before delivery and checks
persisted pending work every five seconds, including after restart without a new
datagram. Queue failure stops the loop rather than dropping into in-memory mode.
Startup and ordinary activity probes use maintenance admission too; the generic
probe method rejects invocation text so it cannot bypass the journal. Ordinary
activity remains best-effort and does not gain invocation deduplication guarantees.
A failed maintained activity probe is throttled by its existing cadence without
blocking the socket loop for 15 seconds, keeping invocation ingestion responsive.

Candidate preparation packages the queue/dispatcher and isolated A/B import checks
include them. Real account-loop fixtures use local datagram sockets, the real
private maintenance controller and synthetic publishing. They verify persisted
work, closed maintenance, account-qualified aliases and no fallback. Startup still
does not supply a factory, so no installed publisher has switched modes. Queue
ownership/provisioning, unknown review, orderly publisher drain and events lost
before UDP reception remain open; durability begins only after queue acceptance.

### Invocation uncertainty review primitives

The private journal now offers bounded `unknown_batches` pages and exact
`review_snapshot` metadata without exposing chat identifiers, messages or tokens.
Snapshot hashes bind account, batch and current per-chat generations. A trusted
operator can call `resolve_unknown` only with an exact snapshot, decision
`delivered` or `not_sent`, and an evidence digest. These are internal methods,
not MCP tools, a CLI, an automated policy decision or a grant of permission.
The digest is an audit reference: its syntax does not prove Slack delivery or
owner approval. A future operator integration must supply verified evidence and
explicit authorization before invoking this operation.

Resolution and its audit receipt commit together. Verified delivery retires only
the claimed generations; later arrivals remain pending. Verified non-dispatch
returns work to pending under a new batch. No send occurs during resolution.
Identical review retries are harmless, even after later work completes; conflicting
reviews, stale snapshots, foreign-account snapshots and old normal finish calls
cannot rewrite history. Existing journals receive only an additive reviews table
after account validation, preserving all queued state.

Nine fixtures cover inventory bounds, reopen/migration, both accounts, same-ID
cross-account snapshot rejection, new arrivals and conflicting/stale evidence.
The maintenance ledger remains separate: resolving an invocation does not clear
an uncertain maintenance ticket. Coordinated recovery, evidence inspection and
owner-facing review UI remain unfinished; no live uncertainty was resolved.

### Configured invocation publisher ownership

`InvocationPublisherOwner` loads the exact `invocation` participant from protected
configuration and opens an already-initialized, account-bound queue. It never
creates missing queue state or falls back to legacy delivery. The generic account
label is validated before opening state and must match publisher binding. The
owner can bind once as invocation_factory, wrapping accept, dispatch and probe
calls with a shared active-operation count.

Its stop event is supplied to the publisher loop. `close(timeout)` stops new
operations and requests loop termination, then waits only for active operations.
If timeout expires, it returns false and retains the journal/owner lock. A later
close can finish after calls drain; it never reopens admission. Late callbacks
cannot access closed storage. Confirmed and unknown outcomes survive reopening;
closing does not resolve a maintenance ticket or replay a batch.

The caller must still join the publisher thread before unloading the process;
storage drain alone is not thread termination. Five fixtures cover A/B loops,
undrained publication, repeat close, missing/wrong configuration, one-time binding
and unknown persistence. Candidate packaging includes this module. Entrypoint
ownership, private queue initialization, controller supervision and coordinated
review remain pending, so no installed runtime starts this owner yet.


### Local maintenance controller lifecycle

`scripts/cloud_maintenance_controller.py` owns an existing account-bound gate
and separate private `controller.sock` endpoints for configured cloud, legacy,
media, publisher and direct HTTP participants. Exact component role sets,
canonical owned 0700 directories and globally distinct credentials are validated
before opening the ledger. Actor namespaces include the component so an original
call in the legacy endpoint cannot finish an identically named cloud call.
Credentials are supplied by trusted configuration; this class neither generates
nor publishes them, initializes a ledger, releases admission, nor exposes admin
RPC. A partial startup closes its owned sockets and leaves admission closed.

Close first drains admission, keeping participant sockets available while work
finishes. The 0–60 second timeout bounds waiting for admitted work; socket teardown
adds the existing bounded connection/shutdown latency. A timeout retains socket,
ledger and owner lock; later close resumes the same cycle. Unknown work prevents
shutdown until separate trusted reconciliation. Successful close holds the gate
before closing sockets and SQLite; restart never implicitly reopens admission.

The component roster is not whole-runtime coverage evidence (`coverage_verified`
remains false). HA entrypoint activation, credential provisioning, operator review,
all background paths and process/thread supervision remain required. This is a
local lifecycle building block, not an installed maintenance service or authority
to deploy, restart or send WhatsApp messages.


### Explicit maintenance state provisioning

`cloud_maintenance_provision.initialize(directory, account, components)` is an
internal trusted setup operation, not an MCP tool or automatic HA startup path.
The parent must already be canonical, owned and 0700. Initialization exclusively
creates a fresh root, an account-bound held gate, component directories and private
0600 participant files with independently generated credentials. If a publisher is
configured, it also initializes the account-bound invocation journal. It returns
no credentials. Files and directory entries are synced; the exact account/role
completion manifest is written last. Existing roots, including incomplete roots,
are never replaced, repaired or deleted. Failed setup requires trusted inspection.

`open_controller(directory, account, components)` requires that exact completion
manifest and protected credential files; the trusted caller supplies the roster.
It opens the existing gate and separate participant sockets without releasing
admission. Missing state, changed roles, wrong accounts, public files and symlinked
markers fail closed. Callers continue to load each component's clients through
`load_participants`. These APIs use the calling OS identity; deployment must choose
and consistently preserve the runtime UID/GID. They do not chown existing data or
claim isolation against a process with the same UID or root access.

The candidate packages these modules for both accounts. HA setup activation,
owner consent, review-based release, process supervision and the remaining
background-path coverage are still unfinished. Provisioning does not itself grant
WhatsApp access or establish a verified whole-runtime maintenance barrier.


### Candidate process entrypoint maintenance wiring

The backend candidate now selects its maintained legacy MCP constructor, direct
HTTP media wrapper and cloud startup dependency when the trusted process environment
sets `HA_DOT_MAINTENANCE_ENABLED=true`. Paths are fixed beneath
`/data/cloud-maintenance` (`legacy`, `http`, `cloud`); the legacy/HTTP account is
`HA_DOT_MAINTENANCE_ACCOUNT`, while the cloud loader retains its existing exact
cloud account binding. Empty/default configuration preserves original behavior.
Requested invalid legacy/HTTP files fail backend construction; cloud configuration
failure leaves the cloud route unavailable. HTTP bearer authentication stays
outside maintenance admission. No token is passed in process arguments.

The media daemon accepts an explicit `--maintenance` flag selecting only
`/data/cloud-maintenance/media`. The media child supervisor passes that flag only
for a boolean-true dependency; generated A/B parents propagate the same explicit
maintenance environment switch. Participant loading still precedes provider or
service construction, so missing requested configuration cannot fall back to
untracked media execution. The child environment remains minimal and contains no
maintenance credentials.

These hooks are not exposed as an HA option, and no running app was changed.
Generated candidate parents now wire controller/publisher startup and ordered
shutdown. Approved provisioning/cutover and remaining background-path coverage
still need integration and acceptance.
Do not activate the environment switch as a substitute for that work, or interpret
these entrypoint hooks as verified full-process maintenance coverage.


### Controller process lifecycle

The packaged `maintenance_daemon.py` process opens only pre-provisioned state.
Its explicit profile flags select cloud/download, media/archive and publisher
participants alongside legacy and direct HTTP participants. Invalid dependency
combinations fail before opening state. `--account` binds the ledger; the default
root is `/data/cloud-maintenance`. No flags initialize credentials, release a
held gate or reconcile unknown work.

The process emits exactly `maintenance_controller_ready` on stdout after its
participant sockets start. This means transport readiness only, including when
the gate is held; it is not permission to resume writes. SIGTERM/SIGINT requests
admission drain while keeping completion IPC available. The default drain wait
is 30 seconds (explicit test/operator bounds 0–60). A clean drain exits zero and
removes owned sockets. A timeout exits nonzero without changing unfinished work
to success or releasing admission; reopening the ledger classifies unfinished
work as unknown. Stale socket files after an uncertain exit are deliberately not
removed by automatic startup and require trusted recovery inspection.

The generated candidate parent starts/checks this process before dependent
workers and requests drain before stopping them. Its controller launch selects
a 60-second drain budget; exceeding it preserves uncertainty. The installed HA
entrypoint is unchanged. Local subprocess fixtures prove lifecycle behavior,
not live maintenance coverage, recovery completion or Pi storage cleanup.


### Parent-side controller ownership

`maintenance_supervisor.MaintenanceChild` starts the controller through `su-exec`
with an explicit UID/GID, account and boolean profile flags. It passes only PATH
and PYTHONUNBUFFERED in the environment, no credentials or participant JSON.
Construction waits for the exact bounded readiness line using a monotonic deadline
and partial-read handling. Missing, malformed, partial or late readiness fails
construction and reaps the child; no backend fallback or automatic restart occurs.

The trusted parent must call `check()` while running; an exited controller raises
an error requiring dependent work to stop. `stop()` sends SIGTERM and waits for
its drain, then kills/reaps only if the deadline expires. It returns false after
forced termination or any nonzero exit, and repeated stop preserves that outcome.
This is not permission to discard unknown ledger entries or unlink stale sockets.
Readiness remains transport-only and does not release a held gate.

Both candidate images package this helper. Local tests execute real controller
children under the test runner identity, with the expected su-exec command shape
checked by the launcher adapter; they do not prove deployed UID/GID changes.
The generated candidate parent now instantiates the helper and connects periodic
checks and ordered shutdown behind the existing explicit default-off switch.
Deployed privilege/ownership and remaining runtime coverage still need acceptance.


### Publisher storage ownership and alias durability

The existing parent publishes as root and atomically replaces
`/data/slack-watch-chats.json`. A future unprivileged publisher cannot assume write
access to that parent directory merely because the JSON file belongs to its UID.
Do not grant broad write access to `/data` to solve this. Publisher process
integration requires a reviewed writable registry location/migration, preserving
existing AUTO aliases, account identity, backend configuration and rollback state.
This remains an explicit startup-integration dependency.

Both account source publishers now fsync the registry directory after the atomic
file replacement and before returning a newly registered alias. Startup also
syncs the parent after loading existing automatic mappings, so a visible rename
from an interrupted sync cannot bypass durability through the registered-chat
fast path. File/rename/directory ordering is covered locally. If directory sync
fails, no newly registered alias is returned for Slack publication; durable
invocation dispatch remains pending with maintenance uncertainty recorded.
Already-registered calls do not add repeated writes or fsync operations.

These changes are source candidates, not part of a newly installed/published
release. Filesystem fsync behavior still requires the planned Pi acceptance;
these tests do not claim protection against every hardware/storage failure.


### Explicit registry snapshot migration primitive

The candidate's `invocation_registry.migrate_registry(source, destination,
account, expected_sha256, uid, gid)` prepares a fresh private registry directory
for the publisher UID/GID. The intended destination is beneath the existing
private store (for example `/data/store/invocation-registry`), not a writable
`/data`. It requires a previously reviewed exact source-byte digest and stopped
registry writers. It validates a private regular single-link source, strict map
syntax, unique aliases/chats and bounded size (8 MiB / 100,000 entries); copies
bytes unchanged; syncs data and directories; rechecks the source observation;
and writes an account-bound completion record last. A missing source is accepted
only with the explicit digest of the empty map bytes `{}`. It is never inferred
from an unreadable source.

Existing destinations, including partial state, are refused without replacement
or cleanup. Source data and permissions remain untouched. `load_registry` checks
completed account-bound state under the runtime UID and allows later valid
publisher updates; it does not require current contents to equal the original
snapshot. Both account registry implementations retain the original aliases and
can append mappings at this destination in local fixtures.

This primitive does not prove writers are stopped: the source recheck detects
observed changes but is not a cross-process lock. It does not update backend
configuration, switch the parent/publisher path, grant permissions, or provide an
automatic rollback. Once new mappings are written at the destination, the old
source is stale; rollback must reconcile the current mapping set before returning
to an old path. A complete approved cutover/recovery procedure and actual Pi
UID/GID/filesystem acceptance remain required. No live registry was migrated.


### Durable publisher process entrypoint

The candidate now packages `invocation_daemon.py`. A trusted parent launches it
under the runtime UID, passes an already-bound private Unix datagram socket with
`--event-fd`, and sends one bounded JSON object on stdin then closes the pipe.
The JSON fields are exactly `webhook`, `bot_token`, `channel`, `watch_chat`,
`watch_map`, and `account_label`; no MCP token is needed. Credentials are not
command arguments, environment variables, durable queue fields or log output.
Input is limited to 64 KiB and a five-second deadline, with duplicate JSON keys
rejected. Bot/webhook and alias configuration retain the existing restrictions.

Default paths are `/data/cloud-maintenance`,
`/data/store/invocation-registry`, and `/data/store/dot-events.sock`. Explicit CLI
path arguments are for trusted setup/test callers, never MCP requests. The child
checks the socket's type, bound path, private parent/mode/owner; loads the exact
account's migrated registry and maintenance participants; and opens the existing
invocation journal. It never creates or migrates that state. Once the existing
publisher binds successfully it emits `invocation_publisher_ready` on stdout;
other generic publisher diagnostics use stderr. Readiness does not release a gate
or prove Slack delivery. A held gate can accept durable pending invocation events
without registering a new alias or posting to Slack.

SIGTERM/SIGINT stop the loop, then close the socket and queue owner. Unexpected
loop termination is nonzero; uncertain Slack acknowledgement stays quarantined
in both durable queue and maintenance state. Tests use actual child processes and
private sockets with an explicitly fake Slack sink; no test contacts Slack or
proves deployed UID switching. Parent pipe/descriptor ownership, process launch,
backend registry-path selection, health monitoring and coordinated drain remain
to be wired before HA activation.


### Parent-side durable publisher launch

`InvocationChild(account, uid, gid, configuration, event_socket)` packages the
publisher startup contract for a trusted parent. It validates and serializes the
bounded configuration, launches through su-exec with a minimal environment,
passes only the event descriptor explicitly, and streams credentials over stdin.
The pipe is nonblocking and startup has one monotonic deadline spanning input and
readiness; a child that does not read or signal readiness cannot hang startup.
The exact `invocation_publisher_ready` line is required. No configuration bytes or
Slack credentials appear in the command or child environment.

After readiness, the parent closes its event socket and startup pipes: ownership
has transferred to the child. On failure the child is reaped but the caller's
event socket remains open for cleanup; fallback publication is not authorized.
`check()` detects an exited/stopped child, and `stop()` preserves clean versus
forced/nonzero outcomes without restart. Controller and publisher share the
PrivateChild readiness/exit implementation; their launch/configuration contracts
remain separate.

Five parent-launch fixtures execute actual publisher children with fake Slack
sinks for both accounts, validate socket handoff, blocked input/readiness cleanup
and unexpected exit, and assert the production command/environment shape. They
run under the test UID, not a deployed su-exec identity change. Both candidate
build contexts package the helper. The generated parent now wires the calls,
selects a pre-migrated registry, monitors the child and orders shutdown. Approved
state migration/cutover and actual Pi acceptance remain required before activation.


### Assembled candidate parent startup and shutdown

When the existing trusted `HA_DOT_MAINTENANCE_ENABLED=true` switch is explicitly
selected, both generated parents validate the pre-migrated registry under the
runtime UID, select that exact path for the backend, and fix the maintenance
account to their build identity. Root startup may validate files owned by the
specified runtime UID; unprivileged callers cannot select another UID. Startup
never migrates or provisions state, releases admission, or changes recipients.
The default path remains the existing registry and legacy publisher thread.

Managed startup orders controller readiness, publisher readiness (when Slack is
configured), media child, then backend. Early termination signals prevent remaining
children from starting; any startup failure runs cleanup. While waiting for the
backend, the parent checks controller/publisher liveness. Shutdown requests controller
drain without waiting, stops the publisher, stops media before the backend, waits
for controller exit, and releases media-owner state last. All cleanup paths are
attempted after a child failure; unconfirmed/unclean cleanup prevents explicit owner
release and raises a review-required error. Controller drain and process waits
remain bounded, so slow/failed workers may still require durable recovery.

Nine new orchestration/generated-parent fixtures cover both accounts, enabled and
disabled paths, actual generated main execution with synthetic process/network
substitutes, startup interruption, partial failure, monitoring and cleanup order.
Combined with real local child-process fixtures, this verifies composition locally;
it does not prove installed HA behavior, full background/pairing coverage, usable
backup recovery or a live maintenance barrier. No new HA option or live activation
was added. The next native candidate build and approved Pi acceptance remain gates.


### Native candidate runtime-identity acceptance fixture

`tests/integration/check_candidate_managed_processes.py` is scheduled inside each
fresh A/B candidate image on both native architectures. Docker supplies `--network
none` and an empty `/data` tmpfs. The fixture initializes synthetic held state under
UID/GID 65532, moves only that fresh tree into the fixed runtime path as root setup,
and uses the real MaintenanceChild/InvocationChild su-exec launch contracts.
It verifies `/proc` identities, private socket handoff, durable pending invocation
receipt, held-gate registry stability, clean shutdown and reload. With the publisher
stopped, it verifies real runtime-UID atomic registry writes and existing alias
preservation, while `/data` remains root-owned 0755 and unwritable to the runtime.

No WhatsApp process, session, credentials or gate release is used. The synthetic
Slack configuration remains blocked by the held gate and container networking is
disabled. The fixture's root preparation is not production installer/cutover proof;
tmpfs behavior is not Pi filesystem or physical media-cleanup acceptance. Local
syntax checks pass; execution results must come from the new native CI run.


### Bounded unresolved maintenance inventory

A trusted local controller owner can call `MaintenanceGate.unknown_work(limit=20,
after=None)` to inspect unresolved tickets without raw SQL. Limits are 1–100;
results contain the account, gate phase/cycle, total unknown count, a bounded
work-ID/kind list with account-bound snapshot fingerprints, recorded component/local
IDs when available, and a continuation cursor. Active/completed work is excluded. The method does not change outcomes,
release admission, validate evidence or authorize execution. It is not exposed
through participant sockets, cloud MCP, Slack or a new admin endpoint.

Ticket IDs are opaque; this inventory does not infer a corresponding media job,
invocation batch or remote effect. Snapshot hashes identify observed local records,
not proof that a write succeeded or failed. Cursor ordering uses retained work IDs;
concurrent newly-unknown records can sort before a cursor, so start a fresh review
from the beginning before final maintenance approval. The gate independently
rejects hold/release while any active or unknown work remains. Cross-journal
correlation, reviewed resolution UI and recovery evidence collection remain open.


The first native run of the runtime-identity fixture failed during fixture setup:
its bootstrap directory was on `/tmp`, while `/data` was a separate tmpfs, so the
rename returned EXDEV on both architectures before controller/publisher acceptance.
The fixture now stages its fresh private tree under `/data` itself and removes the
bootstrap directory after the same-filesystem rename. This preserves /data's
root-owned 0755 mode and the runtime-owned 0700 staged state. Production runtime
code and permissions are unchanged; a new native run must verify the correction.


### Explicit stale controller-socket recovery

Ordinary startup still refuses existing socket paths. A trusted operator may
explicitly select `--recover-stale` on the controller daemon (or the corresponding
local constructor keyword) after reviewing stopped/failed controller state. This
is not selected by the HA parent or exposed as an MCP operation. Recovery requires
ownership of the existing account ledger and closed admission (held or draining),
including when no socket exists. Open admission cannot use this recovery path.

For each fixed private component endpoint, recovery requires an owned 0600,
single-link Unix socket and a bounded connect probe that returns ECONNREFUSED.
A live listener, timeout, other connection error, regular file, symlink, wrong
mode/owner or changed inode is rejected without deletion. The gate lock covers
checking and removing the refused socket; the existing ledger owner lock prevents
another legitimate controller from starting concurrently. Stable trusted private
directories and operator review are still required; this is not protection against
a malicious process with the same UID or proof all previous workers are stopped.

Only the stale endpoint is removed/rebound. Credentials, grants, queued invocations,
unknown tickets and gate ownership/cycle remain intact. Restored IPC does not
reconcile anything or resume admission: unknown work continues to prevent hold
and release. Local A/B subprocess tests restore IPC after an uncertain exit and
confirm new admission remains denied and the unresolved ticket survives. Actual
Pi recovery and evidence-backed release remain separate acceptance requirements.


Corrected fixture execution is now verified by native run `47419576903`: both
accounts logged the real-UID/held-queue/migrated-registry/shutdown PASS on both
architectures, and all four jobs passed. Earlier EXDEV runs remain failed. This
result covers the disposable container identity fixture; it does not extend to
Pi acceptance or the newer explicit stale-socket recovery changes.


### Durable ticket origin for recovery review

Participant admission now records the authenticated component name and its local
work ID alongside the namespaced ticket in the same durable ledger transaction.
The RPC server derives this identity from its configured credential mapping; clients
cannot submit or override a participant field. The gate verifies that the ticket
hash matches the component/local-ID pair. No token, message, recipient, file bytes
or Slack payload is stored as origin metadata.

`unknown_work` returns `participant` and `local_work_id` for tickets admitted with
that metadata. Historical/direct tickets return null for both; no origin is guessed.
Observation fingerprints include recorded origin when present, while historical
unattributed fingerprints retain their prior format. This identifies the local
request source, not whether any external action succeeded. A local ID may itself
be opaque; cross-journal lookup must use the relevant protocol's verified mapping.
No unknown outcome, permission or release changes as a consequence of attribution.

Opening an existing ledger adds nullable origin columns only after validating the
account binding. Existing records, evidence and retry identities are preserved;
ordinary restart still classifies interrupted active work as unknown. Older internal
maintenance implementations that use positional four-column INSERTs cannot write
this expanded schema. Do not remove columns/tickets to force a downgrade: use a
compatible implementation or a separately reviewed full-state recovery procedure.
This schema has not been installed on HA or included in a new published release.


### Coordinated invocation review, internal only

`cloud_invocation_recovery.reconcile_invocation` is an offline operator library,
not a cloud tool, HA action, startup hook or exposed permission bypass. Before
using it, stop the publisher, own both existing journals and review actual Slack
outcome evidence. The maintenance gate must be closed with no active tickets.
The helper requires matching accounts, authenticated `publisher_invocation`
origin, exact batch ID, current queue/maintenance snapshots, an explicit
`delivered` or `not_sent` outcome and an evidence digest. Unattributed historical
records and other components are rejected rather than guessed.

The queue review is durably committed before the maintenance ticket is reconciled.
If the second commit fails, leave admission closed and repeat the exact same
request: the retained queue review makes this safe after process restart. Changed
arguments are rejected. A changed queue snapshot before review requires fresh
review, preserving events that arrived during uncertainty. The helper neither
posts to Slack nor releases maintenance; a reviewed `not_sent` batch remains
pending until a separately approved admission release and normal dispatch.
`MaintenanceGate.review_work` provides the bounded single-ticket binding needed
for retries; its fingerprint remains stable after review, while state/evidence
identify the recorded result. Local locks serialize these journal operations;
they do not establish external-worker quiescence or prove remote delivery.

This module is not packaged as a production recovery interface. Operator UI,
trusted evidence acquisition, known-terminal queue/orphan-ticket reconciliation,
reviewed release and physical Pi fault acceptance remain unfinished.


#### Recorded terminal receipts after lost finish acknowledgement

For a publisher whose queue already committed `delivered` or `not_sent`, use
`terminal_snapshot(batch_id)` and explicitly select `recorded=True` in the trusted
recovery helper. This path verifies the retained outcome instead of changing it.
It writes only an audit review before clearing the authenticated matching
maintenance uncertainty. A later queue generation or batch is not touched, and
retrying the same review after interruption remains safe. No release is implied.
The default uncertain-delivery mode remains separate and cannot substitute for a
terminal receipt. A reviewed terminal receipt proves local recorded dispatch
outcome only, not that Dot woke, read messages or replied.

This closes the known-terminal queue recovery gap described above. Admissions
without a queue batch, historical unattributed tickets, non-invocation signals,
trusted evidence acquisition, operator UI and physical Pi acceptance remain open.
The helper is still offline-only and is not a cloud tool or startup operation.


#### Inspect a recovery page before selecting an operation

`inspect_invocation_recovery(gate, queue, limit=20, after=None)` takes existing,
owned same-account journals and returns a bounded maintenance page correlated with
queue observations. It does not open files, clear work, send, register recipients
or release admission. Opening/reopening either journal separately still has its
documented restart semantics; do not describe that operation as read-only.

Each item keeps the authenticated maintenance origin/snapshot and, only for the
publisher invocation component, a queue observation. `review_mode` is one of:

- `unknown`: an uncertain batch snapshot; independent outcome review is required.
- `recorded`: an existing terminal receipt; use the explicit recorded-review path.
- `retry_original`: an audit review already exists; recover the exact original
  request and evidence. The audit digest cannot reconstruct or replace that evidence.
- null: no supported reconciliation path has been established. Missing batches,
  claimed work, historical unattributed tickets and other components require manual
  investigation; absence is never converted into a `not_sent` conclusion.

Output contains no JIDs, message contents or credentials. It reports current phase,
active/unknown counts and a continuation cursor, always with `observation_only=true`
and `execution_authorized=false`. Pages are bounded to 100 tickets. Refresh from
the beginning before final review because concurrent unknown transitions can sort
before the previous cursor. A matching record is not proof of remote Slack or Dot
execution. Operator integration and actual Pi recovery remain pending.


#### Durable original review requests and resume

New reviews now save an immutable, account-bound request in the queue's private
SQLite database before either outcome journal changes. It contains only the exact
review parameters and evidence digest, never raw evidence, message content or
credentials. Its SHA-256 ID matches the review binding retained by both journals.
`resume_invocation_review(gate, queue, request_id)` reloads those exact parameters
and repeats all current scope, account, outcome and snapshot checks. It cannot
send, infer approval, replace evidence or reopen admission.

The inspection report supplies a retained request ID for interrupted applied
reviews. It also includes up to five saved proposals per matching ticket, so a
failure before the first outcome commit can be investigated without database
queries. `saved_recovery_requests(batch, limit=20, after=None)` supplies bounded
pagination (maximum 100). A saved proposal is not an applied review: never select
or resume one automatically. An obsolete snapshot is rejected; a separately
reviewed fresh proposal gets its own immutable ID, leaving the old record intact.

A request-write failure prevents outcome changes. Identical requests are reused,
conflicting proposals never overwrite each other, and retained request count is
bounded by the configured batch capacity. Exhaustion requires review, not pruning.
The additive request table/index is created only after account validation. Older
reviews without a saved request retain a null request ID; original inputs/evidence
must still be recovered independently and are never synthesized from a hash.
This is an internal offline recovery API; no production UI, MCP admin route or
automatic startup recovery has been enabled.


#### Offline command entry point

The [offline invocation recovery guide](cloud-invocation-recovery.md) documents
`scripts/cloud_invocation_recovery_cli.py`: inspect, explicit JSON review, saved
request pagination and exact-ID resume. It requires an explicit offline assertion,
existing same-account private journals and exclusive ownership. It performs no
process management, initialization, release or network calls. Opening the journals
still performs restart classification/migrations; do not call the whole CLI
read-only. Four real subprocess tests cover A/B flow, owner-lock rejection,
missing/wrong-account state, malformed input and restart classification. This
command is not packaged as an HA/cloud action or invoked by startup.


### Acknowledged admission closure before dependent process shutdown

The managed parent previously sent SIGTERM to the maintenance controller first.
When the ledger had no tracked work, that controller could exit before backend
shutdown completed. This was not complete background-process quiescence, and no
live coverage claim was made; the parent lifecycle now separates those stages.

`MaintenanceChild.request_drain` sends `drain` over its inherited command pipe
and waits at most five seconds for
an exact private stdout acknowledgement. The daemon first durably closes admission
using `begin_drain`, then acknowledges. It keeps its ledger lock and participant
listeners until the parent performs final `stop`/SIGTERM after publisher, media
and backend cleanup. An empty tracked ledger no longer makes the drain request
terminate the controller. Already admitted workers can still report completion.
Readiness/admission-closed markers contain no credentials or private account data.

The command pipe belongs to the existing parent-owned process, not a remote admin endpoint.
Missing/invalid acknowledgement is a managed-shutdown failure: dependent cleanup
is still attempted, but parent media ownership is not explicitly released. There
is no process restart, implicit release or fallback to unacknowledged shutdown.
The parent and controller must come from the same reviewed candidate; older
controllers do not implement this protocol. Direct SIGTERM still invokes bounded
controller drain/close for cleanup and partial-startup failures.

Three new tests verify actual A/B process lifetime at zero/active work, owner-lock
retention, closed admission plus accepted finish IPC, acknowledgement failure and
invalid timeout handling. Existing parent ordering tests now require acknowledged
drain before workers stop. Full backend callback coverage, trusted container-exit
observation and physical Pi shutdown/recovery acceptance remain separate gaps;
this change alone does not set `coverage_verified` or `execution_authorized` true.


### Preserve forced/nonzero media and backend shutdown outcomes

Managed cleanup now calls `finish_media_children(..., require_clean=True)`.
`MediaChild.stop()` returns and retains a clean/unclean result: a required child
that never launched, nonzero exit, or forced kill cannot become clean on retry.
Backend forced termination or nonzero exit similarly fails that managed cleanup.
All remaining cleanup paths, including controller termination, are still attempted;
the parent does not explicitly close media ownership after an unclean result.
An eventual parent process exit releases OS locks, so this is not a persistent
lock guarantee or evidence that unknown external operations did not happen.

The default `require_clean=False` path preserves the existing legacy cleanup
behavior. No runtime option or deployment changed. Four new tests cover real child
clean SIGTERM/forced SIGKILL, sticky outcome/missing launch, strict backend/media
failure handling and parent ownership retention. Process exit is distinct from
verified external delivery and durable storage cleanup; full Pi fault/recovery
acceptance remains required.


### Supervise required media-process liveness in managed accounts

Both generated managed parents now check the configured media child before
starting the backend and on each existing managed polling iteration. A required
media process that never launched, exited (including exit code 0), or is stopping
raises a dependency failure and enters the same ordered drain/cleanup path.
Disabled media has no required process and remains valid. There is no automatic
worker restart, request replay or permission change.

`MediaChild.check()` establishes process liveness only. It does not establish
coordinator readiness, socket health, WhatsApp connectivity, job outcome or cleanup.
Managed diagnostic messages now say parent shutdown is required; legacy mode
retains its existing degraded-service behavior and does not call this check.
The normal polling interval is 250 ms, not an instantaneous or durable detector.

Three new tests cover missing/exited/stopping media, failure propagation out of
managed polling, and actual generated A/B entrypoints under launch/runtime loss.
They verify dependent cleanup and no explicit ownership release after unclean
media exit. Container/Pi fault acceptance and durable supervisor-failure evidence
remain separate requirements before claiming complete maintenance coverage.


### Durable supervision responsibility: controller-layer preparation

`MaintenanceGate.begin_supervision` reserves a `supervisor` work record before
managed dependents may be launched. This trusted-local operation is permitted
while admission is held because it records process responsibility, not permission
to call WhatsApp. It is not exposed through participant IPC. The active record
prevents maintenance hold/release from treating an empty request queue as complete.
A second active/unknown supervision record is rejected, IDs are never reused and
existing record capacity applies without pruning.

`MaintenanceController.begin_supervision` owns one generated runtime ticket.
`confirm_workers_stopped` requires closed admission and that existing lifecycle;
it records completion of that ticket only. It does not clear other active/unknown
work, verify remote outcomes, reopen admission or set coverage true. The trusted
parent must independently confirm clean dependent exits before calling it.

On interrupted controller reopen, the existing active-to-unknown classification
preserves the runtime uncertainty. A subsequent supervision run is rejected until
explicit evidence review resolves the old record. PID/process disappearance alone
is not evidence that an external send failed or completed. Held initialization
cannot be released while this record is active; startup/release sequencing must
respect that invariant rather than bypass it.

This step implements and tests the durable gate/controller contract only. The
daemon/parent completion handshake is not wired to these methods yet, so current
candidate startup does not gain durable runtime coverage from their presence.
The next integration must reserve before readiness/dependent launch and require
an acknowledged clean-exit assertion before final controller close. Missing or
unclean completion must remain unknown, not be automatically finished on SIGTERM.


### Managed runtime record activation and clean-exit acknowledgement

The generated managed parent now launches its controller with `--track-runtime --parent-control`.
The daemon reserves durable supervision responsibility before printing readiness,
so dependents are not launched before that record commits. Ordinary standalone
controller mode remains untracked unless explicitly selected; neither mode is a
claim of complete runtime/physical storage acceptance.

Shutdown closes admission via the acknowledged parent-pipe `drain` stage, stops
publisher/media/backend, then calls `confirm_workers_stopped` only if no parent
exception or cleanup failure is pending. That method sends `workers_stopped` through the same pipe and waits for
an exact private stdout acknowledgement after durable runtime completion. The
controller is terminated last. A partial-startup exception is passed into cleanup
and cannot silently authorize runtime completion merely because a failed child
constructor did not return an object.

Tracked SIGTERM does not auto-complete supervision and does not wait for a parent
confirmation that can no longer arrive. It attempts close immediately and exits
unsuccessfully if work remains. Unfinished runtime responsibility becomes unknown
on journal reopen and blocks another supervision reservation until trusted review.
Unresolved account work remains separately retained. If completion committed but
its acknowledgement was lost, the parent still reports failure; inspect the
retained ledger instead of assuming the acknowledgement or repeating effects.

Clean-exit acknowledgement neither releases admission nor authorizes live work.
A held bootstrap with an active runtime cannot be released; use a reviewed
stop/verify/release/start sequence, not an exemption from the active-record check.
Old controller/parent combinations do not support this handshake and must not be
mixed. No new public admin endpoint, HA option, credential or deployed grant was
introduced. The existing maintenance integration remains default-off.

Three additional tests cover actual A/B termination without completion, retained
unknown records, missing/wrong completion acknowledgements, and parent exception/
cleanup ordering. Existing successful lifecycle tests now explicitly confirm clean
worker exit. The native real-UID container fixture exercises this new handshake;
its result and actual Pi acceptance must be tracked separately.


### Offline reviewed runtime recovery without invocation mutation

`MaintenanceGate.reconcile_supervision` binds worker-exit review to the exact
account, generated runtime ticket, observation snapshot and evidence digest. It
requires closed admission/no active work and an unattributed `supervisor` ticket.
Only that record is reconciled; unrelated uncertain account operations remain
unchanged. Identical retries are accepted and conflicting evidence is rejected.
No admission release, new runtime launch, queue update or external operation occurs.

The offline command now provides `inspect-ledger` and `review-runtime`, explicitly
without a queue directory. The [operator guide](cloud-invocation-recovery.md)
documents the exact input and prerequisites. The command does not establish actual
worker/container exit; the trusted operator must verify and retain that evidence.
It does not fabricate missing origin or classify orphan invocation outcomes.
Four added gate/subprocess tests cover account/snapshot/scope boundaries, repeat
review and byte-for-byte preservation of the untouched invocation database.


### Container-exit observation is separate from image identity

`cloud_container_exit.observe_container_exit` validates supplied Docker inspection
bytes against an exact component/container ID/name/image and the expected run's
start timestamp. It requires an exited, non-running/non-paused/non-restarting/
non-dead/non-OOM state, PID zero, zero exit code and empty error. Started/finished
UTC timestamps are parsed without losing nanosecond precision; sentinel/unstarted,
reversed, future or mismatched-run timestamps are rejected. Observation age is
bounded to 30 seconds using explicit integer nanosecond clock values.

The field contract was checked against Docker's official
[Engine API v1.47 ContainerState specification](https://docs.docker.com/reference/api/engine/version/v1.47.yaml).
This is a parser/reference version, not a claim about the installed HA Engine
version. The validator accepts bounded inspection objects, rejects duplicate keys,
invalid types and non-finite JSON, and omits environment/mount/error/health-log
contents from results and errors. Five fixtures cover all three components,
state combinations, exact run binding, time/freshness boundaries and malformed data.

The result is only `matches_stopped_container_snapshot`. It explicitly leaves
source authentication, live barrier verification and execution authorization false.
A supplied/stale-forged clock or snapshot has no proven provenance. Even a genuine
observation does not keep a container stopped, prove another container stopped,
prove external WhatsApp outcomes or verify payload cleanup. The future trusted
collector must authenticate the source, bind the HA app and run, prevent concurrent
restart under held maintenance, and combine fresh runtime/journal/recovery evidence.
This helper has no Docker access, credentials, CLI or rollout preflight wiring.


### Collector privilege boundary (official-source review)

Research on December 4, 2026 used Supervisor source revision
`0097bc7b2f85e953202f4274b3e033706cc08f64`; this is upstream evidence, **not**
a verification of the installed Supervisor version or its effective policy.

- HA protection mode blocks `docker_api`. The upstream implementation mounts
  `/run/docker.sock` with `read_only=True` when protection is disabled and the
  option is requested. This filesystem mount flag does not establish a
  method-filtered Docker HTTP API. Do not describe it as an authenticated,
  exact-three-container inspection service or grant it to WhatsApp workers.
- Supervisor's Docker API module exposes configuration/registry/storage actions,
  not a general container-inspect relay. `/docker/info` cannot replace exact
  container ID, image ID, run start and exit evidence.
- The default Supervisor role supports info endpoints. The manager role covers
  substantially more than these three apps. A local allowlist in our transport
  limits our code's requests; it does not narrow the credential's server-side
  authority. Keep management credentials outside cloud tools and account workers.
- Raw app info and Docker inspections can contain private options/environment.
  Collect privately, extract only approved evidence fields, and never return raw
  responses through MCP, logs, setup HTML or the rollout journal.

Implementation direction: keep the existing three service containers and their
permissions unchanged. Build an operator-side, exact-binding collector behind
injected authenticated transport first. Test against an isolated Docker fixture;
then select the actual HA-supported execution boundary in the reviewed deployment
plan. Do not silently add a fourth privileged service, expose a socket over the
cloud tunnel, or turn off protection mode. A future persistent installer needs a
separate documented authority decision, even if its UI appears as one setup.

Remaining acceptance for that collector:

1. Pin the installed Supervisor/Engine versions and bind all three approved app
   slugs to exact container/run/image identities through a trusted local source.
2. Reject substituted identities, stale observations, malformed/oversized replies,
   redirects and unsupported routes; redact all raw private fields.
3. Distinguish authenticated collection from independent approval. Never promote
   caller-supplied inspection JSON or a boolean to authenticated evidence.
4. Hold admission closed and exclude concurrent restarts for the entire reviewed
   maintenance operation. A stopped-container snapshot alone cannot provide this.
5. Verify preservation, backup/recovery and actual Pi cleanup independently;
   container exit is not proof of those outcomes.

Sources: [HA protection and API roles](https://contributors.home-assistant.io/apps/guides/security/),
[Supervisor socket mounting](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/docker/app.py),
[socket mount definition](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/docker/const.py),
[Supervisor Docker endpoints](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/api/docker.py),
[Docker daemon authority](https://docs.docker.com/engine/security/#docker-daemon-attack-surface).


### Restricted operator inspection transport

`scripts/cloud_docker_inspection.py` now implements real Unix-socket HTTP reads
for exactly three prebound container IDs and image IDs. The caller explicitly
supplies an existing canonical socket path, expected owner UID, Engine API version
and exact component bindings. Construction copies bindings; no environment token,
network host, DNS, proxy, generic method/path, automatic version negotiation or
retry is available. Only container/image inspection GETs are emitted.

The transport checks socket type/owner/permissions/inode, enforces a total deadline
and a 1 MiB JSON limit, rejects ambiguous framing/redirects/encoding and duplicate
JSON keys, and verifies the returned object's exact ID. Errors omit raw bodies,
paths and private fields. Returned bytes remain private collector inputs and must
pass the image/exit validators before any redacted report is produced.

This is operator-side code, not packaged into the WhatsApp services or an MCP
tool. Socket metadata checks do not authenticate the HA app mapping, establish a
held restart barrier, or narrow the engine credential's actual authority. An
owner-selected execution boundary, installed Engine version verification,
trusted app/run binding and collector orchestration are still required. Local
Unix HTTP fixtures prove transport behavior, not access to a real HA Docker API.


### Combined stopped-bundle collection

`cloud_container_collection.collect_stopped_bundle` composes the restricted
transport's `inspect_container`/`inspect_image` interface with the reviewed-image
and exact-run exit validators. It validates and copies all three expected
bindings before I/O, requires the specified reviewed bundle/platform, reads each
container and image, then re-reads every container. Changed run/finish/image
identities, running/unclean states, incomplete results, backward clocks and a
collection longer than 30 seconds fail as one operation without a partial report.

Only redacted validator results leave collection; raw environment, mounts, names,
health logs and backend errors do not. The second pass detects changes observed
during collection but cannot exclude a later restart. Injected transports and
expected bindings still need trusted provenance. `source_authenticated`,
`live_barrier_verified`, `execution_authorized` and preservation verification
remain false. No setup preflight may promote this report to approval by itself.
This is callable operator-side composition, not a new cloud tool or HA startup
path. Actual HA source binding, the held maintenance barrier and recovery evidence
remain separate unfinished requirements.


Transport/collector integration is also tested over a real local Unix HTTP socket,
using fixture inspections matching the reviewed catalog. The combined path makes
nine GETs on success and fails after the changed second-pass container without
retrying. This supplements separate transport and collector tests; it does not
establish provenance of the installed HA app or test a real Docker daemon.


### Operator command

`cloud_container_collection_cli.py` now provides the explicit local command for
this collection path. It consumes bounded strict JSON bindings on stdin and
requires the socket path, owner UID and API version as arguments. It does not
discover identity, stop services, initialize state, authorize work or run rollout.
Argument/input/backend failures return generic JSON with exit code 2; successful
redacted observation returns 0 while authority flags remain false. See the full
[input schema and operator instructions](cloud-container-inspection.md).


### Correction: default HA stop removes the inspected object

The upstream source review at Supervisor revision
`0097bc7b2f85e953202f4274b3e033706cc08f64` shows `App.stop()` calling
`instance.stop()` without a retention override. `DockerApp.stop` and its base
interface default `remove_container=True`. Therefore the retained stopped-object
collector above is a diagnostic for an available object, **not the mandatory
post-stop gate for normal HA maintenance**. A 404 remains failure and must never
be interpreted as clean exit, confirmed cleanup or recovered remote work.

Revise production integration accordingly: preserve the exact pre-stop app/run
binding, rely on durable managed-runtime completion/unknown records and correlated
Supervisor lifecycle operations, then verify current state and restart exclusion.
Do not add raw Docker mutation, bypass Supervisor, alter stop semantics or create
a replacement container merely to keep an inspectable object. The concrete
trusted lifecycle collector still needs implementation and installed-version
acceptance. Existing source snapshots and fixture passes remain useful but do
not establish this production evidence path.

The same reviewed source names containers `app_<slug>` and includes migration of
legacy `addon_<slug>` names. Neither prefix should be guessed as proof of identity;
bind the observed exact run to the installed Supervisor behavior. Do not silently
select one of two matching names or accept a builder container.

Primary source:
[app stop](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/apps/app.py),
[Docker app naming and stop](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/docker/app.py),
[base stop behavior](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/docker/interface.py).


### Setup panel execution boundary selected

Use gateway ingress for the setup/review presentation, with no Supervisor/Core
API token and no Docker socket in the panel or cloud tool process. The existing
redacted report/preparation output is the presentation model; raw options and
credentials must never become panel data. Keep installation authority in the
separately authorized operator coordinator, which can supervise all three apps
including a gateway update. The gateway cannot update itself through Supervisor;
a panel process in that container is not an independent rollout owner.

Concrete panel implementation sequence:

1. Add a bounded read-only HTTP surface accepting only the actual Supervisor peer
   `172.30.32.2`, never trusting a forwarded-source header to satisfy this check.
   Serve only the prepared review view with relative asset/link paths, no write
   API, credential endpoint, arbitrary file access or proxy behavior.
2. Run it as a separately supervised presentation process with a minimal
   environment. Keep tunnel/runtime credentials out of its environment and
   startup arguments. Failures must be visible without granting additional access.
3. Add ingress metadata only to the reviewed gateway candidate, with no host port
   mapping and no manager/admin/Docker permissions. Preserve root installed
   metadata until a deployment is explicitly approved.
4. Exercise source-address denial, hostile paths/methods, report redaction,
   startup/stop behavior, narrow-screen rendering and relative ingress routing in
   local/native fixtures. Do not call fixture passes installed HA acceptance.
5. Complete authenticated operator-to-panel snapshot provenance and the external
   coordinator/consent flow before calling the combined experience an installer.
   A displayed review or button cannot manufacture a maintenance grant.

This is a selected implementation boundary, not an implemented/installed panel.
It deliberately leaves the full one-installation goal open until the presentation,
trusted operator execution and live acceptance are connected. No new fourth app
or privileged gateway deployment is assumed by this decision.

Official ingress rules were rechecked:
[Home Assistant ingress](https://contributors.home-assistant.io/apps/guides/ingress/).
Ingress authenticates access to a panel; it does not itself authorize app updates.


### Ingress HTTP presentation boundary implemented

`candidates/setup_ingress.py` now provides the read-only HTTP surface. It accepts
only the actual `172.30.32.2` TCP peer before request parsing; forwarded/user headers
do not grant access. Only GET/HEAD `/` serves the immutable caller-supplied view.
Other paths, request bodies and mutation methods are rejected. The server never
loads files, reads options, discovers credentials, proxies requests or evaluates
templates. It emits no request logs, returns no-store/CSP headers and imposes a
two-second whole-request deadline as well as a socket timeout.

The trusted caller must supply an already redacted UTF-8 HTML page, at most
256 KiB. This transport does not establish that page's provenance or redact
arbitrary supplied HTML. There is no remote page replacement/upload endpoint.
Five socket tests cover peer/header spoofing, GET/HEAD and response controls,
paths/methods/bodies, size/encoding rejection and incomplete-request recovery.
The server is not yet wired into candidate startup, packaged, exposed by HA
metadata or visually validated as an installed panel. Presentation process
supervision, trusted report provenance and UI/ingress acceptance remain next.


### Presentation daemon and launcher implemented

`setup_daemon.py` accepts a bounded UTF-8 page only through stdin, with an input
EOF deadline. It binds the ingress server before emitting its exact readiness
marker, handles SIGTERM/SIGINT, and closes the listener on shutdown or startup
callback failure. It does not read HA options or discover a report file.

`setup_supervisor.SetupChild` now sends that page through a nonblocking private
pipe under one startup deadline, checks exact readiness, closes parent pipe ends
and reaps failed starts. Its explicit environment contains PATH and buffering
configuration only; inherited Supervisor/tunnel credentials are not passed.
The shared private-child input routine also serves the existing publisher; its
bounded-write behavior is unchanged. Graceful/forced exit semantics remain
explicit and no automatic restart or legacy fallback is added.

Eight focused tests pass using actual child processes for readiness, signal exit,
oversized/malformed/stalled input, occupied-port refusal, callback cleanup, large
pipe delivery, environment filtering and failed-child reaping. This is process
supervision, **not an OS credential sandbox**: deployment still must define the
presentation UID/filesystem permissions. Nothing is yet wired into gateway
startup, copied into a published image or exposed by HA ingress metadata. Trusted
redacted view production, candidate wiring and visual/live routing acceptance
remain required before the setup panel is usable.


### Optional panel identity boundary

The optional gateway setup profile now requests UID/GID 65531 using subprocess
identity parameters (no shell or threaded `preexec_fn`), clears supplementary
groups, sets umask 0077, closes inherited descriptors and starts from `/`.
Selection requires a Linux root parent; unsupported/non-root launch fails closed
for the panel while existing gateway routes continue. No root fallback is used.
The generic launcher retains its unchanged non-privileged fixture mode when the
explicit option is omitted; the assembled gateway always selects the dropped
identity. Native CI verifies actual process UID/GID, empty groups, zero effective
capabilities, readiness and graceful shutdown inside the candidate image.

This does not yet guarantee all gateway credentials are inaccessible: filesystem
modes, shared process/network namespace and deployed HA options must be reviewed
separately. It grants no Supervisor, Core or Docker permissions. No installed
runtime identity has changed.


### Private gateway storage prerequisite

The optional presentation profile now checks the root-owned `/data` directory
and its regular, single-link `options.json` before launching the unprivileged
child. Group/other permissions on either are rejected. Directory open uses
`O_DIRECTORY|O_NOFOLLOW`; options metadata uses `dir_fd` and no link following.
No file contents are read and no chmod/chown/repair is performed. Failure prevents
panel launch while the assembled gateway still launches its existing routes.
Tests cover permissive modes, wrong owner, missing/non-regular options, symbolic
and hard links, unchanged metadata/content, and route continuity on rejection.

This covers that declared startup storage boundary only. It does not inventory
all credential locations or protect against later privileged modifications.
Actual HA provisioning/permissions and ingress acceptance are still unverified.


### Bound preservation collection

`scripts/cloud_preservation_collection.py` now coordinates the existing keyed
configuration digest across exactly Person A, Person B and gateway bindings.
Trusted operator code supplies `read_snapshot(component, slug)`, explicit stable
slug/repository bindings and the private preservation key. The provider must
return the complete six-field private snapshot described above; no credential
loading, remote discovery, files, CLI or live provider is added by this helper.

It validates/copies all bindings before I/O, reads each account in two passes,
checks every snapshot's component/slug/repository, and rejects observed changes.
Each pass uses the strict canonical HMAC helper, preserving recipient-array order
and value types. Both monotonic elapsed time and wall-clock observation must stay
within 30 seconds. Providers must independently impose bounded I/O; checking the
elapsed time after a callback cannot interrupt an indefinitely blocked callback.

Only role-keyed digests and observation time leave the collector. Failures return
no partial report or raw exception. `stable_across_reads` reports agreement of
those two observations, not atomicity: authenticated source, complete snapshot,
maintenance barrier and execution authorization remain explicitly false. The
actual provider must account for protected files, verified absence and mutable
state exclusions before these observations can support a reviewed rollout.


### Supervisor preservation snapshot provider

`scripts/supervisor_preservation.py` connects exact bound app-info GET responses
to the two-pass collector. It uses an explicitly supplied authenticated request
function and a separate trusted protected-state provider. The constructor copies
all three role/slug/repository bindings. An unexpected identity, empty options,
missing persistent field or wrong value type fails before protected-state access.
No raw private snapshot is printed, logged or returned from the outer collector.

The reviewed field contract comes from Supervisor revision
`0097bc7b2f85e953202f4274b3e033706cc08f64`,
[app-info and options source](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/api/apps.py).
That implementation can redact app options for callers outside the permitted
trust boundary. Persistent settings selected here are boot, network, automatic
updates, ingress panel, watchdog, protection, audio input/output, system-management
settings and log format. Volatile state/version/IP fields are not configuration
fingerprint inputs; artifact and health checks remain separate. Unknown future
persistent fields need an explicit contract review; this is not automatic API
compatibility or proof of the installed Supervisor revision.

Missing protected state is not defaulted to an empty object. The separate provider
must cover effective runtime files/secrets, verified absence and appropriate
exclusion of changing databases/queues. App-info alone does not prove those
facts or resolve external secret changes. The combined collector therefore still
reports source authentication, snapshot completeness, maintenance and execution
as unverified. No real Supervisor connection or permission expansion is wired by
this module. Tests join the provider to the real fingerprint collector and verify
account-bound requests, no raw output, drift rejection and redaction failures.


### Declared protected-file reader

`scripts/cloud_protected_files.py` fingerprints an explicit reviewed inventory
under a trusted private account root. Callers supply the root owner, account,
private HMAC key and at most 32 alias entries, each with a relative path, expected
file owner and explicit optional flag. There is no built-in inventory, path
search, credential discovery, chmod/chown or configuration repair. The result can
serve as the private `protected_state` input to the Supervisor provider.

Directories must be owned by the root/file owner; by default they must be private.
An explicitly reviewed `traversable_directories=True` profile permits read/search
bits while still rejecting group/other writes. Paths use directory descriptors
and no symlink following. Present files must be regular, single-link files with
the expected owner. Secrets remain private. An entry explicitly marked `public`
may permit read bits for public TLS material, but never write or execute bits
outside the owner; execute bits are rejected on all configuration files. FIFOs are opened nonblocking
and rejected. Missing required files and permission errors fail; only filesystem
not-found for an explicitly optional path records absence. Byte reads are limited
to 1 MiB per file and 4 MiB total, with a 30-second checked elapsed-time budget.
Trusted local parent paths and bounded storage I/O remain deployment duties.

Contents never leave the reader: per-file HMACs bind account, alias and relative
path, with size/UID/GID/mode retained for preservation comparisons. File metadata
and path identity are rechecked after reading, including re-resolution from the
held root to reject observed directory replacement. This detects tested races,
not all possible concurrent modifications or atomicity; the outer two-pass
collector and actual maintenance barrier are still required.

The caller must enumerate the complete relevant configuration for the exact
artifact, explicitly distinguish optional absence, and exclude mutable databases,
queues and payloads. No current deployment inventory or live filesystem access
is established by this module. Tests cover content/account/mode changes, optional
absence, missing/oversized files, unsafe ownership/permissions, symbolic/hard links,
FIFOs, traversal and concurrent file/directory replacement.


### Source-layout protected inventory

`scripts/cloud_protected_inventory.py` now enumerates files written by the current
account/gateway provisioning code. Person A/B share the layout while the reader's
HMAC binds the selected account. The caller must supply all effective boolean
features: generated legacy token, TLS, cloud, download, media, archive, managed
runtime and publisher. Inconsistent dependencies are rejected. This is a source
contract, not automatic detection of an installed artifact or effective settings.

Account inventory includes effective `options.json`, generated MCP token, TLS
certificate/key/host marker, legacy and migrated alias registries plus migration
metadata, cloud token/policy, download/media/archive configuration, and maintenance
manifest/participant credentials. Expected owners follow the source: root for
startup settings/token/TLS; UID 65532 for runtime-owned state. Only certificate
and host marker are public entries. Gateway inventory includes effective options;
its temporary CA material is derived from those settings, not a persistent state
source. A missing secret file is never reclassified as public to make checks pass.

Disabled features retain optional inventory entries: a present leftover is still
fingerprinted, and a missing path is explicitly recorded. Enabled/effective
features require their files. No database, queue, ledger, socket or media payload
is included; session/archive recovery, runtime uncertainty and cleanup require
separate evidence. Alias registries can change during normal use and therefore
require stopped writers and the real maintenance barrier before comparison.

The operator must verify the exact image/source layout, profile, canonical root,
file ownership/modes and inventory completeness before using it as rollout
preservation evidence. Existing HA modes are not repaired or changed. Effective
options containing secrets must remain private; an exposed options file fails
rather than being silently accepted. No live inventory has yet been collected.


### Native preservation pipeline fixture

`tests/fixtures/preservation_pipeline_container_check.py` joins the source
inventory, real filesystem reader, Supervisor snapshot provider, two-pass HMAC
collector and rollout journal inside the disposable gateway image. CI mounts
operator scripts/catalog read-only, disables networking and runs separately on
ARM64/AMD64. It creates synthetic root/UID-65532 files with the reviewed private
and public modes; no HA token, real app path or WhatsApp data is present.

For each component it changes one protected file, verifies only that component's
fingerprint changes, and confirms the journal rejects the corresponding claim
without advancing state. It then restores the fixture and exercises the local
journal sequence with explicitly synthetic image/health observations. A
world-readable private token causes collection failure, and journal files are
checked for fixture contents/key leakage. Temporary files are removed on exit.

Passing this proves composition and tested refusal behavior, not real snapshot
completeness, approved installation, actual image/health evidence, a live
maintenance barrier or deployed account acceptance. No executor/network mutation
is invoked by the fixture.


### Operator command composition

`scripts/cloud_collect_preservation.py` now exposes the complete read-only
collection composition to an already-authorized external operator environment.
It requires explicit private stdin credentials, all role bindings, canonical
separate roots, effective feature profiles and an existing private key. It copies
root/profile inputs, rejects overlapping/inode-aliased roots and checks each root
identity before and after protected-file collection. No runtime auto-discovery,
key initialization, app mutation or cloud exposure is added. The existing key
loader uses its private coordination lock; no app data is written.

The returned report deliberately retains false authentication/completeness/
maintenance/execution flags. The command connects data collection, not proof of
operator authority, actual image/profile matching or safe rollout. See the exact
stdin contract in `unified-cloud-setup.md`. Live environment/root binding and
trusted coordinator observations remain pending.


The native preservation fixture now uses the operator command's bound collection
path and invokes its private-stdin entry point with a synthetic Supervisor
transport. It loads a real pre-created private key, compares CLI fingerprints to
the direct result, checks redacted output, rejects overlapping roots without API
reads, and verifies missing-key failure does not regenerate a key. All key/root
files are temporary fixtures; this adds no live credential or network access.


### Authenticated setup controls: supported HA frontend route

Additional official-source review identifies an administrator frontend route that
can keep management credentials out of the cloud-facing gateway:

- Core revision `a21fa3df3f2c79c743ff5fba928821166df9e068`
  [Supervisor WebSocket bridge](https://github.com/home-assistant/core/blob/a21fa3df3f2c79c743ff5fba928821166df9e068/homeassistant/components/hassio/websocket_api.py)
  applies `require_admin` to `supervisor/api`, accepts endpoint/method/data, and
  returns the response data. This is an authenticated administrative capability,
  not permission for arbitrary app or cloud callers.
- Frontend revision `cf98d392408c0eb189bcdd7d33e90d4daf4d8dd6`
  [existing helper](https://github.com/home-assistant/frontend/blob/cf98d392408c0eb189bcdd7d33e90d4daf4d8dd6/src/data/hassio/common.ts)
  uses `callWS` with that bridge for Supervisor reads.
- The official [custom-panel contract](https://contributors.home-assistant.io/frontend/custom-ui/panel/)
  gives a registered custom element the `hass` object. The
  [configuration reference](https://www.home-assistant.io/integrations/panel_custom/)
  supports `require_admin` and local JavaScript modules; its YAML setup requires
  a Core restart. This is a separately installed frontend component, not an
  automatic capability of the existing gateway ingress HTML.

Inference/design candidate: a reviewed local HA custom panel could provide the
single administrator-facing setup/consent surface and use exact allowlisted
Supervisor calls through the current admin session. It need not store a
Supervisor token in browser code or give manager/Docker access to the gateway.
Do not reach through an ingress iframe to scrape parent authentication or enable
arbitrary scripts in the current presentation-only panel.

This does not replace the durable operator coordinator. Browser disconnect,
unknown submission receipts, gateway self-update, protected-file collection,
verified recovery and actual maintenance still require server-owned evidence and
reconciliation. A browser-only journal or successful app-info response cannot
stand in for those controls. Keep installation controls disabled until that
integration is implemented and tested; the existing static ingress review remains
unchanged. Installed Core/frontend compatibility has not been inspected for this
route, and no custom panel, Core change, restart or live administrative call has
been made. Next: prototype only a bound read adapter, then design durable consent
handoff before any write controls.


### Bound HA frontend read adapter

`candidates/setup-admin/supervisor-read.mjs` implements the first frontend data
boundary. A future registered admin panel supplies its bound `hass.callWS` and
exact Person A/B/gateway slug/repository map. Construction copies those bindings;
there is no token input, network-origin argument or arbitrary operation method.
The only exposed operation collects each bound store record and, when installed,
its matching app-info record via `supervisor/api` GETs. Core's existing admin
check remains authoritative; an injected callback alone proves no authority.

Only validated installed/store versions, availability and state leave the adapter.
Options and other raw fields are discarded; public scalars are copied before
further asynchronous calls. Mismatched or malformed later responses fail the
whole review without a partial inventory. It bounds each read to ten seconds and
the collection to thirty, rejects overlapping refreshes and disables that reader
on failure. A timeout cannot cancel work already accepted by Core; the adapter
never retries it or continues through that failed reader.

The output preserves the backend inventory's explicit unverified flags for
source authenticity, immutable images, configuration preservation, runtime health
and execution. No install/update/write route, consent control or storage exists.
Eight local Node tests cover exact requests, redaction, copied bindings/scalars,
absent apps, failures, timeout and concurrency. Native CI now runs these tests on
both architecture runners. No panel was registered, rendered or connected to HA;
actual browser/admin behavior and durable consent/coordinator wiring remain open.

### Running-image evidence during sequential rollout

`scripts/cloud_running_collection.py` adds `collect_running_images` alongside the
retained stopped-container diagnostic. It takes exact role/container/run/image
bindings and a reviewed bundle ID **per role**: Person A can already be upgraded
while Person B and the gateway remain on their reviewed baseline. Unknown bundle
IDs and mismatched expected image-config digests fail before inspection calls.

The collector uses the existing read-only Docker transport. First it reads each
container and immutable image, checking exact container ID/name, expected start
time, image config digest, platform and reviewed version/revision labels. A
running state must have a positive integer PID and no paused, dead, restarting,
OOM-killed or error state. It then re-reads all three containers, rejecting changed
PID/start/image/identity or stopped processes. All reads share a checked 30-second
monotonic budget; backward clocks, private backend errors and partial failures
produce a generic failure with no partial report. Transport timeouts remain
required; the collector cannot interrupt an arbitrary injected blocking callback.

Outputs contain reviewed artifact facts, not raw Docker configuration, PIDs or
private names. `stable_across_reads` records agreement between observations, not
a lock against future restarts. Source authenticity, WhatsApp health, configuration
preservation, live maintenance and execution authorization remain explicitly false.
Do not turn Docker running/health status into MCP/account health evidence.

The operator CLI `cloud_container_collection_cli.py --mode running` uses the same
explicit socket path, owner UID, API version and timeout arguments as its existing
stopped mode. Private stdin contains `platform`, `bindings` and
`expected_bundles` (role → reviewed bundle ID). Stopped mode remains the default
and still expects singular `expected_bundle`. Neither mode discovers containers,
changes permissions, stops/restarts services or authorizes rollout. Existing HA
apps have not received Docker access; trusted deployment/run binding and an
approved inspection environment remain required before actual use.

The running-image report includes a domain-separated SHA-256 `run_fingerprint`
over container ID, image ID, expected start timestamp and PID. This is a
comparison token, not authentication or a restart lock. Joined reviews compare
it across complete image collections while omitting raw process identities.
Preservation report timestamps are checked against each collection request,
with second precision, rather than only the start of the overall review.

### Durable consent handoff: Core integration candidate

Official HA documentation reviewed December 5, 2026 describes registering
integration-prefixed WebSocket commands with `async_register_command`, protecting
administrative commands with `require_admin`, and calling them from a custom panel
through `hass.callWS`. See the [WebSocket extension guide](https://contributors.home-assistant.io/frontend/extending/websocket-api/)
and [integration security guide](https://contributors.home-assistant.io/security/guides/integrations/).
The latter explicitly places integration code inside Core's process. This is a
privileged installation decision, not a sandbox supplied by the custom panel.

Design inference: a small optional Core integration can own durable consent and
journal coordination independently of the browser and the gateway's lifecycle.
This preserves the three app containers while providing a single admin surface.
It is not implemented or installed. It must use the actual installed HA schema
library/version; examples in current docs use `probatio`, so do not assume an
older `voluptuous` integration template is compatible without checking.

Required handoff contract before implementation enables mutations:

1. Server-owned review: a read command returns only a redacted, freshly collected
   plan and its fingerprint. Browser-supplied image/health/preservation booleans,
   file paths, endpoints and credentials cannot become operator evidence.
2. Explicit consent: an admin-only command accepts only that reviewed fingerprint
   and the requested bounded maintenance window. It binds the authenticated HA
   user's identity server-side and durably commits the exact scope before returning.
   Metadata checks, panel refreshes and discovery never create consent records.
3. Durable execution: the existing journal records intent before Supervisor I/O.
   Every possible mutation rechecks exact-plan consent, expiry/revocation and fresh
   recovery/maintenance/health evidence. Closing a browser cannot reset a claim,
   make an unknown operation retryable or regenerate a lost receipt.
4. Status/reconciliation: reads return redacted journal state. Reconciliation is
   a separate explicit operation with fresh evidence; it never clears an unknown
   write by resubmitting. Core restart must reopen the same journal and preserve
   unknown outcomes. No automatic rollout resumes merely because Core starts.
5. Permission boundary: admin authentication establishes who requested maintenance;
   it does not authorize WhatsApp fixture sends or wider source/recipient scope.
   Those keep their separate server-side policies and owner approvals.

The Core location does not solve access to other apps' protected data, exact Docker
run provenance or verified backup recovery. The existing operator review command
requires an independently authorized collection environment with those paths and
transports; do not assume Core has it. Before wiring that command into Core, choose
and verify a supported collection channel, strict role/root bindings, durable key
ownership and restart behavior. Do not add host mounts, Docker access or manager
permissions automatically to make a test pass. Until these dependencies are real,
the frontend remains read-only and the coordinator must report unavailable rather
than accepting uploaded snapshots as trusted live readiness.

### Durable maintenance consent implementation

`cloud_rollout_consent.RolloutConsent` stores exact-plan consent in the existing
private rollout SQLite journal, using the same lock and durable database settings.
Only trusted operator code that has already authenticated an administrator and
received explicit consent may call `record`. Actor identity must come from that
server-side authentication, never a client-supplied actor field. This module does
not authenticate users, infer owner consent or expose a new endpoint.

The record includes the complete validated `MaintenanceApproval`, actor ID and
record time. Recording an identical retry does not add another row; changes to
scope/actor under the same ID fail. A revoked ID is never reactivated. Revocation
is durable and repeatable, preserves the first revocation record and does not
cancel an already accepted Supervisor operation or reset journal outcomes.

The executor accepts an explicit `consent` store tied to that exact journal.
Every existing active-approval check also consults the persisted record, including
the check after durable claim and before submission. Missing/expired/revoked
records, storage errors and mismatched scope deny execution. A revoked claimed
operation remains unknown rather than being made eligible for automatic retry.
The journal lock serializes consent changes with operations: revocation takes
place when committed, not when another thread first requests it, and cannot
retroactively stop an in-flight dispatch.

Legacy trusted internal callers can still provide their existing in-memory
approval without a store; this preserves the earlier operator-library contract.
The future HA admin integration **must** construct and pass the durable store and
must not fall back to memory-only approval on storage errors. No HA integration,
public consent API, automatic resume or live consent has been enabled. Journal
recovery, exact trusted collectors and actual owner approval remain separate.

### Installed Core version and pinned API source checked

A read-only `ha_get_overview(fields=["system_info"])` on December 5, 2026 reported
HA Core `2026.12.0`, state RUNNING. No notification, WhatsApp call, configuration
write, restart or app permission change was made. Only version compatibility is
used here; this read is not a health or deployment acceptance test.

The official `2026.12.0` tag resolves to commit
`7574142344f54a1d052918c7ecb7c5172f2a7dcb`. Its
[Supervisor WebSocket handler](https://github.com/home-assistant/core/blob/7574142344f54a1d052918c7ecb7c5172f2a7dcb/homeassistant/components/hassio/websocket_api.py)
and [constants](https://github.com/home-assistant/core/blob/7574142344f54a1d052918c7ecb7c5172f2a7dcb/homeassistant/components/hassio/const.py)
confirm `supervisor/api`, `require_admin`, endpoint/method/timeout inputs and a
response containing the result's `data` directly. The module imports `probatio`.
This pins the next integration's schema/API target to the observed installation,
rather than assuming an older template. Actual custom-panel loading, admin denial
and integration behavior in HA remain unverified; a future Core update requires
compatibility review again.

### Server-owned admin controller boundary

`cloud_rollout_admin.RolloutAdminController` joins the existing journal, durable
consent and executor for a future authenticated HA bridge. Trusted initialization
binds the exact approval object, plan, adapter and consent store. There is no
memory-only fallback. It does not register a WebSocket, HTTP or MCP endpoint and
has not been installed in HA.

The future HA command handler must enforce `require_admin` on every command and
derive `actor_id` from the authenticated connection. The library checks identifier
shape only; supplying a string is not authentication. The browser's action payload
contains exactly `plan_fingerprint` and `approval_id`; actor/scope/window/recovery
or health fields are rejected. Review/status calls expose redacted version/action
and journal-state facts without raw slugs, job receipts, configuration hashes,
recovery references or administrator identities.

Available internal actions are `approve`, `revoke`, `advance`, `reconcile`.
Approve only persists consent; it never dispatches. Advance performs at most one
existing executor step, with fresh checks and durable consent. Reconcile remains
explicit and evidence-dependent. Restart reopens the journal rather than repeating
an uncertain submission. Storage failure never falls back to in-memory approval.
The controller's review is a bound proposal, not fresh account-health evidence.
Trusted collector and authenticated Core integration wiring remain required.

### Candidate HA command bridge and real-Core fixture

`candidates/setup-admin/ha_bridge.py` registers seven fixed commands beneath
`whatsapp_cloud_setup/`: review, status, inspect, approve, revoke, advance and reconcile.
Trusted setup must supply the already bound controller; duplicate registration
fails rather than replacing handlers. No integration manifest or startup hook
installs this bridge automatically.

The bridge uses HA 2026.12's actual `require_admin`, `ws_require_user`,
`websocket_command` and `async_response` decorators. Review/status/inspect require an
active non-system administrator; write actions additionally require the HA owner.
Actor identity is read only from `connection.user.id`. Payloads accept the exact
bound fingerprint/approval ID and reject extra fields, including on read commands
whose Core schema otherwise takes the type-only fast path. Blocking journal and
collector operations execute through `hass.async_add_executor_job`.

A client disconnect/cancellation cannot cancel work already executing in that
thread; the persistent journal remains authoritative. Errors return generic
instructions to inspect status rather than backend text or an automatic retry.
This bridge neither constructs approval scopes nor gathers collector credentials.
Trusted integration initialization, collector access and an approved installation
remain unfinished; no commands were registered on the user's HA.

The dedicated `test-ha-admin-bridge.yml` workflow runs its fixture in the official
HA Core 2026.12.0 container, pinned to index
`sha256:c9919da0a62f34530d1c640e15c4ec145e86360e22c30d6c55fb59304824f6b6`.
The index response hash was independently checked against the registry header;
it contains Linux AMD64 and ARM64 images (plus attestation entries). Each fixture
container is network-disabled and read-only except a disposable /tmp filesystem.
Actual HA schemas/decorators/thread execution and the real journal/controller are
used; the Supervisor adapter is synthetic. Fixture coverage includes admin,
owner, active/system-user gates, argument rejection, server-derived actor identity,
no dispatch on approval, unknown-receipt retry and revocation. Local compilation
passed; real-container execution must pass before claiming HA API compatibility.

Validation update: [run 47449425387](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47449425387)
passed both AMD64 and ARM64 jobs on source `fac76b4296524b2e86f0602696d2a077dfd4b566`.
Both logs contain the fixture PASS marker covering real Core schemas/decorators,
owner/admin gates, executor-thread dispatch, persisted consent, uncertain retry
and revocation. This establishes compatibility of those APIs inside the pinned
Core container. It does not establish a live WebSocket authentication handshake:
the fixture supplies synthetic connection/user objects and an in-memory Supervisor
adapter. Actual integration loading, session/browser acceptance, trusted collector
initialization and approved deployment remain separate gates.

### Browser coordinator client (not yet in the visible panel)

`candidates/setup-admin/coordinator.mjs` exposes only the seven fixed setup commands
through an injected authenticated `hass.callWS`. Construction makes no requests.
Writes require a preceding explicit review and carry only its copied fingerprint
and approval ID. Read/write guard callbacks must reflect the current active
admin/owner connection; the panel must close this client on auth/connection changes
or disconnect. HA's server checks remain authoritative.

The client strictly validates redacted response fields, ordered A/B/gateway state,
version/action consistency and the bounded maintenance window. Unknown fields or
invalid results fail generically instead of displaying backend data. An expired
window prevents local approval/advance/reconciliation; revocation is not limited
by that local clock check. No credentials, actor IDs, alternate endpoints, browser
storage or permission evidence can be passed to an action.

One call runs at a time with a bounded response wait and no automatic retries.
A dispatched write that times out, errors or returns inconsistent data permanently
blocks further writes through that client, even after review/status refresh.
Read-only inspection remains available. Late replies cannot restore write access.
Closing the client suppresses pending results but cannot cancel server work already
accepted; the durable journal must be inspected before an operator establishes a
new session. UI code must not recreate a client automatically to bypass uncertainty.

Six synthetic client tests plus eight inventory-adapter tests passed locally.
The client is not imported by the published images or the existing read-only
panel yet. Visible consent/status controls, actual HA session acceptance and
trusted backend initialization remain pending.

The browser coordinator is now used by `maintenance-panel.mjs`, rendered only
when the custom panel configuration explicitly enables `coordinator_enabled`.
The default generated configuration leaves it disabled. The inventory panel now
retains its DOM/listeners instead of replacing the full subtree on every HA update,
so connection updates cannot silently recreate the coordinator and lose its
uncertain-write latch. Auth/config loss clears plan/confirmation; a pending-write
loss preserves read-only uncertainty. The bundle includes all four transitive
frontend modules under the content-addressed directory. Local synthetic browser
checks and responsive visual inspection passed; see the unified setup guide.

### Exact backup metadata review (operator candidate)

Official [Supervisor backup API documentation](https://contributors.home-assistant.io/apps/supervisor-api/backups/)
provides a named backup's app versions and per-location size/protection fields.
Those facts do not prove decryptability, archive integrity, image availability or
successful restore. The existing executor's `recovery_verified` precondition
must not be set from a backup name or this metadata report.

`cloud_backup_review.collect_backup_review` takes authenticated read I/O, an
explicit backup slug, three exact role-to-`{slug, version}` bindings, a selected
location and inclusive creation-time bounds. It reads only that backup's `/info`
route twice within a bounded collection window. Both reads must match the chosen
copy and all three baseline app versions. Missing/duplicate app entries, absent
copies, invalid dates/types, changed metadata or clock/deadline anomalies fail.
A null location selects `.local`; other named locations must be explicitly bound.
Cloud-backup storage is outside this collector's location contract.

`SupervisorBackupReviewTransport(token, backup_slug)` restricts network requests
to that one metadata GET on the existing fixed internal Supervisor origin. It
cannot list backups, download archives, create/restore/delete backups or discover
credentials. Existing approved Supervisor backup-read authority is required;
no app permissions or startup configuration are changed by this source.

The redacted report includes only bound role versions, creation/observation times,
selected-copy size/protection and a metadata comparison digest. Raw backup/app/
location names, unrelated app details and credentials are omitted. The digest
identifies compared metadata, **not archive bytes**. Source authentication,
archive integrity, recovery and execution remain explicitly unverified. The
function is not yet wired to a live preflight or the administrator UI.

Five local cases cover coverage/version/copy checks, drift, dates, private error
redaction and transport route restrictions. Archive verification, supported key
handling and approved restore/recovery acceptance remain unfinished.

### Archive format and integrity boundary

Reviewed Supervisor source
[`0097bc7`](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/backups/backup.py)
and SecureTar
[`2026.10.0`](https://github.com/home-assistant-libs/securetar/tree/224df990ebea9a9f99ee72c53564fbed710eb46b).
A backup has a plain outer tar, `backup.json` and inner archives for individual
components. Compression and inner encryption are separate. Supervisor's
`validate_backup` opens one matching inner tar to establish access/password;
it is not an all-component integrity audit and accepts metadata-only backups.
Our three-app recovery gate must require and fully inspect all three bound apps.

SecureTar v3 provides authenticated encryption and truncation detection; legacy
v2 encryption does not provide equivalent authentication. Its password-only
validation consumes an initial portion, while full validation consumes the whole
encrypted member. Neither substitutes for tar-content/coverage checks or an
actual supported restore test. Do not claim a legacy archive has v3 integrity.
Read all plaintext in bounded streams without extracting it to the filesystem;
verify all required members, metadata binding and remaining ciphertext/trailers.
A future production verifier still needs file provenance, resource limits,
protected key input and cleanup. No such verifier is enabled by this research.

`backup_archive_format_check.py` is a synthetic conformance fixture, not the
production verifier. It exercises three-app plain/v2/v3 archives, compressed and
uncompressed payloads, wrong passwords, and v3 second-member corruption/truncation.
It compares independently hashed payload bytes and removes its temporary fixture
archives. Native run `47455391260` passed on `95295a2` for AMD64 and ARM64,
including explicit fixture PASS markers. No real backup/password was used. This
confirms the chosen library behavior, not production recovery readiness.

### Archive verifier core (native-tested, uninstalled)

`cloud_backup_archive.verify_backup_archive` reads a caller-selected private
regular file (owner-only mode 0600, single link, no symlink path) using the pinned
SecureTar 2026.10.0 library. Callers supply its expected SHA-256, exact backup slug
and three baseline app slug/version bindings. The function checks the hash before
and after validation and compares file identity, size, ownership/mode and change
timestamps. It does not download, delete or modify the input.

It requires matching backup metadata and all required inner archives, rejects
duplicate/traversing/link/sparse members, and reads every required regular payload plus
remaining gzip/ciphertext trailers. Metadata/app names and plaintext never appear
in results or errors. Decrypted data is streamed in memory, never extracted.
Authenticated-encryption evidence is reported only when all required members are
v3; legacy/plain reads do not acquire that claim. A successful result still sets
source authentication, recovery and execution to false. Valid tar contents do not
prove that the app can restore, log in or recover its operational state.

Input size, total expanded bytes and member count are capped. Reads reject oversized
allocation requests, and a monotonic deadline is checked around I/O. This is a
**cooperative** core: a hosting process must impose hard wall/CPU/memory limits
before live use, since blocked filesystem calls cannot be interrupted by these
checks. Source/key acquisition, durable evidence binding and isolated worker
lifecycle remain unfinished. No passwords are accepted via argv or an exposed API;
this library takes an in-memory argument from trusted operator code. Memory
zeroization is not claimed.


Native run `47456701377` passed both architectures on source `daf848a`, including
the actual verifier against plain/v2/v3 compressed/uncompressed fixtures, wrong
passwords, corrupted/truncated ciphertext, missing/duplicate/unsafe members,
wrong versions/hashes, permissions, symlink/hardlink inputs and configured limits.
A missing `seekable()` delegation in the checked reader was found and corrected
by the encrypted-member rewind case; the regression also passes locally. The
fixture asserts that no extracted plaintext files remain. These are synthetic
archive checks, not real backup acquisition, hard process-limit or restore tests.

### Backup verifier child process (native-tested, uninstalled)

`scripts/cloud_backup_worker.py` wraps the archive core in a dedicated Linux
Python child. Password and request data use a bounded anonymous stdin pipe, not
arguments, environment variables or temporary files. Only bounded JSON evidence
can return; stderr is discarded and failures are generic. The parent concurrently
services both pipes, limits each direction to 16 KiB, enforces a wall deadline,
and kills the process group on failure/exit. A child holding inherited pipe FDs
cannot extend that deadline. Defaults are 120 seconds wall time, 60 CPU seconds
and 512 MiB virtual address space; configured ceilings are 300 seconds and 1 GiB.
The child disables core dumps and regular-file growth and applies CPU/address
space limits before importing the archive parser or cryptography library.

This is resource containment, **not a security sandbox** or a trusted acquisition
channel. It does not remove filesystem/network access, authenticate the expected
hash, prove restore usability, or grant rollout permission. Linux uninterruptible
kernel I/O may delay process reaping despite SIGKILL; the parent never waits
indefinitely or turns that condition into successful evidence. No claim of secure
memory erasure is made. No worker is wired into live HA yet.

Native run `47457382966` passed on `c68c46d` for ARM64 and AMD64. Both logs
confirm six archive profiles match the core verifier through the bounded worker,
and all five process tests pass, including actual CPU termination and memory
allocation rejection under Linux limits. Local backup regression passed ten tests
with the Linux-only resource test skipped. This is synthetic evidence, not live
backup acquisition or recovery acceptance.

### Exact-copy backup download transport (native-tested, not live wired)

The [Supervisor backup API](https://contributors.home-assistant.io/apps/supervisor-api/backups/#get-backupsbackupdownload)
accepts an explicit `location`; omitting it selects the main copy. The pinned
[Supervisor download implementation](https://github.com/home-assistant/supervisor/blob/0097bc7b2f85e953202f4274b3e033706cc08f64/supervisor/api/backups.py)
returns the selected stored file with `FileResponse`, without decrypting it.

`scripts/supervisor_backup_download.py` binds one backup slug, one local/mount
location and the exact expected byte count before connecting. It always sends
`location`, including `.local`, and excludes `.cloud_backup`. It uses only the
fixed internal Supervisor origin with an explicitly supplied bearer credential;
there is no environment discovery, proxy, redirect, retry, range, list, restore,
delete or caller-controlled URL. This HTTP internal-network boundary is not TLS
server authentication and must not be exposed outside the trusted HA network.

The transport requires a single exact Content-Length (at most 2 GB), unencoded
tar content and status 200. Ambiguous framing, content ranges, duplicate headers,
wrong lengths, truncation and stalled responses fail. Data streams in chunks no
larger than 64 KiB to a caller-owned binary sink; the result contains only byte
count/hash and false authority/integrity flags. A hash of received bytes alone
is not authenticated archive integrity or recovery evidence. HTTP filenames,
raw error bodies and tokens are never returned. No password is sent over HTTP.

The caller must provide a private sink, delete partial/successful temporary copies
when done, bind the pre/post metadata observations, and invoke the bounded archive
worker. That orchestration and crash cleanup are still pending. Network deadlines
interrupt socket I/O; they cannot interrupt a blocked filesystem sink write. Five
loopback tests pass locally, covering explicit local/mount selection, identity,
streamed hash, malformed responses, deadline, partial/sink failure and no retry.
Native run `47457943642` passed on `eb46366` for ARM64 and AMD64, with all
five transport tests passing on each. Source review corrected the expected MIME
type to Supervisor's `application/tar` before this accepted run; the superseded
run `47457906475` was cancelled and is not acceptance evidence. No real backup
was downloaded.

### Private backup acquisition composition (native-tested, uninstalled)

`cloud_backup_acquisition.acquire_backup_review` combines explicit named-backup
metadata reads, the exact-copy downloader, the real bounded archive worker and
repeated metadata review. It accepts only a protected selected copy and an
explicit password, freezes the three app bindings, compares the before/after
metadata digest, and checks the downloaded/verified hash and size. Credentials
are supplied by trusted operator code; no tokens or keys are discovered or saved.
The report remains non-authoritative: internal HTTP is not authenticated server
provenance, and a readable archive is not proof of usable recovery.

The caller supplies a dedicated, canonical, owner-only 0700 staging directory.
An owner-only 0600 permanent lock file serializes reviews; it must not be deleted
while the service is running. Temporary archives use random reserved filenames,
0600 permissions and exclusive creation. File I/O is anchored to the directory
FD; renamed/replaced roots, unsafe entries, links and foreign files cause refusal.
Only validated reserved stale files are removed, under the exclusive lock, before
another acquisition. Another active review fails immediately without reaping its
file. The staging directory must not contain unrelated files.

The result is released only after the temporary archive is closed, removed and
the directory synchronized. Download, worker and metadata failures also remove
the partial copy. A cleanup error suppresses success. Abrupt process exit leaves
an orphan that is reaped at the **next invocation**, not immediately; a deployment
startup hook must invoke reconciliation before serving operator requests. The
small lock remains, containing no archive data or credentials. This is namespace
cleanup, not secure erasure, backup/snapshot removal or proof against power-loss
remanence. Blocked filesystem I/O remains outside socket deadline guarantees.

Six local cases cover composition, partial/error cleanup, cleanup failure,
concurrent ownership, a real abruptly exiting subprocess, and refusal to remove
foreign/symlink entries. Native CI additionally exercises HTTP metadata/download
through the real worker with a synthetic protected v3 archive. Native run `47458485374`
passed on `84c711b` for ARM64 and AMD64: both logs contain the full acquisition
PASS marker and all six cleanup tests passed. No production staging root,
password or backup was accessed. Live authorization,
trusted provisioning, startup reconciliation and supported restore acceptance
remain separate unfinished work.

### Backup staging startup gate (native-tested, uninstalled)

`reconcile_backup_staging(directory)` reuses the exclusive validated-directory
lock and orphan checks without creating a new archive or requiring credentials.
It returns only the number of removed copies and false recovery/execution flags.
An active acquisition, foreign file, unsafe entry or failed cleanup refuses the
operation. Seven local acquisition/staging tests pass.

The uninstalled HA bridge adds `async_register_with_staging(hass, controller,
directory)`. An integration using backup acquisition must await this entry point
before registering operator commands. Cleanup runs in HA's executor, not its
main loop; failure exposes no new commands. Cancellation does not cancel the
filesystem worker and cannot later register commands. The existing synchronous
`register` remains a lower-level bridge entry point for configurations without
backup staging; it is not a substitute for this startup gate in the acquisition
integration. No archive download, credential discovery, consent or rollout runs
at startup. The selected directory still requires trusted provisioning.

Native HA tests now cover failed and cancelled startup and successful orphan
cleanup before command registration, followed by the existing authenticated
session/lifecycle tests. Native run `47458899422` passed on `0f8ebe5` for
ARM64 and AMD64, with startup PASS markers and all seven acquisition/staging
tests passing. The startup entry point has not been installed in Home Assistant;
full integration bootstrap remains pending.

### Private rollout-journal storage prerequisite

Operator initialization must use an owner-controlled journal directory. The
journal now rejects existing directories unless owned by its effective user and
mode 0700; it no longer chmods existing paths. Lock/database files and any SQLite
recovery sidecars must be regular owner-owned 0600 files with one link. Symlinks,
hard links, FIFOs, foreign ownership and broader permissions are rejected before
SQLite opens the database. Existing unsafe files are not repaired, deleted or
reused. New lock/database files use exclusive process locking and private modes.
This is validation within an operator-controlled directory, not protection from
an adversary with the same Unix user or unrestricted ancestor-directory writes.

Regression tests reproduced the old behavior (a 0755 directory was silently
changed and a hard-linked lock accepted). The corrected rollout family passes
61 local tests, including unchanged rejection of hard links, symlinked recovery
sidecars and a FIFO. Nine additional adapter/configuration cases also pass.
Native run `47459352415` passed on `094fcb0` for ARM64 and AMD64, including
all eleven journal tests and existing HA startup/acquisition checks. Trusted provisioning must
select proper private storage rather than rely on implicit permission repair.

### Operator resource owner (native-tested, uninstalled)

`candidates/setup-admin/ha_operator.py` composes the journal, durable consent,
Supervisor adapter and admin controller from explicit server-owned inputs. It
reconciles staging first, freezes plan bindings and checks the supplied approval's
fingerprint against the actual journal. Initialization makes no request,
observation or preflight calls and records no consent. Invalid initialization
closes journal ownership. Inputs/providers must be provisioned by trusted code;
this is not a JSON endpoint, credential loader or proof of collector provenance.

`async_start_operator` runs initialization in HA's executor and registers commands
only after success. If startup is cancelled, the completed worker state is closed
without registration. A duplicate/failed registration closes its new journal.
The returned runtime's `async_stop` removes admission, awaits command drain and
only then closes the journal in the executor. Its shared stop task is shielded,
so cancelling one unload waiter does not close storage prematurely; await stop
again to confirm completion. The hosting integration must retain that runtime
and await shutdown before HA's executor is torn down. An abruptly terminated
process relies on existing durable journal uncertainty and next-start staging
cleanup; this is not a general process supervisor.

Native tests have been added for failed/cancelled initialization, duplicate
registration, journal reopen, no automatic consent/provider calls, cancelled
unload and repeat stop. Native run `47459744968` passed on `33435dc` for
ARM64 and AMD64; both logs contain the lifecycle PASS marker. This resource owner remains
uninstalled; authenticated collector channel, configured source/key provisioning,
actual integration packaging and approved live deployment are still pending.

The initial callback-based lifecycle left cancelled startup work untracked during
executor teardown. The manager and barrier below replace that callback design.
The full integration must still wire and await the barrier before executor
teardown; tested library behavior is not installed lifecycle ownership.

### Integration-wide operator shutdown barrier (native-tested, uninstalled)

`OperatorManager` owns startup tasks, abandoned-start cleanup and returned
runtimes. `async_stop` closes admission immediately, drains runtime commands and
all pending initialization/cleanup, then confirms completion. A cancelled stop
waiter leaves the shared barrier running; reawait it before executor teardown.
If initialization completes after shutdown starts, its journal is closed without
registering commands. A cancellation arriving just after registration retains
ownership of that runtime and schedules tracked shutdown. Cleanup failure cannot
be reported as a successful stop.

The convenience entry points now share one manager in HA data:
`async_start_operator` starts through it; `async_stop_operators` must be awaited
on unload before shutting down HA's executor. A stopped manager rejects further
starts. It is intentionally not silently reset: a future integration reload must
explicitly provision a new lifecycle owner after the previous barrier completed.
The standalone `OperatorManager` class permits that per-load ownership. No HA
stop-event subscription or installed integration manifest is provided yet.

The native fixture adds cancelled-startup/executor-drain overlap, cancellation of
the stop waiter, repeat waiting, late-start rejection and ordinary startup racing
shutdown. Native run `47460124052` passed on `dd4ead6` for ARM64 and AMD64,
with explicit shutdown-barrier PASS markers in both logs. This closes
the previous callback-tracking design gap in candidate code, not live deployment.

### HA stop/unload/reload wiring (native-tested, uninstalled)

`candidates/setup-admin/ha_integration.py` reserves one integration owner per HA
instance before startup, installs a one-shot `EVENT_HOMEASSISTANT_STOP` listener,
and starts through a fresh `OperatorManager`. Failed setup drains its manager
and removes its listener/ownership. Explicit unload awaits the shared barrier
before removing ownership; cancellation cannot allow an early replacement. A
successful unload permits a new owner against the same durable journal, while
repeated unload of an old owner cannot remove a newer one. HA shutdown sets a
persistent shutdown-seen flag so the Core close phase's `not_running` state does
not accidentally reopen admission.

This follows the official [integration event guidance](https://contributors.home-assistant.io/core/integrations/events/).
Pinned [Core 2026.12.0 shutdown](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/core.py)
fires STOP before final-write/close and waits for tracked event tasks, with a
100-second stop-stage timeout. This hook cannot extend that deadline or guarantee
cleanup through blocked kernel I/O; errors/timeouts must not be represented as
successful unload. A future config-entry implementation must retain the returned
owner and await `async_unload` before returning unload success.

A separate native fixture now covers invalid setup cleanup, duplicate-load denial,
cancelled unload, blocked early reload, successful fresh reload, stale-owner
unload, real `HomeAssistant.async_stop` and rejection after shutdown. Native
run `47460544972` passed on `f46e975` for ARM64 and AMD64, with explicit
real-Core STOP/reload PASS markers in both logs. This is an uninstalled lifecycle adapter, not a configured
integration package: trusted providers, manifest/config-entry plumbing, approved
installation and live recovery evidence remain unfinished.

### Namespaced operator code bundle (native-tested, uninstalled)

`python3 scripts/build_cloud_operator.py --output /new/private/path.zip` builds
an offline library artifact, not an installed/configured HA integration. It
collects the local import dependency closure from `ha_integration`, rewrites local
imports to package-relative imports and relocates the reviewed catalog inside
`whatsapp_cloud_operator/data`. Normal imports do not alter HA's search path or
bare module names. Direct-script bootstrap is confined to the child process used
by the resource-limited archive worker. The package initializer has no startup,
credential lookup or consent side effects.

The deterministic ZIP has fixed metadata, explicit generated/source SHA-256 maps
and an external-import inventory. It includes no account bindings, tokens, keys,
private state or live artifacts. Output creation is exclusive and mode 0600.
Source transforms are parsed/compiled before output; changes to the catalog
binding shape or ambiguous local modules fail the build. The generated code is
verified separately from source-layout tests, because import identity matters to
strict controller/consent type checks.

Two local tests pass for determinism, hash coverage, catalog location and isolation
from bare modules. Native CI now runs the packaged HA lifecycle with conflicting
bare-name sentinel modules plus a real protected-v3 archive through the packaged
child worker. Native run `47461038441` passed on `34d1dee` for ARM64 and
AMD64, with packaged lifecycle/worker PASS markers in both logs. Determinism is
for a fixed builder Python version; AST formatting can vary across versions.
External dependency installation, trusted provider wiring, config-entry/manifest
packaging and approved installation remain to finish.


### Installed capability boundary recheck — December 5, 2026, 01:28 UTC

A read-only installed-app inventory and three exact app metadata reads confirmed:

| App | Version | Supervisor state | Protection | Auto-update |
| --- | --- | --- | --- | --- |
| Person A | 0.1.30 | started | enabled | enabled |
| Person B | 0.1.30 | started | enabled | enabled |
| Gateway | 0.0.8 | started | enabled | disabled |

All three report `hassio_api=false`, `homeassistant_api=false`, `docker_api=false`,
`full_access=false`, no privileged capabilities, and no host network/PID/IPC/D-Bus
access. Repository advertised versions still match those installed versions. No
app option, permission, tunnel, image, startup mode or recipient list was changed.
No WhatsApp tools, backup downloads or health probes were called. Only selected
non-secret metadata was retained in documentation; raw options were not published.

This is evidence of the installed access boundary, not proof of current WhatsApp
health or the ability of a future Core integration to reach app-private files.
A gateway-hosted operator cannot assume Supervisor/Docker access under the current
profile. A Core integration's administrator UI likewise does not automatically
supply other apps' private roots, maintenance state or Docker observations.

Next provider implementation must explicitly separate account-owned protected
state/maintenance observations from host image/recovery observations, bind each
to the correct account and installation, and authenticate the channel. Do not
turn ordinary app metadata, catalog expectations, empty job counts or caller
booleans into verified preflight facts. No extra privileges should be added to
these working apps merely to make an initializer appear connected. Any proposed
collector placement and new permission/mount requirements must be concrete and
reviewable before live approval. Provider source wiring remains independent code
work; deployment remains a separate owner-approved step.

### Separate account observation protocol (candidate, no transport activation)

`scripts/cloud_account_observation.py` defines a read-only account-provider
contract separate from participant admission IPC and Dot's WhatsApp tools. Trusted
account startup binds one role, profile digest, separate credential and reader.
Requests have exactly `operation: observe` plus a fresh 128-bit random nonce.
Account selection, filenames, drain/release, restore, sends and arbitrary actions
are absent. Authentication and schema checks occur before the reader runs.

Only the existing keyed configuration digest and normalized maintenance phase/
active/unknown/completed counts can leave the reader. Extra fields, raw private
state, ambiguous JSON, invalid counters and inconsistent held-state counts fail.
Responses bind the fixed account/profile and request nonce to an observation
time. The client rejects mismatched account/profile/nonce, stale observations,
clock reversal, excessive elapsed time and privilege-promoting fields. Neither
side retries. Both retain `snapshot_complete=false`, `live_barrier_verified=false`
and `execution_authorized=false`: these facts alone cannot satisfy preflight.

This is a protocol/dispatch library, **not a deployed authenticated channel**.
The client still requires a bounded private transport that authenticates the
server and protects credentials; the account-owned reader and complete protected
state/profile provenance remain to wire. Credentials must be separate per account
and separate from Dot/participant credentials. Five-second checks are cooperative
until transport deadlines exist. No listener, port, MCP tool, token discovery,
permission change or default startup wiring is added. Seven local tests pass;
Native run `47461835363` passed on amd64 and arm64 for exact source
`00c6fe24e5b95537c14a6b706a23ac7049f5e8a0`, including all seven protocol
tests per architecture. This does not establish a deployed channel.

### Private account observation HTTPS transport candidate

`scripts/cloud_observation_transport.py` supplies the private protocol client
with a fixed HTTPS `/internal/account-observation` route. It requires an explicit
IP endpoint and CA, verifies the certificate/IP against only that CA, accepts only
`observe` plus nonce, and uses a separate caller-supplied observation credential.
It does not discover credentials, follow redirects, retry, use environment proxies
or dispatch WhatsApp/MCP operations. Requests and responses are bounded; exact
JSON response framing, a four-second total network deadline and socket shutdown
cover delayed headers and trickled response bytes. The protocol client still
validates account/profile/nonce/time and keeps all authority flags false.

Seven local loopback TLS tests pass: real protocol round trip, account/profile/token
isolation, malformed framing/no retry, total deadlines including stalled TLS handshakes, untrusted CA/wrong identity,
and invalid configuration/mutation rejection before connection. Native run
`47462546917` passed all seven on amd64 and arm64 for exact source
`aec1809eccc508fd3ce70aad5cd59bd3db62df50`, including the stalled handshake.
This client does not add a production listener, provision keys, wire
account readers or activate any live access. Those remain necessary before the
channel can supply real account observations. No HA settings or advertised app
versions changed; no notification was sent.

### Private observation listener candidate (disabled)

`scripts/cloud_observation_server.py` implements the server side of the private
observation channel. An explicit owner supplies an IP bind address, TLS server
context/certificate and already account-bound `AccountObservationRPC`. Construction
does not bind/listen; `start()` does. Wildcard, public and multicast binds, client
TLS contexts and TLS versions below 1.2 are rejected. There is no default runtime
port, credential discovery, app option, MCP registration or production activation.

The single-request listener bounds concurrent work and uses a two-second network
deadline across TLS handshake, HTTP headers and body. Only the exact observation
POST route with one authorization/content-length/content-type header is accepted;
transfer encoding, compression, Expect, malformed JSON and mutation operations
are rejected. All error bodies are generic and HTTP logging is disabled. Timers
are bound to individual sockets so a previous request cannot abort a later one.

`close()` interrupts stalled network I/O, waits for the serving thread and is
idempotent after success. A trusted reader itself must be bounded: socket shutdown
cannot interrupt Python/filesystem work. If it remains running after two seconds,
close raises and retains ownership; a later close can finish after the reader
returns. It never reports that blocked work stopped or opens a replacement owner.
This library is not a complete deployment or proof of account-state completeness.

Eight local tests pass, including DNS-free startup, an actual server/client TLS round trip, invalid
route/framing/method rejection before reader access, account/token isolation,
stalled TLS/headers, shutdown during handshake and blocked-reader shutdown/retry.
Native run `47463127998` passed all eight on amd64 and arm64 for exact source
`ef515214bbe86fb459ac519a555e75396b2a2f65`. Private credential/certificate
provisioning, runtime reader wiring and approved activation remain outstanding.
No live HA change or notification was made.

Reader wiring constraint: `cloud_configuration_digest.configuration_digest`
currently requires options, Supervisor system options and protected state;
`SupervisorSnapshotProvider` supplies those host-owned system options through
exact app-info calls. An account-local file reader cannot truthfully substitute
for that complete snapshot. Before production reader wiring, define a versioned
local protected-state observation and compose it with separately authenticated
host metadata at the operator. Do not fill missing host fields with defaults,
copy a stale configuration digest, expand app privileges implicitly or promote
the protocol's false completeness/authority flags. This remains implementation
work, not a new requirement for user input.

### Account-local reader and versioned source boundary

Historical protocol v2 milestone (superseded by current protocol v3 below). Its response contains
`protected_state_digest`, never the full `configuration_digest`; version 1
responses are rejected. This corrects the source boundary before deployment:
account-local evidence cannot supply Supervisor system options. The existing
operator still needs to compose authenticated host metadata with this account
observation before constructing a full preservation snapshot.

`scripts/cloud_account_state_reader.py` implements an actual filesystem and
maintenance reader. Trusted startup supplies a canonical data root, reviewed
artifact digest, explicit feature profile, private HMAC key and the already-owned
`MaintenanceGate` for the same account. It never opens a second SQLite owner or
loads credentials. Its immutable profile digest covers account, artifact,
source-layout inventory, required/optional files, owner IDs and directory policy.
Each call rechecks the root identity, uses the existing protected-file verifier
(two passes, including disabled-but-present optional files), rejects observed
drift and returns a domain-separated account/profile-bound HMAC plus actual gate
counts. It returns no contents, paths, per-file metadata, maintenance IDs or keys.

The gate lock has a 1.5-second acquisition limit and file work has a cooperative
1.5-second budget. These do not interrupt blocked kernel file I/O; the listener's
stop/ownership behavior remains applicable. Matching scans are not an atomic
snapshot, proof of inventory completeness, a recovery test or permission to act.
All protocol authority/completeness flags remain false. The artifact/profile must
still be verified by trusted startup, and runtime UID/root access must be proven
before wiring. Existing app privileges were not changed.

Validation: the local profile-binding test passes; eight real UID 0/65532 file
and SQLite-gate cases require the native Linux container and were skipped on the
Mac. Native run `47463694326` passed all nine reader tests without skips on
amd64 and arm64 for exact source `0e2c4fcbdd22b123b5f781bb2ad33809d6b61493`.
The same run passed the updated version 2 protocol, transport and listener suites,
including rejection of version 1. Tests cover file changes, modes,
optional presence, required-file loss, wrong owners/links, root replacement,
closed/contended gates, two-pass drift, deadlines, live gate counters and separate
Person A/Person B/gateway profiles. No
production keys, listener activation, deployment or HA notifications occurred.

### Remote account/host preservation composition candidate

`scripts/cloud_remote_preservation.py` now joins account v2 observations with
host-owned Supervisor settings through the existing full-snapshot provider and
two-pass collector. Startup must supply exactly Person A, Person B and gateway
bindings, one correctly account-bound observation client per role, an explicitly
authorized host request transport and an operator HMAC key. Bindings are copied;
wrong/missing/shared account assignments fail before network I/O. No credentials
or endpoints are discovered and no host privileges are added to account apps.

Each collection makes six fresh exact app-info reads and six fresh nonce-bound
account observations. The full configuration HMAC includes host options/system
settings plus the account profile and protected-state HMAC. Timestamps, nonces
and maintenance counters are deliberately excluded from this configuration hash:
work activity is not configuration drift or permission to proceed. A bad host
identity fails before contacting its account; any remote failure or observed
change fails the collection without a partial-success report or retry. No local
file contents or host secrets appear in the returned report. Existing false
source-completeness/barrier/authorization flags are preserved; this does not
replace deployed source provenance, quiescence or backup/recovery checks.

Six local collector tests pass, plus seven protocol and four host-snapshot tests.
Native run `47464141681` passed on amd64 and arm64 for exact source
`d0cf8112f13a6e1efcea2f4822b0cf2d66e9dd1b`: six collector tests plus the
combined integration fixture. The native integration fixture uses actual
UID-bound temporary account files, SQLite maintenance gates, TLS listeners and
clients for all three roles; only host app-info responses are simulated. It checks
stable composition, a changed Person A file affecting only that account, drift
rejection, foreign host identity rejection before account I/O, and a foreign
account endpoint refusing the credential. This is synthetic integration evidence,
not live HA or Dot acceptance. Runtime provisioning/wiring remains outstanding;
no deployment, permission change or HA notification occurred.

Concrete runtime ownership constraint: account `run.py` uses UID/GID 65532 for
workers while `load_token()` creates the root-owned `mcp-token` with mode 0600.
The account and gateway candidate assemblers take an unused output path. A failure during source copying or validation leaves that path available for another build. The build inputs are listed in `scripts/candidate_context.py` and the component-specific preparation scripts. Add new required compiler or runtime inputs there when updating a candidate. The two legacy account packages retain separate configurations and published image identities.

The candidate launcher (`prepare_cloud_account_candidate.py`) constructs
`MaintenanceChild` with those worker IDs; that child explicitly uses `su-exec`
to launch the maintenance daemon. Therefore the root-file reader and non-root
maintenance owner cannot simply be co-located with their current permissions.
The synthetic root fixture does not prove that deployment arrangement. Next
runtime wiring must separate the root-owned file fingerprint operation from a
bounded private read-only status call to the existing maintenance owner. Preserve
UIDs and file modes; do not duplicate the SQLite owner, weaken token-file access
or add Supervisor/Docker privileges to bypass this boundary.

### Private maintenance status across UIDs (candidate)

`scripts/cloud_maintenance_status.py` adds a separate Linux Unix-socket interface
for the existing maintenance owner. It accepts only `status` plus a fresh nonce,
uses an explicit account-bound credential and checks `SO_PEERCRED` in both
directions. The root reader verifies the configured non-root owner UID before
sending a credential; the server accepts only its configured reader UID. A private
0700 owner directory and 0600 socket are required. No participant admission,
finish, drain, release, restore, account selector or SQLite reopen is provided.

Only normalized phase/active/unknown/completed counters leave the owner. The
response echoes the nonce and bound account, with execution/barrier flags false.
The client validates strict framing/schema, account and nonce under a 750 ms
network deadline, without retries. Server network work has a one-second deadline
and gate-lock acquisition is limited to 500 ms. Stop interrupts connections,
retains ownership if a handler remains running, and unlinks only its own socket
inode; existing sockets are not replaced or recovered automatically.

`AccountStateReader` can now use this bound status client. Across UIDs it reads
fresh status before and after the two file scans, rejects observed counter/phase
drift, and never claims an atomic cross-process lock. The existing direct-owner
path remains available. The 1.5-second cooperative reader budget still applies;
blocked filesystem operations cannot be forcibly interrupted by socket shutdown.
No existing UID, file permission or participant credential is changed.

Validation: three local protocol tests pass; six Linux socket cases are skipped
on Mac. Native run `47464757883` passed all nine status tests and the cross-UID
fixture on amd64 and arm64 for exact source
`7918c3588282f773f3eff2d3d3442d479e9fdb5b`. Existing protocol/listener/composition
checks also pass. The native fixture runs a real maintenance child as UID/GID
65532 for each account and gateway, verifies it cannot read root-owned private
files, and queries it from a root file reader. It also checks preserved 0600
secret ownership, rejection of a second gate owner/wrong server UID and failure
after the status owner stops. No runtime provisioning/startup activation or live
HA access has occurred, and no notifications were sent.

### Explicit status provisioning and daemon lifecycle candidate

`scripts/cloud_maintenance_status_config.py` now provisions a separate status
credential in a newly claimed owner-private 0700 directory, with an exclusive
0600 `credentials.json`. Provisioning returns no credential, does not create a
maintenance gate and never overwrites or repairs existing/partial state. Loading
requires exact account/owner/schema, private modes, a regular single-link file,
no symlink following and unchanged file/root identity. Only trusted internal
callers receive the private binding; it must not be logged or returned to Dot.

The maintenance daemon accepts optional `--status-directory`; absent means no
status listener and no credential discovery. With it, the pre-provisioned service
must start before readiness. Status requests stop before the existing gate owner
is closed. Failure to load/start does not report readiness or create credentials.
`MaintenanceChild` can forward the explicit directory as a separate argv value;
no credential is placed in argv or environment. Existing account launch options
still omit this flag, so neither account is automatically activated. A/B candidate
assembly now copies all required modules; both isolated daemon import/help checks
pass. No advertised image version, HA options or installed app changed.

Local validation: four configuration tests, seven daemon tests (one Linux-only
case skipped), eleven child-supervision tests and isolated A/B assembly imports
pass. Native run `47465640941` passed on amd64 and arm64 for exact source
`59f17d0cf0794f6e112438c812042679a4b81106`: four configuration tests, all eight
daemon tests without skips and the provisioned cross-UID fixture. That fixture provisions separate
credentials as UID 65532 and uses the actual maintenance daemon lifecycle rather
than constructing only a stand-alone status socket. Native checks also cover
optional status readiness/shutdown for both accounts. Parent/root observation
service setup, protected inventory coverage for its new private configuration,
operator endpoint provisioning and approved activation remain outstanding.
No live credentials were created and no HA notifications were sent.

### Provisioned root HTTPS observation service candidate

`scripts/cloud_observation_service.py` provides explicit root-service setup from
fixed account-data paths. `cloud-observation/` must be root-owned 0700 and contain
root-owned 0600 single-link `service.json`, `tls-cert.pem`, `tls-key.pem` and a
32-byte `preservation.key`. The JSON has exactly version/account/bind_host/
bind_port/token; the listener requires an explicit nonzero port and private IP.
Status binding comes only from `cloud-maintenance/observation/credentials.json`,
owned by UID 65532 and authorizing root UID 0; reuse of the HTTPS token for status
is rejected. No files, credentials, keys or certificates are generated or repaired.

Setup verifies file identity/contents around TLS loading, validates the declared
file inventory and queries the live status owner before opening HTTPS. Caller
supplies the reviewed artifact and feature bindings. The returned service owns
shutdown and reports its profile/address, never secrets or rollout permission.
All five new private configuration/key/status paths are included in account and
gateway preservation inventories, including optional-but-present material while
the listener is disabled. Standalone A/B candidate service imports pass.

A restart regression reproduced failure to rebind after a completed connection.
The TCP listener now uses address reuse for TIME_WAIT recovery without enabling
SO_REUSEPORT. Tests require both rejection of a second live owner and immediate
replacement after the first closes. No Unix-socket replacement rule changed.

Local validation passed three inventory, seven file-verifier and nine listener
checks. Native run `47467041961` passed on amd64 and arm64 for exact source
`95bb6b8bd83593e1ebab731500f59ab74c1b06d1`, including the nine listener cases
and the provisioned service fixture. That fixture provisions only
synthetic temporary material, uses the real UID 65532 maintenance daemon and the
root HTTPS setup for Person A, Person B and gateway, verifies TLS round trips and
same-port restart, rejects bad/missing/public configuration and password-protected
TLS keys without interactive prompts, and proves no material was created or repaired. It is not live HA activation. Account startup flags,
root child supervision and operator provisioning still remain to wire. No live
HA changes or notifications occurred.

### Artifact authentication versus preservation equality — protocol v3

A regression reproduced false configuration drift when only the authenticated
software profile changed. The fix separates those meanings. Current observation
wire protocol is **3**, rejecting versions 1 and 2. `profile_digest` still binds
account, reviewed artifact, inventory and directory/owner policy, and every client
still rejects an unexpected software profile. New `inventory_digest` binds the
same public source layout/policy excluding the artifact. The protected-state HMAC
now binds account, inventory digest and actual file fingerprints with a new v2
HMAC domain; it excludes the artifact-bound profile. Host composition includes
the inventory and protected-state digests, not the software profile. Thus a
software-only change preserves configuration equality, while files, owner/mode,
keys, inventory or host settings changes still alter it or fail collection.

`observation_profile()` derives expected public profile/inventory bindings from
reviewed inputs without filesystem access, credentials or a live response. An
operator must supply the expected target artifact/profile independently; it must
not accept whatever profile the remote server advertises. Equal preservation
hashes are not evidence that the new software identity is approved. Inventory
coverage changes still require review and may require a new comparison baseline;
old v2 reports are not silently treated as comparable v3 evidence. All authority,
completeness and maintenance-barrier flags remain false.

Validation: the new local collector regression failed before the fix and passes
after it. Eight collector, seven protocol, sixteen TLS/client/listener and four
public-inventory cases pass locally. Real UID-bound reader tests remain native
only on this Mac. Native run `47467613565` passed on amd64 and arm64 at
exact source `5ec3f473941db83e03dde7f2b336080388533c85`, including all ten
reader and eight collector cases, the root service and cross-UID owner fixtures.
The integration fixture
replaces each synthetic TLS server with a different reviewed artifact binding,
rejects the old client profile, connects with an independently derived new profile
and requires identical full configuration fingerprints for all three roles.
Existing file/inventory drift and account-isolation checks remain in place. This
is synthetic acceptance, not a deployed image upgrade. No HA changes, permission
changes, cloud-plugin refresh or notifications occurred.

### Observation lifecycle supervision hooks

The private listener now exposes a lifecycle-only `check()`: unstarted, closed,
stopping and unexpectedly exited threads fail with a generic error. Unexpected
listener exceptions are contained rather than printed with private details.
This check does not verify source health, WhatsApp connectivity or permission.
The root service forwards it. Optional managed-runtime observation hooks poll
it alongside existing dependencies and stop the reader before stopping the
maintenance/status owner. Reader close failure prevents clean worker
acknowledgement and ownership release while other shutdown paths are attempted.

Ten listener, ten managed-runtime and five existing entrypoint tests pass locally.
Native run `47468245242` passed on amd64 and arm64 at exact source
`55a59783b0149c61c1250d327b38eec4bbafd8f3`: ten listener and ten managed-runtime
cases plus the real provisioned root service fixture passed on each architecture.
Hooks are not activated in account startup; reviewed
image binding, explicit configuration/provisioning and deployed acceptance remain.
No installed versions, live integrations, permissions or notifications changed.

### Explicit account observation startup binding

The assembled Person A/B candidate entrypoint now accepts a keyword-only trusted
launcher argument `main(observation_binding=...)`. Ordinary script execution
calls `main()` and remains disabled. This is an internal launcher interface, not
an MCP tool, new public HA option, environment fallback or permission grant.

Binding schema: exactly `version: 1`, `account: person-a|person-b`,
`artifact_digest: <64 lowercase hex>`, and `features` with all eight boolean
inventory fields (`generated_token`, `tls`, `cloud`, `download`, `media`,
`archive`, `managed`, `publisher`). The account and feature dictionary must match
the effective startup state after existing provisioning, and managed mode must
be enabled. Booleans are validated strictly. The launcher must independently
verify the artifact; this argument cannot attest its own running image. No
artifact binding is written into preserved options or credentials.

When explicitly bound, the existing maintenance child receives the fixed private
status directory. The root observer starts after ordinary configuration/TLS setup
and before the runtime wait, reads only already-provisioned material, participates
in dependency checks and closes before its status owner. Startup or runtime
failure invokes coordinated cleanup and prevents clean ownership release. No
credentials, files or permissions are created or repaired by this observer path.

Four binding tests, six assembled-entrypoint tests (covering both accounts and
observer startup/runtime failures), and ten runtime tests pass locally. Four
release-configuration and seven provisioning regression cases also pass locally.
Native run `47468674010`, exact source
`e0f96008c298facb992bc92e00c147c35a7d14af`, passed on amd64 and arm64, including
all four binding/six assembled-entrypoint cases and the real root service fixture.
The assembled entrypoint tests use controlled child/service doubles; the separate
root service fixture exercises real TLS and cross-UID status, not a deployed app.
A trusted installer/launcher and root private provisioning
still need wiring and acceptance; this change does not activate deployed accounts
or complete the end-to-end installation. Gateway startup remains separate work.

### Gateway lifecycle-only maintenance profile

The gateway can now explicitly provision/open an empty participant roster. Empty
rosters remain rejected for Person A/B. `component_roles(gateway=True)` and the
maintenance daemon/child `--gateway` profile reject account capabilities and
require the gateway account binding. This creates no account participant tokens
or request-admission sockets. It uses the existing durable supervision ticket to
track parent responsibility; only a confirmed stopped runtime can finish that
ticket. An unconfirmed exit retains unknown work and cannot authorize reuse.
A held phase alone does not prove absence of unresolved work.

This is lifecycle accounting, not per-request tunnel/WhatsApp coverage. The
controller still reports `coverage_verified=false`; observation authority and
barrier flags remain false. The actual gateway parent has not yet adopted the
profile. Its existing tunnel startup, credentials and installed container remain
unchanged. The gateway protected inventory now includes optional-but-present
`cloud-maintenance/complete.json`; this inventory change requires a reviewed
baseline transition rather than treating old/new coverage hashes as equal.

Local validation: thirteen child-supervision tests (including actual gateway
subprocess clean/unconfirmed shutdown), seven provisioning, ten controller and
four inventory cases pass. The eight-case daemon suite has seven local passes
and one Linux-only skip on Mac. Native run `47469168532` passed on amd64/arm64,
exact source `15b83614c3a8f98890f7edc0e4a4cd0bba5b1b95`, including all thirteen
supervision, seven provisioning, ten controller, four inventory and eight daemon
cases. Real cross-UID and root TLS fixtures now use the empty gateway profile
for the non-root status owner and passed on both architectures.
Explicit initialization is still
required; ordinary startup never provisions or repairs state.

### Gateway observation startup integration

The assembled gateway now accepts `main(observation_binding=...)`, using the same
strict version/account/artifact schema as account startup and exactly empty
`features` for `gateway`. The default call remains disabled. A supplied binding
is validated before route startup. It starts the pre-provisioned lifecycle owner
as UID/GID 65532 using Python's Linux process identity controls (no Debian
`su-exec` dependency), with supplementary groups cleared, a minimal environment
and private umask; the root observer then starts before pilot/tunnel children.
No credentials are passed in command arguments and no files are provisioned.

The parent checks observation ownership alongside route processes. Explicit
managed shutdown attempts every child and the optional panel, closes the reader
before its status owner, and acknowledges stopped workers only after all exits
are confirmed clean. Timeout/forced exit, nonzero exit, observer failure, parent
failure or lost acknowledgement retains uncertainty. Resource cleanup is not
explicitly performed through the managed path after an uncertain shutdown.
This is lifecycle evidence, not downstream WhatsApp outcome reconciliation.
Both panel and non-panel candidate paths are wired; ordinary installed startup
and tunnel identities are untouched.

Local tests pass: four assembled gateway/panel cases, three observation lifecycle
cases, five binding cases and thirteen maintenance-supervision cases. Native
run `47470220219` passed on amd64/arm64 at exact source
`8df2e4007fbff552a85a94d4046d4cc1b42074b6`. The fixture uses actual assembled modules, root TLS
service, UID 65532 maintenance child, a harmless real worker, and ledger inspection
after clean shutdown. It uses synthetic data only; no real tunnel or WhatsApp.
The trusted installer/launcher, provisioning and live acceptance remain required.

Native gateway startup exposed a real protocol mismatch: the maintenance gate
permits a supervision ticket while admission is held, but the observation
validator rejected any held state with active/unknown counts. The new regression
failed before the fix. Observation now preserves these counts without granting
barrier or execution authority; ordinary account admission remains denied.
Eight protocol tests and four local status tests pass (seven status cases require
Linux). The first native attempts `47469751145` and `47469978064` did not pass;
corrected native run `47470220219` passed on both architectures, including eight
protocol and all eleven status cases plus the assembled gateway fixture. This fix also applies to held account
startup, not only gateway startup. No grant or gate-release behavior changed.

### Explicit root observation provisioning

`scripts/cloud_observation_provision.py` now provides
`initialize_observation(data_root, account, bind_host=..., bind_port=...,
certificate=<PEM bytes>, private_key=<PEM bytes>)` for trusted installer use.
It requires root, a canonical root-owned data directory without group/other
write access, a private literal IP and an explicit nonzero port. It exclusively
creates `cloud-observation/` mode 0700; all four files are root-owned mode 0600.
It returns no credentials and starts no process, socket, grant or gate operation.

The installer supplies reviewed certificate/key bytes. An in-memory client/server
TLS handshake validates key matching, chain/validity and the exact IP identity
without DNS, network access or system trust roots. Encrypted keys cannot trigger
password prompts. After validation it generates an independent 32-byte
preservation key and HTTP token; `service.json` is written last. Writes and
parent directories are synchronized. Existing complete or partial directories
are refused without overwrite, repair, deletion or key rotation. Failed partial
material remains private for explicit review; it is not retried as fresh setup.
Provisioning does not distribute the operator credential/CA binding or attest the
running image; those installer steps remain separate.

Local non-root denial and actual in-memory TLS/IP tests pass; five root-only
cases passed natively in run `47470652228` on amd64 and arm64, exact source
`4bf57e520d749b707f2f1b540cad41db1cf53b6d`: all seven provisioning cases and the
assembled gateway composition passed. The gateway native fixture now uses this
initializer rather than hand-writing its root observation
configuration, then exercises the existing real TLS/status/lifecycle path.
No live Home Assistant files or credentials were created or changed.

### Private operator observation-client bindings

`scripts/cloud_observation_clients.py` provides explicit initialization and loading
of the operator's root-private client binding directory. `initialize_client_bindings`
exclusively creates it under a canonical root-owned 0700 parent, writes a new
32-byte preservation HMAC key and `clients.json` as 0600 files, and returns no
credentials. Existing or partial state is never overwritten. Its input contains
exactly Person A, Person B and gateway, each with a private literal-IP HTTPS URL
and explicit port, CA PEM and independent token. Duplicate destinations/tokens,
public IPs, extra fields and invalid TLS bindings are refused. The entire JSON
file is bounded to 16 KiB, including CA material; larger certificate chains need
an explicitly reviewed format change rather than truncation.

`open_preservation_collector(directory, request, host_bindings, expected_profiles)`
verifies root ownership, file modes, single-link regular files, stable reads and
exact schema, then constructs the existing remote collector. Expected software
profiles remain separate trusted startup inputs and are not accepted from the
credential file. Constructing clients performs no host or endpoint requests.
The collector still reports unverified source completeness and false authorization
flags; these files do not attest a running image or approve an operation.

The native TLS composition fixture now initializes and reloads these private
bindings, preserves the same HMAC key across reviewed artifact-profile changes,
and retains drift/isolation/redaction checks. One local non-root rejection test
passes. Native run `47471199398` passed all five cases and full three-role TLS
composition on amd64 and arm64, exact source
`fdc3d9d121873545d18fefe586ed64ae9137a2d2`, including artifact-only preservation,
stale-profile denial, drift, isolation and redaction.
Wiring these files into the installer transaction and HA operator lifecycle remains
open; no live credentials, HA files, plugin settings or permissions changed.

### Operator STOP listener ownership correction

Review of native run `47471199398` found Core logging
`ValueError: list.remove(x): x not in list` during STOP on both architectures,
even though the former test's journal-closure assertions passed. The operator
registered a one-shot listener, which Core removed before callback execution,
then attempted to unsubscribe it again during owned unload. The integration now
uses a regular listener whose removal belongs exclusively to the existing shared
unload task. Repeated callbacks await that task; reload/stop admission rules are
unchanged. This avoids double removal while retaining explicit manual unload.

The native real-Core fixture now fails on any Core ERROR during the stop sequence,
in addition to verifying journal closure, cancellation barriers and reload rules.
The same fixture exercises the isolated packaged operator. Two local bundle tests
and syntax checks pass. Corrected native run `47471579082` passed direct and
packaged real-Core STOP acceptance on amd64/arm64, exact source
`04c1b3af11e19c40c0b612bca13ad9f7782d4145`. The new Core ERROR assertion passed
and the previous duplicate-removal traceback is absent from both native logs.
Historical passes prove their stated closure assertions, not absence of this previously unchecked
Core error. No deployed HA integration or running app was changed.

### Installation review using remote observation bindings

The existing `scripts/cloud_review_installation.py` command can now construct its
preservation provider from the private operator binding files, alongside the
existing Supervisor inventory, running-image inspection and optional account
health probes. This connects remote account-local file observations to the same
review composition; it does not convert review output into executor authority.

Private JSON stdin has two mutually exclusive preservation modes. Both use
`supervisor_token`, exact `bindings`, `docker`, `platform`, `expected_bundles` and
`target_bundle`, with optional `account_health` using the private health contract below. Local
mode retains `roots`, `features`, `key_directory`, `traversable_directories`.
Remote mode replaces those four fields with exactly:

```json
{
  "observation_clients": {
    "directory": "/private/operator-observation",
    "expected_profiles": {
      "person-a": "<independently reviewed 64-hex profile>",
      "person-b": "<independently reviewed 64-hex profile>",
      "gateway": "<independently reviewed 64-hex profile>"
    }
  }
}
```

This fragment is not a complete executable request. The operator binding directory
must already be explicitly provisioned; expected profiles come from reviewed
artifact/layout inputs, never a server response. Remote mode does not load local
account roots or the local-mode HMAC key. Binding-load failure stops review with
a generic redacted error and no local fallback. Repeated preservation checks use
fresh endpoint calls through the existing collector. Mixed/extra mode fields are
rejected before transport construction. Input remains private and bounded to
32 KiB; output remains review evidence with execution unauthorized.

Four command cases and nine review-composition cases pass locally, including
legacy-mode compatibility, remote wiring, repeated checks, mixed-mode rejection
and redacted failure without fallback. Native run `47472003467` passed these
four command and nine review cases on amd64/arm64, exact source
`2e0980b6b425e597c15a1e4cbd171454520e02a7`, alongside the existing real TLS
composition and Core lifecycle fixtures. The command tests use controlled provider
doubles; they are not a live Supervisor or WhatsApp review. This is
an explicit operator command, not an installed HA config entry or a Dot tool;
installer transaction, trusted launch configuration and live acceptance remain.

### Authenticated fresh installation inspection

The candidate HA bridge adds read-only `whatsapp_cloud_setup/inspect` alongside
`review` and `status`. Its JSON arguments are exactly HA's `id` and command `type`;
account bindings, image expectations, paths, credentials and provider evidence
cannot be supplied by a browser request. The same authenticated administrator,
active-user and non-system-user restrictions apply as other reads. Write commands
retain owner-only restrictions. An unconfigured inspection provider returns a
generic unavailable error; it never falls back to supplied data or legacy access.

Trusted operator startup may receive an already constructed
`RemoteInstallationInspection` through the optional `inspection` argument. Create
it in an executor from explicit transports, private endpoint binding directory,
reviewed profiles and image/host bindings. Construction performs no remote reads;
each call uses the existing bracketed installation review. The HA initializer
requires that exact provider type. The provider and reachable dependencies are
included in the namespaced operator bundle, without automatic setup or activation.

Inspection runs in the existing executor/drain lifecycle under the journal lock.
It accepts only fresh, bounded review evidence with execution unauthorized and
returns generic component labels, installed/store versions, availability, and
`configuration_matches_review`. It omits slugs, credentials, file paths, raw
configuration digests, image bindings and provider extras. A match only compares
the current digest to the bound proposal; it does not assert completeness,
recovery, quiescence, live cloud acceptance or permission to update. Inspection
never records consent, modifies the proposal or advances a rollout.

Local provider, admin-controller and bundle tests pass (2, 7 and 2 cases). Native
run `47472784708` passed on amd64/arm64, exact source
`a00b79d7bcbe2ad66c65d26f6bdaf7c1655d44ad`, including real HA WebSocket access,
provider/admin tests and the isolated packaged operator. The first run
`47472618359` exposed a missing read-only CI source mount for the newly reachable
local queue dependency; the corrected mount retains namespaced packaging rather
than relying on a bare external module. The real HA WebSocket fixture tests configured and
unconfigured inspection, administrator/member access, argument rejection and
no provider execution for rejected callers. Existing operator shutdown draining
also covers this command. No live HA command or plugin was registered.

### Client coordination for fresh inspection

The setup coordinator now exposes `inspect()` as its seventh fixed command. A
current proposal review is required before sending it, but owner/write permission
is not required. It sends only the fixed command type. The server summary now
includes the bound `plan_fingerprint` and returns components in canonical Person
A, Person B, gateway order. The coordinator rejects a different fingerprint,
noncanonical roles, unexpected fields, stale/future timestamps and any claim of
execution or cloud-acceptance authority. Browser clock disagreement fails closed;
it is not a reason to bypass the server's independent freshness checks.

Inspection returns a copied summary without changing the reviewed approval state.
It cannot clear the existing client write lock after a lost/uncertain write, even
after a fresh review. No retries or automatic inspection calls were added. The
visual panel still needs an explicit inspection control/display and visual QA;
this change exposes the client method without claiming that UI work is complete.

Nine Node coordinator tests and seven Python admin tests pass locally. Native CI
now runs both sides alongside real HA WebSocket and packaged lifecycle tests.
Run `47473174502` passed on amd64/arm64, exact source
`c6a693d9a60fa8e1c333f910b94e2516bffe96f6`, including all nine Node and seven
admin cases. No live HA or plugin changes occurred.


### Installation inspection panel — source implementation

The maintenance panel now provides **Inspect installation** after a proposal has
been reviewed. It displays a timestamped snapshot of installed/store versions,
store availability and configuration comparison for Person A, Person B and the
cloud gateway. Inspection is an explicit administrator read; it does not approve
maintenance or establish WhatsApp cloud acceptance. Owner-only write controls and
the uncertain-write restriction remain in effect.

A new review, write, inspection failure, changed proposal or administrator identity
clears the snapshot. A same-plan status refresh may retain the timestamped
historical snapshot; use Inspect installation again for current observations.
No automatic polling or retries were introduced. Errors remain generic.

Validation: nine coordinator tests and three panel-build tests passed. An isolated
browser using synthetic responses verified review-before-inspect, non-owner
administrator access with approval disabled, exact read command packets, error
redaction, recovery after error and identity-reset clearing. Desktop 1200px and
mobile 390px screenshots were visually inspected; the mobile page had no
horizontal overflow. No live Home Assistant or WhatsApp calls were made.
This panel is source-only and has not been installed or published as an image.


### Private observation binding transfer — candidate source

`initialize_clients_from_services` now lets the trusted installer initialize the
operator's private connection directory from three explicitly mounted service
data roots. It validates exact account identities against independently supplied
reviewed URLs, private root-owned source files, unique endpoints/tokens and CA
parsing, then rechecks source identities/content before destination creation.
Only URL, CA certificate and HTTP token are transferred. TLS private keys and
service preservation keys are neither read nor copied. The operator gets its own
preservation key. Existing/partial destination state is never overwritten.

This helper performs no network calls, activation, approval or permission changes.
It requires trusted filesystem mounts; it does not create or discover them. The
installer must still bind verified artifacts, provision mounts, activate services
and validate live endpoints through the reviewed transaction. It does not prove
that a listener is running or that a certificate is valid for an active endpoint.

Local non-root denial passes. Native run `47474061285` passed on AMD64 and
ARM64 at exact source `2024c423b5cd8b76fe2d72a92fb71341eb61b384`. All eight
client-binding tests executed, including seven root/TLS cases and the three new
transfer cases for private round trips, foreign/mismatched/unsafe sources and
changed-source rejection. HA bridge, packaged lifecycle and TLS composition
checks also passed. No live installation was changed.


### Provisioned binding TLS composition — native acceptance

The three-role remote preservation fixture now initializes each service through
`initialize_observation`, transfers bindings through
`initialize_clients_from_services`, reloads the operator collector and then makes
real loopback TLS calls. It no longer hand-constructs the operator credential map.
Each service has an independent generated HTTP token and preservation key. The
existing restart/artifact-profile rejection, configuration comparison, drift,
account-isolation and redaction checks exercise this provisioned chain.

This is a synthetic Linux fixture with real files, TLS and maintenance gates;
it does not install HA apps or exercise the deployed launcher. Native run
`47474412721` passed on AMD64 and ARM64 at exact source
`55a2d1c83b14080025f943501e708b26866fcb59`. Both logs confirm the provisioned
three-role chain, restart, drift, isolation and redaction checks passed. Live
activation and trusted mount wiring remain open.


### Persisted observer startup binding — candidate source

The generated Person A/B and gateway entrypoints now load optional root-private
`/data/cloud-observation/startup.json` on ordinary startup. The trusted installer
can create it exclusively with `initialize_startup_binding` after independently
verifying the artifact. It contains the exact account, artifact digest and feature
profile; effective account settings must match, including managed mode. The
existing keyword binding remains available to trusted launchers and test fixtures.
No file is created or repaired during startup. Absence preserves the disabled
path; an existing malformed, foreign-account, unsafe or changed file fails closed.
The initializer requires an existing same-account service configuration and never
overwrites an existing startup binding.

This closes the ordinary entrypoint path, not installer deployment. The file is
not image attestation: the operator must independently verify running image
identity and the expected observation profile. It is software binding metadata,
so it is intentionally outside the preserved-configuration fingerprint; including
its artifact digest there would falsely report configuration drift on upgrades.
Reviewed binding replacement/rollback, trusted mounts, artifact verification and
activation still need the installer transaction. No user permission is inferred
from this file, and it cannot enable WhatsApp reads/writes.

Local validation passed seven startup tests, six A/B entrypoint tests and four
gateway tests. Native run `47474888137` passed on AMD64 and ARM64 at exact source
`515df9b3015200a79abc37007bc04d1625cf4ed1`, including all nine startup tests
(two require root), account entrypoints, gateway composition and packaged HA
lifecycle. Entrypoint fixtures exercise loaded bindings with controlled lifecycle
providers; root service/TLS tests remain separate evidence. No installed image,
tunnel or live permission changed.


### Exact startup binding replacement — source candidate

`replace_startup_binding(data_root, expected, target)` provides an installer-only
software binding transition and the same operation in reverse for an explicitly
reviewed rollback. It requires root-private storage, validates both bindings,
requires unchanged account/features, and compares the current binding exactly.
A nonblocking directory lock serializes cooperating replacements. It rechecks
current and service files before an atomic replacement, then synchronizes the
directory and verifies the resulting bytes. It does not change service credentials,
feature flags, listeners, WhatsApp permissions or any image.

The caller must already have recorded maintenance consent/intent and independently
verified the expected/target images. The helper neither creates approval nor proves
runtime health. An exact target on a later explicit call returns `already_target`
after local durability checks; unexpected current content is denied. Interrupted
`.startup-next.json` staging is retained and blocks further transitions pending
operator review; it is never automatically overwritten, deleted or reused.
Installer orchestration, reviewed pending-state cleanup and actual rollback
acceptance remain unfinished. Do not present this helper as a complete installer.

Seven local startup cases pass. Native run `47475979060` passed all thirteen
startup cases on AMD64 and ARM64 at exact source
`55efe491b493293bf2277739d36e45d128e67c5e`, including six root-specific cases.
The four new tests cover all-role replacement/retry/reverse, scope drift and lock
contention, retained interrupted staging, and lost acknowledgement after atomic
replacement. The existing HA lifecycle, gateway routing and TLS checks also
passed. No live services or grants changed.


### Automatic-update rollout guard — source candidate

The Supervisor rollout adapter now samples the existing recovery/quiescence
provider first, then reads store installation state and installed app-info for all
three journal-bound components. Every installed app must report literal
`auto_update: false`. Missing, malformed, foreign or unavailable metadata is
rejected before the executor claims or submits an operation. An absent app is
accepted only for a first-install baseline whose step is still pending; previously
installed or already-advanced components cannot disappear. The original preflight
timestamp is retained, so these extra reads cannot refresh old evidence.

This guard does not change auto-update settings, cancel jobs or establish a
maintenance barrier. Independent fresh recovery, job quiescence, image and
preservation checks remain mandatory. Changes to automatic-update settings must
be part of an explicitly reviewed maintenance action, with a new preservation
baseline afterward and an agreed restoration step. Current live A/B settings are
still enabled, so the new adapter would deny an attempted rollout against that
state. No settings were changed to make a check pass.

Eight local adapter cases pass: normal update sequence and job outcomes, unknown
receipt handling, automatic-update denials across all roles, malformed/foreign
responses, re-enabling a previously checked component, freshness and first
installation. Native run `47476760136` passed on AMD64 and ARM64 at exact
source `0fd633046a47feab80f5736e806120ab383e31d0`; all eight adapter cases
executed, alongside the existing HA/package/TLS checks. Twenty-five executor and
two operator-bundle cases also passed locally. This is source-only and does not
activate maintenance or live access.


### Automatic-update visibility in setup inspection — source candidate

Bound Supervisor inventory now includes a strict boolean `auto_update` for an
installed app and null only for an explicitly uninstalled app. An absent or
non-boolean installed setting is rejected. The combined review compares this
field across its bracketing reads, so a change during collection invalidates the
review even if the supplied configuration digest is unchanged.

The server's redacted installation inspection and the coordinator's strict response
schema carry that boolean into the maintenance panel. Each app row displays
“Automatic updates on — blocks rollout” or “Automatic updates off”. The view
changes no setting, consent or execution authority; current checks remain required
when advancing. Deploy matching server/client bundles together: old inspection
responses without this field are rejected rather than interpreted as disabled.

Validation: 12 inventory/planning tests, four preparation tests, ten combined-review
tests, seven admin tests, nine Node coordinator tests and five packaging tests
passed locally. An isolated synthetic browser at 1200px and 390px showed all three
rows without overflow; only review/inspect commands were issued and non-owner
approval remained disabled. Both screenshots were visually inspected. Native run
`47477312376` passed on AMD64 and ARM64 at exact source
`4febf85dc3b60ab51753bbecb50db6ee2a57c58f`, including real HA bridge/packaging,
all nine coordinator cases and strict inventory/review checks. Nothing was installed
on live HA and no automatic-update setting or WhatsApp permission changed.

## Tracked supervision diagnostics — source only

The read-only maintenance observation now distinguishes `supervision_active`
from total `active` work. Only active runtime reservations recorded by the trusted
supervision path count; ordinary tickets labelled `supervisor` do not. Unknown
or finished reservations do not count. A controller restart still makes unresolved
active work unknown and closes admission.

Account-observation wire protocol is now 4; local maintenance-status IPC is 2.
Clients and services require matching bundles and reject older responses. The
preservation fingerprint retains its existing `account-observation-v3` material:
these diagnostic counters are not configuration changes.

This is not a maintenance barrier. A supervised parent may still own background
WhatsApp/archive work. Neither subtracting the count nor seeing a held phase
permits backup, update or release. Admission/drain/release rules are unchanged;
`live_barrier_verified` and `execution_authorized` remain false. No deployed
service, permission or tunnel was changed. Full local regression: 806 tests,
769 passed and 37 Linux/root fixture skips. Native run `47478282859` passed on
ARM64 and AMD64 for source `8116b1239d438dc885784dba9defc1e7ac41cda3`. Logs
confirm tracked/untracked counter checks, malformed-response rejection, held-gate
admission denial, actual UID-separated status and assembled gateway TLS coverage.
This is source validation, not image publication or HA installation.

## Parent control channel — source candidate

Managed Person A/B and gateway controllers now require a dedicated inherited
stdin pipe for ordered `drain` then `workers_stopped` commands. The parent uses
one deadline for writing and waiting for the exact acknowledgement. Tracked
controllers ignore SIGUSR1/SIGUSR2; those signals cannot complete supervision.
EOF, malformed/oversized/combined commands and confirmation before drain fail
closed. Unconfirmed runtime work remains unknown on restart. Ordinary untracked
cleanup remains available, but tracked startup without its pipe is rejected.

This replaces the earlier signal handshake in source only. There is no network
management endpoint, admission release or live change. Matching parent/controller
bundles are required. Descriptor possession is not protection against privileged
or same-UID OS debugging compromise. Trusted deployment/process isolation and a
live held barrier remain separate requirements. Full local regression passed:
809 tests, 772 passed and 37 Linux/root skips. Native run `47478965955` passed
on ARM64 and AMD64 for source `4b29f8077ab055a7e3a92af12359de9aeb93f49d`.
Both logs confirm unsolicited-signal denial, invalid/closed pipe handling, startup
binding rejection and assembled gateway/root-observer operation with UID 65532.
The daemon suite remains in its existing native lifecycle step; a redundant
second invocation was removed after reviewing the logs. No candidate image was
published and no HA installation changed.

## Observed standby lifecycle — source candidate

The trusted account-parent API `enter_managed_standby` now drains admission,
stops publisher/media/backend and checks clean exits, confirms supervision,
then requests a hold while retaining the controller and read-only observer.
`GatewayObservation.standby` performs the corresponding route-worker/panel stop.
Neither path releases external media ownership or route certificates. Final
shutdown still closes readers before the status owner and cleans resources last.

The inherited parent protocol adds ordered `hold` after `workers_stopped`. The
controller requires its own completed supervision and refuses active or unknown
participant work. Repeated successful calls remain held; no worker restart,
resume, reconciliation or permission change is provided. Missing owners, failed
drain, unclean exits and lost observation/hold confirmation fail without claiming
standby success. The caller still owns final cleanup on errors.

These are parent lifecycle APIs, not an installed operator action. Generated
entrypoints now have the explicit in-process request/wait hook described below. A separate
authenticated control path, exact runtime/image/consent binding, maintained parent
wait loop, recovery verification and authorized resume remain required. Observation
credentials remain read-only and all observation authority flags remain false.
Full local regression passed: 816 tests, 779 passed and 37 Linux/root skips.
Native retained-observer run `47479670353` passed on ARM64 and AMD64 for source
`83b5ad67677eb8a7051e18f5297d7ed838f89c0a`. Logs confirm real account-child
standby, active/unknown hold rejection, and actual gateway UID 65532 status/TLS
observation after worker exit, repeated hold and final cleanup. No live apps or
published images changed.

## Generated parent standby wait — source candidate

Generated A/B and both gateway profiles accept an optional in-process
`standby_requested` threading event. It requires bound observation, and A/B also
require managed runtime. The default is absent; no HA option, signal, MCP tool,
HTTP action or environment variable creates a request. Invalid request types are
rejected before startup, and missing observation prevents worker launch.

Once requested, the owned workers enter standby and the parent stays alive,
checking controller/observer liveness until final stop. It does not poll stopped
workers as a restart trigger, clear/release admission, or resume when the event is
cleared. Observation failure propagates through existing failure cleanup. Tests
exercise actual generated A/B parents and gateway with/without setup panel;
fixtures provide controlled child objects and a parent stop signal.

An authenticated owner-approved dispatcher still needs to create and bind this
request to the exact running parent and consent. Ordinary production entrypoints
pass no event and retain their existing behavior. Full local regression passed:
820 tests, 783 passed and 37 Linux/root skips. Native run `47480062218` passed
on ARM64 and AMD64 for source `27ca6f21e17dbd5abb93425551bb4ad0a1d83e70`.
Both logs confirm generated A/B and gateway wait-loop tests plus retained
standby when a request is cleared. Nothing was deployed.

## Planned authenticated standby dispatch contract

This contract is partially implemented by the parent-local handler below, but no
control transport is activated. It connects the completed parent
wait hooks to the existing owner-only HA control and durable consent boundary.
It must not introduce a WhatsApp/cloud tool or reuse observation credentials.

1. Keep the existing HA-derived owner identity and exact plan/approval matching.
   Before dispatch, verify durable consent is still active for the server-bound
   maintenance window; browser arguments cannot choose an endpoint, credential,
   runtime identity or approval window.
2. Give each account/gateway parent a fresh boot identity and a separately
   provisioned control credential. Authenticate TLS and bind role, artifact/profile
   and that exact boot identity. Restart must invalidate old requests even when
   account/profile remain unchanged. Observation tokens must never authorize stop.
3. Use a short one-way standby request, with an immutable request ID. Commit the
   bound intent in the operator journal before sending it. The parent may set its
   existing event once; identical retries must refer to the same request. Foreign
   roles, changed payloads and competing requests must be rejected. This channel
   cannot release admission, resume workers, alter recipients, install images or
   read arbitrary files/messages.
4. Distinguish acceptance from completion. A receipt means the event was accepted;
   it is not a held barrier. Parent-owned progress must become held only after the
   existing worker-exit and controller-hold acknowledgements, with observation
   still serving. Caller-supplied flags, an event alone or total active=0 cannot
   manufacture that evidence.
5. Lost responses require read-only reconciliation of the same request and boot.
   Do not create a replacement key, resend to a new boot or infer success from
   container state. Expiry/revocation prevents new dispatch; it does not resume an
   already stopped runtime or erase accepted work. Parent/channel loss leaves
   review-required state rather than granting a timeout release.
6. Test all three roles with synthetic workers: cross-account/boot/profile denial,
   read-token denial, concurrent identical/conflicting requests, lost acknowledgement,
   restart, revocation/expiry, unknown work, observer failure and exact final stop.
   Then verify actual authenticated transport and generated entrypoints on both
   architectures before proposing any owner-approved installation.

Provisioning and live activation remain separate approval gates. This contract
does not authorize using any expired pilot grants or broaden account permissions.

## Parent-local standby request handler — source only

`cloud_standby_request.ParentStandbyRequests` implements the request state for
one parent boot, with an independent control credential that must differ from
its observation credential. Identity discovery is authenticated; standby/status
bind exact account, profile, boot ID, request ID, approval ID and plan fingerprint.
A fresh boot receives a fresh random identity and cannot accept an old request.

The first request requires an injected authorization provider to return literal
true within a checked five-second clock interval. There is no default approval
provider. Identical accepted retries return current state without signalling
again; changed or competing requests are denied. Read-only status reconciliation
remains possible after consent revocation for an already accepted request.
Acceptance alone stays `requested`; only the trusted parent callback can mark
`held` after its real lifecycle checks. Failed requests cannot become held again.
Closing the handler denies further calls and never clears an accepted event.
All responses retain false barrier/execution authority flags.

Thirteen local tests pass, including concurrent identical/conflicting requests,
read-token denial, cross-binding/restart denial, lost-response reconciliation,
malformed/evidence-field rejection, authorization failure/delay, and closure during
authorization. Native run `47480724281` passed on ARM64 and AMD64 for source
`6712ebd724d81a84817b211a28fa093e63a516d5`; logs confirm concurrent retry/conflict
and restart isolation checks. This does not establish live transport or consent provenance.

This module is not yet packaged or instantiated by the generated parents. There
is no new listener, network route, credential provisioning or live invocation.
Authorization-provider provenance, parent held/failure callbacks, TLS transport,
HA owner-consent wiring and durable operator intent/reconciliation must be composed
before use. In-memory parent status is not a durable operator journal or proof
of a real deployed barrier. Existing integrations and permissions are unchanged.

## Durable standby dispatch — source only

`cloud_standby_dispatch.StandbyDispatch` uses the existing private rollout journal
and durable consent. A trusted caller supplies an independently verified exact
account/profile/parent-run binding and authenticated, bounded transport callback.
It commits one immutable intent before its one possible standby submission,
rechecks consent after commit, and never resubmits an existing intent. Construction
after process loss converts abandoned claims to unknown. There is no discovery,
approval creation, new listener, reset operation or automatic replacement key.

Reconciliation sends only status for the same stored request, including after
approval expiry. Replies must match the nonce, account, profile, boot and request,
use the exact schema, and arrive within the checked five-second interval. Failed
or late reads retain historical evidence with `observed_now=false`; a saved held
phase never becomes proof of a current barrier. Unknown, requested and failed
intents block a new parent request for that account. After a previously observed
hold, a separately verified new parent binding may receive its own distinct
intent under still-active consent; this is not replay to a replacement boot.

Twelve local tests pass. They use real SQLite and the parent request handler;
a separate SQLite connection proves the claim is committed before callback I/O.
Coverage includes all roles, concurrent callers, lost acknowledgements, restart,
revocation/expiry, binding drift, malformed/late replies and storage failure.
Native run `47481158059` passed on ARM64 and AMD64 for source
`0fd36a409865ba12c1b87a9ca09a091bc2493d06`, including committed-intent, concurrent
caller and lost-response/restart tests. The HA action integration below is newer
source; actual authenticated transport and parent lifecycle callbacks remain
unfinished. No deployment or live permissions changed.

## HA standby actions — uninstalled source candidate

The HA bridge now registers `whatsapp_cloud_setup/standby` as an owner-only write,
using the same exact `plan_fingerprint` and `approval_id` fields as other writes.
It accepts no caller-selected account, endpoint, runtime/profile or credentials.
All three `StandbyDispatch` providers must be bound server-side to the same
journal, approval and consent. Consent is checked before each role; any uncertain
result stops the remaining dispatches. Repeating the action cannot resend an
existing intent. `standby_requests_recorded` means requests were recorded, not
that maintenance, backup or rollout is authorized or complete.

`whatsapp_cloud_setup/standby_status` is an authenticated administrator read with
no scope arguments. It reconciles only stored requests, including after consent
expiry/revocation, and returns redacted per-role phase/current-read results.
It never resumes workers or creates requests. The operator initializer optionally
accepts trusted `standby_bindings` (profile digest, parent-run ID and request
callback per role); it constructs the dispatchers without calling those providers
or recording consent at startup. With no bindings these actions fail closed.

Full local regression passed: 847 tests, 810 passed and 37 Linux/root skips.
Native run `47481754088` passed on ARM64 and AMD64 for source
`b8c99fe43076e17b42aa92273f22576cfc9f4ce0`: actual pinned HA owner-only schemas,
durable consent, one request per role, read-only reconciliation, no resends and
operator startup without provider calls all passed. Invalid bindings released
the journal. No HA registration, app configuration or live permissions changed.

### Maintenance panel controls — source only

The panel now exposes explicit **Prepare maintenance** and **Check worker status**
actions for all three roles. Preparation requires an owner, active durable consent,
configured providers and no claimed, waiting, unknown or failed rollout operation.
The backend independently enforces the operation guard. Status is an administrator
read; saved results whose current status is unavailable are visibly marked.
No polling, automatic retries or worker resume is introduced. Plan changes and
request failures discard the displayed standby snapshot.

The matching server/coordinator status schema now requires `standby_available`
as a boolean. It means providers are configured, not that transport works or a
live maintenance barrier is proven. Deploy the matching server and panel together;
older or missing metadata fails closed.

Twelve coordinator, ten controller and three panel-build tests passed locally.
Synthetic desktop (1200×1000) and mobile (390×844) visual checks passed with no
horizontal overflow; owner, configured-provider and pending-operation button
guards were exercised. The isolated browser and local preview were closed.
Native run `47482489011` passed on ARM64 and AMD64 for source
`fcf6edc258d05001ba194a5ca06a43da1824d66c`, including all twelve coordinator tests
and actual HA owner/schema, startup-binding and no-resend checks. Authenticated parent
transport/provisioning, lifecycle progress callbacks and installed HA acceptance
remain required.


## Parent request lifecycle integration — source only

Generated Person A/B and gateway parents now accept an optional server-owned
`ParentStandbyRequests` instance. The entry point requires the exact handler type,
rejects a simultaneous external event, and validates account/profile against its
loaded observation binding before starting workers. Account mode must still be
managed. The handler is packaged with each candidate; no option or listener
constructs it automatically.

The account wait loop and gateway parent mark the accepted request held only
after the existing clean-worker-exit and controller-hold sequence returns.
Final cleanup closes the request channel **before** dismantling the observation
and controller; the outer wrapper also closes it on early return or startup
failure. Closing never clears the request event or resumes workers. This is
local lifecycle evidence, not rollout permission or production acceptance.

Local coverage: eight generated-account tests (both accounts, successful hold,
failed acknowledgement and wrong-profile startup), five gateway assembly tests
(with/without panel, observer loss, wrong profile and status denial during
cleanup), fourteen parent-handler tests and fifteen managed-runtime tests passed.
The final full local regression passed: 850 tests, 813 passed and 37 Linux/root
fixture skips. Native run `47483070905` passed on ARM64 and AMD64 for lifecycle source
`4fe848b21a14c7b7b5b1b49e87351c9b1571172f`. Logs verify generated A/B
acknowledgement handling, wrong-profile/closed-handler rejection and gateway
held-state lifecycle (including both panel profiles). Trusted transport,
credential provisioning, current authorization-provider composition and actual
HA activation are still required. Existing installed images, tunnels, recipient
permissions and expired live scopes are unchanged.


## Private standby HTTPS transport — source only

`cloud_standby_transport` adds an explicit private-IP HTTPS endpoint at
`/internal/parent-standby`, separate from the read-only observation route.
`StandbyServer` accepts only a `ParentStandbyRequests` handler; its independent
control token cannot be substituted by the observation token. Stopping the
listener closes that handler after confirmed listener shutdown. Construction
neither starts a listener nor records permission.

`StandbyTransport` reuses the bounded TLS/framing implementation: explicit CA,
TLS 1.2 minimum, IP literals only, no system trust, redirects, encodings, chunked
responses or automatic retries. Standby restricts destinations to private or
loopback unicast addresses. Responses are limited to 16 KiB and the entire
transport exchange has a maximum four-second deadline. The listener uses the
existing two-second socket bound and one-request-at-a-time ownership; the supplied
authorization provider must itself be bounded.

Trusted operator composition creates `StandbyClient(account, profile_digest,
control_token, transport)`, then explicitly calls `identity()`. This read returns
the nonce-verified parent boot identity without requesting standby. Once bound,
the client rejects a replacement boot instead of silently rebinding. Supply its
`request` method and verified runtime ID to `StandbyDispatch`; the dispatcher's
durable consent and committed-intent rules still govern every write. The client
accepts only exact `standby`/`status` packets for its account/profile/boot and
checks exact replies, false authority flags and a five-second exchange bound.
No network response creates permission or a verified maintenance barrier.

Nine local tests passed over real loopback TLS, covering all three roles,
independent credentials, wrong routes/duplicate headers, pinned CA, parent
replacement, forged replies, lost-response status recovery and a real SQLite
intent committed before the parent authorizer runs. Seven existing transport
and ten listener regression tests also passed. Full local regression passed: 859 tests, 822 passed and 37 Linux/root skips.
Native run `47483643458` passed on ARM64 and AMD64 for source
`c0e538f410aa00d926ec5f637408b80b0a78ab8f`, including the nine real TLS standby
checks and existing observation transport/listener regressions. It includes the
reviewed artifact catalog mount missing from initial run `47483579621`.

The generated candidates package the module but do not activate it. Private
credential/certificate provisioning, a current authorization provider, trusted
startup/HA operator composition and approved installation remain unfinished.
No live listener, port, tunnel, WhatsApp grant or recipient setting changed.


## Private standby provisioning and service — source only

`initialize_standby` exclusively creates root-owned `cloud-standby` material:
0700 directory, 0600 certificate/key/configuration, independent generated control
token and `service.json` written last. The same account's private observation
configuration must already exist. It validates private IP/TLS identity without
networking, returns no credentials and neither replaces nor repairs existing or
partial state. Failed initialization requires explicit review.

`open_standby` loads that material without creating or repairing files, verifies
ownership, modes, symlink/hardlink exclusion, bounded reads and unchanged files
across TLS validation. It takes trusted artifact/features and an explicit bounded
current-authorization callback. Opening or reading identity never calls that
authorizer, grants permission or starts WhatsApp workers. `StandbyService` retains
the handler/listener, exposes `check`, and invalidates the handler before close.
The caller must retain and close this service as part of parent ownership.

**Binding correction:** generated parent entry points now derive and validate the
observation **profile digest**, including account, image and effective inventory,
instead of incorrectly comparing the handler profile to the image digest alone.
Updated A/B and gateway tests use the real derivation and reject the old image-only
binding before worker launch. No affected code was installed on HA.

The protected source inventory now includes all three optional standby files for
every role, with secrets kept private even when the listener is disabled. This
changes derived inventory/profile hashes; operator and parent must use matching
candidate code and freshly derived expected profiles. Credentials are not replaced
or permission expanded by that profile derivation.

Generated account/gateway assembly and inventory tests pass locally. The non-root
provisioning/open boundary passes locally; eight root TLS/filesystem/service tests
require the native ARM64/AMD64 fixture. Full local regression passed: 868 tests,
823 passed and 45 platform/root skips. Native run `47484075171` passed on ARM64 and AMD64 for source
`e2fbb7f32b65ad84887f5b1444cdd35cd1ff75d4`, including all eight root-only
TLS/provisioning/service tests without skips in the native fixture. The service is packaged but not automatically
activated: trusted startup service ownership, HA credential distribution/current
authorizer composition and an owner-approved installation remain required.


## Parent-owned standby startup — source only

Generated A/B and gateway `main` entry points now accept an explicit trusted
`standby_authorize` callable. It is mutually exclusive with externally supplied
standby events/handlers. Without an explicit callable or installer-created private callback configuration, behavior stays disabled. Once the
parent has validated its actual observation/image/features binding, it opens the
pre-provisioned private service and registers cleanup before worker startup.
No browser field, HA option or environment variable grants this activation.

The parent checks listener health during normal operation and while held.
Shutdown invalidates the handler before dismantling evidence; listener closure
participates in ordered cleanup. An unconfirmed close still attempts worker,
observer and controller cleanup, but prevents a clean runtime acknowledgement,
resource release or automatic resume. An outer cleanup owner also covers early
startup returns/failures. Successful service closure is idempotent.

Local generated-parent tests cover both accounts and both gateway panel profiles,
explicit startup, no authorizer call during startup, startup failure and listener
loss while held. Six gateway ownership tests and sixteen account runtime tests
include listener-close failure while remaining cleanup proceeds. Full local
regression passed: 870 tests, 825 passed and 45 Linux/root skips. Native run `47484543546` passed on ARM64 and AMD64 for source
`1d7764f7fc7b8e97b39c098fe6f8ffb051c8fe3a`, including generated A/B/gateway
listener startup/loss and cleanup-failure ownership checks.

The live authorization provider and HA/operator credential composition are still
required. In particular, do not implement the parent callback by reacquiring the
same rollout-journal lock: `StandbyDispatch` holds it during the network exchange,
and `RolloutConsent.is_active` also acquires it. A callback into that locked path
would deadlock. The integration must use a bounded independent read of committed
intent/consent state, preserve revocation/expiry and exact request/account binding,
and receive separate acceptance coverage. No live configuration changed.


## Independent committed-consent reader — source only

`StandbyConsentReader` checks the operator's existing private journal using a
separate SQLite `mode=ro` connection with `query_only=ON` and
`trusted_schema=OFF`. It never takes the dispatch thread's Python journal lock,
creates tables/files, records approval or changes an intent. It belongs in the
trusted operator environment; no journal is mounted into a WhatsApp container.

The constructor binds an absolute, private, owner-matching directory/database,
owner-lock identity, exact maintenance approval, account, profile and parent boot.
Every call requires the exact six-field parent request. A consistent transaction
must contain the matching plan, unrevoked durable consent from a recorded actor,
and exact **committed claimed** intent. Missing/uncommitted, unknown, already
accepted, mismatched, expired or busy-rollout state returns literal false. Each
request rereads consent; there is no cached permission. A nonblocking kernel-lock
probe denies orphaned claims when the operator has closed; it does not attest
operator process identity or replace callback lifecycle ownership.

Storage/sidecars are bounded to 16 MiB and retain private modes, no symlinks or
hardlinks and the original file identities. SQLite waits at most 50 ms for locks;
progress/final checks reject exchanges beyond 500 ms, clock regression or expiry.
Filesystem/SQLite uncertainty denies access rather than repairing storage.
Thirteen local tests pass, including a real dispatch invoking a parent callback
on another thread while holding its journal lock, all three roles, exact request
binding, revocation, uncommitted visibility, storage/owner changes and timeout.
Database bytes and modification time remain unchanged by the read.

Native run `47485072129` passed on ARM64 and AMD64 for reader source
`47d2c7a72d6ff4823da7edf19205df84e3215451`, including all thirteen consent checks,
actual cross-thread dispatch callbacks and closed/replaced owner-lock denial.
The authenticated callback protocol,
response freshness/expiry checks, server lifecycle, credential distribution and
HA operator composition remain required before activation. This reader alone is
not a remotely callable authorization service and does not authorize deployment.


## Authenticated consent callback — source only

`cloud_standby_authorization` adds an explicit private HTTPS read endpoint,
`/internal/standby-consent`, with an independent callback credential distinct from
both parent-control and observation credentials. Its exact `check` packet contains
a nonce and the six-field standby request; no approve/revoke/write operation is
accepted. The server uses one exact `StandbyConsentReader` bound to the reviewed
account/profile/boot/approval and returns only a boolean decision, request digest,
nonce and timing fields. It never records permission or returns journal rows.

The parent-side callable checks the entire request digest, unique nonce, exact
schema, boolean result, response freshness and expiry **after arrival**. A private
CA and IP-bound TLS transport have a one-second callback timeout; there are no
cached decisions or automatic retries. Server close invalidates pending results
before waiting for listener shutdown. A closed/late/mismatched/expired/denied
callback returns false to the parent and cannot set its standby event. Closure
does not undo a previously accepted request or resume stopped workers.

Ten local tests pass, including nested real TLS exchanges for Person A, Person B
and gateway: committed operator dispatch → parent request → authenticated consent
callback → independent read-only transaction → parent acceptance. The dispatch
thread retains its journal lock throughout, without deadlock. Tests also cover
replay/forgery, distinct credentials, revocation, expiry on arrival, closure during
read, private CA and protocol boundaries. Isolated subprocess imports prove the
packaged parent client imports neither the operator journal nor consent-reader
module. Two operator-bundle checks pass. Native run `47485567680` passed on ARM64 and AMD64 for source
`98f0d04e7fecc9f91ebf1d68a4f9ad8d7d67ae1b`, including nested TLS authorization
for all roles and isolated parent imports without operator journal modules.

The client module is packaged in the generated candidates; activation requires an explicit callable or installer-created private callback configuration (see the later provisioning section).
Trusted startup must establish parent identity, bind/start the operator callback,
and only then make standby dispatch available. Callback TLS/credential provisioning,
private configuration distribution, HA lifecycle/reader composition and explicit
approved activation remain unfinished. No live port, permission or integration
was changed by these source-only fixtures.


## HA operator callback ownership — source only

The operator accepts optional server-owned `standby_callbacks` for exactly the
same three roles as `standby_bindings`. Each entry supplies a private host/port,
server TLS context and independent callback/control/observation token bindings;
callback tokens must also differ across roles. Browser commands cannot supply
these fields. Constructor validation copies scalar mappings and starts no listener,
performs no parent discovery and records no consent.

`OperatorState.start` explicitly starts the callback group in HA's executor before
registering the command bridge. Cancellation or failure during that phase closes
all partially started listeners before releasing storage. Once registered, command
admission is removed and active commands drained before callback/storage cleanup.
Readiness checks run before each standby dispatch; an unavailable callback group
cannot create a new intent. This is listener ownership/readiness, not proof of
remote connectivity or live maintenance permission.

The group invalidates every RPC before attempting every listener close. Failed
closure retains state and journal ownership; the manager keeps an explicit set of
unclosed states, including failures from registered runtimes. Shutdown attempts
remaining cleanup but retains its historical review-required failure result even
if that retry releases resources. No automatic listener restart, request replay,
permission creation or worker resume is introduced.

Fourteen local callback tests cover real TLS groups for all roles, partial startup,
close failures and copied credential bindings; eleven admin tests include rejecting
standby before intent creation on readiness failure. Two package checks pass.
Extended real-HA lifecycle fixtures cover explicit startup without consent/sends,
partial failure, cancellation during callback startup and retained failures from
both startup and registered runtimes. Full local regression passed: 898 tests,
853 passed and 45 Linux/root skips. Native run `47486320244` passed on ARM64 and AMD64 for source
`4d4631035940c31af124ee3e3867a055ea841308`, including the actual HA callback
ownership lifecycle marker and 14 callback tests on each architecture.

Trusted certificate/context provisioning, private configuration distribution,
verified parent identity acquisition and actual HA integration bootstrap remain
required. Starting listeners is now an explicit lifecycle phase, but no instance
was configured, installed or started on live HA.

Private parent callback configuration is now implemented in source for all three
roles. Installer-created root-owned callback/CA files enable startup loading;
absence disables it and partial/invalid state fails closed. No consent is inferred.
See [the canonical provisioning section](ha-cloud-implementation-plan.md#persisted-parent-callback-configuration--source-only)
for schema, ownership, test scope and remaining bootstrap/deployment work.

Operator-side private TLS/config provisioning and explicit executor loading are
implemented in source. See [the canonical operator configuration section](ha-cloud-implementation-plan.md#private-operator-callback-tls-configuration--source-only)
for the schema and remaining installer/bootstrap work. Parent-side native validation
passed run `47487163998` on both architectures; operator-side private configuration and HA startup passed `47487524722` on both architectures.

Explicit all-role parent identity acquisition is now wired into trusted HA startup
as an alternative to preverified bindings. It reads identities only, returns no
partial mapping and sends no standby requests. See [the canonical bootstrap section](ha-cloud-implementation-plan.md#explicit-parent-identity-bootstrap--source-only).
Private endpoint loading and complete config-entry/provider wiring remain open;
this source is not installed; native identity/bootstrap validation passed `47487818911` on both architectures.

Saved parent endpoint loading now composes with private callback loading and fresh
identity acquisition through one explicit HA initializer input. See [saved operator parent connections](ha-cloud-implementation-plan.md#saved-operator-parent-connections--source-only).
Configuration loading stays offline; only the separate bootstrap reads identity.
Native validation and complete installable config-entry/provider wiring remain open.

The candidate operator bundle includes a HA config-entry lifecycle adapter with
entry-owned runtime data, trusted in-memory binding registration and retained
ownership on failed unload. See [the canonical adapter section](ha-cloud-implementation-plan.md#ha-config-entry-lifecycle-adapter--source-only).
Native validation, custom-integration packaging, persistent provisioning and
actual config-entry manager acceptance are still open; nothing is installed.

Config-entry adapter validation passed native run `47488477410` on both architectures.
A reproducible uninstalled custom-integration candidate and actual HA loader/entry
manager fixture are now prepared; validation is pending. See [candidate packaging](ha-cloud-implementation-plan.md#custom-integration-candidate-package--uninstalled).
Persistent provisioning, user setup flow and approved installation remain open.

The initial custom-integration manager fixture failed before loading the candidate:
HA's device registry was loaded before setup. The ordering is corrected in source;
run `47489376698` is not package/manager acceptance evidence.

The candidate also includes the config-flow version handler required by Core for
existing entries. User setup still aborts pending private provisioning; no creation
or approval path was added. Manager acceptance must include this correction and
the registry-order fixture fix, not just the earlier adapter passes.

Custom-integration manager acceptance passed native run `47489659578` on both
architectures after registry and version-handler corrections. Setup/unload/reload
and rejection without provisioning are verified with the actual packaged library.
Persistent provisioning/user setup remains unfinished. A scoped combined Supervisor
inventory/rollout transport is implemented with targeted local tests; see [the canonical transport section](ha-cloud-implementation-plan.md#scoped-supervisor-operator-transport--source-only).
No live HA or notification changes.

Private saved Supervisor credentials can now be loaded by explicit HA startup,
with an exact account/app mapping and no network or consent during loading.
See [saved Supervisor binding](ha-cloud-implementation-plan.md#saved-private-supervisor-binding--source-only).
This source remains uninstalled. Native run `47490266736` passed on ARM64 and
AMD64, including actual HA startup and the three root-private configuration tests.
Complete persistent installer recipes and observation/preflight providers remain
open; see [the current composition review](ha-cloud-implementation-plan.md#remaining-production-provider-composition--code-review-december-5)
for the concrete restart, image replacement, maintenance and recovery dependencies.


### Installation-review CLI private health contract

`scripts/cloud_review_installation.py` now uses the dedicated TLS operator-health
endpoint for optional `account_health`, matching the installation inspection
provider. It no longer imports the gateway's MCP health transport or modifies
`sys.path` to load gateway code. Supply exactly `person-a` and `person-b`, each
with `url`, `ca_pem` and `token`. The URL must identify the private literal IP and
`/internal/operator-health` path. Both normalized endpoints and credentials must
be distinct; use the separately provisioned health credentials, never legacy MCP
or cloud credentials. The shared offline parser validates the complete roster
before any inventory or health request. A legacy `/mcp` URL is rejected, with no
fallback to WhatsApp tools.

Each health call is a nonce-bound GET with a four-second overall deadline and
returns only connected/logged-in/pairing flags. It cannot read chats or send
messages. This route exists only on a reviewed account candidate with explicitly
provisioned health material; the currently installed older images do not acquire
it from this source change. Omitting `account_health` still performs review
without a connection-health claim. Review output is never rollout authorization.
