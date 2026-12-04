# Next candidate: one approved self-chat text per account

Status: durable ledger and bounded write policy implemented and tested offline;
startup wiring, native builds and activation
remain pending. Scoped read
acceptance passed for both accounts. It grants no permission to send messages.

## Scope and proposed contract

Keep the existing two tunnel identities, route-to-account bindings and working
Mac integrations. Add no general send passthrough. Each account gets a disabled
by default, expiring grant bound to its verified self-chat, one exact owner-
approved text and one quoted marker message. Preserve both upstream allow_send
and recipient eligibility, plus account-specific local-client restrictions.
An ineligible self-chat is a blocker, not permission to change the allowlist.

Proposed tools, **not deployed and not yet runtime-discovered**:

- `approved_text_send(approval_id, idempotency_key)`: no caller-selected recipient,
  text, URL or credentials. Resolve the server-held approval, durably reserve its
  one allowed dispatch, then return a job ID. Identical retries return that job;
  conflicting reuse is rejected. A new key cannot consume the same approval twice.
- `approved_text_status(job_id)`: account-scoped state and minimal outcome metadata.
  Return no message body, credential or raw recipient identifier.

Prepare exact schemas during implementation. The owner must approve final text,
quote target, account, recipient, expiry and rollout before activation. A candidate
fixture could be `🤖 Cloud write test A` / `🤖 Cloud write test B`, quoting each
account's verified read-test marker. These are proposals, not authorization.

## Implementation gates

- [ ] Audit current server and adapter write restrictions for both accounts;
      enforce their intersection in the gateway without modifying permissions.
- [ ] Implement immutable, expiring grants and identity revalidation immediately
      before dispatch. Disabled/expired grants expose no live send capability.
- [ ] Persist account-scoped job metadata and atomic approval consumption before
      dispatch; restrict filesystem permissions and omit payloads from logs.
- [ ] Persist queued, dispatching, succeeded, failed-before-dispatch and unknown
      outcomes. Restart after dispatch may mean unknown; never blindly resend.
- [ ] Design reconciliation using reliable upstream evidence. If proof is absent,
      return unknown and require an explicit owner decision; do not guess success.
- [ ] Make shutdown, expiry and cancellation semantics explicit: cancellation can
      prevent queued work but cannot retract a send already handed to WhatsApp.
- [ ] Add isolated verified-TLS write transport; no arbitrary upstream tool proxy.
- [ ] Complete negative and failure-path tests with fake transports/fixtures:
      disabled/expired grants, wrong account, alias remap, denied recipient,
      allow_send false, quote/prefix restrictions, concurrent duplicate calls,
      new-key duplicate approval, restart at each dispatch boundary, lost response,
      malformed upstream result and credential/log redaction.
- [ ] Build both architectures, verify artifacts, and prepare rollback before
      requesting owner activation approval.

## Owner-approved acceptance and rollback

After implementation passes, present the exact two messages and recipients plus
expiry and restart effects for approval. Notify the owner when this action is
needed. Refresh only the existing private plugin catalogs after approval and
provide Dot with actual discovered names, schemas and expected results.

Dot uses only cloud plugins to start and poll each send, retries the same request
to prove deduplication, and verifies one delivered message per approved account.
Verification reads need their own explicit scope if the old read grant expired.
Do not extend that grant implicitly. Independently record cloud results and keep
physical Mac-off/restart/Slack-wake acceptance as separate checks.

Rollback disables live-write grants and dispatch workers, refreshes catalogs and
restores the prior gateway if needed. Preserve outcome records for reconciliation;
never erase an uncertain send record and retry. Already dispatched messages cannot
be undone by rollback. Existing tunnel identities and recipient permissions stay
unchanged. Media, large-file jobs, invocation replies and broader recipients remain
later stages in the main implementation plan.

## Offline ledger evidence — 2026-12-04

`whatsapp_mcp_gateway/send_ledger.py` implements transactional SQLite metadata,
account/approval and account/request-key uniqueness, full-sync commits, a
single-process lifetime lock and serialized thread access. It stores no message
body, recipient JID, media, URL or credential. Directory/database permissions are
0700/0600. Approval fingerprints bind future policy; callers must still implement
and recheck authorization before reserving or claiming work.

