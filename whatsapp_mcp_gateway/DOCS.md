# Cloud connectivity pilot — Person A and Person B

Installed migration baseline: gateway 0.0.8 and separate Person A/B account apps
0.1.30. Both accounts passed independent bounded cloud read, text and 35-byte
media upload/download acceptance. The last live media grant expired on December
4, 2026 at 14:02:47 UTC. Historical pilot settings below do not authorize new
calls, renewed writes or broader reads. The newer multi-file/recovery candidates
are not installed by publishing these docs.

Start with the [shared setup guide](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/unified-cloud-setup.md),
[Dot operating guide](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md) and
[recorded media results](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-media-results-2026-12-04.md).
The gateway transports the account's scoped original MCP tools in direct mode;
it does not grant WhatsApp permissions or replace account isolation.

Historical pilot modes: this experimental HA app tests a private connection from Dot cloud to the Pi.
Version 0.0.6 exposes `connection_health` plus six bounded synthetic transfer
tools. Explicitly enabled, time-limited account scopes add two WhatsApp read tools
using protected upstream credentials. A separate explicit, expiring grant can add
`approved_text_send` and `approved_text_status` for one exact self-chat send per
account. Media and general upstream tool forwarding are not exposed by this release.
Synthetic writes touch only test memory. Existing recipient/send permissions
are unchanged. Both accounts passed independent scoped cloud read acceptance;
see [results](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-read-results-2026-12-04.md) and
[scope configuration and rollback](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-read-activation.md).
The bounded text sends passed independent Dot acceptance for both accounts; see
[results](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-text-results-2026-12-04.md) and
[the historical text handoff](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-text-acceptance.md). See also
[text configuration](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-text-configuration.md).

## Required setup

Create two separate Secure MCP Tunnel identities for the intended ChatGPT
workspace/account and grant each runtime key only the tunnel access it needs.
Verify custom MCP plugin availability and write-tool eligibility before planning
the later messaging phase. Enter credentials only in the HA app's protected
Configuration fields, never in chat or commands. HA stores options on disk;
protect backups as they can include configuration secrets.

| Option | Purpose |
| --- | --- |
| `person_a_tunnel_id` | Tunnel serving Person A's pilot endpoint. |
| `person_a_runtime_key` | Runtime credential authorized for that tunnel. |
| `person_b_tunnel_id` | A different tunnel serving Person B's endpoint. |
| `person_b_runtime_key` | Runtime credential authorized for Person B's tunnel. |

Both accounts must be configured; duplicate tunnel IDs are rejected. Start the
app and enable HA start-on-boot/watchdog as appropriate. The app opens no mapped
port and uses no HA Core/Supervisor API. It initiates outbound HTTPS to the tunnel
service. Its MCP routes bind only to loopback inside this container.

In ChatGPT, create two private MCP plugins using the corresponding tunnel IDs.
Name them Person A Connectivity Pilot and Person B Connectivity Pilot. Review
and authorize the connections through the product UI. Do not choose a different
workspace just to bypass a restriction.

## Test from Dot cloud

1. Discover `connection_health` in each plugin.
2. Call with `{"nonce":"person-a-cloud-check"}` on Person A and an independent
   nonce on Person B.
3. Check `account`, the exact nonce and `status: ok`. With no active live grants,
   expect `mode: pilot_read_only` and `whatsapp_access: false`. Active approved read
   or text grants report `approved_read_only` or `approved_text_write` respectively,
   with `whatsapp_access: true`; this indicates capability, not a successful read/send.
4. Disconnect the Mac and repeat; then repeat from a Slack-triggered wake.
5. Restart this HA app and verify that both connections recover.

The local `/health` endpoint reports only that the Python HTTP server runs; it
does not prove OpenAI polling or Dot connectivity. Only successful remote calls
complete the pilot. Keep nonces non-sensitive; do not include names, JIDs or keys.

## Failure and rollback

Missing credentials: the app exits with a generic configuration message. If a
child process exits, the supervisor stops the other children rather than leaving
one account silently disconnected. HA watchdog/restart behavior needs live testing.
For missing tools, verify tunnel readiness, workspace association and plugin
connection; do not change WhatsApp recipient permissions.

