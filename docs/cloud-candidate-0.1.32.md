# Candidate bundle: accounts 0.1.32 and gateway 0.0.10

Status: published and independently registry-verified. Not installed or approved
for live access. HA version fields remain accounts 0.1.30 / gateway 0.0.8.
The existing published candidate 0.1.31 / 0.0.9 remains separately documented.
Do not infer a new live grant from either candidate.

## Exact source and required evidence

Intended runtime source: `1ac89620d92a0a199fab9fc21ee2d6dd4f80b839`.
Build profile: reactions included, with runtime activation still default-off.
Native run [47374825551](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47374825551)
passed all four architecture/PostgreSQL jobs for that exact source and profile.
Publication run [47375461452](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47375461452)
completed successfully. Anonymous verification independently checked both
platforms for all three components: manifest/configuration/layer SHA-256 and
length, source/version/profile labels, and index response digest equality.
No credentials or image payload files were persisted. Subsequent poll case-spelling tests change test coverage only and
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
- [x] Candidate publication completed without changing HA version fields.
- [x] Independently hash all platform manifests, configurations and layers;
      verify source/version/profile labels and both architectures.
- [x] Record immutable digests in this document and the reviewed bundle catalog.
- [ ] Obtain explicit owner approval for concrete deployment and live scopes.
- [ ] Complete the remaining independent Dot and HA acceptance gates.

These images are not a claim of production readiness, full upstream capability
acceptance or 2 GB cloud transfers. The complete goal and remaining engineering
are tracked in the implementation plan and independent work queue.

## Verified immutable artifacts

| Component | Index | ARM64 platform | AMD64 platform |
| --- | --- | --- | --- |
| Person A | `sha256:568c5aa8148022014be801ca0a96c6fa3b1e178e7d47987f0cd6e9134675b46a` | `sha256:52a67d1d1e4676a47e85c6361e740e01df1a8133b06abae5e6aafc15bac4591f` | `sha256:339001e2ce82ae10e8897a7b40cd79ef402588803df0b5abb0d07ceae8b84d20` |
| Person B | `sha256:a00eeb10e118f806beb45d426e38ab75f6b37edb1a0d7fd7d0693752f9337c3e` | `sha256:3149a8c6923b45d47516491e7335449a137cdaf5411b9ac0d44baa11adcad4b0` | `sha256:ddcfad62fdae9ec6d565307a97da76de5efe0bd0fea4ee9ebff36a3df08c6df4` |
| Gateway | `sha256:4f1f1aebfe1e50a7b89e178529e4a151ac27807c0e160eef0ab4e4cfe1bfdbb9` | `sha256:aa2efe1db36ca02341d5eee0b30475d048dcd6d372c807167b0c0f480d331cfb` | `sha256:15941ad252e457414a5a9dd6e57630db2b55ade79f922952d423618fa368c511` |

These are published candidate identities, not evidence of installed HA images.


## Verified image configuration identities — December 4

Fresh anonymous registry verification passed for all six platform images, including
manifest/configuration/layer sizes and hashes and the recorded source/version
labels. The report's configuration digests below are now in the reviewed catalog.
These records enable comparison with authenticated image-inspection evidence;
they are not observations of the current HA deployment or permission to downgrade.

| Component | Platform | Configuration digest |
| --- | --- | --- |
| Person A | arm64 | `sha256:f4db29cc508086892b037810694a25d3a26c87c5f5feb7e2dc73c4fd035a41c7` |
| Person A | amd64 | `sha256:18b8ed2b49b8a490ed5fa3abb3474e99c6bbc70a9fef3c4555c1a4cb12770999` |
| Person B | arm64 | `sha256:c98f4ef0ef4e725e35d31db36e82027a0831bf60104c6c8aff0cb4459f54e16f` |
| Person B | amd64 | `sha256:67bafaae4c1a05aba48ded4010d6ab482ae7650576c81ef1724ca421246ad558` |
| Gateway | arm64 | `sha256:1a8e6c5ee1ba35e34c995977476520665ecf081f96864920ae9f9b4650efd27b` |
| Gateway | amd64 | `sha256:4efcde1913cfb4c201db6c858013b5bff17444a620a1534713855e30b7145c00` |