A durable claim permits one dispatch. Startup changes interrupted dispatches to
`unknown_outcome`; no terminal state can be claimed again. Cancelling or expiring
a queued job is supported, but an in-flight send cannot be cancelled by changing
its metadata. Successful receipt IDs survive reopening. No reconciliation method
or retention purge is exposed yet; consumed approvals must not be erased and reused.

Ten ledger tests pass, including 50 concurrent reservations/claims, conflicting
keys, cross-account access, policy changes, invalid transitions, symlink rejection,
permissions, persisted receipts and actual subprocess death without graceful close.
The full Python suite passes 63 tests. This is local filesystem evidence, not
container-restart, provider-delivery or power-loss acceptance. The module is not
packaged into the deployed gateway and cannot contact WhatsApp. No deployment,
permission, credential or runtime tool changes were made.

## Offline policy evidence — 2026-12-04

`write_policy.py` adds immutable one-message grants, maximum one-hour validity,
account-bound approval fingerprints and exact server-held recipient/text/quote.
Both test accounts use the conservative robot-prefix and quoted-reply constraints.
The caller supplies only approval ID and idempotency key. Status remains readable
for a configured account after grant expiry so uncertain sends can be inspected.
An empty registry exposes nothing; disabled grants expose no send operation.

The internal execution path checks current grant validity, backend permission and
recipient evidence, resolved identity and reply ownership, then checks expiry
again before its durable dispatch claim. A changed grant cannot consume an old
queued job. Backend exceptions before dispatch fail without sending; exceptions
or malformed receipts after dispatch become unknown outcomes and are not retried.
Ten policy tests pass for both accounts; the full Python suite passes 73 tests.

The backend contract has a Go preflight implementation tested against synthetic
archives; the Python adapter now passes local HTTPS integration. Fixture evidence must not be
mistaken for a live permission check. Preflight must derive
allow_send, recipient eligibility and quoted-message identity from authenticated
upstream state, and the actual send must retain its own authorization checks.
Real Go handler HTTPS integration has passed. Scheduling, configuration,
native builds and owner-approved activation remain. No live tools were added.

## Go server preflight evidence — 2026-12-04

Both build contexts now apply the identical `cloud-write-preflight.patch` after
the existing read-identity patch. `check_text_send` registers only when the new
`HA_DOT_CLOUD_WRITE_PREFLIGHT` environment flag is exactly true. No HA configuration
or startup code enables this flag yet, and no new release has been deployed.

Inputs are one chat reference, its expected canonical JID and a quote ID. The
handler explicitly rejects read-only mode, resolves the existing account-local
alias, checks canonical identity, calls the existing recipient authorization
policy and retrieves that exact quote in that chat. It returns permission and
identity evidence only, never quote text. Missing, deleted or cross-chat quotes
are denied. It sends no WhatsApp message and does not grant write authorization.

The audit confirmed that existing allow_send maps to the server read-only option;
the server ordinarily hides write tools in that mode. Existing recipient checks
retain their self-chat exception and invocation registry behavior. The gateway
must still enforce its additional owner grant and account-specific restrictions.

A fresh pinned-source extraction applied both accounts' identical patch sets and
passed all five Go package suites, including the Python-over-TLS read integration
and new preflight tests. Tests cover default-hidden discovery, read-only mode,
denied recipients, valid quoted destination, alias remapping and missing/deleted/
cross-chat quotes. This is offline evidence with a fake WhatsApp transport; live
preflight and delivery remain untested. No existing integration was modified.

## HTTPS write adapter evidence — 2026-12-04

`WriteTransport` uses the verified TLS/bearer transport with a closed allowlist:
`check_text_send` and `send_message`, with exact argument keys. The separate read
adapter still rejects both. The write adapter permits requests up to 16 KiB,
retains the 64 KiB response cap and operation deadline, and performs no automatic
retries. Returned send evidence must match the exact recipient and text, contain
from_me true and a valid receipt ID; only that ID reaches the job ledger.

The fresh-source Go integration runner now starts two write-enabled real MCP
handlers over TLS, backed only by fake WhatsApp senders and synthetic archives.
Python executes preflight and the full policy/ledger/send path for both accounts.
It checks wrong credentials, wrong quote ownership, identity mismatch, receipt
projection, retry deduplication and cross-account job denial. The Go harness
independently asserts each fake sender received exactly one expected message and
quote. Both accounts deliberately reuse the same alias/JID fixture to prove that
route-selected credentials/archive state, rather than labels alone, isolate them.