Rollback: stop this app or disable its live grants and refresh plugin catalogs.
Preserve existing tunnel identities/keys and any uncertain-send ledger evidence;
do not rotate keys as an incidental rollback step. Existing WhatsApp apps and Mac clients continue
to operate independently. No account session or message database is migrated.

The tunnel implementation is pinned to v0.0.22 with build-time SHA-256 checks.
Upstream licensing: https://github.com/openai/tunnel-client/blob/master/LICENSE
Architecture and implementation tracking are in the repository's
`docs/ha-cloud-implementation-plan.md`. This is a pilot, not a completed
always-on WhatsApp deployment.

## Startup readiness

Version 0.0.2 waits up to 30 seconds for the local health server before launching
either tunnel client. A running HA container alone does not prove connectivity.
If logs report `startup catalog failed; control-plane polling disabled`, check
local server readiness and update the pilot before attempting plugin registration.
Use separate restricted runtime keys with Tunnels Read/Use only, and record their
expiration privately. Renew before expiration; never paste keys into Dot or docs.

Version 0.0.3 explicitly disables upstream OAuth discovery for this health-only
loopback server and polls only the MCP channel. This does not disable tunnel
authentication or grant WhatsApp access. Select No authentication in the private
plugin for this pilot only; production upstream authentication is a separate step.

# Synthetic cloud acceptance — Person A and Person B

Version 0.0.4 adds test-only writes to the existing pilot plugins. It has no
WhatsApp credentials, recipient list, HA API access, external download URLs or
filesystem payload storage. Existing production apps are unchanged. Successful
tests do not authorize live WhatsApp reads or writes.

## Authentication and limits

Requests use the existing private Secure MCP Tunnel and workspace-bound plugin.
The HTTP server binds only to container loopback; there is no public upload URL.
“No authentication” in the pilot plugin means no additional upstream OAuth,
not public access. Never publish or map the local port. Tunnel keys remain in
protected HA options. Separate routes select the account on the server; callers
cannot supply an account field to switch accounts.

Each account has at most four jobs (including released/failed tombstones until
expiry), each at most 65,536 bytes. Chunks contain at most 4,096 decoded bytes;
the HTTP request cap remains 16 KiB. Responses contain at most one chunk. The
five-minute TTL starts at creation and is never extended by reads/retries. A
one-second background sweep removes expired jobs. Release erases payloads
immediately; hash failures also erase payloads. In-memory jobs disappear on
process restart. This is deliberate test behavior, not production recovery.
Python/runtime copies are not a cryptographic memory-erasure guarantee. No
payload is written by this app to container or HA files; host swap/core dumps
and copies retained by the client are outside this guarantee.

The short calls and job polling avoid relying on long MCP requests or giant
base64 envelopes. This stage proves only small-file transport, not 2 GB support.
Production needs separately approved authorization, persistent metadata-only
job recovery, uncertain-send reconciliation, resource limits, and cleanup tests.

## Tool discovery and permissions

Keep both existing tunnel identities. After updating this HA app, refresh the
MCP action catalog for BOTH existing private plugins in ChatGPT Settings. Review
and approve only the six synthetic tools below. Do not create duplicate tunnels
or use a local client fallback if discovery fails. A write approval prompt is
expected for synthetic_begin/upload_chunk/commit/release when the client policy
requires it. Do not bypass it or change unrelated permissions.

`connection_health` remains unchanged for compatibility. Its `pilot_read_only`
mode describes that health operation; the full catalog now includes synthetic
writes. All results explicitly report `whatsapp_access: false`.

Tool names below are exact server names. Dot's runtime names are discovered,
not assumed: use the Person A / Person B Connectivity Pilot namespaces. The
previously proven health runtime names are
`mcp__codex_apps__person_a_connectivity_pilot_connection_health` and
`mcp__codex_apps__person_b_connectivity_pilot_connection_health`.

## Exact schemas

### `synthetic_begin`

