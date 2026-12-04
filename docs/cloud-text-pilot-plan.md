# Next candidate: one approved self-chat text per account

Status: durable ledger implemented and tested offline; policy, transport, worker,
startup wiring and activation remain pending. Scoped read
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
