# Proposed bounded cloud media acceptance — not authorized or active

This proposal follows independent original-tool read acceptance for both accounts.
It does not authorize deployment, sending or downloading. Native candidate
validation and immutable artifact identification must finish before owner approval.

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
