# Media candidate artifacts and rollback evidence

## Candidate build

Source: `b2d9f0370b7edecd0642759c582eba74d34c911d`.
Native validation: [47337364666](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47337364666), PASS on ARM64/AMD64.
Artifact workflow: [47338125192](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47338125192), completed successfully.
Targets: Person A/B 0.1.30, gateway 0.0.8. Do not use until the workflow completes
and registry provenance, all layer hashes, catalog binding and platform digests
have been independently checked. No release metadata or HA installation changed.

## Rollback release manifests

Anonymous registry reads verified index manifests and each platform's manifest
and configuration hashes. All six platform configurations identify source
`f9b4b267017ec545ae8ff40152c26eab9ea8d53e`. These are registry artifacts for the
currently reported release versions, not a new runtime measurement of installed
image bytes. Existing HA option snapshots contain private credentials and must
remain outside this public document/source control.

| Component | Release | Index digest | ARM64 digest |
| --- | --- | --- | --- |
| Person A | 0.1.29 | `sha256:1cd65f728a9a7303f8b926172810b606856a32f90dddbeb033472e4f9e82fefd` | `sha256:3a0ebb27a7159e2c4e615980c0e54e69bf97aa4d30562b5a39f62080de97664a` |
| Person B | 0.1.29 | `sha256:82ef42fcc5b1e7fd37bf28f448b07ba3da5e17af41507480801982ab185371cb` | `sha256:d4ef5befa3236508abf939ceaf909615f9a43f6842cc01dc0c4a8bc908e039e6` |
| Gateway | 0.0.7 | `sha256:4c0f320365ef50555513f5c9dfe1d2fbcc555e54c8545fa998433a3d47f412b3` | `sha256:b93f537435d7a49dac856dfe0a24adc9fb752dc65eb6b0fb32934979b1bbff07` |

AMD64 rollback digests:

- Person A: `sha256:ea163261d4eadfbbe5f35d6f2adef5e3bdfcac4d226897c3ed2cc6fc76077dbc`
- Person B: `sha256:3c459fbe2d9459b117a54d14dc5216bb865813e2714ad36a3206ddedb4276bd8`
- Gateway: `sha256:2be8cac1d4f0f24904e8e266ccc89fac8aa702dde0b299ab725386193587d5ba`

Rollback must disable new media/download grants, preserve account data and
recipient lists, and restore only still-valid approved cloud policies. Expired
read or write windows must not become active again. Preserve minimal transfer
ledger evidence to prevent duplicate sends; do not retain payload copies.

## Before owner approval

- [x] Candidate workflow success and full registry/layer verification.
- [x] Exact candidate platform digests and catalog hashes for upload/download phases.
- [x] Current options captured in session; configured recipient/flags reviewed.
- [ ] Create durable protected HA backup before installation; verify runtime provider preflight before any send.
- [x] Review deployment order against current HA state; see proposal activation sequence.
- [ ] Present the exact [media pilot](cloud-media-acceptance-proposal.md) for approval.

## Published candidate manifests

All platform configuration labels identify source b2d9f03. Full streamed layer
verification is tracked separately below; a manifest hash alone is insufficient.

| Component | Version | Index digest | ARM64 digest | AMD64 digest |
| --- | --- | --- | --- | --- |
| Person A | 0.1.30 | `sha256:3da4ea1675cee92fcb77efff70a3cd188b5d11990dbb27d2135265ef10bb702e` | `sha256:60edc87b262b953c8c342410aef45d93ec32702123217a96e1d7e1ec0bdea9ea` | `sha256:6b51486a3f064fad6aaabcded2fa52d472fa802cb4de256a023be07d3877805d` |
| Person B | 0.1.30 | `sha256:47c875f03e3fda0d5829a2df2d488ef984d384fcf9d8fbd8b67e2874fa4edaea` | `sha256:fdd9f5369ae6d749062986709b3e9d01b519745088095c73d7d35676ddc89943` | `sha256:1d103b4c4429dfb92c628540c703f2b7c8a795d8642c1133bc8d5bb9bb3c3c43` |
| Gateway | 0.0.8 | `sha256:184b2357d483d41b2c0bf721aea62d2db86f20565e946b200bd95697b06ca999` | `sha256:d25125594145e503da6c6bb963df71dcfcf23b747cb4527df7a71132e5a9bd4f` | `sha256:254eee749451581b147368a5aa7c928ee31fe97968d5ca4344c61d339a21a5f2` |

## Candidate catalog binding

A local SDK catalog-profile test against unchanged b2d9f03 runtime sources
verified the same catalog hashes for both accounts, with identity and preflight
flags enabled and the normal write-capable options. These are the complete
backend catalogs; the grant middleware exposes only explicitly permitted tools.
No tools become authorized by inclusion in this catalog.

| Profile | Full tool count | SHA-256 |
| --- | --- | --- |
| baseline | 34 | `dd913f9301a8421b8424ae4f2863d24d1940333eab199613ecdda0737bb715c7` |
| both | 43 | `d07a39a0d75f7b0c5d504ada7a8f5d1e8027ccac42511a1f21bcafde77388569` |
| download | 38 | `1556f3dfdc82b2ad1eccc3e5cd281d1634f9a68f367fbf0b4c9ea278f41c35d9` |
| upload | 39 | `d1acb1d35d90598f59f249a04ce87809c79693aff022c8c2ec96b97edc50ec3a` |

The profile test is a later test-only addition, not a runtime-source change.

## Full registry verification — PASS

`verify_release_images.py` passed for both account images at 0.1.30 and gateway
0.0.8 on ARM64 and AMD64. Anonymous downloads verified manifest/config hashes,
expected source/version/architecture labels, and every streamed image layer's
SHA-256 and byte count. No credentials or image payload files were persisted.
This verifies registry artifacts; no HA installation or live media test occurred.

## Approved deployment

Owner approval received. Protected HA backup `5be6a617` completed before update.
Supervisor installed accounts 0.1.30 and gateway 0.0.8 successfully. Both legacy
connection health checks passed; previous options are preserved. The six-tool
upload catalogs and cloud health pass directly. Window: 2026-12-04T13:02:47Z
to 14:02:47Z. Independent Dot acceptance is pending; see the media handoff.


## Verified image configuration identities — December 4

Fresh anonymous registry verification passed for all six platform images, including
manifest/configuration/layer sizes and hashes and the recorded source/version
labels. The report's configuration digests below are now in the reviewed catalog.
These records enable comparison with authenticated image-inspection evidence;
they are not observations of the current HA deployment or permission to downgrade.

| Component | Platform | Configuration digest |
| --- | --- | --- |
| Person A | arm64 | `sha256:fb8608e1cba26101dbfc36b5cc502f96144133317abb47b987438d90a4257020` |
| Person A | amd64 | `sha256:044defa58ce2d231e8960d3b71d0553d02e143f32a2773968e91d44160467084` |
| Person B | arm64 | `sha256:565a632ff5f14b0968246770d1771314ec82aa0f2c46b6bceb38f888d35e6d6c` |
| Person B | amd64 | `sha256:f4fed5c4b92cb9e6e46f35610fe278bae842da659137793e5aa1db522731f995` |
| Gateway | arm64 | `sha256:6aba15b7a856edba09dedea7b50c76e2d242c78043eb2e816636d98e38e5b6ec` |
| Gateway | amd64 | `sha256:ef9863c7ff8c73ae9623e87b4186781f3b6169c3624b051535fff21bf63d24ad` |
