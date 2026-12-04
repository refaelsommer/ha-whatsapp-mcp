# Prepared candidate: accounts 0.1.34 and gateway 0.0.12

Status: publication in progress. Not yet registry-verified, installed or approved
for live access. HA release metadata stays accounts 0.1.30 / gateway 0.0.8. The
last published reviewed candidate remains [0.1.33 / 0.0.11](cloud-candidate-0.1.33.md).
Do not add this preparation record to the reviewed artifact catalog until all
platform artifacts have been published and independently verified.

## Exact source and required evidence

Prepared source: `3b016bf2bab915deb852dadf254bbf7aa8ff9073`.
Profile: reactions included; managed runtime activation remains default-off.
Native validation handle: [47447304416](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47447304416).
The run completed successfully on both architectures, including all required
integration and PostgreSQL jobs, for this exact SHA. Publication run
[47448013448](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47448013448)
was dispatched with this source and reactions enabled. Its completion and
independent registry verification remain pending.

The standard gateway publication path does not enable the optional setup ingress
profile. The HA custom admin panel and operator commands remain separately
installed source artifacts, not automatically available from these image tags.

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
