# Install WhatsApp MCP and connect a responder

**Choose a host first.** [Installation options](install-options.md) covers HAOS, Windows, Mac, Linux servers and Raspberry Pi 5 boot media. The following steps require a running Home Assistant OS installation.

**0.0.309 · Group writes disabled for every account.** This overrides all earlier group creation, participant addition and recovery instructions. Do not collect rosters, defer, resume, retry or use another route. Stale requests return `GROUP_WRITES_DISABLED` with `automatic_retry=false`. Explain the stop briefly. Approved group lookups and regular chat operations remain available.

**0.0.306 · [Document participant lists](owner-phone-pairing.md#group-requests-in-replies).** Omit the linked phone when preparing a new list. MCP also removes it from quoted documents and reports its original position. Verify the receipt. Keep the private owner start ID for [read-only recovery checks](owner-phone-pairing.md#resume-a-group-request) with `resume_request` and `status_only=true`. An ID alone never authorizes a retry.

**0.0.305 · [Resume a group request](owner-phone-pairing.md#resume-a-group-request).** If a technical issue blocks group creation or additions before dispatch, the assistant can use an eligible recovery ID. For issues on its side it must request deferral while the original command is active. The same assistant can finish that verified step within 30 minutes of the original WhatsApp message without another post. Older failures and uncertain deliveries remain closed.

**0.0.304 · [Group requests in replies](owner-phone-pairing.md#group-requests-in-replies).** Reply to a visible file, message or contact card in the same chat. In your reply, ask the assistant to create a group or add people and give the exact group title. Existing permissions and admin checks apply.

**0.0.303 · [Choosing a transfer mode](message-fidelity.md#choosing-a-transfer-mode).** The 2 MiB inline response limit is separate from the 2 GB original. Prefer advertised original paging. Older direct document readers can use exactly `alias`, `message_id`, `byte_offset` and `byte_limit` within client limits. Follow safe next steps and stop on denial or uncertain delivery.

**0.0.302 · Worker discovery.** Use this patch or later for the [existing group operations](owner-phone-pairing.md#add-people-to-an-existing-group). After each worker upgrade verify admin `GET /cloud-tools` and fresh responder discovery. If authenticated discovery fails, check the packaged worker revision before changing credentials. Keep grants unchanged.

**0.0.301 · [Add people to an existing group](owner-phone-pairing.md#add-people-to-an-existing-group).** For an explicit owner request use `owner_chat_request` with one exact target (`group_name`, `group_jid` or `alias`). For names, batch `resolve_group` then use its ready group ID, draft and numbers. Call `add_group_members` once. The linked phone must be a group admin. Report existing members and partial results. Never retry uncertain additions.

**0.0.300 · [Create a group by name or number](owner-phone-pairing.md#create-a-group-from-an-owner-message).** Review the full owner text. Use `owner_chat_request` → `resolve_group` for all names together when advertised. Clarify all ambiguities in one reply. Check the ready roster and pass `draft_id` and `participants` to `create_group` once. Numbers alone need no draft. Report partial results. Never retry an uncertain creation.

**0.0.298 · [One call for a known chat](agent-discovery.md#one-call-for-a-known-chat).** Use the authorized action directly. MCP checks the current grant in that call, including account-wide Write for new chats. Skip routine permission lookups. Verify the returned data or receipt and stop on denial or uncertainty.

**0.0.297 · [Owner requests](owner-phone-pairing.md#owner-request-permissions).** Home Assistant → WhatsApp MCP → WhatsApp accounts → View account → Chat permissions → Owner requests. All three switches default off. Only the dashboard can change them. Inspect with the current paired assignment and `paired_phone__route_check` with `include_owner_request_permissions=true` when advertised. Check fresh start permissions for `owner_chat_request`. Scheduling to another chat requires cross-chat, scheduling and Write. For [image and failure replies](owner-phone-pairing.md#image-and-failure-replies), use only the original synchronous finish. Require `image_reply_allowed=true` for a PNG.

**0.0.294 · [Standing text sends](agent-discovery.md#check-permissions-through-the-live-api).** Verify the resolved chat and current Write scope on a supported route. No extra recipient entry is needed for text under standing Write. Preserve the separate limits on paired phones, invocations and legacy grants.

**0.0.287 · [Dashboard enrollment](owner-phone-pairing.md#dashboard-enrollment).** With automatic enrollment and `include_enrolled`, linked dashboard accounts get their own invocation names and reactions. Refresh the account directory after linking. Verify the generation and SELF scope before use. Preserve existing permissions.

**Original files on 0.0.280.** Verify the live account-qualified tool contract and [direct file permissions](message-fidelity.md#send-any-file-through-2-gb). Confirm a private streaming client and [safe resume support](message-fidelity.md#resume-a-large-download) before relying on long transfers across execution steps. Tool availability can differ between hosted responders.

**0.0.255.** [Queue messages](multi-account.md#queue-messages) shows the status of each active request. [Video speech](voice-progress.md#video-speech) supports MP4 audio extraction through 45 minutes. Verify the local recognizer and both responder backups. Keep approved background reads separate from owner invocation progress.

**0.0.253.** [Dot seven-minute notes](voice-progress.md#dot-seven-minute-candidate) require the matching private adapter and both verified instruction copies. Only native Dot owner requests with the default window qualify. Grok and paired accounts retain their existing limits.

For 0.0.251 [original audio retrieval](message-fidelity.md#retrieve-an-original-recording), refresh the connector and check for `byte_offset` and `byte_limit` on `get_approved_chat_media`. Verify a complete synthetic transfer through the intended client before choosing a larger page size.

In 0.0.250, [ordinary Dot transcription](voice-progress.md#whole-voice-notes) keeps recordings through five minutes in one recognition job on the default staged route. Use the matching private worker and verify every page. Existing owner access and Grok behavior stay unchanged.

From 0.0.241 follow the [MCP owner reply decision](owner-phone-pairing.md#replies-on-an-enrolled-phone). With `owner_reply_policy=self_or_verified_write`, a verified paired owner start can return `owner_reply_scope=approved_chat` for one same-chat reply. Match the generation and event. Base SELF registration still governs pairing and does not grant history elsewhere.

Use this guide for the **single WhatsApp MCP app** on Home Assistant OS. The configuration below targets 0.0.230. Use the files for your installed release. Old gateway and individual account app guides describe earlier deployments.

| Your starting point | First action | Success looks like |
| --- | --- | --- |
| New HA and phone | [Link one phone](#link-one-phone) | The correct phone stays logged in after an app restart. |
| New Dot or Grok on working HA | [Replace a hosted account](#replace-a-hosted-account) | The replacement is configured and paused while the current bot serves. |
| Working connector, no automatic replies | [Connect the responder](#connect-the-responder) | A genuine owner request reaches the right chat once. |
| Both bots already working | [Check history readiness](#check-history-readiness) | The source has a verified database and both controllers can receive notices. |
| Switch appears stuck | [Diagnose the last successful step](#diagnose-the-last-successful-step) | Identify the exact job before taking action. |

**What you need.** HA admin access, an ARM64 or AMD64 host, an authorized phone with WhatsApp Linked devices, and a private place for credentials. Automatic replies also require a hosted agent with the necessary connector and event features, an administrator who can provision the worker policy, and a private MCP connection. Dot uses Slack events. Grok uses a webhook and a separate return connection. Neither requires the other for basic discovery. Check the hosted features in your own account before buying or configuring infrastructure.

## Link one phone

1. In HA, open **Settings → Apps → App store → Repositories**. Add `https://github.com/refaelsommer/ha-whatsapp-mcp`. Install **WhatsApp MCP**. Leave **Reserve existing accounts** off on a clean system. For migration, [preserve the original slots](../whatsapp_mcp/DOCS.md) before first start.
2. Start the app, choose **Open Web UI**, then **Add account**. Enter a display name. Scan the QR with **WhatsApp → Linked devices → Link a device**. Confirm the linked phone and **Logged in**. Treat the QR and the resulting session as private. Use **Settings** for English or Hebrew.
3. Record the actual account reference privately. Configure invocation names and optional reactions on the account. Verify edits with fresh messages. A name, a watched chat ID or a reaction alone gives no permission to read or reply.
4. Make an encrypted HA backup that includes the app. Verify it is available before changing routes or credentials. Enable automatic app startup in HA if required. Verify login survives restart. Stop here if you only need the local dashboard.

## Provision the private connection

The dashboard can link a phone before it has any cloud route. A technician must configure the following in **Settings → Apps → WhatsApp MCP → Configuration**. Stage and validate the settings together before restarting. A restart interrupts all workers. Keep the previous private configuration for rollback.

| Option | Value or source |
| --- | --- |
| `worker_cloud_policies` | JSON string keyed by actual slots. Each needs a distinct worker token, an account-bound native policy serialized as a string, and only approved capabilities. See the [SELF example](#self-profile-example). |
| `shared_cloud_routes` | JSON string containing a list of account routes with explicit tool names. Use the same references as the profiles. |
| `shared_cloud_enabled`, `automation_library_enabled` | Enable both for compound invocation handling, checkpoints and automation backups. Both default off. |
| `shared_cloud_token` | A new high-entropy upstream bearer, separate from the worker, tunnel, webhook and other connector credentials. |
| `shared_tunnel_enabled`, `shared_tunnel_id`, `shared_tunnel_runtime_key` | For the bundled Dot tunnel, obtain the ID and runtime key from the private tunnel provider. The client targets the app's loopback `/mcp` on 18120. Leave client authorization forwarding off for this shared-bearer setup. |
| `grok_discovery_token` | Only for Grok. See [connect Grok](grok-bot-install.md#2-connect-grok-to-the-existing-mcp) for the additional runtime credential and HTTPS route. |
| `context_service`, `owner_phone_pairing` | Optional private JSON strings. Omit until the respective prerequisites below are met. |

Keep secrets in approved private settings. Never put a real policy, QR, bearer, webhook URL, generation, message or phone identifier in source control, agent prompts or a support issue. Do not expose an internal listener directly to the internet. After restart check app logs, worker login, tunnel state and plugin discovery separately.

### SELF profile example

This is a **shape example** for one owner and one self-chat. Replace every angle-bracket field locally. Use the verified canonical SELF JID of the linked phone. Use the same value in every recipient, route and grant. The app cannot infer a trusted worker manifest from a display name. This example assumes the minimal native feature set with signed invocation reactions, no optional media or archive features. For [incoming video previews](message-fidelity.md#inspect-an-incoming-video), verify that this account already has the approved attachment reader.

First prepare this inner policy. Use the backend revision of the packaged worker, not the HA app version or your Git checkout. For the matching single-app build, check the replacement revision after the colon in [the Dockerfile](../whatsapp_mcp/Dockerfile) and the minimal signed-reaction catalog digest in [owner_phone_policy.py](../whatsapp_mcp/owner_phone_policy.py). Verify the actual worker build and tool set match before use. For any other feature set obtain its reviewed catalog digest. Choose an approved finite UTC time window and track expiry.

```json
{
  "version": 1,
  "account": "person-a",
  "backend_revision": "<verified-worker-revision>",
  "catalog_sha256": "<verified-catalog-sha256>",
  "approval_id": "<private-approval-reference>",
  "grants": [
    {"tool":"message_context","argument_scope":"constrained","arguments":{"chat_jid":["<self-jid>"]},"starts_at":"<start>","expires_at":"<end>"},
    {"tool":"typing","argument_scope":"constrained","arguments":{"chat_jid":["<self-jid>"]},"starts_at":"<start>","expires_at":"<end>"},
    {"tool":"send_message","argument_scope":"constrained","arguments":{"recipient":["<self-jid>"]},"starts_at":"<start>","expires_at":"<end>"}
  ]
}
```

For `worker_cloud_policies`, serialize the inner object once into the `policy` field, then serialize the outer object for the HA option. Use a private JSON editor or local serializer. Never paste credentials into an online formatter. The worker token uses 32–512 URL-safe letters, digits, underscores or hyphens. The independent notice key is 64 lowercase hexadecimal characters.

```json
{
  "person-a": {
    "token": "<unique-worker-token>",
    "policy": "<serialized-inner-policy>",
    "send_recipients": ["<self-jid>"],
    "cloud_write_preflight": true,
    "invocation_source_events": true,
    "invocation_reactions": true,
    "notice_edit_key": "<notice-key>",
    "invocation_routes": {
      "<self-jid>": {"automation":"personal-whatsapp-assistant","editable":false,"quote_required":true}
    },
    "signal": {
      "label":"PERSONAL_A",
      "invocation_names":"Example assistant,Example helper",
      "watches":{},
      "bot_token":"<slack-bot-token>",
      "channel":"<private-channel-id>"
    }
  }
}
```

For `shared_cloud_routes`, the matching native route is:

```json
[{"ref":"person-a","tools":["message_context","typing","send_message","invocation_start","invocation_finish"]}]
```

HA derives preflight and signed reaction grants and adds the finish-status operation. Do not publish internal helpers. The route includes real sending capability within its approved scope. Only attach trusted clients. For the Slack webhook alternative or a different publisher see [Slack setup](dot-slack-trigger-setup.md). A Grok-only signal profile can omit Slack credentials, but needs its own authorized webhook path before delivery. Keep a unique label per account. Recheck [scope and approval](authorized-users.md) before adding any other chat.

## Connect the responder

Start with one dedicated direct responder and a separate assignment listener. Keep the control listener reachable when the reply task is paused. The HA library stores definitions and checkpoints. The hosted account runs the tasks. Saving one does not install the other.

- **Dot** — Follow the [fresh Dot checklist and task instructions](fresh-dot.md). Verify the private plugin on the executing task and a harmless Slack wake before the first owner message.
- **Grok** — Follow the [Grok checklist](grok-bot-install.md#start-here-on-a-new-grok-account). Verify a harmless webhook ID in the actual routine and separately verify the runtime connector. Port 18122 discovery alone cannot execute replies. Check the [runtime verifier](../README.md#grok-runtime-access) on the trusted host. Never reuse Dot's bearer. For an authenticated `automation_assignments_changed` event, have an always-reachable controller fetch the live assignment. If the main Grok session alone owns activation, configure and verify the hosted parent wake and reconciliation path. An HTTP success alone proves no acknowledgment.

Use the live account prefix from `list_accounts({})`. Verify the designated automation key, routes and grants against the actual installation. Start with matching disabled definitions and [save and read back both copies](dot-automation-library.md#deploy-and-verify-each-automation-change). Only enable the approved owner of the route. Verify one fresh, unquoted SELF message with a distinctive harmless phrase, one reply, confirmed receipt and released lease. Test a second invocation separately. Do not use a real send to probe tool discovery.

## Optional local voice transcription

**Dot.** Dot receives audio and transcribes inside its own runtime. Refresh the hosted connector and verify [direct owner audio](message-fidelity.md#direct-listening-on-dot) with the synthetic clip before relying on it. Dot can use its own private Faster-Whisper. Do not call HA Whisper, a third-party service or an alternate archive route.

**Grok.** Configure [private local speech recognition](voice-progress.md#local-transcription-progress) and verify account-specific discovery. No HA Whisper invocation fallback.

After a restore, [verify the definition and reinstall dependencies](message-fidelity.md#back-up-and-verify-a-responder). With explicit approval, test a harmless quoted English recording longer than five minutes on an authorized route. Confirm recognition, any requested Hebrew translation, disclosure of gaps and the actual reply receipt separately. Use offline fixtures for denied access and expired leases.

## Check history readiness

**Clean-install limitation in 0.0.230.** A new system defaults to Dot. There is no selected SQLite history file simply because the phone is linked. The managed source backup requires an active file. The documented first import starts with an existing active Grok and its external database. It does not initialize a blank Dot source. If there is no selected source, keep the working responder and stop before switching. The repository still needs a supported first-database setup for that case. Do not create placeholder database files, edit the registry or force an acknowledgment. See [source selection](../whatsapp_mcp/context_service.py) and [switch prerequisites](../whatsapp_mcp/responder.py).

For an existing, authorized source, back up the app and verify the [initial export and managed return](context-handoff.md#ha-reader-for-both-responders). Example private `context_service` for a reviewed SELF-only dataset:

```json
{
  "managed":["dot"],
  "dot_start_context":true,
  "managed_grok_return":true,
  "managed_accounts":[{"account":"person-a","generation_stamp":"<current-generation-stamp>","self_only":true}]
}
```

Get the generation stamp from the effective responder's fresh authenticated assignment directory. Match the entire retained source to the approved account list. A wider file will fail. For explicitly approved full-account history use `self_only:false` for that account only. Preserve SELF-only routes. This example excludes additional phones by default. Never combine this example with standalone backup policies, external reader tokens or Grok self-report. Any eligible owner start on the shared connector can receive scoped context. Review that exposure with each affected owner.

**Optional in 0.0.238.** After establishing HA as the history service for both responders, follow [automatic history for linked accounts](context-handoff.md#automatic-history-for-linked-accounts) to include current and future verified routes. Keep the existing generation pins. This option does not seed an empty database.

- HA schedules [Grok backups](context-handoff.md#scheduled-grok-backup). For external Grok verify **Back up now** reaches `backed_up` and a new timestamp before relying on the timer. Set the interval in hours, e.g. 24. Zero turns it off. Dot writes directly to HA. After a managed return Grok must also use HA exclusively. Disable competing local writers and bot timers.
- Before switching, verify the incoming task can read current routes and perform a switch-bound acknowledgment. Check native backups and the reviewed pin set. Drain outstanding replies. Only the owner submits **Settings → WhatsApp responder → Switch responder**. Confirm the actual destination.
- Wait for **Sync complete**, then ask for the earlier SELF phrase without quoting it. Have the new bot answer a new question. Switch back and verify that answer by original bot and time. Repeat a switch to catch one-use restrictions. Verify after a restart. Log only sanitized results. A successful restore alone proves neither hosted recall nor a successful return.

## Signed feedback on an existing account

New paired SELF accounts already enable signed feedback. Audit older native profiles individually, including secondary account owners. Check the account’s own invocation routes and send window, then compare the original worker catalog against the pinned build before changing settings.

For a legacy media worker with no reaction reads, run `TestReviewAccountCatalogUpgrade` with private `WA_PRIVATE_CATALOG_INPUT` matching the original account, ordered media recipients, size, identity and preflight flags and original catalog digest. Use the verified `signed_only` digest for that profile. This variant registers the signed internal operation without reaction history. Never copy another account’s digest or key. Leave unmatched profiles unchanged.

From 0.0.286 the profile loader enables signed feedback whenever an owner invocation route exists, even for a legacy false or missing flag. It preserves an existing signing key. Without one it derives a dedicated key from the unique worker credential and keeps voice notice edits off. This does not replace catalog review. An unsigned catalog must be migrated before upgrade or the native worker will reject the changed tool set. Preserve existing grants and fixtures. Verify that only `set_invocation_reaction` is added to the effective grants, restricted to existing invocation chats and the four status emoji. Keep the operation private. Check for idle queues and transfers before restarting the app. Verify worker health, then compare a fresh source’s reaction receipts with handset display. Do not replay a request or re-pair a working phone.

## Diagnose the last successful step

| Symptom | Check first | Safe next step |
| --- | --- | --- |
| Phone logged in, no tools | Native policy, shared route, token, tunnel and runtime account | Refresh the correct plugin and recheck in a fresh hosted run. Do not rely on a fixed tool count. |
| Tools visible, no reply | Signal label, publisher, enabled subscription, account prefix, current grant and queue | Compare the event reference and receipt. A progress reaction is not delivery. Do not send a duplicate. |
| Switch disabled or no active database | Library, configured mode and verified active source | Resolve the missing prerequisite. A backup-only service cannot switch. |
| Backup or restore stopped | Source reachability, generation, complete file scope and latest verified slot | Follow [scope review](context-handoff.md#when-a-backup-needs-scope-review). Preserve the last good copy. |
| Restored, waiting for activation | Check notice delivery, actual listener run, pending job and controller decision separately | Follow [repeat activations](context-handoff.md#repeat-activations). No fixed revision. Managed completion can have `transferred=false`. Never manually acknowledge for the receiver. |
| Need to abort before acknowledgment | Review the exact original bot in **Cancel switch** | Confirm rollback, verify the new revision and original selection. Discard late events. If activation won the race, use a fresh verified reverse handoff. |
| Missing earlier replies | Check active binding and same-chat search before finish | Page by time, include assistant turns and disclose gaps. Never replay a send or reconstruct deleted text. |

## Replace a hosted account

Keep the working installation online. Inventory its [automation backups](dot-automation-library.md), unresolved actions, dependencies, authorized accounts, pins and history authority. Restore definitions disabled. Reconnect credentials privately and verify fresh subscriptions, worker bindings and runtime tools. An automation backup contains no linked phone session or SQLite database. A replacement HA host needs a separate encrypted app restore and current identity verification. [Restore a fresh bot](context-handoff.md#restore-on-a-fresh-bot). Never leave old and new schedules running together.
