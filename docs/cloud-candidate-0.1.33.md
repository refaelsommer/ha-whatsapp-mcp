# Candidate bundle: accounts 0.1.33 and gateway 0.0.11

Status: published and independently registry-verified; not installed or approved
for live access. HA version fields remain accounts 0.1.30 / gateway 0.0.8.
The previous verified 0.1.32 / 0.0.10 bundle remains available as a separate record.

## Exact runtime source and evidence

Runtime source: `df97487f6b3beddd8416926a8246e0a794a107b8`.
Build profile: reactions included, runtime activation default-off.
Native [run 47382569621](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47382569621)
passed both architecture jobs, including 245 Python tests per architecture,
Go/TLS acceptance and image builds, and both PostgreSQL jobs.

Publication [run 47383492521](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47383492521)
completed successfully using that exact source. Its workflow revision is a later operator-only commit;
the explicit `source_revision` selects the runtime source above. Anonymous
verification passed for all six platform images: manifest/config/layer sizes and
hashes, source/version/reaction labels and both platform entries. All three index
response hashes matched their registry digest headers. No image payloads or
credentials were persisted. The reviewed artifact catalog now includes this bundle.

## Changes since 0.1.32 / 0.0.10

- Trusted v2 admission can explicitly configure `job_seconds` from 1 to 86400.
  A job still expires at the earlier of policy expiry or its first acceptance
  plus that duration. Retries never renew it. Existing configurations retain
  their existing configured values; no policy is automatically lengthened.
- Python and Go enforce the same bounds. Exact-file v1 grants remain limited
  to one hour. Longer staging does not change the one-hour provider-send bound.
- The separate archive verification configuration accepts the extended original
  grant while keeping its own read window capped at one hour.
- Job expiration, cancellation, success and process-exit cleanup remain intact.
  Restart loses staged payloads and preserves interrupted/uncertain outcomes;
  it does not recreate bytes or dispatch a second send.

The changes do not prove 2 GB cloud delivery. See the
[timing budget and remaining acceptance](media-transfer-budget.md). Download
size limits are unchanged. The newer operator rollout journal is not part of
these runtime images and has no connected HA execution adapter.

## Rollout and rollback boundary

No deployment is authorized by this publication. Preserve the existing tunnel
identities, account data, options and recipient permissions. New live scopes,
restarts and installation require a separately approved maintenance stage.

Before reverting to code with the one-hour v2 ceiling, drain/cancel active
staging jobs, retain uncertain-send evidence and restore an explicitly reviewed
compatible policy. Old parsers reject an extended policy; do not silently shorten
it or erase the ledger to force startup. The earlier candidate's schema and
reaction rollback boundaries also apply. Supervisor does not support pinning
an arbitrary old image by adding a version to an install/update URL.

Pending: approved HA deployment/acceptance, physical storage/resource checks and
independent Dot large-file tests. Publication and registry integrity do not prove
installed health, delivery, cleanup or cloud performance.

## Verified immutable digests

| Component | Index | ARM64 | AMD64 |
| --- | --- | --- | --- |
| Person A | `sha256:c1f3941813b06346d83b61cc9ff7db393a62670cf6398f940b0be1f75a12629d` | `sha256:232241979a9ccd089711426b7b6f5c2ad72d28a5cc71dc043c3253a013351e1e` | `sha256:01c9815c569245c404c84fbf2b8371a1f352c969831498a54a14f06bc680522a` |
| Person B | `sha256:42934978e062a37c02ddc51b5de86982f7943a1564d5c7f58f5c9751f9928714` | `sha256:aba482e7cf6ed7a40905dd906cce421f19d59ee794b41da4d5ce8383031b552d` | `sha256:5d1454ed1fc93ee5962c9903869f0507882f779284d5e9b311ae271a7a606554` |
| Gateway | `sha256:5af015fa05bb7dcdb354d63aef956c22ae47d62c2d29992200cf3933ae061ed1` | `sha256:9cfd734a082be72fe37845eb729df05b18ec43496b78a5a723e2ac79254ea604` | `sha256:4b60cd4fe1001c880d1a4fbc8a8ec0c5e80eb774fba4d935baafde6b8af96959` |


## Verified image configuration digests

A fresh anonymous verification rechecked all six platform manifests, configurations
and layers against their content hashes and provenance. The verifier now records
`config_digests` alongside platform manifest digests in its public-only report.
The reviewed catalog includes these values for this bundle. They are expected
image-configuration identities, not observations of any installed container.
A future authenticated inspector must independently obtain the running image
identity and bind it to the correct component/platform; labels alone are not proof.

| Component | Platform | Configuration digest |
| --- | --- | --- |
| Person A | arm64 | `sha256:920e8ad90d3f303d456bc4e01c4f2b3302b7e411b53829ee83e1c8f0c974f0e7` |
| Person A | amd64 | `sha256:b643f76199fb8623422dbd6fcea2954aa191e5a3092124b672c2b95f79e3840c` |
| Person B | arm64 | `sha256:20acf68731c9c620e94769a4dc758883422ba6249d26df8d5bd2e47669dd89ac` |
| Person B | amd64 | `sha256:8b4df955e0a90c58d867e84baafb4a2adb5e9d5ea33b558fdf3e8988b50d7cdb` |
| Gateway | arm64 | `sha256:d107614113ecabf0151175322f2ba3f378ddd42fb34180f46215d13597b80f6f` |
| Gateway | amd64 | `sha256:bc9def55639886230b4553e0095a36a5f4ec5dd0a880ddff76ac92bf1ebb8169` |
