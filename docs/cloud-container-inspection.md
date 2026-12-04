# Operator container inspection

This command collects image and stopped-run observations for Person A, Person B
and the gateway. It is **not an MCP tool**, installer, permission grant, process
stop command or proof of a held maintenance barrier. The existing WhatsApp apps
have not been given Docker access.

**Use only for retained containers.** The reviewed upstream Supervisor stop path
removes an app container by default. A normal HA stop may therefore return 404
instead of an exit inspection. This command intentionally fails in that case;
absence is not a zero-exit receipt. Do not change HA stop semantics or recreate a
container to make this diagnostic pass. Production maintenance needs durable
runtime completion and Supervisor lifecycle evidence, with independent restart
exclusion; this command cannot replace them. Installed-version behavior remains
to verify. Do not disable HA protection or mount a socket
merely to run this command; the execution boundary needs independent review.

Run it only where the reviewed local inspection socket is already available:

```sh
python3 scripts/cloud_container_collection_cli.py \
  --socket-path /run/docker.sock \
  --socket-owner-uid 0 \
  --api-version v1.47 \
  --request-timeout 10 < /private/reviewed-container-bindings.json
```

The path, owner UID and API version above are illustrative, not detected installed
values. Verify them for the actual execution boundary. No network host, proxy,
environment credentials, engine discovery or automatic version negotiation is
used. The timeout bounds each read; the complete collection has a 30-second budget.

The input is a UTF-8 JSON object of at most 16 KiB with exactly these fields:

| Field | Required value |
| --- | --- |
| `platform` | `arm64` or `amd64`, verified for the target installation |
| `expected_bundle` | Exact reviewed bundle ID in `reviewed-artifact-bundles.json` |
| `bindings` | Exactly `person-a`, `person-b`, `gateway` |

Each binding contains exactly:

| Field | Required value |
| --- | --- |
| `container_id` | Full 64-character lowercase hexadecimal container ID |
| `container_name` | Exact Docker name, including its leading slash |
| `image_id` | Exact `sha256:` image configuration digest, not a tag or manifest digest |
| `expected_started_at` | Verified start of the intended run, UTC RFC3339 with optional nanoseconds |

Obtain those bindings through the trusted installation-management path and review
them before collection. The command does not discover them or authenticate their
association with HA apps. Keep the input local and private; do not put actual
installation identities or credentials in shared docs. Credentials are not part
of this schema.

On success, exit code 0 returns one JSON report containing all three redacted
image/exit results. The first pass reads each exact container and image; the
second re-reads all three containers. The command rejects unclean/running states,
changed runs, unexpected bundles, incomplete or oversized responses, duplicate
JSON fields, redirects and expired/inconsistent time observations. No retry or
partial result is returned. Raw environment, mounts, names and logs are omitted.

Exit code 2 returns a generic JSON failure without private input or server errors.
Preserve the intended bindings and investigate the actual state; do not revise an
expected run just to make a mismatched observation pass. `--help` prints usage.

Even after success, `source_authenticated`, `live_barrier_verified`,
`execution_authorized` and `configuration_preservation_verified` remain false.
Two reads can detect an observed restart, but cannot prevent one after the read.
A reviewed rollout still needs authenticated app bindings, held admission and
restart exclusion, complete preservation/recovery evidence, fresh owner approval
and independent live acceptance. Never turn this JSON into approval by changing
its flags.

See [installation design](cloud-installation-design.md) for the privilege boundary
and [implementation plan](ha-cloud-implementation-plan.md) for current evidence.
