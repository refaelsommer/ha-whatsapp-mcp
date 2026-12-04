# Media candidate artifacts and rollback evidence

## Candidate build

Source: `b2d9f0370b7edecd0642759c582eba74d34c911d`.
Native validation: [47337364666](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47337364666), PASS on ARM64/AMD64.
Artifact workflow: [47338125192](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47338125192), currently running.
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

- [ ] Candidate workflow success and full registry/layer verification.
- [ ] Exact candidate platform digests and catalog hashes for upload/download phases.
- [ ] Private option snapshots and effective recipient-policy preflight.
- [ ] Review deployment/restart and rollback commands against current HA state.
- [ ] Present the exact [media pilot](cloud-media-acceptance-proposal.md) for approval.
