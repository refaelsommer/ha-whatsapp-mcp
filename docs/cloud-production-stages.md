# Production cloud migration: scope, approval and recovery

Status: **scoped cloud reads and bounded cloud text sends passed for both accounts**.
Gateway 0.0.6 and both account apps 0.1.28 were deployed after explicit approval. See
[read evidence](cloud-read-results-2026-12-04.md) and
[synthetic evidence](cloud-synthetic-results-2026-12-04.md).
The newer exact-text and self-chat verification grants run from
2026-12-04T10:10:14Z to 2026-12-04T11:10:14Z without automatic extension.
Only the two exact approved self-chat sends are authorized; media and general
WhatsApp access remain excluded. See the [activated handoff](dot-text-acceptance.md).
Independent send/retry/archive/isolation evidence is in
[the text acceptance results](cloud-text-results-2026-12-04.md).

The production direction is a [direct tunnel or thin policy relay](cloud-relay-plan.md)
that reuses upstream tools. The bounded wrappers below describe pilot safeguards,
not a requirement to rebuild each WhatsApp operation. Direct transport has local
synthetic evidence; it is not enabled in either live plugin. Read-source scope
must be explicit because the upstream recipient allowlist restricts only writes.
## Implemented read stage: one approved source per account

Prepare and locally test a gateway with live access disabled by default. Keep the
existing tunnel identities, account paths and working WhatsApp apps. Do not
forward arbitrary MCP methods or expose the upstream tool catalog wholesale.
Use an explicit server-side tool allowlist and immutable route-to-account mapping.

Deployed read tools (available only during the approved grant):

| Tool | Inputs and boundary |
| --- | --- |
| `connection_health` | Existing nonce; report configured mode without probing chats. |
| `approved_chat_identity` | One explicit account-local `chat_ref`; return the approved canonical identity/display name only after authorization. |
| `approved_chat_messages` | Same `chat_ref`, explicit UTC `since`/`until`, and `limit` 1–20 (default 5). Require an owner-approved test interval of at most one hour. No unbounded history or global search. |

For each account the owner must approve one specific chat/alias and time interval.
Store actual identifiers privately, outside Git and chat prompts. Authenticate
the upstream with that account's bearer credential and verified certificate;
never disable TLS checks. The configured upstream URL and trust material are
server-controlled. Verify HA container reachability and certificate identity in
a bounded health handshake before reading. No caller-supplied URL or credential.

Resolve AUTO aliases through the selected account's authoritative mapping, then
require the canonical chat to match that account's approved read source. Reject
unknown/ambiguous mappings, changed identities, cross-account references and
extra arguments. A discovered alias is not a new read grant. If safely bounded
upstream reads cannot be implemented, fail closed rather than fetch broad history
and filter only after disclosure. Media, contacts lists, group-member lists,
history fetch, send, typing, edits, deletes and forwarding remain absent.

Before asking for activation approval, prepare the exact tool schemas, mock-backed
implementation, private configuration fields, negative tests and rollback release.
The owner then approves account/source/time bounds and plugin catalog expansion.
Only after that approval enter upstream credentials securely, enable the approved
read routes and refresh both catalogs. Test independently through Dot. Show only
minimal marker/message-ID evidence in the acceptance report, not chat transcripts.

Required local tests: no upstream call when disabled or unauthorized; invalid
and cross-account aliases; malicious extra fields; limits/time range validation;
missing/wrong credentials; certificate mismatch; upstream failure/timeout; route
isolation; no credentials or message bodies in logs; bounded response size and
clear pagination/truncation. Confirm write tools cannot be dispatched even if
called by name without discovery.

## Authorization parity before any writes

Effective access is the intersection of gateway account policy, upstream server
permissions, approved recipient identity and Dot's saved owner authorization.
Synthetic permissions, Slack wakes and invocation registration cannot expand it.
Do not change existing HA allowed_recipients or allow_send for this migration.

Current reviewed constraints from local-client documentation/source audit:

| Layer | Person A | Person B |
| --- | --- | --- |
| Existing server | Requires allow_send and eligible recipient | Same |
| Explicit read source | Required by local adapter for messages/search/media/history | Same |
| Text | Preserve existing scope and exact approved destination | Approved literal recipient, exact recipient/text/reply_to fields, nonempty reply target, text begins 🤖 |
| Media | Preserve approved destination and one source only | Approved literal recipient, caption begins 🤖 |
| Typing | Preserve existing scope; omit initially | Approved chat, exact chat_jid/on, real boolean |
| Edit/delete/forward | Existing explicit edit/delete confirmation and restricted forwarding pair; omit initially | Not exposed by existing local adapter; omit |

Before implementation, re-audit actual private policy without printing credentials
or recipient lists. Do not assume both clients have equal permissions just because
the server images have equal features. Canonicalizing an AUTO alias must not
silently bypass an existing literal-recipient restriction: migrate that exact
approved identity explicitly, or deny it pending a separate owner decision.
Reply targets must belong to the same account and chat. Recheck effective policy
when a queued write executes, not only when accepted; revocation must stop it.

