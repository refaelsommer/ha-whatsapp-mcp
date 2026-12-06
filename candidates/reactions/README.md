# Incoming reaction support — candidate status

Shared Person A/B archive extension. Its earlier baseline is included in the
published, uninstalled 0.1.31 images. Newer source changes below are not yet in a
published image, and no live reaction scope is enabled. `store.patch` adds the table and deletion/expiration cleanup to the
pinned, account-patched upstream. The Go files add latest-observed reaction state
and tests. `events.patch` and `wa/` wire live reaction messages and explicit
reaction-message entries and embedded reaction snapshots from history sync into
that archive. Run with
`tests/integration/run_cloud_read.py --reactions`.

Implemented storage behavior:

- Canonical chat/message/reactor keys keep separate conversations isolated.
- Newer sender event timestamps replace older state; identical retries do not
  change state. Equal timestamps use event ID as a deterministic tie-break only,
  not a claim of chronological order.
- Empty emoji records a removal tombstone; an older replay cannot restore it.
- Unicode emoji bytes are preserved, including modifiers and ZWJ sequences.
- Deleted targets are unreadable and reject new reactions. Deletion, expiration
  and startup cleanup remove reaction rows alongside message metadata.
- Unknown targets are ignored in this initial storage layer. Empty results mean
  no active *observed* reactions, not complete historical coverage.
- Archive identity migration merges both chat and reactor keys, retaining the
  newest event or removal tombstone on collisions. Reactions whose canonical
  target is deleted are dropped, and repeated identity merges are idempotent.

Remaining before release:

- An explicit bounded missing-target/gap strategy. History-batch reaction
  entries are applied after base messages and deletions; missing targets outside
  that batch are still ignored and must be represented as coverage limitations.
- Define handling for events without sender timestamps; current extraction rejects
  these rather than substituting receipt time and corrupting ordering.
- Reviewed per-message cloud grants and release selection. Candidate HA activation
  wiring is now present, default disabled; it is not installed or enabled in
  current private plugins.
- Independent live reaction ingestion and Dot acceptance. Native SQLite and
  PostgreSQL reaction/cleanup checks now pass on both architectures as recorded
  below; they do not establish complete historical coverage.
- Independent owner-approved cloud tests and remaining storage/concurrency gates.
  Native A/B candidate image validation passed at the revision recorded below.

Initial targeted SQLite tests passed for replay/replacement/removal across store
reopening, Unicode, chat isolation, deleted-target rejection and expiration row
cleanup. This evidence does not establish live reaction ingestion or Dot access.
The full five-package patched upstream suites also pass with this candidate
applied (MCP server, aliases, archive, WhatsApp adapter and command startup).

Event adapter tests additionally pass for canonical LID/device-to-phone identity,
live add/remove/older replay, same-chat key validation, unknown sender timestamp
rejection, and a history reaction appearing before its target within one batch.
These are synthetic events; no WhatsApp account was contacted by the tests.
The identity-merge regression covers duplicate target messages, reactor renames
in a separate group, preservation of a newer removal, deleted canonical targets,
absence of stale identity rows, and a repeated merge producing no changes.

## Candidate MCP contract

`message_reactions` is registered only on the separate cloud server when
`HA_DOT_REACTION_READ=true`. The legacy constructor never registers it. It is a
read-only tool, separate from the existing write tool `react`. A future cloud
manifest must explicitly grant the exact `chat_jid`, `message_id`, and requested
`limit`; current message-read grants do not implicitly authorize it.

Input example (synthetic identifiers only):

```json
{"chat_jid":"120363000000000000@g.us","message_id":"fixture-message","limit":100}
```

Output includes `chat_jid`, `message_id`, `reactions` (reactor JID, exact Unicode
emoji, sender `event_at` as RFC 3339), `coverage:"observed_only"`, and `truncated`.
Limit defaults to 100, with maximum 500. Storage retrieval is capped at 501 rows
so truncation is detectable without an unbounded result. Deleted/missing targets
return an error; empty active results do not establish complete history. Removal
tombstones are retained internally for replay protection and omitted from output.

