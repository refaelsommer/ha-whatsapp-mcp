# Next owner-approved stage — scoped original-tool cloud route

Status: owner explicitly approved the scoped original-tool read cutover on
2026-12-04. Deployment and independent Dot acceptance are complete. Both accounts
passed original-tool reads, identity, emoji fidelity and server-side negative
scope checks at 12:43:53–12:44:22 UTC, before the renewed 13:18:18 UTC expiry.
See [execution evidence](dot-original-read-acceptance.md#independent-execution-evidence--renewed-window-pass).
The scope below is historical and does not authorize new reads. The later media
pilot is tracked in [the current plan](ha-cloud-implementation-plan.md).

## Why this stage

Independent Dot connectivity, synthetic transfer, bounded reads and bounded text
sends have passed for both accounts. Native A/B candidate images and their Nginx
TLS route passed. The new route exposes the original Go MCP tools through the
existing tunnel, with a separate credential and a generic server-side scope.
The gateway selector's native image check passed on ARM64 and AMD64. Ordinary operations do not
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
- [x] Complete candidate artifact version/provenance verification and release wiring.
- [x] Publish and anonymously verify A/B 0.1.29 and gateway 0.0.7 on both architectures (run 47321298964; source `f9b4b267017ec545ae8ff40152c26eab9ea8d53e`). Release wiring remains pending.
- [x] Review actual schemas and test required source/time/limit constraints for the three selected tools.
- [x] Assemble and offline-validate inactive per-account draft manifests against actual catalogs; activation timestamps/approval IDs remain pending owner approval.
- [x] Prepare a filled owner approval proposal with versions, scope and rollback.
- [x] Obtain approval before provisioning/installing/switching any live route (owner approval received 2026-12-04).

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

On 2026-12-04, metadata-only `tools/list` checks of both existing account endpoints
returned 34 tools each, with no pagination. Both actual catalogs confirm the
three selected input schemas, including `recent_messages` optional upstream
fields which the cloud grant must make mandatory and exact. Catalog snapshots
are stored privately outside the repository for manifest preparation. This check
did not call any WhatsApp read/write tool and does not prove cloud cutover.

Both catalogs have Go SDK canonical digest
`dd913f9301a8421b8424ae4f2863d24d1940333eab199613ecdda0737bb715c7`.
Private draft manifests use the verified self-chat identifiers from local reading
state, the exact candidate build revision and three grants above. A temporary
Go test exercised the actual `ParseCloudManifest` against each captured catalog:
both passed account/build/catalog validation. All draft grants deliberately use
an already-expired placeholder window and `draft_not_approved` approval IDs.
They cannot authorize current calls and must not be installed as active approvals.

All three proposed HA configuration files were assembled outside the repository
from the exact tested source, with the published candidate versions/image names
and new optional schema fields. YAML parsing passed. These drafts do not alter
the HA store or installed configuration. Release integration review and the
explicit owner approval remain required before installation or route changes.

## Ready-for-review deployment proposal

Install Person A and Person B **0.1.29** and gateway **0.0.7**, from the verified
candidate artifacts above. Expect brief app restarts; no HA Core restart is
required. Preserve existing tunnel/plugin identities, WhatsApp sessions, legacy
MCP endpoints, recipient allowlists and backend operation flags. Add separate
cloud credentials and only the three read tools listed above, with one-hour
access from activation. The fixed readable history is **2026-12-04 10:46:00–10:47:00
UTC** (12:46–12:47 local on that date), in each account's verified self-chat only.
`connection_status` exposes that account's connection metadata; it grants no
message access. There are no new sends or media operations in this stage.

Disable the completed pilot write grants before selecting direct routes; keep
their job/receipt ledger. Apply A then B and verify each endpoint/catalog before
refreshing the corresponding existing plugin. Give Dot the exact discovered
names and inputs to independently read the previously sent test messages.
Expiry must deny further tool calls without relying on Dot to stop.

Rollback is the gateway's existing `pilot` route with its existing tunnel identity,
old write grants disabled, and refreshed private plugin discovery. Account cloud
endpoints can be disabled separately while legacy endpoints remain available.
Do not erase account databases or receipt ledgers and do not repeat test sends.

Latest pre-deployment HA inventory: A/B **0.1.28** started with automatic updates
enabled; gateway **0.0.6** started with automatic updates disabled. Consequently
do not publish the staged HA version/configuration changes until owner approval.
Candidate image publication alone does not update their installed apps. Existing
pilot expiry is fixed at 2026-12-04T11:10:14Z; it is not extended by this proposal.

Approval is required by the owner's staged-migration instruction before enabling
any new live access. This proposal authorizes only this routing/read acceptance
stage, not full tool exposure, media, polls, reaction writes or broader history.

## Activated result

Installed A/B 0.1.29 and gateway 0.0.7, preserved prior account options/tunnel
identities, disabled completed pilot writes, and refreshed both existing plugins
to Read 3. Window: 2026-12-04T11:12:53Z–12:12:53Z, no renewal. Live local TLS
identity, source-scope and credential-isolation checks passed. See the
[exact Dot handoff](dot-original-read-acceptance.md) for pending cloud acceptance.
