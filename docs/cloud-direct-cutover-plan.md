# Next owner-approved stage — scoped original-tool cloud route

Status: preparation only. No installation, route switch, secret provisioning or
new live read/write scope is approved by this document.

## Why this stage

Independent Dot connectivity, synthetic transfer, bounded reads and bounded text
sends have passed for both accounts. Native A/B candidate images and their Nginx
TLS route passed. The new route exposes the original Go MCP tools through the
existing tunnel, with a separate credential and a generic server-side scope.
The gateway selector's native image check is pending. Ordinary operations do not
need separate Python adapters; media transport remains a later, distinct gate.

## Proposed bounded operation

After final builds/artifact verification, request explicit approval to install the
tested A/B and gateway candidates with brief restarts. Keep the same tunnels,
private plugins, WhatsApp sessions, recipient settings and existing Mac endpoints.
Provision unique cloud-only credentials through protected HA configuration.

Expose only these original tools per account for one hour after activation:

- `connection_status`: paired account connection metadata only.
- `resolve_chat_reference`: exactly the already verified self-chat reference.
- `recent_messages`: exactly that self-chat, fixed interval
  `2026-12-04T10:46:00Z`–`2026-12-04T10:47:00Z`, maximum 20 messages and own messages
  included. This interval contains the independently verified text fixtures.

The approval request must state this minute of self-chat history explicitly;
the earlier pilot approval does not automatically transfer to the new endpoint.
Generate each manifest against its actual tool catalog and reviewed build revision.
No writes, media, contact search, global history search, other chats or broad
argument grants are part of this proposal. Do not expose a tool just because it
appears in the upstream catalog.

## Cutover procedure after approval

1. Preserve account-qualified completed text receipts and the gateway ledger.
2. Disable each account's old pilot write grant before switching that route. The
   selector rejects direct mode while that worker remains enabled. Keep any
   unknown/queued outcome intact; never erase the ledger to enable a new attempt.
3. Provision and verify the separate `/cloud/mcp` endpoint with the reviewed
   manifest, correct account/build/catalog binding and its own credential/CA.
   Do not broaden existing backend flags or recipient lists.
4. Set that account's gateway route to `direct`, retaining its tunnel identity.
   Start/restart the tested gateway and refresh the existing private plugin.
   Verify discovery contains exactly the approved original tools and no writes.
5. Repeat for the other account; preserve independent configuration and credentials.
6. Give Dot a filled, exact prompt using the discovered runtime names and schemas.
   Dot verifies account identity, the existing outgoing text/receipt in the fixed
   minute, negative cross-account/source calls and expiry. Do not paste credentials
   or private chat identifiers into public docs. Compare private receipt IDs using
   the existing private acceptance companion.

## Rollback

Switch the affected gateway route back to `pilot` using its existing tunnel.
Leave old write grants disabled; completed acceptance is not permission to send
again or renew old windows. Refresh plugin discovery and verify synthetic health.
If reverting app images is necessary, use verified prior versions and retain the
WhatsApp databases, cloud receipt ledger and tunnel identities. Revoke cloud-only
credentials only as an explicit cleanup decision, not by rotating legacy keys.

## Remaining pre-approval gates

- [x] Native gateway candidate image/supervisor acceptance (run 47320210157, ARM64/AMD64).
- [ ] Complete candidate artifact version/provenance verification and release wiring.
- [x] Review actual schemas and test required source/time/limit constraints for the three selected tools.
- [ ] Assemble exact per-account manifests without exposing private values.
- [ ] Prepare a filled owner approval proposal with versions, scope and rollback.
- [ ] Obtain approval before provisioning/installing/switching any live route.

Passing this stage will establish the production routing mechanism, not full
capability parity or media delivery. Polls and remaining operations must then be
enabled/tested under their reviewed scopes, and file jobs/cleanup/large-transfer
acceptance must still be completed for both accounts.

## Offline scope evidence

The actual patched Go server test verifies all three discovery entries and the
real `recent_messages` fields: `chat_jid`, `since`, `until`, `limit` and
`include_from_me`. The proposed grant requires every one with its exact approved
value. Missing or changed fields are rejected before dispatch. Synthetic messages
prove `since` inclusive / `until` exclusive behavior and no cross-chat leakage.
Both `chat_ref` identity lookup and message addressing resolve AUTO aliases before
scope checks; remapping an alias to a different source loses access. Generic JSON
number constraints preserve exact values instead of rounding through float64.
The test does not itself authorize the equivalent live one-minute read.

Candidate publication and anonymous verification are described in
`cloud-candidate-artifacts.md`. The new workflow requires successful native tests
for the exact checked-out source and does not modify HA's update manifests.
