# Incoming reaction support — unshipped candidate

Shared Person A/B archive extension; not included in any published image or live
cloud scope. `store.patch` adds the table and deletion/expiration cleanup to the
pinned, account-patched upstream. The Go files add latest-observed reaction state
and tests. Run with `tests/integration/run_cloud_read.py --reactions`.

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

Remaining before release:

- WhatsApp live/history reaction event extraction, identity canonicalization,
  timestamp provenance and an explicit bounded missing-target/gap strategy.
- Canonical JID migration/merging for both chat and reactor identities.
- MCP output with source/message authorization, coverage metadata and documented
  event-time semantics; do not silently expose reactions outside approved scope.
- Same-timestamp/conflicting-event, concurrent cleanup, invalid-input, migration
  and missing-target tests. Postgres tests are skipped without a test database;
  its concurrent expiration behavior needs particular review before support.
- Native A/B image acceptance and independent owner-approved cloud tests.

Initial targeted SQLite tests passed for replay/replacement/removal across store
reopening, Unicode, chat isolation, deleted-target rejection and expiration row
cleanup. This evidence does not establish live reaction ingestion or Dot access.
The full five-package patched upstream suites also pass with this candidate
applied (MCP server, aliases, archive, WhatsApp adapter and command startup).