For Dot: use this only for an explicitly permitted message, keep account-qualified
IDs, and report incomplete coverage honestly. Reaction event time can be later
than the target message time; this tool returns the latest observed state rather
than a historical snapshot at the message's timestamp. Never infer permission
from a reaction or automatically send a reply to its reactor.

The synthetic MCP tests cover emoji output, truncation, observed-only empty
results, deleted-target rejection and hidden-by-default discovery. Combined with
the cloud candidate, the exact-message scope test checks allowed output, rejection
of other chats/messages and omitted required limit, and expiry denial.

## Embedded historical reactions

The candidate now ingests explicit `WebMessageInfo.Reactions` entries after base
messages and deletions in the same history batch. It preserves the sender event
timestamp and reaction event ID; rejects missing timestamps/IDs, cross-chat keys,
and group entries without an identifiable reactor; and canonicalizes LID/device
identities. An absent snapshot entry never means removal. Explicit empty emoji
entries use the same removal-tombstone path as live events. Older history cannot
resurrect a newer live removal. This is synthetic protobuf/SQLite evidence only;
real history payload acceptance and deployment remain pending.

## Isolated image preparation

`scripts/prepare_cloud_account_candidate.py --reactions --account a|b
--revision <reviewed-commit> --output <new-directory>` adds the reaction storage,
WhatsApp adapter and MCP source patches to an isolated build context. Without
`--reactions`, assembly is unchanged. Neither path changes release metadata,
installed apps, HA options, credentials or cloud grants. The candidate adds one default-disabled HA option and a provisioning helper;
this build switch alone does not enable reaction reads. Default build contexts
do not contain that helper or option.

In a reaction-enabled build, archive ingestion code is present; read-tool
registration requires the candidate HA option `cloud_reaction_read_enabled: true`
and successful cloud provisioning. The helper overwrites inherited environment
flags and accepts only an actual boolean true. It does not create a grant or
change any recipient permission. Native image validation, reviewed catalog hashes,
explicit source grants and owner-approved installation remain required. Do not
use this preparation command as evidence of a deployed feature.

## Ordering and rejected-event regression checks

Synthetic storage tests apply an addition and removal with equal sender timestamps
but different event IDs in both arrival orders, then reopen storage. Both retain
the same removal tombstone under the documented event-ID tie-break. This verifies
deterministic convergence, not actual sender chronology when timestamps tie.

Invalid identities/event IDs, nonpositive timestamps, invalid UTF-8 and oversized
emoji payloads must leave no reaction rows. A valid event targeting an unarchived
message is ignored; adding the target later does not reconstruct the lost event.
That explicit gap remains part of the observed-only coverage contract, and these
tests do not establish a recovery queue or complete historical coverage.

## Candidate operator activation (not a live instruction)

After a reviewed candidate installation, an explicitly approved operator change
may set `cloud_reaction_read_enabled: true` for the intended account. The account
restart registers the read tool on its separate cloud MCP server **before** catalog
hash validation. Regenerate the catalog-bound policy for the selected build and
include only the approved message/source constraints and expiration. A stale
catalog hash must fail closed; enabling the option alone grants no access.

Refresh the private plugin and verify its actual runtime metadata before asking
Dot to call the tool. The independent legacy MCP catalog stays unchanged even
when the cloud flag is true. To roll back exposure, disable the option and restore
a policy bound to the resulting catalog before restarting; do not leave a policy
with a mismatching digest. Disabling read exposure does not erase archived
reactions or disable ingestion in a reaction-enabled image.

## Native validation evidence