Create a synthetic upload job. Same request_key and metadata reuse the job until expiry. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "request_key": {
      "type": "string",
      "pattern": "^[a-zA-Z0-9_-]{1,64}$"
    },
    "size": {
      "type": "integer",
      "minimum": 1,
      "maximum": 65536
    },
    "sha256": {
      "type": "string",
      "pattern": "^[a-f0-9]{64}$"
    }
  },
  "required": [
    "request_key",
    "size",
    "sha256"
  ],
  "additionalProperties": false
}
```

### `synthetic_upload_chunk`

Upload up to 4096 decoded bytes in order. Identical chunk retries are safe. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    },
    "offset": {
      "type": "integer",
      "minimum": 0
    },
    "data_base64": {
      "type": "string",
      "maxLength": 5464
    }
  },
  "required": [
    "job_id",
    "offset",
    "data_base64"
  ],
  "additionalProperties": false
}
```

### `synthetic_commit`

Queue asynchronous SHA-256 verification. Poll synthetic_status; does not send any message. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

### `synthetic_status`

Read upload, queued, ready or failed state. Unknown and expired jobs are not found. Read-only: true.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

### `synthetic_download_chunk`

Download at most 4096 bytes from a verified synthetic upload. Returns chunk SHA-256. Read-only: true.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    },
    "offset": {
      "type": "integer",
      "minimum": 0
    }
  },
  "required": [
    "job_id",
    "offset"
  ],
  "additionalProperties": false
}
```

### `synthetic_release`

Erase synthetic payload immediately. Repeat calls succeed. Metadata stays until expiry for deduplication. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

## State and retry contract

`synthetic_begin` returns account, job_id, state=uploading, size, received=0,
sha256=null, expires_in_seconds, whatsapp_access=false. Reusing request_key
with identical size/hash returns the same job until expiry; conflicting metadata
fails. After expiry, the key can create a new test job. Do not use that behavior
as a production send-deduplication contract.

Upload is sequential; offset equals received. An identical already-written
range is accepted without appending again; a changed retry or gap fails.
Commit requires all expected bytes, returns queued and starts a worker. Status
returns ready with the actual SHA-256, or failed for mismatch. Repeated commits
in queued/ready/failed states do not schedule additional work. Released jobs
cannot be uploaded, committed or downloaded. Release is idempotent even for an
unknown or wrong-account ID and never changes the other account's job.
Download requires ready, returns offset, next_offset, eof, data_base64,
chunk_sha256 plus job status fields. Poll status at most once per second until
ready/failed or expiry. Tool validation failures return isError=true; do not
blindly retry bad arguments. Unknown, expired and cross-account jobs yield the
same not-found error. Job IDs are opaque; retain their account qualification.

## Prompt to paste into Dot after refreshing both plugins

```text
Use only your cloud runtime and the existing Person A Connectivity Pilot and
Person B Connectivity Pilot plugins. Do not use the Mac or existing WhatsApp
connections. These are synthetic tests only; do not read or send WhatsApp.
Discover and report the actual runtime names for connection_health and all six
synthetic tools documented below. If missing or denied, report the exact error
and stop the affected account; do not substitute another connection.

For EACH account independently:
1. Call connection_health with a distinct non-sensitive nonce.
2. Materialize this harmless UTF-8 fixture on your cloud computer, compute its
   byte count and SHA-256 yourself, and base64 encode the actual bytes:
   Bytes: b'Cloud MCP synthetic round trip\n'
   Expected size: 31
   Expected SHA-256: 09dd24b64f030b21c739f1832ad30fedf9b4dfa5c8ffd79f3cefea119580afa8
   Expected base64: Q2xvdWQgTUNQIHN5bnRoZXRpYyByb3VuZCB0cmlwCg==
3. Call synthetic_begin with a fresh account-qualified request_key (ASCII
   letters/digits/underscore/hyphen, max64), size and sha256. Save the job_id.
   Repeat the identical call and verify the same job_id.
4. Call synthetic_upload_chunk with job_id, offset=0 and data_base64. Repeat
   identically and verify received did not grow. Only harmless fixture bytes.
5. Call synthetic_commit with job_id. Record queued; poll synthetic_status
   until ready or failed (at most once per second). Verify account, size,
   SHA-256 and whatsapp_access=false. A fast completion is valid; do not invent
   a pending state beyond the actual commit response.