All five Go package suites pass with this integration. The Python suite passes
76 tests. No real WhatsApp call, HA install, permission change or plugin refresh
was performed. Async worker scheduling, protected options, packaging, native
builds, final policy review and explicit activation approval remain required.

## Background execution evidence — 2026-12-04

`write_worker.py` runs one worker per configured account. Calls can reserve a
job and return without waiting for dispatch; workers poll only current-policy
queued records. One account's delayed provider call does not block the other.
Metadata/policy exceptions halt dispatch instead of entering a retry loop.
The future HTTP integration must refuse new sends when workers are unhealthy.

Shutdown stops selecting new jobs and rechecks the stop signal after preflight.
A queued job left during shutdown can resume under the same still-valid approval
when a fresh process starts. A dispatch already in progress may complete; a false
stop result means the caller must not close its ledger yet. Interrupted dispatch
is recovered as unknown_outcome and never selected by workers. Old-policy queued
metadata is not selected and cannot send under a new grant fingerprint.

The full Python suite passes 81 tests. Five worker tests cover both accounts,
one delayed account, shutdown during
preflight, storage failure and restart with queued versus ambiguous intents.
No live gateway wiring or deployment was performed. HA options, HTTP integration,
worker-health handling, process lifecycle and native build checks remain.

## Gateway configuration and dispatch wiring — 2026-12-04

Candidate startup now loads strict per-account write options, constructs durable
state only when configured, starts the background workers and exposes the bounded
send/status routes. Worker health gates new sends. Disabled defaults preserve the
existing seven-tool synthetic catalog (plus separately approved read tools).
SIGTERM stops the listener and drains workers within the bounded shutdown period.
Both account apps now offer the optional, default-false preflight flag.

The full Python suite passes 85 tests, including configured-account separation,
async dispatch/status, worker-stop denial and invalid-config sanitization before
storage recovery. Python compilation and diff checks pass. Configuration and
operator semantics: [text configuration](cloud-text-configuration.md). Native
builds, deployed lifecycle checks, final permission review and owner approval
remain pending. No live configuration or versions were changed.

## Shutdown review and native validation candidate

The supervisor now sends each child one termination signal, including repeated
owner/system stop requests, and waits up to 35 seconds for the gateway before
forced termination. Gateway SIGTERM is ignored after shutdown begins so cleanup
is not interrupted by a second signal. Shutdown during readiness does not launch
tunnels. A new regression test passes; full Python suite: 86 tests pass.

Native CI now covers Go read/write TLS integration and explicitly checks clean
container termination. Native results are pending. Forced termination or HA's
external stop deadline can still interrupt a send; the durable unknown-outcome
recovery remains required. No live update or scope change has been performed.

Native runs launched for source `4474b81b8ed9259545e4f288ef85c264573ec9b4`:
- [Gateway test/build](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47311623394).
- [Account candidate 0.1.28 builds](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47311627704).

Both were queued at the initial check. These are candidate artifacts only;
installed versions and HA version manifests remain unchanged. Verify all native
jobs, anonymous artifact pulls and provenance before advancing a release manifest.

Native gateway run 47311623394 completed successfully for ARM64 and AMD64:
Python tests, real Go read/write TLS integration, image build, pinned tunnel
executable, default-disabled health and clean container termination all passed.
All four account image builds in 47311627704 passed; manifest publication and
anonymous full-payload verification are still pending at this checkpoint.
The prepared owner proposal and later Dot prompt are in
[bounded text acceptance](dot-text-acceptance.md); they are not yet activated.

## Candidate validation complete; awaiting owner activation approval

Run 47311627704 completed successfully, including both manifests. Anonymous
verification of candidate 0.1.28 at source
`4474b81b8ed9259545e4f288ef85c264573ec9b4` passed manifest/config hashes, platform
and version/revision labels, and all streamed layer hashes/sizes for both accounts
on ARM64 and AMD64. No downloaded payload files were retained. Gateway native CI
passed both architectures. Candidate tests/builds are complete; live acceptance
is not. HA version manifests remain unchanged pending owner rollout approval.

Request approval using the exact scope in `dot-text-acceptance.md`: two self-chat
texts with their existing marker quotes, one-hour send and verification-read
grants from activation, candidate A/B updates and gateway rollout/restarts,
existing private plugin refreshes, and no changes to recipient lists/tunnels.
The self-chat send grant explicitly covers any older Mac-client literal-recipient
restriction; it does not grant broader destinations or bypass upstream checks.
