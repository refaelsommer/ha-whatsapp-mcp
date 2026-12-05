# Candidate bundle: accounts 0.1.35 and gateway 0.0.13

Status: **published and independently registry-verified; not installed or approved
for live access**. Publication run `47504888612` passed all six platform builds
and three manifest jobs. HA advertised versions remain accounts 0.1.30 / gateway
0.0.8. The previous candidate is [0.1.34 / 0.0.12](cloud-candidate-0.1.34.md).
All index, platform and config digests are recorded in the reviewed artifact
catalog under `accounts-0.1.35_gateway-0.0.13`.

## Frozen source and evidence

Published source: `ae88c775fe303eead80c7fdbef7de5596d17f2ba`.
Profile: reactions enabled; managed runtime/recovery activation stays opt-in.

- Local full suite: 1,071 tests, 995 passed and 76 platform skips, recorded in
  `/tmp/wa-signal-shutdown-suite.log`. An earlier full run had an intermittent
  controller-stop failure; its isolated rerun passed. The source now avoids a
  separately reproduced Event/signal-handler lock hazard. A passing rerun does
  not identify the exact cause of the earlier uncaptured failure.
- HA native run: `47504099901`, passed both ARM64 and AMD64 for this exact source.
- Full candidate native run: `47504295627`, reactions and `large_payload=true`,
  passed all four jobs: both architectures and both reaction PostgreSQL jobs for
  the exact source. Full logs: `/tmp/wa-candidate-035-native.log`.
  The 2,000,000,000-byte fixture is local synthetic
  storage coverage, not a cloud/WhatsApp maximum-size acceptance test.
- Anonymous registry HEAD checks on December 5 found all nine proposed version
  and platform tags absent, including a fresh check immediately before dispatch.
  Never overwrite a tag; reconcile partial publication using its existing run.

Independent anonymous registry verification passed for Person A, Person B and
gateway on both architectures: index digest headers, manifest/config/layer hashes
and sizes, source/version and reaction-profile labels. Reports:
`/tmp/wa-candidate-035-accounts-verified.json` and
`/tmp/wa-candidate-013-gateway-verified.json`; logs use the matching `-verify.log`
paths. Only public digests were saved; no credentials or image payload files
were persisted. This establishes artifact integrity/provenance, not live health.

Catalog integration validation ran 608 tests: 533 passed, 74 platform skips and
one documentation-evidence failure. After adding the missing digest list below,
all five artifact-catalog tests passed; both operator packaging tests also passed.
The failure required no runtime changes.

## Runtime scope

The account/gateway build contexts include the newer private observation,
maintenance and recovery service/lifecycle changes accumulated since 0.1.34.
They retain separate account identities and use explicit private provisioning;
publishing an image does not create credentials, change recipient/read policies,
activate a managed runtime or expose more cloud tools.

Recent runtime fixes validate private media-ledger primary and SQLite sidecar
files before opening them, preserve uncertain-send records on restoration, and
avoid condition locks in maintenance signal handlers. Unsafe preexisting file
ownership/modes require review rather than automatic chmod or deletion.

The custom HA operator, its saved-plan loader and installer UI remain separately
packaged source artifacts. Standard gateway publication does not enable the
optional setup panel or install the custom integration. The candidate images do
not add Supervisor, Docker or Core API access. Trusted provider reconstruction,
complete recovery certification and the final setup flow remain unfinished.

## Publication and activation gates

1. Verify successful exact-source native results, including matching reactions.
2. Recheck all nine destination tags are absent.
3. Dispatch `build-cloud-candidates.yml` with the frozen SHA above,
   `account_version=0.1.35`, `gateway_version=0.0.13`, `reactions=true`.
4. Independently run `verify_release_images.py` for both account images and the
   gateway, verifying index/platform/config/layer digests and provenance labels.
   Persist only public verified digest reports, not payloads or credentials.
5. Record actual digests in the reviewed catalog and update this note only after
   every image passes. Leave stable HA version manifests unchanged.

Installation, restarts, data migration and live scopes still require the staged
owner approval. Preserve existing integrations, tunnels and permissions. Retain
the rollback restrictions in the prior bundle note: never discard unknown jobs,
blindly downgrade managed state, or reactivate an expired grant. Physical Pi
cleanup, complete Dot parity, real cloud throughput and Mac-off invocation/reply
remain independent live acceptance requirements.

## Verified immutable digests

### person-a

- Index: `sha256:6ff0de2200cc5bfdb07743e54425654e4b675d756c96ab737a1f326082d6ef19`
- arm64 manifest: `sha256:999a00fd239ede601f0e96f48ec5c829910ad42fbb241236a1d172be7bcd4543`
- arm64 config: `sha256:11fc387ab78d5bae7c5d7722f7ef81a1034bb8eada84f9c00e94f2e76cac6ebf`
- amd64 manifest: `sha256:5661f65eeae302ce6fe04ed9967af77926a066a27f3981f28430e341e4d2d816`
- amd64 config: `sha256:32e84fad5cc8efb670b91163c65a430ff6d00bb9f2a80088cb12e014bd97e1cb`
### person-b

- Index: `sha256:1776c1ddb612e7b6404963cbcb2881716cfc151f07a0e7e63e03a0899741311d`
- arm64 manifest: `sha256:d5c6f29a6aec21dae809a8b06c63c19563750db0d5b5338de8023d97d95936a9`
- arm64 config: `sha256:093fe0d28ac554d1fabaab3e5cb8bf215ddd3b9779ac21d4017e234daa58173b`
- amd64 manifest: `sha256:534777d467b60cad3b62aa712fa3be83ad81d9d3f556221929fa47c40291f86e`
- amd64 config: `sha256:0f44ffc9dea3d6f44af5118c60a36564d53f26c8b011226f535590e7b47d415a`
### gateway

- Index: `sha256:a0cd6f72a00ffd5e7589d8fd74e01d9d3c48e1426522c4322ba3d9aab6903fba`
- arm64 manifest: `sha256:aab5c4558afb52c22c2efb4d438e8dea4ec5eb220769179646c45a80513b1738`
- arm64 config: `sha256:2dcf72a83fcaffa36350260003ccb93da8e43cd5930c581732c77e2fd228df51`
- amd64 manifest: `sha256:991d9c2b659599b29c8e3b5b66fd1cd87a61e738d65f740292f74bd6ab83e501`
- amd64 config: `sha256:c6f1ce9233cc1c667fad2ffeeafd1b1fbec8223f69644f375ed8b0a506ccba71`