6. Call synthetic_download_chunk with job_id and offset=0. Decode and save the
   returned bytes on the cloud computer; independently verify exact contents,
   size, full SHA-256 and chunk_sha256, eof=true and next_offset=size.
7. Call synthetic_status for this job_id through the OTHER account; expect
   isError=true, not found. Do not use real chat IDs or any private file.
8. Call synthetic_release twice through the correct account. Both should
   return released. Download must then fail with isError=true.
9. Repeat with a 12,288-byte harmless fixture: bytes(range(256)) repeated 48
   times. Compute its SHA-256 locally; upload/download in 4,096-byte chunks,
   verifying every chunk and the complete reconstructed file; release at end.
10. Create one small expiry-test job. Retain its account-qualified ID and
    return on a later wake after >300 seconds. Expect status not found/expired.
    Report this separately as pending until the later call actually runs.

Provide actual tool names, inputs except large base64, outputs, hashes and
execution location for both accounts. Report any write approval prompt and its
outcome. Never claim that these tests prove WhatsApp permissions or 2 GB support.
No live WhatsApp stage is authorized by this test.
```

## Following acceptance

Codex records independent results for both accounts and fixes failures before
requesting owner approval for live scope. Repeat health and synthetic reads
with the Mac powered off, after a pilot restart, and from a Slack wake. A restart
must make old test jobs unavailable; a new request_key starts a new test. Do not
restart either existing WhatsApp app for this test. The later authorization
migration must snapshot exact account-specific allowlists and local policy into
private deployment state, test parity without widening access, and preserve
AUTO alias account scope and invocation/edited-message routing. Only then
present the proposed live scope for explicit owner approval.

# Connect a different Dot account to the Raspberry Pi

This runbook uses **Source account** and **Target account** for ChatGPT identities.
**Person A** and **Person B** always mean the two WhatsApp account routes; they do
not mean the two ChatGPT logins. Never rename or swap the WhatsApp routes during
a ChatGPT account migration. This is a procedure, not authorization to execute a
migration or expand live access.

## Scope and current evidence

The Pi already hosts the server in the HA app **WhatsApp MCP Cloud Pilot
(Person A and Person B)**. A Mac is useful for browser setup but is not the
runtime host. No DigitalOcean server, router port forwarding, public domain or
SSH access for Dot is required. HA manages the container; the container runs the
MCP server and two outbound tunnel clients. TLS protects the outbound connection;
the upstream HTTP routes are loopback-only inside the container.

At version 0.0.4 this app is synthetic-only. Both cloud health calls passed in
the source account. Four synthetic writes and three reads were discovered in
each plugin; independent synthetic round-trip acceptance passed in the source
account on 2026-12-04. It has no
WhatsApp credentials or live WhatsApp route. Moving this pilot does not by itself
move production WhatsApp capabilities, Dot memory, approvals or automations.

## What changes

| Component | Migration treatment |
| --- | --- |
| Raspberry Pi / HA installation | Keep in place. |
| Existing Person A/B WhatsApp apps and linked sessions | Keep in place; no re-pairing for this pilot migration. |
| WhatsApp recipient lists and AUTO mappings | Preserve exactly; never copy one account's list into the other. |
| Existing Mac clients | Preserve as fallback. |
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
- Keep a secure recovery copy of the original four HA options. HA backups may
  contain keys; do not upload or commit them. Never paste keys into Dot.
- Complete or release synthetic jobs; they disappear when the pilot restarts.
- Leave both existing WhatsApp apps and Mac scripts untouched.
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
   choosing Tunnel and the correct respective ID. For this synthetic pilot,
   choose No authentication for the upstream, review the warning and create,
   then connect each plugin. Tunnel authorization is still required. Do not
   carry this upstream-auth choice into future production routes without their
   separate security design. See the [official plugin setup guide](https://developers.openai.com/api/docs/guides/custom-mcp-server).
7. Plugin Settings → Refresh tools for each connection when server tools change.
   The observed version 0.0.4 catalog has three reads and four synthetic writes.
   Preserve the target's approval policy; never broaden global permissions just
   to make a test pass. Resolve missing eligibility with the account administrator.
8. Give the target Dot the prompt below and collect actual results. Do not use
   the source Dot's passing results as evidence for the target account.

The current HA pilot supports exactly two routes and one pair of tunnel clients.
It does not offer parallel old/new tunnel configurations or seamless cutover.
Replacing its IDs briefly interrupts the pilot and loses synthetic jobs. Existing
WhatsApp integrations continue independently. For zero-interruption live migration,
first implement and test a separately isolated candidate gateway; do not manually
clone HA storage or start competing clients against a shared stateful MCP session.

## Prompt for the target Dot

```text
You are testing two private plugins in THIS ChatGPT account:
Person A Connectivity Pilot and Person B Connectivity Pilot.
Use your cloud runtime only, without the Mac or local clients.
Do not use any existing WhatsApp connection or access private files/chats.

