# Remaining end-to-end acceptance handoff

Prepared December 4, 2026. **Not an approval or an instruction to execute now.**
The last media grant expired at `2026-12-04T14:02:47Z`. Do not reuse a historical
prompt, receipt or successful test as authorization for a new call. Owner-requested
HA notifications remain muted. Independent engineering continues before requesting
one consolidated owner/Dot handoff.

## Verified baseline and proposed release

| Item | Evidence and limit |
| --- | --- |
| Last verified installation | HA app metadata rechecked Dec 5, 2026, 04:00 UTC: both account apps 0.1.30 and gateway 0.0.8, all reporting started; store versions match. Core 2026.12.0/ARM64 matches the pinned native target. This does not establish WhatsApp login, tool health or cloud connectivity; recheck before maintenance. |
| Independent Dot passes | A/B cloud health, synthetic bytes, bounded reads/text, original-tool reads with emoji, and 35-byte upload/download. [Recorded results](cloud-media-results-2026-12-04.md). |
| Latest reviewed runtime candidate | Accounts 0.1.35 and gateway 0.0.13, source `ae88c775fe303eead80c7fdbef7de5596d17f2ba`. [Exact immutable artifacts and rollback limits](cloud-candidate-0.1.35.md). Published and verified, not installed. |
| New operator code | Planning/journaling, bounded backup verification, cleanup, authenticated HA command lifecycle, stop/reload wiring and isolated library packaging have native evidence. The confirmation flow, private bootstrap reconstruction, administrator panel lifecycle and actual HTTP assets passed on both architectures (`47509656426`, `47509840609`). Local code installation and review provisioning each passed five native tests in `47510153654`; their composed HA fixture passed both architectures in `47510255077`. Initial private credential onboarding, complete recovery preflight and execution activation remain unfinished. Newer operator source is not included automatically in published runtime images. |
| Remaining end-to-end evidence | Physical Pi cleanup, actual failure recovery, general capability acceptance, large cloud transfers, and owner-authored invocation/edited-invocation → Slack → Dot → permitted WhatsApp reply with Mac off. |

The [main plan](ha-cloud-implementation-plan.md) and
[independent work queue](independent-work-queue.md) remain authoritative for code
and validation progress. This checklist organizes the external handoff; it does
not remove unfinished engineering from the goal.

## 1. Prepare the concrete owner review

Before requesting approval, the operator must privately collect and verify:

- Actual A/B/gateway slugs, platform, immutable installed image evidence and store
  offers; do not substitute catalog expectations for observed values.
- Exact options, account/recipient/read policies, tunnel identities and protected
  state; use the same protected preservation key before/after maintenance. Keep
  credentials, JIDs, phone numbers and raw snapshots out of public Git and prompts.
- A usable protected recovery point, required decryption material, and a supported
  recovery procedure for the exact current/candidate bundles. Backup existence
  alone is not verification. Never assume Supervisor supports arbitrary version
  pinning, rollback URLs or restoring expired grants as active.
- A maintenance mechanism that prevents conflicting updates/new work, with no
  active Supervisor or media operations. Preserve unknown-send records. A single
  empty-queue observation is insufficient.
  The Dec 5 baseline has A/B auto-update enabled and gateway auto-update disabled.
  Keep candidate tags separate from stable store manifests until the approved
  maintenance plan addresses this; publishing a new stable version can trigger
  installation without a separate manual update click. Preserve current settings
  unless the reviewed maintenance scope explicitly changes them. The newer
  source adapter requires all installed apps to report auto-update disabled
  before rollout, without changing settings itself. Review the temporary change,
  collect a new preservation baseline and define restoration before execution;
  also verify that no earlier update job remains active.
- Exact tools and argument constraints, recipient/source identities, message/file
  fixtures, counts, retry keys and absolute UTC start/expiry for the next stage.
  Use separate approvals for fixture writes and maintenance; a deployment does
  not itself approve WhatsApp actions. Do not widen existing recipient lists.

Only then present one review with versions, restarts, concrete live effects,
limits, rollback and which manual actions remain. Existing broad migration intent
and expired pilot approvals cannot fill missing consent.

## 2. Deploy only the approved scope

Follow [installation/upgrade design](cloud-installation-design.md). Verify each
component before advancing; recheck earlier components for drift. Keep legacy
connections and both tunnel identities intact. Unexpected state or lost receipts
stop the sequence for evidence-based reconciliation, never a blind repeated
update. Reinspect actual installed image, preserved settings and account health.

Refresh both private plugin catalogs and each affected tool description. Include
phase, account, exact active expiry, allowed operations and fixture/receipt bounds.
Metadata must agree with server-side grants. Metadata changes never authorize
calls by themselves. Pausing/resuming Dot previously refreshed stale descriptions;
it is a troubleshooting step, not proof that every client refreshed.

## 3. Dot discovery handoff — metadata only

Fill the brackets from the reviewed, active configuration before sending this.
Do not copy credentials or private policy files into the prompt.

```text
Metadata check only. Do not call WhatsApp tools or change permissions.

For Person A and Person B, report the exact runtime tool names and schemas for
[EXACT TOOL LIST]. The approved phase is [PHASE], with absolute UTC expiry
[EXPIRY]. Expected fixture/reference bounds are [MINIMAL APPROVED REFERENCES].

Compare each individual tool's scope description with those bounds. Report MATCH,
STALE or MISSING per account and tool. Quote only conflicting scope text; omit
credentials and unrelated private data. Discovery alone is not execution.
```

