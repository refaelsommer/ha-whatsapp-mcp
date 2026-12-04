# Candidate bundle: accounts 0.1.31 and gateway 0.0.9

Status: published and registry-verified; not installed or approved for live scope.
HA repository version fields remain 0.1.30 / 0.0.8, so this publication does not
request an HA update. Do not install based solely on this document.

## Source and evidence

- Runtime source: `f529ec42e9b63bea5955d74dec4b0b4a182dc971`.
- Feature profile: reactions included in the build; runtime activation remains
  default-off and requires its own approved catalog and tool grants.
- Native validation: [47362184807](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47362184807),
  completed successfully on ARM64 and AMD64.
- Candidate publication: [47363100868](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47363100868),
  completed successfully. Its workflow revision is separate from the exact source
  input above; image provenance must identify the runtime source.
- Desired artifacts: Person A 0.1.31, Person B 0.1.31, gateway 0.0.9. All three
  version tags were absent before dispatch, with baseline registry access verified.

Both architectures passed 193 Python tests, patched Go and TLS integration,
catalog comparison, image builds, bounded filesystem contention and forced-death
space restoration. Reserved 2,000,000,000-byte payload measurements:

| Architecture | Admission | Upload | Total | Peak RSS | Reserved bytes |
| --- | --- | --- | --- | --- | --- |
| ARM64 | 0.000975 s | 3.487 s | 7.812 s | 17,907,712 | 2,000,007,168 |
| AMD64 | 0.001471 s | 3.783 s | 8.935 s | 18,927,616 | 2,000,007,168 |

Both verified the full hash and released all payload descriptors with no named
payload files. These measure local synthetic storage, not Dot, tunnels,
WhatsApp transfer speed or actual Pi storage. Small live A/B media acceptance
belongs to the older installed release and does not validate this candidate.

## Compatibility and rollback boundaries

| Component/configuration | Candidate behavior | Rollback requirement |
| --- | --- | --- |
| Existing legacy endpoints | Keep existing credentials, recipient lists and account identity. | Preserve the previous working options and data separately for each account. |
| Cloud upload config v1 | Exact-file schema remains supported. | Only restore an explicitly approved, still-valid scope; expired pilots stay disabled. |
| Cloud upload config v2 | Explicit policy selects multi-file declaration schema, reserved storage and durable intent guards. | Older 0.1.30 does not support v2; disable new job activation before restoring it. |
| Cloud catalog/policy | Catalog digest and build revision must match the chosen feature profile. | Restore the matching old policy only if still valid and approved; never reuse a new catalog digest with old code. |
| Upload ledger | Existing transfer columns retained; companion tables add policy/intent bindings. | Preserve all records, especially dispatching/unknown outcomes. Do not delete tables or retry keys. |
| Download ledger | Candidate retains restart/release metadata. | Keep it; do not revive an old download approval to work around rollback. |
| Gateway/tunnels | Keep the same two identities, protected keys and verified account routes. | Restore the known gateway artifact/options; never recreate tunnels as rollback. |

Mixed-version deployments have not received independent Dot acceptance. Treat a
partial rollout as maintenance, not proof that the whole bundle is ready. The
server must deny mismatched policy/catalog configuration while the existing
legacy integration remains intact. The media ledger does not make ordinary
upstream/legacy writes idempotent.

## Required checks before any owner installation request

- [x] Publication succeeds for all six architecture/component images and three indexes.
- [x] Verify anonymous pulls, full streamed layer hashes, source/version labels,
  reaction profile and exact index/platform digests; record the results here.
- [x] Revalidate the 0.1.30 / 0.0.8 rollback manifest identities from the
  [installed-release artifact record](cloud-media-artifacts.md#published-candidate-manifests).
- [ ] Complete remaining independent reconciliation, setup and acceptance tooling
  listed in the [work queue](independent-work-queue.md).
- [ ] Prepare exact bounded owner-readable scopes and Dot instructions for the
  requested next stage, including the freshly derived catalog and policy digest.

Only after explicit deployment approval: create and verify protected backups,
drain account workers, install the approved bundle during its maintenance window,
verify pairing/session continuity and unchanged recipient settings, and refresh
private plugin metadata. No new live access follows from an image build. Keep
Mac integrations intact until independent approved cloud acceptance passes.

Rollback must preserve outcome evidence and must not resend queued/uncertain
jobs or reactivate expired grants. Physical HA cleanup, Pi restart/network fault
behavior, large cloud transfers and independent Dot invocation/reply acceptance
remain external gates. No owner action is being requested by this draft.

## Rollback registry recheck

Fresh anonymous registry reads matched all three recorded 0.1.30 / 0.0.8 index
digests and all six platform manifest/configuration hashes. Every configuration
still identifies source `b2d9f0370b7edecd0642759c582eba74d34c911d`, the expected
version and the corresponding Linux architecture. This recheck did not download
or rehash layer contents, inspect installed image bytes, capture new HA backups,
or establish that any old authorization remains valid. Keep those distinctions
when preparing the eventual maintenance approval.

## Verified candidate digests

Independent anonymous registry checks streamed and hashed all image layers,
verified manifest/configuration hashes, and checked exact source/version labels,
both Linux architectures and `whatsapp-reactions=true`. Both verification
commands completed successfully. No image payloads or credentials were saved.

| Component | Index | ARM64 | AMD64 |
| --- | --- | --- | --- |
| Person A 0.1.31 | `sha256:5664d98accdf3381b9bb22a7b72d288e9d075991c72e338af248b65cfdbd78cb` | `sha256:04f72de00d287ce15f40c767e35337f8fcd885bd0dc68267992e6b1b77d95bba` | `sha256:070b9e1179c9c611239b5114988046f9cf6028568c222ebc2e5ba5ad936e7a04` |
| Person B 0.1.31 | `sha256:8a8dea7fef2c8c719f05b621517dd20877721e3f54bec3db9653a4c337504774` | `sha256:12160997fdee3a4fcff79e77eb5080be58718c0453c6efa0f2b1ae5dad8561c4` | `sha256:30e00dcf89c9f9f3fd5efb22ba9aeba47d210e53eb7b4ac35c4f7f5f7f2216bb` |
| Gateway 0.0.9 | `sha256:774d0d03b2cbaaa3ff046191d09d3cb2958c033015187a23bab4b9d2c9b08fcf` | `sha256:d9e15f178ece91fdaf0c352656b95246847cb997cc9b738b47d1a61886aae4e9` | `sha256:71d8fb666cf033b2cde5fe2277ea8fa74852bf7c034d88a62b507cc216a8b408` |