Discover each plugin and its actual runtime tool names. Call connection_health
with different non-sensitive migration nonces. Report full responses, including
account, nonce, status, mode and whatsapp_access, plus any isError value.
Expected: correct Person A/B identity, exact nonce, status ok,
mode pilot_read_only, whatsapp_access false.

Then follow the exact schemas and harmless fixtures at:
https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/synthetic-cloud-acceptance.md
Verify writes, retries, both upload/download SHA-256 values, cross-account
rejection, release and later expiration. Report actual evidence per account.
If tools are missing or denied, report the precise failure and stop that test.
Do not change permissions or claim production access is working.
```

## Acceptance and rollback

Record each separately for A and B: target Dot health result, discovered catalog,
synthetic small/multi-chunk file hashes, retry behavior, cross-account rejection,
release, later expiration and approval prompts. Repeat with the Mac powered off,
a pilot restart, and a Slack-triggered target Dot wake. Old synthetic IDs must
be unavailable after restart; new jobs must work. Confirm the target's own Slack
connection and wake routing—webhook delivery alone does not prove the intended
Dot receives and acts on it. Do not send a live WhatsApp test without explicit
owner approval for the account, destination and content.

If acceptance fails, restore the protected original four HA options and restart
only the pilot. Recheck source Dot health. Leave source keys/plugins valid until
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

Capture actual allowlists and policy references privately, then implement and
unit-test equal-or-narrower server enforcement before exposing live tools. Unknown
aliases, cross-account aliases and a successful synthetic write must never grant
recipient access. Preserve owner-authored invocation and edited-message routing,
account-qualified AUTO mappings, approved recipient scope and deduplication.
Dot memory/approvals are not proven portable; have the owner validate the new
Dot's scope instead of treating copied prose as authorization. Full production
migration remains gated by the implementation plan and explicit owner approval.

## Verified cloud milestone and next production gate

On 2026-12-04 Dot independently passed all 14 runtime tools, both account health
calls, 31-byte and 12,288-byte uploads/downloads with independent hashes, retries,
account isolation, double release and later expiry rejection, using its cloud
computer only. No WhatsApp access or permission changes occurred.

Full evidence: https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-synthetic-results-2026-12-04.md

Next-stage design: https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-production-stages.md

No live tools are enabled. The next proposed stage is read-only for one explicitly
approved source/time interval per account, after offline implementation and tests.
Do not treat synthetic writes as production authorization. Jobs currently vanish
on restart; durable metadata, uncertain-send reconciliation and large-file
transport require further implementation. 2 GB transfers remain unproven.

## Unreleased scoped-read candidate

Source now supports optional approved read scopes, disabled by default. This is
not deployed live access. Before configuring any scope, use the complete guide:
https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-read-activation.md
It lists every HA option, tool contract, limit, owner approval and rollback step.
Do not enter upstream credentials or enable scopes until the candidate build
and the owner-approved activation stage are ready.


## Unreleased text pilot candidate

Source now includes disabled-by-default text approval options and durable send
jobs. This is not enabled by the installed 0.0.5 deployment. Read the
[text configuration guide](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-text-configuration.md) for exact fields,
retry/unknown-outcome semantics and rollback. Live activation requires separate
owner approval after candidate validation; no recipient permissions are added.