If stale, fix/refresh and repeat this metadata check before sending execution
instructions. If the grant expires meanwhile, stop; a fresh window needs approval.
Do not ask Dot to work around its local tool inventory with legacy/Mac clients.

## 4. Materialize one bounded execution packet per stage

After discovery matches, provide Dot a **fully filled** packet, not generic
permission to test everything. Include:

1. Exact discovered names and current input/output schemas for both accounts.
2. Complete literal request JSON for every permitted call; exact approved account,
   chat reference/window/limits or server-bound media policy, as applicable.
3. Deterministic harmless fixture definition, UTF-8/base64 bytes, byte size and
   independent expected SHA-256; generate values before approval, never improvise
   a different file or recipient during execution.
4. Permitted identical retries and request keys, expected statuses and polling
   bounds. Original writes such as polls/edits are not idempotent job APIs: an
   uncertain result stops sends until separately permitted reconciliation.
5. Explicit approved negative inputs. A foreign-account denial should reveal no
   identity, content or job metadata; distinguish schema rejection from server
   policy rejection. Never broaden reads merely to investigate a failed check.
6. Expiry, stop conditions, permitted release/cleanup calls and report format.
   An expired grant permits no new calls, including negative tests or cleanup
   tools; server cleanup must operate independently of client authorization.

The historical [original read](dot-original-read-acceptance.md),
[text](dot-text-acceptance.md), [upload](dot-media-acceptance.md) and
[download](dot-media-download-acceptance.md) documents demonstrate packet structure.
Their old values and windows must not be executed again.

## 5. Remaining acceptance groups — both accounts

| Group | Required evidence | Dependency |
| --- | --- | --- |
| Original tools | Runtime schemas/exposure, exact approved success and negative scope checks for every row in the [parity matrix](cloud-capability-parity.md). Disabled conditional tools remain denied; discovery is not functionality. | Specific owner-approved fixtures. Group admin, status audience, call rejection and destructive actions need their own narrow scope; never affect ordinary groups merely to tick a row. |
| Message fidelity | Exact complex Unicode in text/captions/edits, same-chat quote binding, observed reactions including replacement/removal and coverage qualification. | Reviewed reaction-enabled build/configuration and permission; follow [fidelity contract](message-fidelity.md). |
| Invocation routing | Owner-authored new message and edited message containing an invocation; correct account-local alias; existing alias reused without redundant registration; exactly the expected Slack wake. | Owner action or separately authorized owner-context fixture. Bot-prefixed direct probes do not prove invocation behavior. |
| Dot reply | Slack wakes Dot in cloud, Dot resolves the account-qualified AUTO reference, reads only approved context, and replies to the verified permitted destination. New-chat name/permission confirmation occurs once where required by Dot's authorization agreement. | Independent Dot execution and owner approval for any newly permitted recipient. Never infer write approval from invocation/registration alone. |
| Mac independence | Evidence that the Mac is physically off/disconnected while the preceding wake/read/reply succeeds through cloud tools. | Owner or independently verified environment state. A Mac-run direct probe is insufficient. |
| Direct transport | Exact A-to-B and separately approved reverse-direction probe, one marker/receipt and bounded receiver observation; no resend after uncertainty. | [Prepared direct probe](direct-delivery-probe.md), explicit live fixture approval and supported execution path. Does not substitute for Dot. |
| Media | Progressive harmless cloud round trips, independent byte/hash checks, retries, isolation, expiry/cancel/release, measured latency and quotas. | Start small; measure each account before larger tests. [Timing gate](media-transfer-budget.md). Upload ceiling 2,000,000,000 bytes; current incoming ceiling 800 MiB. No claim of two-way 2 GB. |
| Recovery/cleanup | Controlled approved restart/network fault, no duplicate send, persisted unknown outcome and verified reconciliation; inspect Pi/container/proxy/HA storage after success, failure and expiry. | Maintenance approval, real Pi inspection path and durable evidence. Local tests and released API states do not establish physical cleanup. |

Media admission may allow up to 24 hours only under explicitly configured v2
policy; v1 stays at one hour, and neither mode renews a deadline on retry. Measure
actual cloud throughput before choosing the approved maximum-size fixture.
If insufficient, evaluate a separately approved bulk path; do not assume private
Library links are downloadable by the Pi or introduce a public file host.

## 6. Report, release decision and rollback

Dot's report must state execution environment, exact runtime tool names, UTC call
times, per-account job/receipt IDs, retry outcomes, decoded size/hash, denied-query
layer and release results. Include missing/unrun/uncertain checks explicitly.
Keep private identities and message bodies out except approved harmless markers.
Codex separately records image/configuration checks and physical cleanup evidence.

A failure stops the affected stage. Preserve evidence and unknown-send guards.
Disable new scope through the approved rollback procedure, retaining legacy
connections, tunnel identities and accounts. Never clear a ledger to retry, resend
an uncertain message, expand permissions, restore an expired grant, or perform an
unapproved downgrade to make the test pass.

Only mark end-to-end completion after all applicable matrix rows and required
flows have evidence for both accounts. Pending optional account/workspace moves
follow the [portability runbook](cloud-account-migration.md); an A/B pass does not
prove a new workspace or future Person C account is connected or authorized.
