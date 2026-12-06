# Connect a different Dot account to the Raspberry Pi

This runbook uses **Source account** and **Target account** for ChatGPT identities.
**Person A** and **Person B** always mean the two WhatsApp account routes; they do
not mean the two ChatGPT logins. Never rename or swap the WhatsApp routes during
a ChatGPT account migration. This is a procedure, not authorization to execute a
migration or expand live access.

## Current single-app deployment

The **WhatsApp MCP** HA app runs the dashboard, account workers, shared MCP listener and outbound tunnel client on the Pi. Dot discovered both migrated accounts through a single private plugin. The private ChatGPT plugin is **WhatsApp MCP Connectivity**. The existing shared registration was renamed in place. A new Dot in the same authorized workspace should select this plugin. A different workspace needs its own authorized registration or workspace access as described below. The repository distributes the Home Assistant app; the private plugin has no public directory installation link. Select the WhatsApp identity using the account-qualified tool name.

For Slack-triggered automations, follow the [Slack subscriber cutover and transport test](dot-slack-trigger-setup.md#5-prove-delivery-and-switch-executors).

### Connect a target workspace

1. Confirm the target workspace can install a private tunnel-backed MCP plugin and that its intended users may access every account published through that tunnel. Keep each worker's operation and recipient policies in effect.
2. Have the workspace and Platform administrator verify the tunnel association. If independent ownership is required, provision one target-owned tunnel and runtime credential. Record the current HA configuration securely for rollback.
3. In the combined app's Configuration, keep the worker profiles, shared routes and shared listener credential. When changing tunnel ownership, replace the shared tunnel ID and runtime key together, then restart the combined app. Allow for a brief interruption to all workers. Keep credentials in protected settings.
4. Create a private custom MCP plugin named **WhatsApp MCP Connectivity** in the target workspace, select its authorized Secure MCP Tunnel, and bind it to the shared listener’s `/mcp` endpoint with the matching private authentication settings. Refresh its tools and have the target Dot discover the catalog. Check both account prefixes, the expected operation counts for the configured policies, and the absence of unauthorized operations. A target workspace cutover still requires independent testing.
5. Rebind each saved automation to its discovered account-qualified tools. Keep triggers, per-chat permissions and deduplication checkpoints. Verify a normally authorized call from each account before retiring the old connection. To roll back a tunnel switch, restore the saved tunnel settings and automation bindings and verify discovery again.

See the [Dot operating guide](dot-operating-guide.md#first-connection-from-a-new-dot) for the verified two-account catalog. The remaining sections describe the earlier two-tunnel pilot and its historical tests. Use them when maintaining or recovering that deployment.

## Historical two-tunnel pilot


The Pi already hosts the server in the HA app **WhatsApp MCP Cloud Pilot
(Person A and Person B)**. A Mac is useful for browser setup but is not the
runtime host. No DigitalOcean server, router port forwarding, public domain or
SSH access for Dot is required. HA manages the container; the container runs the
MCP server and two outbound tunnel clients. TLS protects the outbound connection;
the upstream HTTP routes are loopback-only inside the container.

Version 0.0.4 was synthetic-only. Later bounded cloud read, text and media tests
passed independently for both accounts on December 4; those grants have expired.
The last recorded HA app-metadata check on December 5 reported gateway 0.0.8 and
account apps 0.1.30. This is historical deployment evidence, not current health or
permission to call tools. Consult [remaining acceptance](cloud-remaining-acceptance.md)
and the [implementation plan](ha-cloud-implementation-plan.md) for current
candidate and deployment evidence before migration.

The gateway can now route to separately authorized WhatsApp backends. Do not
treat an installed production route as the old unauthenticated synthetic service.
Moving connections does not automatically move Dot memory, approvals, Slack
automations or recipient authorization. Start a target-account migration with
metadata discovery and a separately approved test scope.

## What changes

| Component | Migration treatment |
| --- | --- |
| Raspberry Pi / HA installation | Keep in place. |
| Existing Person A/B WhatsApp apps and linked sessions | Keep in place; no re-pairing for this pilot migration. |
| WhatsApp recipient lists and AUTO mappings | Preserve exactly; never copy one account's list into the other. |
| Existing Mac clients | Retired for this installation. Dot uses the private cloud plugins. |
| Pilot app code | Reuse; no account email is hard-coded. |
| Platform tunnel identities | Reuse only with an authorized target association, or create two target-owned identities. |
| Runtime keys | Reuse only where deliberately retaining source ownership; use new restricted target-owned keys for independent ownership. |
| ChatGPT private plugins | Create/connect in the target account and verify there; do not assume an account-to-account plugin transfer. |
| Dot instructions, state, approvals, Slack wakes | Re-establish explicitly and verify; do not assume they follow plugin installation. |

## Choose the ownership model

**Independent target ownership (recommended for leaving the source account):**
create two tunnels and restricted runtime credentials under the target's own
Platform organization, associated with its intended ChatGPT workspace. Configure
the existing HA pilot to use them at cutover. The source's tunnels can be kept
for rollback until acceptance succeeds. This avoids depending on source-account
membership or credentials long term.

**Retain the existing organization/tunnels:** an authorized administrator may
associate the target context and grant suitable access if the platform supports
and permits that account relationship. This is sharing access, not automatically
transferring ownership. Do not guess workspace IDs or assume that sharing across
unrelated personal accounts will be available. Verify in the target UI first.
Adding a target association can make the existing endpoint available to another
account; review that access expansion explicitly before applying it.

OpenAI separates Platform tunnel roles from ChatGPT plugin permissions. Tunnel
administration needs Read/Manage; runtime use needs Read/Use. Workspace association
and custom-plugin eligibility must both be checked in the target account.
See [official tunnel documentation](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).

## Before cutover

- Identify the intended target login and workspace in both Platform and ChatGPT.
  Do not put personal emails or workspace IDs into shared repository docs.
- Verify the target can create and install private custom MCP plugins and that
  Dot actually uses this same account/workspace. Check eventual write availability
  through synthetic tests rather than inferring it from the subscription name.
- Record the source pilot version, both tunnel IDs, key references/expiration,
  plugin IDs/names and boot/watchdog settings in a private deployment record.
  Store actual credentials in a protected secret store or HA configuration only.
- Keep a secure recovery copy of the complete reviewed HA configuration and
  protected state, including tunnel and backend bindings; the original four
  tunnel fields are no longer the entire configuration. HA backups may contain
  keys; do not upload or commit them. Never paste keys into Dot.
- Inventory active and uncertain jobs before migration. Synthetic jobs are
  ephemeral, but production media/operation journals retain retry and uncertain
  outcome records. Do not clear those records or replay jobs into the target.
  Invoke cleanup tools only within their active authorization.
- Keep both existing WhatsApp sessions linked during migration.
- At a future live cutover, stop the old Dot's automatic responders first so
  two Dots cannot respond to the same invocation. Record outstanding/uncertain
  sends and reconcile them; do not replay them into the target account.

## Provision and connect end to end

1. In the intended Platform organization, inspect
   <https://platform.openai.com/settings/organization/tunnels>. Reuse suitable
   authorized identities or create distinct Person A and Person B pilot tunnels.
   Verify the intended target ChatGPT workspace association for each.
2. Create separate restricted runtime keys via Platform API keys. The observed
   pilot setup used only Tunnels Read and Use, with all model/file permissions
   disabled. Record expiration and a renewal owner privately. Do not use an
   admin key for the running container. Separate keys permit independent
   revocation; they do not alone prove per-tunnel principal isolation—inspect
   effective organization roles and resource scope as well.
3. In HA, open Settings → Apps → WhatsApp MCP Cloud Pilot → Configuration.
   For a fresh HA installation, add this repository to the App store first,
   install the pilot, and use the same fields below. UI labels can change;
   select the app by name, not another account's production WhatsApp app.

   | HA option | Value |
   | --- | --- |
   | `person_a_tunnel_id` | Target Person A tunnel ID |
   | `person_a_runtime_key` | Restricted runtime key authorized for A |
   | `person_b_tunnel_id` | Different target Person B tunnel ID |
   | `person_b_runtime_key` | Restricted runtime key authorized for B |

4. Save all four values and restart **only this pilot app**. It loads options
   at process startup. Both values must be valid: one failing tunnel process
   stops the other and the supervisor. Keep start-on-boot and watchdog enabled.
   No HA Core restart or production WhatsApp app restart is needed.
5. Inspect pilot logs without publishing credentials. Verify both MCP sessions
   initialize and no dependency/catalog error blocks polling. Running status
   alone is insufficient. The app maps A to `/person-a/mcp` and B to
   `/person-b/mcp` at loopback port 8090; do not enter these internal URLs into
   ChatGPT or expose that port publicly.
6. Sign into the **target ChatGPT account**. Plugins → Add → Add custom MCP
   server. Create Person A Connectivity Pilot and Person B Connectivity Pilot,
   choosing Tunnel and the correct respective ID. For a separately configured
   synthetic-only route matching the historical pilot,
   choose No authentication for the upstream, review the warning and create,
   then connect each plugin. Tunnel authorization is still required. Do not
   carry this upstream-auth choice into future production routes without their
   separate security design. See the [official plugin setup guide](https://developers.openai.com/api/docs/guides/custom-mcp-server).
7. Plugin Settings → Refresh tools for each connection when server tools change.
   Inspect the actual current tool names, schemas and scope text. The historical
   0.0.4 synthetic catalog is not the expected production catalog.
   Preserve the target's approval policy; never broaden global permissions just
   to make a test pass. Resolve missing eligibility with the account administrator.
8. Give the target Dot the metadata-only prompt below. Only after it matches the
   reviewed target configuration and owner approval, provide a fully populated
   execution packet from the remaining-acceptance guide. Do not use source Dot
   results as target-account evidence.

The current HA pilot supports exactly two routes and one pair of tunnel clients.
It does not offer parallel old/new tunnel configurations or seamless cutover.
Replacing its IDs briefly interrupts cloud access and loses synthetic jobs.
Preserve durable production journals; do not interpret that interruption as a
failed send eligible for retry. Legacy WhatsApp integrations remain separate.
For zero-interruption live migration,
first implement and test a separately isolated candidate gateway; do not manually
clone HA storage or start competing clients against a shared stateful MCP session.

## Prompt for the target Dot

```text
You are testing two private plugins in THIS ChatGPT account:
Person A Connectivity Pilot and Person B Connectivity Pilot.
Use your cloud runtime only, without the Mac or local clients. Metadata check
only: do not call any tools, access chats/files, change permissions or send tests.

Report each plugin's actual runtime namespace, tool names/schemas, account scope,
phase and expiry. Flag missing tools or conflicting/stale descriptions. Do not
assume connection_health or the historical synthetic tools are still exposed.
Do not execute old prompts, receipt IDs or expired grants from repository docs.

Wait for the exact approved execution packet after this report. Discovery does
not establish connectivity or successful reads/writes, and source-account test
results are not evidence for this target account. Omit credentials and private
identifiers from the report.
```

## Acceptance and rollback

For the separately approved synthetic stage, record each separately for A and B:
target Dot health result, discovered catalog,
synthetic small/multi-chunk file hashes, retry behavior, cross-account rejection,
release, later expiration and approval prompts. Repeat with the Mac powered off,
a pilot restart, and a Slack-triggered target Dot wake. Old synthetic IDs must
be unavailable after restart; new jobs must work. Confirm the target's own Slack
connection and wake routing—webhook delivery alone does not prove the intended
Dot receives and acts on it. Do not send a live WhatsApp test without explicit
owner approval for the account, destination and content.

If acceptance fails, follow the reviewed rollback for the complete protected
configuration and state, preserving unknown outcomes and original grant expiries.
Restart only components covered by that approval. Recheck source connectivity
through its currently approved health scope. Leave source keys/plugins valid until
rollback is no longer required; never recover by widening recipients or turning
off TLS verification. Record failure evidence without payloads or secrets.

After target acceptance and explicit cutover approval, retire the old Dot's
invocation automations and old plugin access. If sharing existing tunnels, remove
obsolete source workspace access only after reviewing which other integrations
use it. Revoke only migration-specific old keys when no longer needed. Do not
delete unrelated API keys, tunnels or the old WhatsApp apps as incidental cleanup.

## Production permission migration gate

The current local clients add restrictions beyond the server. A source audit on
2026-12-04 confirmed the following; re-audit at actual cutover because local
files and deployment options can change:

- Both clients require an explicit chat for list/recent/search messages, media
  and older-message fetch; media additionally requires an explicit message ID.
- Person B text sends require exactly recipient/text/reply_to, an approved
  literal recipient, a nonempty reply target, and the assistant marker 🤖.
  Media requires an approved recipient and assistant-marked caption. Typing
  requires exactly chat_jid/on, an approved recipient and a real boolean.
- Person A edit/delete require exact argument sets and explicit confirmation.
  Forwarding is limited to a fixed approved pair of chats.
- Effective server send permission and recipient checks remain mandatory.
  Keep Dot's one-time owner approval for a newly invoked chat separately.

Capture actual allowlists and policy references privately, then verify the
candidate's configured server enforcement and tests against that scope before
exposing live tools. Close any remaining enforcement gap first. Unknown
aliases, cross-account aliases and a successful synthetic write must never grant
recipient access. Preserve owner-authored invocation and edited-message routing,
account-qualified AUTO mappings, approved recipient scope and deduplication.
Dot memory/approvals are not proven portable; have the owner validate the new
Dot's scope instead of treating copied prose as authorization. Full production
migration remains gated by the implementation plan and explicit owner approval.