After read acceptance, propose one exact harmless text and destination per account.
Obtain separate owner approval before enabling narrowly scoped text writes.
Keep new-chat one-time name/permission confirmation in Dot and bind approval to
account plus verified identity. Saved approvals from another account do not carry
over automatically. Invocation and edited-invocation behavior stays unchanged.

## File sizes and viable transport

| Path | Current evidence / limit |
| --- | --- |
| Synthetic MCP chunks | 4 KiB decoded chunks, 64 KiB maximum job, 4 jobs/account, 300-second TTL. Cloud-tested at 31 and 12,288 bytes only. |
| Existing inline media | Adapter/server 16 MiB; actual proxy client_max_body_size is 1 MiB including JSON/base64, so 16 MiB is not an end-to-end limit. |
| Existing URL documents | Source code limit 2,000,000,000 bytes, one synchronous send/account, up to one hour. Live 2 GB cloud delivery unproven. |
| Existing media download | Separate authenticated route, documented 800 MiB ceiling; not automatically exposed by the MCP tunnel. |

Do not pass multi-GB base64 through a single MCP call. 2,000,000,000 bytes at 4 KiB
requires about 488,282 upload calls, so the synthetic protocol is an acceptance
probe, not an adequate production large-file design. Choose a measured bounded
chunk size or an explicitly approved short-lived streaming data channel after
verifying actual cloud runtime/transport limits. Do not assume Library URLs are
public or introduce a third-party file host without authorization.

Keep requests small, authenticated and account/job-scoped, with total-size quotas,
chunk integrity, expiry and cancellation. Signed URLs are secrets: do not put them
in durable job records, logs or Dot prompts. Preserve URL destination validation
and TLS verification. Proxy body limits and buffering need tests that establish
no disk spill or payload retention; merely raising the size limit is insufficient.

## Durable metadata without durable payloads

Production jobs require a transactional, account-separated metadata store.
Persist request key, canonical recipient binding, operation, size/hash,
authorization/policy version, timestamps, state and final WhatsApp message ID.
Avoid captions, message text, payload bytes and credentials in long-lived job
metadata. Protect identity-bearing metadata and define its retention explicitly
before rollout. Terminal deduplication records must outlive the retry window.

Proposed lifecycle:

`receiving → verified → queued → sending → succeeded`

Alternate states: `cancelled`, `expired`, `failed`, `interrupted`, `unknown_outcome`.
Commit acceptance and execution transitions atomically before external effects.
Use one worker lease per job and account-level concurrency limits. Same idempotency
key plus same operation metadata returns the prior job; conflicting reuse fails.
Do not equate a payload hash with a unique send intent. Recheck authorization at
execution. Polling returns status promptly; a long transfer never holds one MCP
request open for its entire duration.

Payloads stay in bounded memory or immediately unlinked temporary storage, with
file descriptors closed on every exit path. Completed payloads must not enter
SQLite/WAL, logs, proxy temp files, named durable files or HA backups. Metadata
may survive restart; payloads deliberately do not. Receiving/verified jobs with
lost data become interrupted and require an explicit re-upload. A sending job
found after restart becomes unknown_outcome, never automatically queued again.

Persist the delivery receipt as soon as available. A timeout, crash after sending,
or archive failure can conceal a successful WhatsApp send. Reconcile only in the
approved destination using provider evidence and a stable outbound ID if the
provider supports one; do not assume hash/time matching proves non-delivery.
If delivery cannot be determined, retain unknown_outcome and ask the owner before
any resend. Exactly-once delivery is not promised. Cancellation/expiration stop
pending work and release payloads; neither can undo a send already in flight.
Report possible delivery truthfully and continue metadata reconciliation.

Test crashes before send, during upload, after provider acceptance but before
metadata commit, and during cleanup. Test concurrent duplicate requests, policy
revocation, expired leases, process death, disk/memory limits, hash mismatch,
partial upload and lost responses. Verify both jobs and cleanup across real
container restarts before offering production media. Test progressively larger
harmless fixtures and publish the measured ceiling, not just source constants.

## Approval sequence and rollback

1. Finish offline read implementation and negative tests, then request the exact
   two read scopes. No live credentials, connection or catalog change beforehand.
2. Owner-approved read-only activation; Dot verifies each account independently.
3. Separate text-send approval, implementation parity and receipt verification.
4. Separate media/recovery tests and explicit harmless recipient/file approval.
5. Invocation, edited invocation, restart, Slack wake and Mac-off acceptance.

Keep the tested synthetic release/configuration as rollback. Disable live routes
first, stop new jobs and preserve uncertain outcomes; restore the prior pilot
release without deleting journal evidence. Refresh catalogs to remove live tools,
and verify both synthetic health routes. Existing production WhatsApp apps and
Mac integrations remain unchanged. Rollback cannot unsend a delivered message.
Do not revoke or recreate working tunnel identities as incidental rollback.

## One product, three containers

The owner selected separate Person A, Person B and gateway containers with one
user-facing installation experience. Keep all source, tests and documentation in
this repository. Design one setup entry point, combined readiness reporting and
coordinated version/update guidance; avoid making users assemble unrelated guides.
Supported HA installation orchestration and manual approval requirements must be
verified before implementing or advertising one-click installation. Setup must
not require granting the runtime gateway HA administration permissions.
This UX requirement does not authorize live WhatsApp access or permission changes.

