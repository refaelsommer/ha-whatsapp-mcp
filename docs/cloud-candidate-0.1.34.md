# Candidate bundle: accounts 0.1.34 and gateway 0.0.12

Status: published and independently registry-verified; not installed or approved
for live access. HA release metadata stays accounts 0.1.30 / gateway 0.0.8. The
previous reviewed candidate remains [0.1.33 / 0.0.11](cloud-candidate-0.1.33.md).
All verified platform/index/config digests are recorded in the artifact catalog.

## Exact source and required evidence

Published runtime source: `3b016bf2bab915deb852dadf254bbf7aa8ff9073`.
Profile: reactions included; managed runtime activation remains default-off.
Native validation handle: [47447304416](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47447304416).
The run completed successfully on both architectures, including all required
integration and PostgreSQL jobs, for this exact SHA. Publication run
[47448013448](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47448013448)
completed successfully with this source and reactions enabled. Independent
anonymous registry verification passed for all six images, including manifest,
config and streamed layer sizes/hashes, source/version/reaction labels, both
architecture entries and all three index digest headers. No image payloads or
credentials were persisted.

The standard gateway publication path does not enable the optional setup ingress
profile. The HA custom admin panel and operator commands remain separate source
artifacts requiring their own approved installation; these image tags do not
install them.

## Runtime changes since the last published candidate

The account build contexts now include the managed maintenance controller,
invocation publisher and supervised media/backend lifecycle. When explicitly
activated in a separately reviewed environment, these coordinate admission,
acknowledged shutdown, durable responsibility records and uncertain outcomes.
They preserve invocation routing and separate account policy while adding an
account-local durable invocation registry/queue and explicit recovery procedures.
Default activation stays off; publication does not configure the environment flag,
change a recipient list, renew a grant or expose another MCP operation.

The source also includes expanded cloud authorization/message-fidelity coverage
and the accumulated supervised-runtime fixes verified by the native workflow.
Use the source diff and its executed tests for exact implementation review;
this release note is not proof of production capability parity or live health.

The newer operator inventory/image/preservation collectors, rollout journal,
consent and admin review code are not a connected automatic installer. Their
presence in this Git revision does not add Supervisor/Docker permissions to apps.

## Publication procedure

1. Verify successful native run for the exact source and reaction profile above.
2. Recheck that all nine destination tags are absent: three multi-platform tags
   and their ARM64/AMD64 platform tags. Existing tags must never be overwritten.
3. Dispatch `build-cloud-candidates.yml` with the exact source SHA,
   `account_version=0.1.34`, `gateway_version=0.0.12`, `reactions=true`.
4. After successful publication, run `verify_release_images.py` separately for
   account and gateway versions, with exact revision/reaction expectations.
   Independently stream-check manifest/config/layer sizes and hashes and record
   all platform/index/config digests. Do not persist image payloads or credentials.
5. Only after verification, update this note and the reviewed artifact catalog.
   Keep HA's advertised version fields unchanged pending approved deployment.

## Activation and rollback limits

Installation/restarts, managed-runtime activation and live WhatsApp scopes need
separate concrete owner approval. Preserve both existing tunnel identities, app
data, credentials, source/recipient permissions and legacy integrations.

For any managed-runtime activation, first verify the exact deployed data layout,
private ownership, durable key and registry migration, supervision participants,
maintenance/recovery evidence and unknown-send records. Never flip the switch
merely to satisfy a readiness check. The initial deployment may keep it disabled
while that separately scoped acceptance remains pending.

Do not downgrade an active managed runtime by simply changing image tags. Hold
admission, reconcile responsibility and uncertain operations, verify clean shutdown
and preserve the protected registry/queue/ledger before following a reviewed
recovery procedure. Do not delete state, replay unknown writes, reactivate expired
grants or recreate tunnels to make older code start. Supervisor version pinning
must use supported deployment/recovery behavior, not invented update URL suffixes.

No publication or local test proves physical Pi cleanup, account health, complete
Dot capability parity, 2 GB cloud transfers or Mac-off invocation/reply. Those
remain separately approved end-to-end acceptance gates.

Preparation check: anonymous registry HEAD requests found all nine proposed tags
absent on December 5, 2026 (local time). This is a point-in-time check only; the
publication workflow must repeat its overwrite refusal immediately before push.

## Verified immutable artifacts

| Component | Index digest | ARM64 manifest | AMD64 manifest |
| --- | --- | --- | --- |
| Person A | `sha256:434a67d438d92a2c85dbd8aa197e45a8db43283474223a46dc9d2b5263361dfb` | `sha256:d23ed75a44909d092a9228608b878a38720a235b63fe71e91bc0da665795d5ea` | `sha256:0e5c703de8daa0fe1137e164554152228e32e73a999136245753c08e4075e492` |
| Person B | `sha256:0b5c14767934e23f4e4178f0c3e2e562376861f5d6f38a8e83506669f169737f` | `sha256:cc90c19898e0982e195df91ebfaae20bda8e52dbc4fadfc381e010551fde3838` | `sha256:e269047448e328ea6973e876c64cf441693898995c4f63ccfb37b3229642c37e` |
| Gateway | `sha256:df337ffea988fe1d602e37735111dbd3a84bc1657a2d1704c00b0cab7c9914ba` | `sha256:9207d1e0fa5add28ecf92385cd3b7b1a3392bc04c009047213846546827b954f` | `sha256:50c8b6f2c45cc41e5efdd4fa642767a3c5e0f1670974c3e94159423c3dcef84a` |

| Component | ARM64 config | AMD64 config |
| --- | --- | --- |
| Person A | `sha256:9562b01f3628ceab248b464b1cd80441d0bda594beb5c671f34ae307f4433dd8` | `sha256:0313c68d1c745f9103f005594946b400619fd1522a0188a25b4bf18fadda470c` |
| Person B | `sha256:946f7a5dcbe2ee350e9dc144f5432f9d7bf16642742e8b52d70f2252039ac47a` | `sha256:b44317518966859b8cc77a05cabef855661dc539e93a8432dc25a61c09e074bb` |
| Gateway | `sha256:85b6af94991bf94f92608b680b6e7f2e1300647547182c8fd41409e2bfef9cf1` | `sha256:c64e34913e7486968c3611bbecf5f0c22e22c155acdd3176de1daf561a2a7c85` |
