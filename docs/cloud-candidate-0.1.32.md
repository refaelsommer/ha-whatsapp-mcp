# Candidate bundle: accounts 0.1.32 and gateway 0.0.10

Status: publication running. Not yet registry-verified, installed or approved
for live access. HA version fields remain accounts 0.1.30 / gateway 0.0.8.
The existing published candidate 0.1.31 / 0.0.9 remains separately documented.
Do not infer a new live grant from either candidate.

## Exact source and required evidence

Intended runtime source: `1ac89620d92a0a199fab9fc21ee2d6dd4f80b839`.
Build profile: reactions included, with runtime activation still default-off.
Native run [47374825551](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47374825551)
passed all four architecture/PostgreSQL jobs for that exact source and profile.
Publication run [47375461452](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47375461452)
is in progress; its result and registry verification are pending. Subsequent poll case-spelling tests change test coverage only and
are not part of this source snapshot.

The earlier retirement source `79d1bce` passed all four native jobs in run
47374174942, including 221 Python tests on each architecture. That evidence does
not validate the newer argument-parser correction. Actual Dot acceptance and
physical HA resource/cleanup checks remain separate gates.

## Changes since candidate 0.1.31

- V2 media dispatch reserves a message ID before sending and verifies the same
  identity through provider preflight, send and receipt. Unknown outcomes cannot
  silently become a fresh send with a replacement request key.
- A separately authorized, default-off archive recovery worker can reconcile an
  original uncertain media job against exact account/message/file evidence.
  Reconciliation records an archived outgoing attempt, not recipient delivery.
- Completed ledger records can retire from admission counting 30 days after
  their grant expired. Retry identities, receipts, dispatch bindings and audit
  records remain intact. Unknown outcomes never retire. Separate admission and
  retained-record limits fail closed; metadata is not automatically deleted.
- Conflicting identical reaction event identities are hidden until a newer event
  resolves them. Target-first expiration cleanup addresses concurrent reaction
  insertion/deletion; SQLite and PostgreSQL tests cover those races.
- The cloud scope rejects duplicate JSON keys and alternate case spellings of
  constrained arguments before alias rewriting or backend dispatch.
- TLS fixture tests preserve complex Unicode, edited captions, reply identity
  and separately scoped quote context. They do not prove live ingestion or Dot
  display behavior.

## Compatibility and rollback

Preserve each account's existing archive, credentials, recipients, aliases and
tunnel identity. Never copy one account's options into another. Keep the legacy
routes intact. No capability flag or catalog change grants permission by itself.

V1 exact-file media remains supported. V2 dispatch now requires the matching
provider/client handshake; an old v2 provider lacking the reserved-ID contract
must fail before a send. Do not mix coordinator/provider files from different
builds. A historical uncertain job without an originally stored ID cannot be
retroactively assigned one for recovery.

Disable new recovery activation before rolling back to a build that does not
support it. Keep all ledger companion tables and audit rows. Older ledger code
ignores retirement markers and counts the original rows, so it may refuse new
admissions at its older capacity; deleting metadata is not a remedy. Older
reaction code does not understand conflict markers: disable reaction exposure
and revalidate any downgrade rather than assuming identical read semantics.

Cloud policies remain bound to the exact source revision and catalog. Preserve
expired grants as disabled; never restore them as a rollback shortcut. Stop and
reconcile in-flight jobs within an approved maintenance window before changing
images. API release and synthetic cleanup do not replace physical HA inspection.

## Publication and rollout checklist

- [x] Exact-source native validation passed on ARM64 and AMD64.
- [x] All candidate tags verified absent with baseline registry access working
      (both account 0.1.32 tags, gateway 0.0.10, and all architecture suffixes).
- [ ] Candidate publication completed without changing HA version fields.
- [ ] Independently hash all platform manifests, configurations and layers;
      verify source/version/profile labels and both architectures.
- [ ] Record immutable digests in this document and the reviewed bundle catalog.
- [ ] Obtain explicit owner approval for concrete deployment and live scopes.
- [ ] Complete the remaining independent Dot and HA acceptance gates.

These images are not a claim of production readiness, full upstream capability
acceptance or 2 GB cloud transfers. The complete goal and remaining engineering
are tracked in the implementation plan and independent work queue.
