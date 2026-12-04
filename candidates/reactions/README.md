# Incoming reaction support — unshipped candidate

Shared Person A/B archive extension; not included in any published image or live
cloud scope. `store.patch` adds the table and deletion/expiration cleanup to the
pinned, account-patched upstream. The Go files add latest-observed reaction state
and tests. `events.patch` and `wa/` wire live reaction messages and explicit
reaction-message entries from history sync into that archive. Run with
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

- Embedded historical reaction snapshots (distinct from reaction-message events)
  and an explicit bounded missing-target/gap strategy. History-batch reaction
  entries are applied after base messages and deletions; missing targets outside
  that batch are still ignored and must be represented as coverage limitations.
- Define handling for events without sender timestamps; current extraction rejects
  these rather than substituting receipt time and corrupting ordering.
- MCP output with source/message authorization, coverage metadata and documented
  event-time semantics; do not silently expose reactions outside approved scope.
- Same-timestamp/conflicting-event, concurrent cleanup, invalid-input
  and missing-target tests. Postgres tests are skipped without a test database;
  its concurrent expiration behavior needs particular review before support.
- Native A/B image acceptance and independent owner-approved cloud tests.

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
