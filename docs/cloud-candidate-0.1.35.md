# Candidate preparation: accounts 0.1.35 and gateway 0.0.13

Status: **publication in progress; not yet registry-verified, installed or approved
for live access**. Publication run: `47504888612`. Keep HA advertised versions at accounts 0.1.30 / gateway 0.0.8. The
latest published candidate remains [0.1.34 / 0.0.12](cloud-candidate-0.1.34.md).
Do not add this preparation to the verified artifact catalog before publication
and independent registry verification.

## Frozen source and evidence

Proposed source: `ae88c775fe303eead80c7fdbef7de5596d17f2ba`.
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