## Future: user-added WhatsApp accounts

Owner-requested future capability: an Add WhatsApp account flow supporting
Person C, Person D, Person E and more, while the current rollout remains A/B.
Each account must be legitimately linked by its owner/authorized administrator;
adding a family label does not grant access to someone else's messages.

The current pilot hard-codes two routes, four tunnel options and two processes.
Generalization is a moderate architecture/setup change, not just another label.

- Replace fixed A/B branches with a validated account registry keyed by immutable
  opaque local IDs. Keep editable display labels separate from identity.
- Preserve existing A/B IDs, routes, tunnel identities and approvals during upgrade.
- Keep a distinct WhatsApp session/store, credentials, AUTO namespace, recipient
  policy, job ownership and invocation routing for each registered account.
- Provision a separate scoped cloud connection per account initially; do not let
  an arbitrary caller-supplied account parameter select another account's credentials.
- The Add flow covers account label, isolated runtime provisioning, WhatsApp
  pairing, secure tunnel/plugin setup, recipient authorization and health tests.
- Verify HA's supported multiple-instance/app packaging mechanism before choosing
  runtime provisioning. Do not assume one HA app slug can be installed repeatedly.
  Avoid copy-pasting one permanent source tree for each child/account.
- Apply per-account and global transfer quotas; publish a tested capacity for Pi
  memory/disk/CPU rather than promising unlimited accounts.
- Support explicit disable/remove with rollback and cleanup of only that account's
  runtime/keys/jobs; do not silently delete WhatsApp history or backups.
- Test A/B migration, a third account, duplicate IDs/routes, isolation, renames,
  partial setup failure and removal without interrupting remaining accounts.

Do not weaken the present authorization gates for extensibility. This is a
future roadmap item, not authorization to connect additional family accounts.

## Current implementation and evidence

Implemented in the source candidate, not deployed:

- `read_policy.py`: immutable account bindings, disabled-by-default scopes, one
  approved reference/canonical identity, maximum one-hour interval, strict UTC
  bounds, 1–20 message limit, approval expiry before/after backend calls and
  validation of returned identities/timestamps/counts. Outputs omit raw JIDs,
  contact/media fields and unknown fields; upstream errors are sanitized.
- `upstream.py`: verified-TLS/bearer MCP transport with IP SAN checks, no proxy
  or redirects, shared 15-second operation deadline, 4 KiB requests and 64 KiB
  responses. Supports JSON/SSE and session cleanup. If the deadline is exhausted,
  a server session may require upstream idle cleanup. No automatic retries.
- Identical `cloud-read-identity.patch` in both WhatsApp build contexts: exposes
  `resolve_chat_reference` only with cloud_read_identity true. Resolves exactly
  one account-local reference and queries only that archived chat.
- `read_config.py`, gateway dispatch and packaging: optional protected HA fields
  construct per-account scopes. Disabled accounts have seven tools; enabled
  active scopes add two read tools. Missing/invalid enabled configuration fails
  startup without logging secrets. Expired grants reject calls even if a client
  retains a cached catalog. Health reports configuration, not connectivity.

All 53 Python tests passed locally. Pinned-source checksum/patch parity checks
and five Go package suites passed. The reusable
`tests/integration/run_cloud_read.py` starts two real Go MCP handlers with
synthetic SQLite stores, separate bearer credentials and local TLS certificates.
The Python adapter/policy passed exact identity, bounded message reads, same-alias
account routing, wrong-token/unknown-alias and write-denial tests. No live account
or HA connection is used by these tests.

Native ARM64/AMD64 integration and pilot builds passed for the earlier candidate
([run 47304946283](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47304946283)).
The startup-wired candidate `7640611` passed
[native pilot CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47305412148)
and [account image builds for candidate 0.1.27](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47305500582).
All four account image builds and both manifests passed. Anonymous manifest,
config and payload hashes, sizes and source revision checks also passed. Account
HA version manifests and installed account versions are 0.1.27. The owner-approved
rollout enabled only identity resolution and bounded gateway read scopes;
existing recipient/send permissions are unchanged.

Exact configuration, schema, owner approval and rollback:
[read activation](cloud-read-activation.md). Read candidate CI, image verification, owner-approved activation and independent
Dot acceptance are complete. Read expiry, physical Mac-off/restart/Slack-wake
checks and subsequent explicitly approved stages remain.

The account-policy registry is independent of display labels/tunnel count. It
does not authorize caller-controlled account switching. Current separate tunnels
remain in place; a shared tunnel requires a separate authenticated-account design
and new isolation acceptance tests.


## Required full-capability finish line

The owner requires every supported upstream MCP operation through the HA cloud
gateway for both accounts. Text/media pilots are stages, not the final scope.
Use [the per-tool parity matrix](cloud-capability-parity.md), including polls,
status, message actions, contacts, calls and optional group administration.
Retain operation-specific permissions and independently verify Dot access.
