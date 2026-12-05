# WhatsApp cloud gateway — Person A and Person B

This gateway connects Dot's cloud runtime to the two account MCP servers on
Home Assistant. It keeps account routes, credentials and tunnel identities
separate. The direct route transports permitted original MCP tools; it does not
reimplement each WhatsApp action or grant permission to use it.

## Current release and authorization status

The last verified installed migration baseline is gateway **0.0.8** with account
apps **0.1.30**. The reviewed **0.0.11 / 0.1.33** candidate is published and
registry-verified, but is **not installed** by publishing documentation or updating
this repository. Reinspect the actual installation before maintenance.

Both accounts independently passed bounded cloud health, read, text-send and
35-byte upload/download tests. The last live media grant expired on **December 4,
2026 at 14:02:47 UTC**. Those completed tests and old examples authorize no new
calls. Full tool acceptance, physical Pi cleanup, large cloud transfers and the
complete invocation/reply flow with the Mac off remain unfinished.

Start with:

- [One setup entry point](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/unified-cloud-setup.md)
- [Dot usage guide and reusable prompts](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md)
- [Current implementation status](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/ha-cloud-implementation-plan.md#current-engineering-and-remaining-gates)
- [Reviewed candidate and immutable images](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-candidate-0.1.33.md)
- [Remaining acceptance handoff](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-remaining-acceptance.md)

## Configure the direct cloud route

Configure Person A and Person B independently. For each row below, replace the
`person_a_` prefix with `person_b_` for the other account. Values come from the
verified account installation and approved tunnel configuration, never guesses
from a name or a copied credential from the other account.

| HA option | Meaning |
| --- | --- |
| `person_a_route_mode` | `direct` connects the tunnel to the account's scoped cloud MCP endpoint. `pilot` selects historical health/synthetic/pilot tooling instead. Mode selection is not permission to expand access. |
| `person_a_tunnel_id` | Existing approved tunnel identity for this account. Preserve it during migration. |
| `person_a_runtime_key` | Protected runtime credential permitted to use that tunnel. |
| `person_a_cloud_upstream_url` | Verified HTTPS URL of this account's cloud endpoint, not its legacy endpoint. |
| `person_a_cloud_token` | This account's dedicated cloud credential. Keep separate from legacy and other-account credentials. |
| `person_a_cloud_ca_pem` | Actual trusted account-server certificate/CA material used for TLS verification. Do not disable verification. |

Both account tunnel identities are required and must differ. The gateway opens
no mapped public port; its tunnel clients initiate outbound connections. Its
current app configuration does not grant Supervisor administration access. New
operator libraries in this Git project do not add such privileges to the gateway.

The account server owns the approved build/catalog-bound tool policy, recipient
rules, source restrictions and expiration. Configure only an approved policy
using the [scope documentation](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-production-stages.md).
The gateway cannot make an expired or denied policy valid. Existing Mac endpoints
and credentials remain separate and must not be used as silent fallbacks.

Enter secrets only in protected HA configuration. Options and backups may contain
credentials; never paste them into prompts, logs, source control or ordinary
command arguments. Pairing, new workspace connections and permission changes
remain owner-controlled steps.

## Register and verify the cloud plugins

Register each approved tunnel as a private plugin in the intended ChatGPT
account/workspace. Reuse the existing Person A and Person B plugin identities
when appropriate. See the [account/workspace migration runbook](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-account-migration.md)
for moving to another account without copying WhatsApp sessions or widening access.

Before any newly approved live test, refresh both plugin catalogs and individual
tool descriptions. Dot must report the actual runtime names, schemas, account,
phase, exact expiry and approved source/fixture bounds. If metadata is stale,
fix it before execution. Pausing/resuming Dot previously helped it see refreshed
metadata; that observation is not a guarantee or a replacement for checking.

Discovery is not execution. Use the fully specified, owner-approved packet from
the [acceptance handoff](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-remaining-acceptance.md).
Do not assume `connection_health` is exposed in direct mode: the original tool
is `connection_status` when granted. Neither a local process-health response nor
a connected tunnel proves that Dot can call the intended tools. Independently
verify both accounts from Dot's cloud runtime.

## WhatsApp tools and files

Use the [generated tool reference](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/pinned-tool-reference.md)
for original inputs/results and the actual discovered schema for the installed
build. Tool visibility depends on active cloud scope and backend capability flags.
A recipient allowlist alone does not restrict every read tool; directories, group
metadata and historical reads need their own explicit scope.

Original `send_media` can be transported directly when granted. It accepts one
source (`data`, server `path`, or public HTTPS `source_url`) and returns a message,
not a durable job. Dot's cloud-computer path is not a server path. After an
uncertain original send, do not retry automatically or switch APIs to resend.

The separately approved media-job path transfers bounded chunks from Dot's cloud
computer, with job IDs, status polling and release. Candidate v2 adds scoped
multi-file admission and recovery; it requires the corresponding installed
release and policy. Keep the original key after uncertainty. Download permission
is separate from upload permission. Verify actual bytes/hash and release payloads;
do not erase outcome ledgers. See the [media instructions](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md#6-send-files-from-the-cloud-or-legacy-computer).

A 2,000,000,000-byte outgoing document ceiling is not a demonstrated cloud
transfer capacity. Incoming job downloads currently have a separate 800 MiB
ceiling. Do not advertise two-way 2 GB support or infer physical storage cleanup
from a released job response.

## Installation, updates and recovery

The repository contains read-only inventory/planning libraries, a durable rollout
journal and a bounded executor. They are **not a live connected installer or
owner-consent UI**. Use the [installation design](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-installation-design.md)
and the supported HA administration flow until that integration is implemented
and approved. Do not give this gateway broader HA permissions to bypass the gap.

Before an approved restart/update, verify recovery, preserve exact account options
and tunnel identities, and prevent new work while active operations drain.
Unknown send outcomes must remain recorded. Recheck installed images,
configuration and account health after each component; a matching version string
alone is insufficient. Do not blindly repeat an update after losing its receipt,
or assume Supervisor supports arbitrary version pinning/downgrades.

## Historical pilot reference

Historical synthetic, bounded-read and bounded-text modes remain documented for
understanding the migration, not as current live instructions:

- [Synthetic acceptance and fixtures](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/synthetic-cloud-acceptance.md)
- [Bounded-read configuration](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-read-activation.md)
- [Bounded-text configuration](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-text-configuration.md)
- [Recorded bounded-media results](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-media-results-2026-12-04.md)
- [Archived complete pilot schemas and examples](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/33fd1d2/whatsapp_mcp_gateway/DOCS.md)

Do not replay those prompts, old time windows or receipt-bound calls. A new test
requires a current approved packet and matching runtime metadata.


## Background document sending (unreleased, disabled by default)

The prepared gateway exposes `send_file` and `file_send_status` only for an account
whose `person_a_file_enabled` / `person_b_file_enabled` is explicitly true.
Each account needs its own `_file_upstream_url` (private HTTPS `/mcp`),
`_file_token`, `_file_ca_pem`, and `_file_recipients` (comma/whitespace-separated
canonical addresses copied from its existing recipient allowlist). Do not put
credentials in prompts or source control. The upstream independently enforces
recipient authorization and the 2,000,000,000-byte document limit. There is no
pilot expiry for this explicitly enabled configuration; disable it to revoke it.
The tunnel must route to this gateway's account endpoint to discover these tools;
a direct route to the backend does not expose the gateway job tools.

For Dot, once deployed and verified:

1. Obtain a direct HTTPS download URL for the file. An ordinary private ChatGPT
   Library URL is insufficient: cookie-free download was tested and returned 401.
   A suitable external transfer route is still awaiting owner approval.
2. Call `send_file` with a unique `request_key`, an authorized canonical
   `recipient`, `source_url`, `file_name`, and optional `caption` / `mime_type`.
   Files are sent as documents. Do not embed large base64 or pass local paths.
3. Save the returned `job_id` with the account and poll `file_send_status` using
   that same account. `succeeded` includes the WhatsApp message ID.
4. If the begin response was lost, repeat the exact same request/key. Do not
   change the key to retry an uncertain send. `unknown_outcome` requires checking
   the recipient's actual messages before any further send. A second concurrent
   send in one account returns `failed_before_dispatch`; it has not been sent.
5. Remove the temporary source object after verified completion, using the
   approved storage route. The gateway stores no file bytes or source URLs;
   its existing ledger retains job identifiers, hashes and receipts. The account
   streaming sender owns temporary upload cleanup, which still needs live proof.

The background worker avoids the tunnel's 120-second request deadline; its
private upstream call has a one-hour limit. Neither these local tests nor the
2 GB code limit proves that a real 2 GB WhatsApp send works. Live tests from both
accounts, plugin discovery, and payload cleanup remain required before release.

### Open Web UI — connection status (unreleased)

Open the gateway app in Home Assistant and select **Open Web UI**. Refresh to
check the gateway process uptime and both WhatsApp sessions. Each card shows
the configured route and the result of a fresh connection_status call.
The dashboard uses the account's health HTTPS /mcp URL, token and pinned CA
(person_a_health_* or person_b_health_*), falling back to a configured file,
read or write connection. Missing or unavailable probes are labeled separately.
Uptime measures the local gateway process. Cloud connectivity requires a
successful call from Dot. The experimental setup-panel build keeps its setup UI.
