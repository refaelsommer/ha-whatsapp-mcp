# Bounded cloud media acceptance — owner approved, deployment in progress

This proposal follows independent original-tool read acceptance for both accounts.
Owner approved this exact deployment and two-phase media scope on 2026-12-04.
Activation began at 13:02:47Z and expires at 14:02:47Z. Protected HA backup `5be6a617` completed at
12:59:32 UTC, covering both 0.1.29 account apps and gateway 0.0.7.

## Exact proposed scope

One synthetic document from each account to Person A's verified WhatsApp address:
Person A sends to its own chat; Person B sends to its chat with Person A. Read-only
configuration inspection found that address explicitly listed in both recipient
lists. Person B's self-chat address was not explicitly listed in its own list.
Do not add it or modify either list. Verify canonical identity and effective
provider policy against the selected build before activation. Private addresses
remain in protected local/runtime configuration, not this document.

- Filename: `cloud-media-fixture.txt`
- MIME type: `text/plain`
- Bytes: UTF-8 `Cloud MCP media acceptance fixture` followed by one LF.
- Size: 35 bytes.
- SHA-256: `f47c81e30a8810cdfb8fb4821cf4fe0dc02f2d0353e9a4e9bb7894aeb5d18d19`
- Base64: `Q2xvdWQgTUNQIG1lZGlhIGFjY2VwdGFuY2UgZml4dHVyZQo=`
- Captions: `🤖 Cloud media test A` and `🤖 Cloud media test B`, respectively.
- One single-use file grant and one stable request key per account.
- Common approval window: one hour from explicitly approved activation. No
  automatic extension. No other sends, media, chats or recipient changes.

## Two phases under the proposed approval

1. Upload/send: expose the five bounded outgoing job tools with the exact account,
   file, recipient and caption bound server-side. Dot generates these public
   fixture bytes in its cloud computer, begins a job, uploads with hash, retries
   identically, commits and polls. Verify a succeeded receipt before recording a
   send. Unknown outcomes stop acceptance and must never be resent automatically.
2. Download: bind a protected download grant only to the exact archived outgoing
   message ID returned by each successful approved send, in that same account's
   destination chat. No arbitrary source selection or archive search. If a
   receipt cannot be resolved to a verified archived attachment, stop. Configure
   the four download tools with a 35-byte ceiling and the exact fixture hash,
   retaining the same absolute expiry. This configuration change may need brief
   account restarts and plugin refreshes; include them in the owner approval.
   Dot downloads, verifies bytes/hash independently, releases twice and confirms
   subsequent reads fail. The second phase must not permit a second send.

Test both account routes, wrong-account job lookup, invalid offsets/oversize
chunks, identical retries, no tool fallback, and cleanup. An input-schema denial
is not evidence of independent server-side scope enforcement; record the layer.

## Evidence and release gates

Before the approval request: successful native A/B/gateway builds at an exact
source SHA, selected immutable image digests and versions, catalog hashes for
both phases, reviewed private runtime policies, preserved option snapshots, and
a concrete rollback procedure. Existing working tunnel identities and Mac
integrations must remain intact. Do not claim image publication or readiness
until these artifacts have been inspected.

After approval: independently record Dot tool names, timestamps, per-account
jobs/receipts, decoded bytes/hash, retries and denials. Inspect Pi/container and
proxy temporary storage after release and after controlled interruption. Do not
claim that recipient-side copies are the only copies anywhere: WhatsApp and
recipient devices have their own storage/backup behavior. The controlled
requirement is no retained payload in MCP/HA storage after cleanup.

Rollback disables cloud media/download options and restores the previously
approved cloud route/policy only if still valid; an expired policy stays disabled.
If reverting account images, use the preserved installed image digests and verify
legacy connection health. Never restore expired grants as active. Preserve
minimal ledger evidence for duplicate-send prevention, without payload bytes.

## Limits that remain after this small-file pilot

This 35-byte test does not prove 2 GB throughput, shared-disk budgeting, host
power-loss behavior, durable download-job recovery, reactions, polls, full tool
parity or Mac-off invocation/Slack wake. Incoming downloads remain capped at
800 MiB. These stay on the overall implementation plan even if this pilot passes.

## Approved activation sequence

Verified artifact versions: accounts 0.1.30, gateway 0.0.8, source b2d9f03.
Full registry/layer checks passed; exact digests/catalog hashes are in
[the artifact record](cloud-media-artifacts.md). A fresh HA read confirms A/B
0.1.29 and gateway 0.0.7 are started. A/B automatic updates are currently enabled;
gateway automatic updates are disabled. Therefore publishing changed account
release metadata is part of deployment and must wait for approval.

After explicit approval:

1. Create a protected HA backup for the three apps and preserve current options.
   The session already holds read-only option snapshots; do not dump credentials
   or private identifiers into logs or public artifacts. Confirm snapshot success
   before changing installed versions.
2. Update release metadata/schema only to the verified candidate images and
   install through supported HA app/update actions. Brief restarts are expected.
   No cloud media/download grant is active during this installation. Unmatched
   build/catalog policies fail closed; preserve legacy integrations/tunnels.
3. Verify all three app versions and health. Set a common activation start and
   one-hour end; bind each outgoing policy to the upload catalog hash and exact
   protected file grant. Keep current cloud credentials and recipient lists.
4. Refresh existing private plugin catalogs, verify only approved tools are
   exposed, and run provider authorization preflight without sending. Stop on
   an unexpected canonical destination or denied existing permission; do not
   widen the allowlist. Give Dot the exact fixture/tool prompt.
5. After both independently verified send receipts, disable outgoing activation
   and bind each download phase to only that account's receipt attachment.
   Use the download catalog hash and preserve the original absolute expiry.
   Refresh plugins after the brief configuration restarts.
6. Verify Dot's download evidence, local payload cleanup, expiry enforcement and
   legacy health. Keep the broad production goal open for remaining gates.

If the common expiry arrives before either phase is complete, stop. Any new
window requires renewed owner approval. If installation fails, stop activation
and use the recorded rollback versions/digests; never activate an expired policy.
