# Cloud candidate artifacts — publication and verification

Publishing a candidate image is preparation, not permission to install it, expose
tools, change recipients or switch tunnels. HA version/image manifests remain
unchanged until a concrete owner-approved deployment is ready.

`build-cloud-candidates.yml` accepts an exact project source revision and separate
account/gateway versions. It first requires a completed successful native
`test-cloud-pilot.yml` run for that same revision. Builds check out that exact SHA,
assemble the isolated contexts, and publish all three components for native
ARM64 and AMD64 with source/version/provenance labels. Existing version tags and
manifests are refused rather than overwritten. The workflow does not change HA
metadata or call Home Assistant.

The account binaries embed the reviewed project SHA in the cloud approval
boundary. The gateway retains the existing pilot component and adds route
selection; its old pilot MCP serverInfo version may remain 0.0.6 independently
of the candidate image/package version. Direct connections discover the actual
account MCP server's version and tools.

After publication, anonymously verify registry manifests, platform sets, labels
and every unique layer's size/hash without retaining image payload files:

```sh
python3 scripts/verify_release_images.py ACCOUNT_VERSION --revision SOURCE_SHA --reactions true --report-json /private/path/account-digests.json
python3 scripts/verify_release_images.py GATEWAY_VERSION --revision SOURCE_SHA --reactions true --components gateway --report-json /private/path/gateway-digests.json
```

Use the reaction profile actually validated for that source. The optional JSON
reports contain public version/source/index/platform digests only and are written
after all requested components pass. Always check the command exit status; an
older report at a reused path is not evidence of a later failed invocation.
The verifier hashes the index response and requires its `Docker-Content-Digest`
header to match. Reused layers must retain the same declared byte count and
remain anonymously accessible in each repository. Reports do not prove installed
HA provenance or authorize rollout; add reviewed catalog entries only after all
three component checks pass.

An unavailable/private package is a failed HA pull gate, not permission to bypass
verification or put registry credentials into a Dot prompt. Fix package
availability through the authorized repository/package controls before announcing
the HA update. Preserve the tested prior image references for rollback.

## Verified candidate publication — 2026-12-04

Publication run [47321298964](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47321298964)
completed successfully after exact-source native acceptance run 47320709493.
Runtime source revision: `f9b4b267017ec545ae8ff40152c26eab9ea8d53e`.

| Component | Candidate version | Anonymous ARM64 verification | Anonymous AMD64 verification |
| --- | --- | --- | --- |
| Person A | 0.1.29 | PASS | PASS |
| Person B | 0.1.29 | PASS | PASS |
| Gateway | 0.0.7 | PASS | PASS |

The verifier fetched each platform manifest and image configuration and checked
all unique layer hashes/sizes, expected revision/version labels, and the exact
two-platform set. Shared layers were additionally checked for anonymous access
in each repository. No runtime credentials or image payload files were persisted.
The new gateway package is anonymously pullable; no registry credential setup is
needed for these verified tags.

The owner subsequently approved installation. A/B 0.1.29 and gateway 0.0.7 are
installed with the bounded original-tool read scope; see
[the live handoff](dot-original-read-acceptance.md). This does not establish full
cloud parity or authorize further access expansions.

## Assembly after release metadata publication

HA release configurations now already contain the cloud option/schema fields.
Candidate assemblers preserve matching fields exactly once rather than inserting
duplicate YAML keys. Conflicting values or duplicate fields fail the build.
This keeps future candidate preparation compatible with both pre-release and
published configurations without changing runtime permissions.

Regression validation: three release-configuration tests and the ten existing
cloud provisioning/gateway-route tests pass. Both account configurations and the
gateway configuration remain byte-identical after candidate assembly. This is a
build-tooling correction only; installed images are unchanged.