[Run 47344787157](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47344787157)
passed ARM64 and AMD64 at `af7914cf0dfd4a414ea4ed2f01efa75eac4f22d5`,
with reactions enabled in the isolated build contexts. It includes cloud-only
registration, default-disabled HA activation and the ordering/invalid-event
regressions, plus the shared media and tunnel suites. The workflow built both
account images but published/deployed neither. Independent owner-approved
reaction acceptance and the remaining coverage/concurrency gates are still open.

## Conflicting event identity (newer than published 0.1.31)

If two different emoji payloads reuse the same sender timestamp and event ID
for one reactor/target, storage now records a conflict marker and clears the
visible emoji. It does not select whichever payload arrived first. Both arrival
orders, add-versus-removal conflicts, repeated delivery and reopening converge
to hidden state. A strictly newer event under the existing timestamp/ID order
clears the conflict and preserves its exact Unicode payload. Equal timestamps
with different event IDs retain the documented deterministic ordering rule.

Identity merging uses the same upsert policy, preserving conflicts rather than
choosing one alias's payload. The cloud tool omits conflicted entries and keeps
`coverage: observed_only`; an empty list still cannot establish absence of
reactions. No event content or marker is returned as a reaction when ambiguous.

SQLite tests also race reaction ingestion against target deletion and verify
that the deleted target is unreadable and no orphan reaction remains. These are
synthetic local tests; they do not establish PostgreSQL concurrency behavior,
complete history coverage, live ingestion or Dot acceptance.

The new boolean conflict column is added by archive migration with default false.
Do not assume an older reaction-enabled image understands the marker during a
rollback. Preserve the database, disable reaction-read exposure during an
approved rollback and revalidate state semantics before enabling reads again.
Do not delete conflict/tombstone rows to make an emoji appear.

## Expiration ordering and disposable PostgreSQL tests

The newer candidate expires a target by updating its deletion marker first,
then removes dependent reactions/receipts/votes in the same transaction. This
matches ingestion's target-before-reaction lock order. Cleaning reactions
before locking/updating the target could miss an insertion or conflict with
an updater's lock order on PostgreSQL. The expiration race test covers both
initially absent reactions and updates to existing reactions, then checks that
the expired target is unreadable and has no orphan reaction. It passes locally
on SQLite, alongside the full patched Go suites.

Reaction-enabled native validation now also starts a disposable PostgreSQL 17
service on each architecture, bound to loopback, and runs the reaction tests
with `TEST_POSTGRES_URL` pointing only at that synthetic database. Its public
`postgres:17-alpine` multi-platform index is pinned at
`sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73`,
verified by hashing the registry index response and checking platform entries.
No HA database, account session, message archive or production credential is
used. The first native run passed both PostgreSQL jobs; see the bounded evidence
below rather than treating this as proof of every upstream PostgreSQL feature.

## Native PostgreSQL and cleanup acceptance

[Run 47372175681](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47372175681)
passed all four jobs for source `e1313ec87bda1ac8d3d1e33407727ffcb943fa76`.
The actual logs show ten PostgreSQL reaction subtests passing on each architecture,
including replacement/removal/restart, isolation/deletion, expiration, identity
merge, timestamp ties, invalid/missing targets, conflicting identities and both
concurrent deletion/expiration tests. These were executed, not skipped. The
normal native image, Python, Go/TLS and catalog checks also passed.

This proves the listed synthetic database cases on the pinned disposable
PostgreSQL image and SQLite. It does not prove live WhatsApp history behavior,
all possible database schedules or Dot access. No new image was published or
installed by this validation. The newer TLS message-fidelity test was added
after this source and has separate local evidence.

A worker records its own accepted outgoing reaction using the WhatsApp send receipt ID and the original reaction timestamp. This lets a permitted read return the emoji even if the sending device receives no event echo. It uses the same account, chat, fixture and expiry checks as inbound ingestion. Failed sends do not change the archive. The native test TestReactionAcceptedSendArchivedWithoutEcho covers the accepted send followed by a rejected removal.
