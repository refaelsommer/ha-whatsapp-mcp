# WhatsApp MCP for Home Assistant OS

## Choose your setup

Start with **WhatsApp MCP**, the current multi-account app for Home Assistant OS (HAOS). New to Home Assistant? Choose your machine below. The guides cover first boot, phone linking and how to keep your assistant online.

| Your setup | Install today |
| --- | --- |
| Home Assistant OS already running | [Add this repository and install WhatsApp MCP](docs/install-options.md#existing-home-assistant-os) |
| Windows PC | [Install HAOS in a Windows virtual machine](docs/install-options.md#windows-pc) |
| Apple silicon Mac | [Set up HAOS with UTM](docs/install-options.md#mac) |
| Linux server or Docker host | [Run the HAOS VM and check Docker options](docs/install-options.md#linux-server-and-docker) |
| Raspberry Pi 5 | [Write boot media, start the Pi and enable automatic startup](docs/install-options.md#raspberry-pi-5-boot-media) |

**Always-on hosts** · Home Assistant OS on dedicated hardware, a Raspberry Pi 5 or an always-on server can keep WhatsApp MCP running when your laptop is asleep. Enable **Start on boot** in the app. If you use a VM, configure it to start with the host too.

**Without Home Assistant** · [Nexus AI Hub](docs/nexus-architecture.md) is the proposed parent application. The planned [Windows and Mac setup wizards](docs/install-options.md#desktop-setup-wizards) would install a local server and open its dashboard. The wizards, [Docker Compose stack and Pi 5 image](docs/install-options.md#standalone-nexus-roadmap) are still in planning. Home Assistant Container alone cannot install the current HAOS app.

Explore the proposed [AI assistants dashboard](docs/nexus-architecture.md#ai-assistants-dashboard) and [Nexus Memory examples](docs/nexus-architecture.md#everyday-memory-examples). See how [per-person permissions](docs/nexus-architecture.md#memory-permissions-by-person) would let a family share a trip date in [Memory Spaces](docs/nexus-architecture.md#memory-spaces) while keeping the original email private.

Already connected? [Connect your assistant](docs/fresh-install.md#connect-the-responder) · [Recover an existing setup](docs/fresh-install.md#replace-a-hosted-account) · [Feature guides](#feature-guides)

## Recent changes

**0.0.310 · [Trace a timeout](docs/agent-discovery.md#trace-a-timeout).** Report UTC, operation and X-MCP-Request-ID if available. A connection timeout leaves a write uncertain. Do not retry or switch routes.

**0.0.309 · Group writes disabled for every account.** This overrides all earlier group creation, participant addition and recovery instructions. Do not collect rosters, defer, resume, retry or use another route. Stale requests return `GROUP_WRITES_DISABLED` with `automatic_retry=false`. Explain the stop briefly. Approved group lookups and regular chat operations remain available.

**0.0.308 · Installed version.** Check the release under the WhatsApp accounts or Settings heading. For tool support, also check the connected client’s current catalog.

**0.0.307 · [Unavailable linked identity](docs/context-handoff.md#unavailable-linked-identity).** Managed history stays available for verified accounts. Stop work on an unverified account. Never change accounts or repeat an uncertain action after reconnection.

**0.0.306 · [Document participant lists](docs/owner-phone-pairing.md#group-requests-in-replies).** Omit the linked phone when preparing a new list. MCP also removes it from quoted documents and reports its original position. Verify the receipt. Keep the private owner start ID for [read-only recovery checks](docs/owner-phone-pairing.md#resume-a-group-request) with `resume_request` and `status_only=true`. An ID alone never authorizes a retry. Only on explicit admin approval of a verified legacy failed document addition may the original bot check its event reference as documented.

**0.0.305 · [Resume a group request](docs/owner-phone-pairing.md#resume-a-group-request).** If a technical issue blocks group creation or additions before dispatch, the assistant can use an eligible recovery ID. For issues on its side it must request deferral while the original command is active. The same assistant can finish that verified step within 30 minutes of the original WhatsApp message without another post. Older failures and uncertain deliveries remain closed.

**0.0.304 · [Group requests in replies](docs/owner-phone-pairing.md#group-requests-in-replies).** Reply to a visible file, message or contact card in the same chat. In your reply, ask the assistant to create a group or add people and give the exact group title. Existing permissions and admin checks apply.

**0.0.303 · [Choosing a transfer mode](docs/message-fidelity.md#choosing-a-transfer-mode).** The 2 MiB inline response limit is separate from the 2 GB original. Prefer advertised original paging. Older direct document readers can use exactly `alias`, `message_id`, `byte_offset` and `byte_limit` within client limits. Follow safe next steps and stop on denial or uncertain delivery.

**0.0.302 · Worker discovery.** Use this patch or later for the [existing group operations](docs/owner-phone-pairing.md#add-people-to-an-existing-group). After each worker upgrade verify admin `GET /cloud-tools` and fresh responder discovery. If authenticated discovery fails, check the packaged worker revision before changing credentials. Keep grants unchanged.

**0.0.301 · [Add people to an existing group](docs/owner-phone-pairing.md#add-people-to-an-existing-group).** For an explicit owner request use `owner_chat_request` with one exact target (`group_name`, `group_jid` or `alias`). For names, batch `resolve_group` then use its ready group ID, draft and numbers. Call `add_group_members` once. The linked phone must be a group admin. Report existing members and partial results. Never retry uncertain additions.

**0.0.300 · [Create a group by name or number](docs/owner-phone-pairing.md#create-a-group-from-an-owner-message).** Review the full owner text. Use `owner_chat_request` → `resolve_group` for all names together when advertised. Clarify all ambiguities in one reply. Check the ready roster and pass `draft_id` and `participants` to `create_group` once. Numbers alone need no draft. Report partial results. Never retry an uncertain creation.

**0.0.298 · [One call for a known chat](docs/agent-discovery.md#one-call-for-a-known-chat).** Use the authorized action directly. MCP checks the current grant in that call, including account-wide Write for new chats. Skip routine permission lookups. Verify the returned data or receipt and stop on denial or uncertainty.

**0.0.297 · [Owner requests](docs/owner-phone-pairing.md#owner-request-permissions).** Home Assistant → WhatsApp MCP → WhatsApp accounts → View account → Chat permissions → Owner requests. All three switches default off. Only the dashboard can change them. Inspect with the current paired assignment and `paired_phone__route_check` with `include_owner_request_permissions=true` when advertised. Check fresh start permissions for `owner_chat_request`. Scheduling to another chat requires cross-chat, scheduling and Write. For [image and failure replies](docs/owner-phone-pairing.md#image-and-failure-replies), use only the original synchronous finish. Require `image_reply_allowed=true` for a PNG.

**0.0.294 · [Standing text sends](docs/agent-discovery.md#check-permissions-through-the-live-api).** Chat or account-wide Write covers the verified text destination without separate worker enrollment. Preserve quote and signature rules. Check the receipt and never switch tools to retry.

**0.0.293 · [Owner chat activation](docs/invocation-triggers.md#owner-identity-and-first-chat-queue).** An account-wide Write grant supports on-demand activation. For a queued start, wait for MCP to wake the request. Never replay or request a duplicate grant.

**0.0.292 · [Action history](docs/multi-account.md#action-history-messages).** Filter by WhatsApp account and search by the recorded bot. A later switch preserves earlier labels. Never infer the executor from a template name or the current assignment.

**0.0.290 · [Action history messages](docs/multi-account.md#action-history-messages).** Open Action history on the responder dashboard to search verified requests and confirmed replies. Keep legacy rows metadata-only. Verify current chat access before and after reading the archive.

**0.0.289 · [Edited owner requests](docs/invocation-triggers.md#owner-identity-and-first-chat-queue).** On `state=superseded`, stop the old wake silently. Only the edit’s own authenticated wake can start it. Never retry or report a permission denial.

**0.0.288 · [Owner identity and first-chat queue](docs/invocation-triggers.md#owner-identity-and-first-chat-queue).** Use the current start’s `owner_name` for assistant attribution. On `state=queued` await a fresh MCP wake. Never retry or infer missing Write from a source verification failure.

**0.0.287 · [Dashboard enrollment](docs/owner-phone-pairing.md#dashboard-enrollment).** With automatic enrollment and `include_enrolled`, linked dashboard accounts get their own invocation names and reactions. Refresh the account directory after linking. Verify the generation and SELF scope before use. Preserve existing permissions.

**0.0.286 · [Owner reactions](docs/invocation-triggers.md#first-chat-receipt).** Every owner reply route uses signed MCP feedback. Check the invoking account’s own worker if markers are missing. Never add a second reaction or replay the request.

**0.0.285 · [Steer an active request](docs/invocation-triggers.md#steer-an-active-request).** Check the original owner fence with `invocation_steer` before finish and about once a minute during long work. Split [intentional waits](docs/invocation-triggers.md#interruptible-waits) at those checks. Drain verified steers in arrival order on the active task, even across waiting requests. Leave ordinary requests in FIFO order. Member workflows refresh their own rules. Never start another run or replay an action. MCP handles 👀 → 🤔 → ✅ on the steering message itself. Never add a bot reaction or extra send.

**0.0.282 · [Read receipts and poll results](docs/history-search.md#read-receipts-and-poll-results).** For an authorized direct standing read, request `include_read_receipts` or `include_poll_results` on `list_messages` or `search_history` only when advertised. Both default off. Preserve anonymous voting and report only observed evidence.

[WhatsApp Web features missing from MCP](docs/whatsapp-web-gaps.md)

**0.0.281 · [Intentional cancellation](docs/invocation-triggers.md#stop-or-continue).** On `state=cancelled` with `reason_code=cancelled_by_user`, stop silently. Discard the draft. The responder, parent and recovery agents must never retry, react, acknowledge or use a separate send. A rejected or uncertain finish never authorizes alternate delivery.

## Files and active requests

| Task | How it works |
| --- | --- |
| [Send an original file](docs/message-fidelity.md#send-any-file-through-2-gb) | From 0.0.280, one direct `write_approved_chat` route for PDF, ZIP, video or other files through 2 GB. Use current Write and permitted `send_media`. No separate Drive recipient list. Choose inline only if the whole request fits 1 MiB, otherwise stage with the account’s required caption prefix. |
| [Download the original](docs/message-fidelity.md#parallel-original-downloads) | Use standing Read or Write, a visible source and advertised `file_output=original`. Stream privately, up to three 5 MiB pages at a time on compatible clients. Verify every page and the complete file. |
| [Resume a large download](docs/message-fidelity.md#resume-a-large-download) | Grok can continue between execution steps after saving a complete batch. Keep the same transfer and window, return within 120 seconds and respect the original lease. A lost page, expired reader or restart ends this transfer. |
| [Monitor or cancel](docs/multi-account.md#file-transfers) | **Queues → File transfers** shows progress, recent speed and estimated time left for each stage. Confirm cancellation there or use [bot cancellation](docs/message-fidelity.md#bot-cancellation). Discard partials on cancellation. Verify sends by receipt even at 100%. |
| [Stop or steer](docs/invocation-triggers.md#stop-or-continue) | Remove your own qualifying reaction before final dispatch to stop the request. Use your configured name with `הסט` or `steer` to continue it, for example `רובי הסט גם מחר`. This does not resume a file transfer. |

**0.0.272.** Use [reply threads](docs/history-search.md#reply-threads) on the existing account-qualified `search_history`. Filter direct quotes with SQL `reply_to` or pass `thread_id` and one authorized chat for connected replies. Follow every cursor. Adjacent messages alone do not establish a reply.

**0.0.271.** Use [archive search](docs/history-search.md) to find older messages in approved chats with Hebrew text, filters or a restricted SQL SELECT.

**0.0.270.** [Invocation names](docs/invocation-triggers.md#name-boundaries) match standalone words. For example, `רובי,` works and `מרובים` stays silent.

**0.0.269.** [Read a quoted photo](docs/message-fidelity.md#read-a-quoted-photo) in a client that only shows text using verified JPEG or PNG bytes.

**0.0.268.** Reply directly to a video with the configured name and “summarize this video” or “סכם את הסרטון” to request a [summary of its speech](docs/voice-progress.md#explicit-requests) on a supported local responder.

**0.0.267.** The [mobile accounts screen](docs/multi-account.md#mobile-accounts) has a compact toolbar, searchable account rows and a settings gear. Tap anywhere on a row to open that account.

**0.0.266.** [Tool failures](docs/agent-discovery.md#authenticated-tool-failures) now distinguish a rejected operation from sign-in problems. If a checkpoint is unavailable, preserve saved progress and stop the affected run.

**0.0.264.** A [backup lookup](docs/dot-automation-library.md#missing-or-inaccessible-automations) can return `not_found` when no matching automation is visible. Check the requested key and the current library view before taking action.

**0.0.263.** In **Settings → WhatsApp responder → SQLite context**, check database health and recent activity at a glance. Adjust the interval and retention directly on the card. Choose a [saved snapshot](docs/context-handoff.md#review-a-restore) to compare message and chat counts before restoring.

**0.0.262.** Under **Settings → WhatsApp responder → SQLite context**, [choose how many snapshots to keep and preview a restore](docs/context-handoff.md#snapshot-retention-and-restore). The rolling 24-hour count includes stored user messages and assistant replies. Set up [optional database health alerts](docs/context-handoff.md#database-health-alerts) to monitor the database while the dashboard is closed.

**0.0.261.** Open **Settings → WhatsApp responder → SQLite context** for [live database health](docs/context-handoff.md#sqlite-context-health), storage, message counts and check time. **Verified snapshot** shows a separate recovery copy on the same HA storage.

**0.0.260.** [Worker read initialization](docs/agent-discovery.md#worker-read-initialization) distinguishes WORKER_READ_UNAVAILABLE from a login failure. Keep checkpoints unchanged on failed reads.

**0.0.259.** Check [activity metadata](docs/agent-discovery.md#activity-metadata) for first-use registration. With existing full account Read/Write, request the exact chat directly even if its alias is unsaved. For schedule replies, confirm reactions on included sources first, then send the authorized text. MCP applies the remaining shared reaction interval. Do not add a client sleep. Avoid per-group roster scans. Keep unknown group sizes pending and respect connector stop instructions.

**0.0.258.** Discover [active chat windows](docs/agent-discovery.md#active-chat-windows) before using `list_active_chats`. Verify incoming-only results, current permissions and cursor scope. Keep message reads separately authorized.

**0.0.257.** [Owner dispatch](docs/invocation-triggers.md#owner-dispatch) stops automatic repeats after confirmed transport acceptance. Verify timeout recovery, delayed claims and explicit resend separately.

**0.0.256.** Duplicate names and reactions now show a localized error inside the open dashboard popup. Verify correction without navigation with `tests/single_app/check_signal_browser.mjs`. Check [owner reaction ordering](docs/invocation-triggers.md#first-chat-receipt) on each linked account with delayed receipt workers. [Terminal transcription notices](docs/voice-progress.md#terminal-transcription-notices) require current authority and a compatible hosted schema. Leave the original job in control on duplicate starts.

**0.0.255.** [First chat receipt](docs/invocation-triggers.md#first-chat-receipt) covers names and reaction triggers. [Queue messages](docs/multi-account.md#queue-messages) shows the status of each active request. [Video speech](docs/voice-progress.md#video-speech) supports MP4 audio extraction through 45 minutes. Verify the local recognizer and both responder backups. Keep approved background reads separate from owner invocation progress.

**0.0.253.** [Dot seven-minute notes](docs/voice-progress.md#dot-seven-minute-candidate) require the matching private adapter and both verified instruction copies. Only native Dot owner requests with the default window qualify. Grok and paired accounts retain their existing limits.

**0.0.252.** [Local transcription progress](docs/voice-progress.md#local-transcription-progress) uses one signed owner notice and measured 5% steps. Check hosted availability before use. Preserve the existing single finish, current grants and responder assignment.

**0.0.251** supports [approved original recording downloads](docs/message-fidelity.md#retrieve-an-original-recording) up to **800 MiB**. Dot and Grok should verify 5 MiB pages on their respective connections using the synthetic probe. The file limit is independent of transcription duration. See [deployment and client verification](docs/multi-account.md#december-15-2026--approved-recording-retrieval).

In 0.0.250, [ordinary Dot transcription](docs/voice-progress.md#whole-voice-notes) keeps recordings through five minutes in one recognition job on the default staged route. Use the matching private worker and verify every page. Existing owner access and Grok behavior stay unchanged.

Link up to ten phones in one Home Assistant app. Start with one phone and one self-chat. Add automated replies, extra accounts and shared history only when you need them.

| I want to… | Start here |
| --- | --- |
| Install on a new HA system | [Install the app, pair a phone and configure the private connection](docs/fresh-install.md) |
| Set up a fresh Dot | [Copy the setup prompt and two task templates](docs/fresh-dot.md) · [Verify features](docs/fresh-dot.md#feature-acceptance) |
| Ask Dot about a Codex project | [Configure the optional private owner handoff](docs/dot-operating-guide.md#project-questions-through-codex) |
| Set up Grok | [Connect the webhook and runtime](docs/grok-bot-install.md#start-here-on-a-new-grok-account) |
| Add or remove invocation names or emoji | [Owner commands and same-chat member approval](docs/invocation-triggers.md) |
| Answer a reaction on a newly linked phone | [Paired SELF replies](docs/owner-phone-pairing.md#replies-on-an-enrolled-phone) |
| Give new phones isolated history automatically | [Enable managed account enrollment](docs/context-handoff.md#automatic-history-for-linked-accounts) in 0.0.238. Paired phones keep SELF-only access. |
| Replace an existing bot | [Recover the saved installation](docs/fresh-install.md#replace-a-hosted-account) |
| Fix a stalled switch or missing replies | [Diagnose by stage](docs/fresh-install.md#diagnose-the-last-successful-step) |

**Before switching** check [history readiness](docs/fresh-install.md#check-history-readiness). Installing the app does not create hosted tasks or seed a blank managed history database. The first managed import and a repeat activation have different requirements.

## Feature guides

| Task | Where to start |
| --- | --- |
| Transcribe or translate a voice note | [Compare the two workflows](docs/message-fidelity.md#transcribe-a-voice-note). [Dot](docs/message-fidelity.md#direct-listening-on-dot) receives verified audio and runs its own private recognizer. [Grok](docs/voice-progress.md#local-transcription-progress) retrieves verified audio and transcribes locally without HA Whisper. File acceptance does not establish recognition capacity. [Configure early status and separate download and transcription progress on Dot](docs/voice-progress.md). |
| Retrieve a recording for private processing | [Download approved audio](docs/message-fidelity.md#retrieve-an-original-recording) in 0.0.251. Up to 800 MiB per file, 5 MiB per page by default and at most. |
| Inspect an incoming WhatsApp video | [Read sampled video frames](docs/message-fidelity.md#inspect-an-incoming-video) for approved MP4 clips up to 800 MiB in 0.0.240. The attachment reader can report progress while HA prepares the preview. |
| Let an enrolled owner get replies in other chats | [Use dashboard Write permissions](docs/owner-phone-pairing.md#replies-on-an-enrolled-phone). MCP verifies each request and binds the reply to its source chat. |
| Add an account by QR | [Automatic enrollment](docs/owner-phone-pairing.md#automatic-enrollment) covers SELF-only delivery, the two invocation names and the new SELF route. |
| Update the active or incoming bot | [Account directory refresh](docs/owner-phone-pairing.md#account-directory-refresh) explains how to replace stale routes without changing pins. |
| Back up Grok without switching | In **Settings → WhatsApp responder → SQLite context**, choose **Back up now**. Verify `backed_up` and the new timestamp. [Schedule subsequent backups](docs/context-handoff.md#scheduled-grok-backup) in whole hours. Zero disables the timer. |
| Choose a backup scope | Compare [exact chats](docs/context-handoff.md#exact-standalone-backup-scope), [selected phones](docs/context-handoff.md#back-up-selected-phones) and [all linked phones](docs/context-handoff.md#dynamic-standalone-backups). |
| Replace a hosted bot | [Restore instructions, runtime and data](docs/context-handoff.md#restore-on-a-fresh-bot) separately. Verify the actual route and receipt before retiring the previous installation. |
| Check an approved group member’s context | [Authorized Users](docs/authorized-users.md#managed-group-history) separates recent WhatsApp messages from retained invocation history and describes the grant controls. |

**Backup-only mode** (0.0.219 and later) keeps the switch disabled. A successful backup does not authorize migration. A job reporting `scope_review` needs a [scope check](docs/context-handoff.md#when-a-backup-needs-scope-review) before another attempt. HA owns reactions, with 550 ms between an enabled ✅ and text dispatch. Confirm delivery by receipt.

**Optional in 0.0.220.** The [HA reader for both responders](docs/context-handoff.md#ha-reader-for-both-responders) takes over history reads and writes after the first managed return to Grok. HA verifies the selected database before [activation acknowledgment](docs/context-handoff.md#activation-acknowledgment). Check the [deployment evidence](docs/multi-account.md) before attempting a switch. For installations that keep Grok-local history, see [external worker verification](clients/README.md#private-grok-readiness-client).

WhatsApp reactions on existing messages are available on standing chat reads. Assistants should use the live tool schemas and returned fields when a request depends on a feature added after installation. [Reading shopping markers and other reactions](docs/message-fidelity.md#dashboard-reaction-reads)

<img src="whatsapp_mcp/icon.png" width="96" height="96" alt="Codex connected to WhatsApp through MCP">

The two migrated accounts share one tunnel. Dot independently discovered both account catalogs through one plugin. The [dashboard migration plan](docs/multi-account.md) records cutover and remaining acceptance checks.

Open **WhatsApp MCP → Open Web UI** to see your accounts and default responder. Select **Dot** or **GrokBot** for connection details, action history and searchable backups. The dashboard remembers English or Hebrew in the current browser. [Dashboard guide](docs/multi-account.md#dot-screen)

Fresh Grok install or migration: [setup sequence, live findings and backup verification](docs/grok-bot-install.md#start-here-on-a-new-grok-account).

**Before Dot or Grok takes over WhatsApp replies**, complete the [capability review and responder readiness check](docs/agent-discovery.md#before-taking-over-as-responder). Match the live tools to the saved routine and verify its HA backup. [Individual hosted API and permission checks](docs/hosted-permission-checks.md)

On an existing installation, load the private [shared AGENTS.md memory](docs/agent-discovery.md#shared-agentsmd-memory) with `automation_get({"key":"agents-md"})`. Use it and the target account’s alias dictionary for owner-confirmed chat names.

**Never assume a permission is missing.** For an authorized request, follow the required checks and try the relevant API. Report a permission denial only when HA explicitly returns one. See [how to interpret the live result](docs/agent-discovery.md#check-permissions-through-the-live-api).

See [switch and rollback confirmations](docs/context-handoff.md#confirming-a-switch) before changing responders.

## Start here for Dot and other AI agents

For Grok Bot, follow the [separate webhook and MCP installation guide](docs/grok-bot-install.md). It covers a Slack-free setup and identifies the required HA integration.

### 1. Recover a new Dot or AI agent on an existing HA system

Use the [Dot task templates and acceptance table](docs/fresh-dot.md) to check the recovered tasks without overwriting local approvals.

For a rehearsal, leave the original Dot running and stop after step 3. Keep the target’s operational schedules and handlers disabled. If the target cannot access the existing private plugin without replacing the production tunnel, stop and report the setup dependency. [Different-account and workspace setup](docs/cloud-account-migration.md#connect-a-target-workspace)

For a new Dot or Codex account, follow [shared chat permissions](docs/dot-operating-guide.md#shared-chat-permissions) before restoring automations.

1. In the authorized ChatGPT workspace, connect the new agent to the existing private plugin **WhatsApp MCP Connectivity**. The Home Assistant app hosts the server on the Pi. The plugin registration is private to the workspace; installing the GitHub repository in HA does not install a plugin in ChatGPT. Have the owner authorize the new agent or workspace where required. Discover the live tools, then call `list_accounts({})` to match saved account references with dashboard names and routing prefixes. Verify each required operation in the live catalog and check the automation library. Keep the existing HA app, paired accounts and tunnel in place. [First connection](docs/dot-operating-guide.md#first-connection-from-a-new-dot)
   Use the [agent discovery guide](docs/agent-discovery.md) to distinguish active account routes, invocation names, watched chats and operation-specific grants before recovering a saved binding.

2. Call `automation_list`. Read each saved definition, checkpoint and action record with the backup API. Verify revisions and digests, run restore validation, and identify missing dependencies or unknown cursors. Restore each automation into the new agent **disabled**. If its scheduler cannot create disabled entries, stage them offline. [Backup API and restore procedure](docs/dot-automation-library.md)
3. Reauthorize the new agent’s Slack and other required connectors. Match the saved workspace, channel, verified publisher and event filters. Prepare subscriptions and verify transport with a harmless signal while restored WhatsApp actions are disabled. HA keeps its publisher credentials. [Slack trigger runbook](docs/dot-slack-trigger-setup.md)
4. At the owner-approved handoff, stop the old executor, reconcile pending actions, copy the final checkpoints and transfer the leases. Verify the new executor owns each lease before enabling its schedules and subscriptions. An unknown outcome needs reconciliation before another send. [Executor handoff](docs/dot-automation-library.md#restore-rehearsal-and-handoff) See [schedule watcher checkpoints](docs/dot-automation-library.md#schedule-watcher-checkpoints) for future events, recurrence and interrupted updates.
5. Observe a normal scheduled run and a Slack-triggered run. Verify the intended account, action outcome and checkpoint advancement, then track each restored automation through normal execution. Save future definition changes and checkpoint every run. [Fresh-agent acceptance checklist](docs/ha-cloud-implementation-plan.md#fresh-dot-migration-acceptance-after-the-active-goal)

#### Copy this into a new Dot

```text
Set me up on the existing Home Assistant WhatsApp MCP system.
Read https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/fresh-dot.md and follow its existing-installation path and feature acceptance table.

1. In my authorized ChatGPT workspace, discover the private plugin named WhatsApp MCP Connectivity. If it is missing, tell me which workspace or connector authorization the owner must complete. For a different workspace, use the workspace setup runbook. Keep the existing HA installation and WhatsApp pairings.
2. Discover the actual runtime tool names. Use list_accounts to match each saved account reference to its tool prefix. Verify the read/write capabilities needed by each automation separately. Keep the accounts and approved chat scopes separate.
3. List the saved automations and read their definitions, checkpoints and outstanding actions. Validate each restore and stage its schedule or event handler disabled. Report missing grants, unavailable tools, unknown cursors and actions with uncertain outcomes. Never replay an uncertain send.
4. Verify the Slack connection, channel, trusted publisher and event filters using the Slack trigger guide. Test a harmless wake with WhatsApp actions disabled. Reauthorize any other required private connectors through their own setup flows.
5. Report which automations are ready and which need owner setup. Wait for the owner-approved handoff before activating schedules or subscriptions. Reconcile the old executor, transfer leases and verify that only one executor can send. Confirm execution and checkpoint advancement on normally authorized runs.
```

### 2. Full starter installation on a new HA system

Use the [installation guide](docs/fresh-install.md) and [Dot task templates and acceptance table](docs/fresh-dot.md). The steps below summarize the order.

1. In Home Assistant, open **Settings → Apps → App store → Repositories**, add this repository, install **WhatsApp MCP**, start the app and select **Open Web UI**. [HA app guide](whatsapp_mcp/DOCS.md)
2. Add each account in the dashboard and scan its QR code from WhatsApp’s **Linked devices** screen. Verify the account identity, then configure its invocation names, approved chats and intended operations. [Account dashboard](docs/multi-account.md) · [Invocation aliases and approval](docs/auto-chat-aliases.md)
3. Configure the shared secure tunnel and private plugin, authorize the agent, and discover the account-qualified tools from its cloud runtime. Verify the intended account’s connection. [Connection setup](docs/dot-operating-guide.md#first-connection-from-a-new-dot) · [HA configuration](whatsapp_mcp/DOCS.md)
   Set up and verify [standing chat permissions](docs/dot-operating-guide.md#shared-chat-permissions) before enabling schedules.
4. For event-driven automations, configure the HA Slack publisher and the agent’s receiving subscription, then verify a harmless wake. For large files, configure private Drive staging and validate a small transfer and cleanup first. [Slack setup](docs/dot-slack-trigger-setup.md) · [Drive file transfers](docs/2gb-file-send.md)

[PDF delivery with a shared Write grant, admission errors and safe recovery](docs/2gb-file-send.md#send-a-pdf-with-an-approved-chat-write-permission)

5. Enable the automation library, create the intended automations and save their definitions and checkpoints. Verify backup readback and create an encrypted HA app backup. If importing an existing library, follow the recovery checklist above before enabling restored schedules. [Automation library](docs/dot-automation-library.md)

For day-to-day use, consult the [operating guide](docs/dot-operating-guide.md), [tool schemas](docs/pinned-tool-reference.md), [capability inventory](docs/cloud-capability-parity.md) and [current implementation plan](docs/ha-cloud-implementation-plan.md).

### Deployment and acceptance

For dated rollout evidence see [migration status](docs/multi-account.md). For development see [local translations](docs/architecture-review.md#local-translations).

Historical checkpoint. The shared HA app was verified installed at **0.0.36** on December 6. Dot verified a 100 MB document send through private Drive on each account and a 2,000,000,000-byte send on Person A. For the 2 GB transfer, WhatsApp returned a receipt and the MCP reported Drive deletion. An independent December 5 check found all six staged Drive objects absent and both HA worker scratch directories empty. The December 6 interrupted 5 MiB transfer still requires separate reconciliation. [Independent cleanup evidence](docs/2gb-file-send.md#independent-cleanup-check-december-5) Each installation’s runtime catalog and owner grants determine which operations an agent can use. [Transfer evidence](docs/2gb-file-send.md) · [Deployment record and pending tests](docs/ha-cloud-implementation-plan.md)

### Earlier deployment and operator references

The earlier separate account apps, gateway candidates and Mac Python clients are historical deployment paths. Operators maintaining those systems can consult the [candidate release record](docs/cloud-candidate-0.1.36.md), [historical bounded media pilot](docs/cloud-media-results-2026-12-04.md), [large-file timing analysis](docs/media-transfer-budget.md), [offline invocation recovery](docs/cloud-invocation-recovery.md) and [unified cloud setup](docs/unified-cloud-setup.md).

This project uses [Stephan Meijer’s whatsapp-mcp](https://github.com/StephanMeijer/whatsapp-mcp) with account-specific extensions.

The sections below record installation background and version history. Historical
limits and pending checks describe those releases; use the guides above for the
current contract.

Two separate app slugs run independent archives, sessions and random credentials. The initial release is read-only, with group administration disabled and disappearing-message expiration enabled. Each account holder must authorize linking. Do not use on another person's account without their consent.

## Installation and status

The initial release was a local prototype; current releases use verified pre-built ARM64 and AMD64 images. It can be added to the HA app store if the repository is accessible to Supervisor. Install Person A first, start it, open its HA ingress panel, then scan its QR. Person B is independent. Neither app publishes an MCP port by default. Version 0.1.2 supports optional TLS-only port 8443 with an explicit local IP in tls_host and a persistent self-signed certificate. Obtain the public certificate via authenticated HA ingress at /certificate, pin it in the client, and keep the network private. Do not open the port to the internet or disable protection. The QR is shown through authenticated Home Assistant ingress.

The upstream MCP endpoint is /mcp with a per-install Bearer token kept in /data/mcp-token. Set a separately generated strong random token in the private HA app configuration if you need to provision a client; the adapter rejects tokens shorter than 32 characters. A secure private transport is required before connecting a client; no direct public endpoint is configured here. The HA ingress panel intentionally never displays the secret or proxies arbitrary MCP requests. Pairing and runtime behavior must be tested on HAOS before enabling a client route. Do not copy credentials or databases to Git.

Historical messages depend on the history returned by WhatsApp; historical attachments may no longer be downloadable. Image/audio behavior needs verification using harmless test files. The upstream archive persists messages in SQLite, and will require a bounded retention policy before production use. Automatic monitoring and invocation behavior require the optional configuration described below.

Version 0.1.3 adds opt-in write access restricted to an explicit recipient allowlist (JIDs or phone numbers). Leave sending disabled unless the account holder authorizes it. Group administration stays disabled. The upstream send-enabled mode includes other message actions such as read receipts and deletion; clients must restrict use to approved actions.

Version 0.1.4 builds the pinned upstream MPL-2.0 source with a download-only cap of 64 MiB. Sending remains limited to 16 MiB; size checks remain enforced. The source and exact patch are documented in the Dockerfile. Build may take longer on ARM64; runtime verification is pending.

Version 0.1.5 keeps the 64 MiB inline MCP response cap and supports a separate authenticated, TLS-only binary download route for files up to 800 MiB. The client must stream the response to disk rather than decode a giant JSON payload. Downloads use a private temporary directory, one large download per account at a time, and remove the temporary server copy on completion or on restart. Sending remains 16 MiB. WhatsApp availability and media expiry still apply. No new port, public endpoint, or permission is required. Runtime verification on HAOS is pending.

### Optional Slack event pilot (0.1.6)

The add-on can emit a fixed startup test and a generic, coalesced activity
marker to a Slack Incoming Webhook restricted to a private channel.
Both optional fields are empty by default. Configure only the authorized
account in the Home Assistant app Configuration tab:

- `slack_webhook`: the private Slack Incoming Webhook URL (password field).
- `slack_watch_chat`: an explicitly authorized direct WhatsApp chat JID.

The local read-only MCP query is scoped to that one chat. It scans every
five seconds, excludes outgoing messages, and coalesces notifications to
at most one per minute. Slack receives only `DOT-HA-TEST` or
`DOT-WA-ACTIVITY`, never message text, names, IDs, or media. This is a
pilot; keep existing polling until the receiver proves reliable. No
Slack secret belongs in Git, logs, or chat. Clear the optional fields
and restart to disable. Restarting does not replay old messages.

### Optional Slack activity signals (0.1.9)

The linked WhatsApp client's **live message event** supplies a canonical chat ID to a private local socket after the message is archived. History sync does not generate notifications. The add-on uses a constant-time lookup against the configured watch map (up to 200 chat IDs per account). It does not scan chat histories to detect activity. Only a configured label goes to Slack; neither chat IDs, phone numbers, message content nor media are sent to Slack. Outgoing assistant-signed messages are suppressed to avoid feedback loops; human messages from linked devices are eligible. Activity is coalesced at most once per minute, so a burst can produce a single signal containing several labels. Slack/Dot may apply additional delivery or automation rate limits.

Set `slack_watch_chats` to a JSON object of opaque labels and exact, authorized chat IDs in the add-on Configuration. For example (fictional IDs): `{"PROJECT":"12345@g.us","CONTACT":"123456789@s.whatsapp.net"}`. Keep the configured `slack_watch_chat` for an existing legacy label if needed. Configure a private Slack channel using the authorized `slack_bot_token` and `slack_channel` fields. Keep the map and downstream automation scopes aligned when adding or removing chats; update the configuration and restart, not the software version. A watch entry does not grant permission to send a message. The separate send allowlist is unchanged. The emitted format is `DOT-WA-ACTIVITY PROJECT,CONTACT` (labels sorted; no payload). Only trusted bot/channel events should be consumed, and the receiving automation must resolve each label against its own authorized job scope before reading anything.

Run `python3 -m unittest discover -s tests -v` with Python 3.11 or newer. The suite includes offline checks for the watch map and local socket routing. The [single-app workflow](.github/workflows/single-app.yml) runs additional worker and packaging tests on Linux.

### Personal and family message edits

Version 0.1.10 emits the existing content-free activity signal after a live
edit is successfully applied to the archive, for the explicitly configured
personal and family watch routes only. It ignores unknown routes, work routes,
history synchronization, failed/stale edits and assistant-prefixed outgoing
edits. The 60-second aggregation remains in effect. Message IDs, text and edit
timestamps remain in the private archive instead of being sent to Slack.

### Explicit personal assistant invocation (Person A 0.1.11)

In explicitly configured personal/family routes, a live owner-authored message
or a successfully applied edit containing the phrase "העוזר האישי שלי"
emits an additional content-free `DOT-WA-INVOKE LABEL` notification.
It is independently coalesced for five seconds; the existing 60-second
activity notification behavior and recipient permissions are unchanged.
Unknown and work routes are not included, and Person B is unchanged.
A notification is a wake-up hint, not authority to send or change permissions.

Person A 0.1.12 adds the optional `invocation_names` configuration field.
Set it to comma-separated literal names, such as `העוזר האישי שלי,דוט שלי`.
Whitespace around each name is ignored, matching is case-insensitive, and
empty entries do not match anything. An empty field disables only invocation
signals; the existing activity triggers and permissions are unchanged.
Restart Person A after saving the configuration.

Both Person A and B 0.1.13 support `invocation_names` and `account_label`.
The defaults in 0.1.14 are PERSONAL_A and PERSONAL_B respectively; the labels are editable
uppercase ASCII aliases. Invocation signals now carry both the account and
the configured chat alias, for example `DOT-WA-INVOKE PERSONAL_A SELF` or
`DOT-WA-INVOKE PERSONAL_B B_Y1`. Ordinary activity markers remain compatible with
existing subscriptions. Account B remains read-only in its configuration.
No message text, phone numbers or credentials are sent to Slack.

### Automatic invocation registration (0.1.16, Person A and B)

When you write a configured `invocation_names` literal in an unregistered direct
or group chat, the container creates a random, stable `AUTO_<24 hex characters>`
tag, saves the tag-to-chat mapping, adds it to the live watch map, and only then
sends `DOT-WA-INVOKE PERSONAL_A AUTO_...` (or the configured account label).
Slack receives tags only: no chat IDs, names, message text or media.
This replaces the unreleased `ANY_CHAT` fallback.

The same flow handles a successfully applied **owner-authored message edit**
containing an invocation name. Incoming messages, history synchronization,
failed/stale edits and assistant-signed outgoing messages do not register chats
or invoke the assistant. Matching remains case-insensitive and literal;
comma-separated empty names do not match. Empty `invocation_names` disables
invocation signals and automatic registration.

- Existing manual or automatic entries reuse their tag without registration or
  a disk write. Manual aliases take precedence for the same chat after restart.
- Automatic entries are stored privately in `/data/slack-watch-chats.json`
  (mode 0600), separately inside each account's persistent container volume.
  They use the same alias-to-JID shape as `slack_watch_chats` and are merged into
  the same active lookup. The HA Configuration field remains the manual list;
  the container does not rewrite Supervisor options.
- New entries take effect immediately, without a restart. Future ordinary
  messages use the existing `DOT-WA-ACTIVITY AUTO_...` mechanism. Ordinary edit
  activity retains the existing personal/family alias restriction, while
  invocation edits work for all registered or newly discovered chats.
- Registration is atomic and happens before Slack delivery. On registration or
  Slack failure, the pending invocation retries on the five-second dispatch
  interval; an already saved tag is reused. Pending delivery is in memory and
  is not replayed after a restart. A corrupt or conflicting registry disables
  the publisher with a configuration error rather than overwriting mappings.
- Invocation batches contain at most 200 tags every five seconds; activity
  batches contain at most 200 tags every minute. Automatic registration can
  extend a full manual watch map. A webhook or bot works with no manual watches.
  When both transports are configured, the existing bot preference remains.
- `allowed_recipients` and `allow_send` still control sending and are not changed.

**Receiver integration:** the Slack payload format is unchanged. A receiver
with a static alias map must also resolve the new `AUTO_...` tags from the
account's private automatic map, merged with its manual map. Slack does not
receive or resolve this mapping. Version 0.1.16 did not provide MCP alias resolution. Version 0.1.17 resolves
automatic tags directly in existing MCP tools; see the guide below. Do not infer permission to send from a watch entry.

**Historical rollout:** version 0.1.16 introduced this registration behavior and
required the normal app restart when installed. Subsequent chat registrations
required no restart. Use the current release and setup guidance above for present
installation decisions; preserve each app's persistent data and automatic tags.

**Validation:** local socket/webhook and registry tests cover save-before-send,
empty manual maps, tag reuse, persistence, ordinary activity routing, independent
accounts, malformed events, failed writes, corrupt files, retries and manual
alias precedence. The existing owner-authored edit hook feeds the same invocation
path. Live HAOS/WhatsApp/Slack delivery remains to be verified after installation.

### Direct MCP use of automatic tags (0.1.17)

The AUTO tag in the example is fictional. Substitute the tag from the actual account-qualified event.

Both accounts now accept registered `AUTO_...` tags directly in existing MCP
chat/recipient parameters. For example, Dot can call `list_messages` with
`{"chat_jid":"AUTO_0123456789ABCDEF01234567","limit":20}` on Person A.
The MCP resolves the tag privately, reads that chat, and returns the normal
result. Live registrations require no restart or reconnect. Unknown tags fail
explicitly; sending permissions and read-only configuration are unchanged.

The authenticated binary media route supports the same aliases. Existing
registry file ownership is migrated on startup so the unprivileged MCP can
read it, and new registrations preserve that ownership.

See [the complete alias contract and ready-to-paste Dot prompt](docs/auto-chat-aliases.md)
for supported parameters, examples, errors, permissions and testing details.
Update both HA apps to 0.1.17 before using the new MCP behavior.

### Invocation authorizes its recipient (0.1.18)

Owner-authored invocation messages and edits now automatically add that chat to
the **effective recipient allowlist** on both accounts before Slack delivery.
This supersedes the earlier watch-only registration behavior. The manual
`allowed_recipients` field remains intact; persisted invoked chats extend it
live. Existing automatic registrations also qualify after upgrading.
Manually watched chats keep their tag and are persisted on their first
invocation; already authorized chats require no additional write.

The global `allow_send` setting still controls whether sending tools exist.
An empty manual recipient list is now supported without permitting arbitrary
recipients. Status/group-admin restrictions and message-ownership checks remain.
No per-chat restart is needed.

The technical behavior above remains available. The original 0.1.18 Dot
instructions to skip all recipient questions are superseded by the 0.1.19
agreement below.

### One-time chat confirmation in Dot (0.1.19)

For a newly invoked chat without a saved approval, Dot asks the user for the
contact/group name and explicit permission to write there. It waits before
writing, saves the confirmation by account and chat alias, and then carries
out the request. Later requests in that approved chat do not repeat those
questions. Message and edit invocations follow the same flow; repeated events
while approval is pending should not produce repeated questions.

Automatic MCP registration still supplies technical recipient eligibility.
It is not proof of Dot approval. Dot owns the durable approval records and
respects denials and revocations; the MCP has no separate approval-state API.
Existing explicitly approved chats may reuse their saved approval.

The [Dot prompt and complete guide](docs/auto-chat-aliases.md#prompt-for-dot)
and embedded MCP instructions reflect this agreement. Update both apps to
0.1.19 for matching server instructions and give Dot the updated prompt.
Registration, alias resolution and backend sending permissions are unchanged.

### Typing indicator (0.1.20)
The write-enabled MCP exposes `typing`: `{"chat_jid":"<explicitly allowlisted chat JID>","on":true}`.
Call with `"on":false` when the response is sent or abandoned. This sends
WhatsApp's temporary typing presence only; it does not send a message or mark
messages read. The same recipient checks apply, and the chat must be explicitly
configured in the recipient allowlist (or self). Read-only accounts do not
expose the tool. The caller must only use it for an actual response being
prepared with the owner's authorization.

### Media limit correction (0.1.21)
Preserves the 16 MiB upload, 64 MiB inline download, and 800 MiB streamed download
limits. Oversize downloads consistently report a limit error whether detected
from metadata, actual file size, or the bounded file writer. The media tests now
exercise the correct inline and stream limits and are included in the build.

### Person B permission parity (0.1.23)

Person B now uses the same recipient policy as Person A 0.1.21.
This supersedes Person B 0.1.22's explicit-list-only restriction:
owner-invoked chats extend the effective recipient allowlist live, and an empty
manual list no longer forces the account into read-only mode when
`allow_send: true`. An empty manual list still does not authorize arbitrary
chats: only invoked recipients and the existing self-chat exception qualify.

The account-wide `allow_send` switch remains required, and Dot still obtains
and remembers one-time chat-name and writing approval. Typing retains its
shared explicit-recipient requirement. Person B keeps its own account label,
credentials, archive and registry. This release changes shipped code only;
it does not change live HA settings. Update Person B to 0.1.23 to use it.

### Same-chat reply context (0.1.24, Person A and B)

Both apps return an optional `reply_to` field on archived messages. It is the
opaque WhatsApp message ID of the message quoted by a same-chat reply, not the
quoted text. It works for text and media replies, including history messages
when supplied by WhatsApp. An edit keeps the original reply reference.

After verifying the invoking chat and owner-authored request, read the
original using the existing tool (with the same chat ID/alias):

```json
{"chat_jid":"<same chat ID or alias>","message_id":"<reply_to>","before":0,"after":0}
```

Call `message_context` with that input. Use `get_media` with the same chat
and original message ID only when relevant and authorized. If the original
is missing or deleted, report that it is unavailable; do not guess IDs or
search different chats. Older records may have no reply metadata until a
history replay supplies it. No new tool, authorization, or Slack payload
is introduced. The Slack marker still contains only routing labels.

### Pre-built images (0.1.25 and later)

Starting with 0.1.25, Home Assistant downloads the matching pre-built image
for each app and device architecture instead of compiling Go locally. The
first release was built on GitHub Actions and both ARM64 and AMD64 manifests
and their layers were verified accessible anonymously. Existing app options
and session storage are unchanged.

The **Build release images** GitHub Actions workflow builds Person A and
Person B on native ARM64/AMD64 runners, executes the existing Go tests
during each build, and publishes versioned multi-architecture images to
GitHub Container Registry. It takes a candidate version as input; the
distributed images contain source-built binaries, not WhatsApp session
data or local Home Assistant configuration.

Release order:
1. Update source and documentation on main; dispatch the build with the
   intended next version.
2. Confirm all four build jobs and both manifests succeeded. On first
   publication, make the two packages public using their GitHub package
   settings; verify anonymous pulls for both architectures.
3. Only then point each app config at its corresponding image name and bump
   both versions to the verified tag. Keep slugs and live options unchanged.
   Never reuse an existing image tag for different code.

Official reference: https://contributors.home-assistant.io/apps/guides/publishing/

### Large outgoing documents (0.1.26)

Both Person A and Person B now include a source-level `send_media.source_url`
implementation for documents up to 2,000,000,000 bytes. Large photos/videos use
`kind: "document"`; inline sends and native media retain their 16 MiB limit.
The HTTPS source streams into an immediately unlinked encrypted temporary file,
with no retained upload payload in the container or HA storage after completion,
failure, cancellation or process termination. Message metadata remains archived.

See [the tool contract, storage details and ready-to-paste Dot prompt](docs/large-media-send.md).
Release images for both accounts and architectures passed their build tests and
anonymous download/hash verification. Update both HA apps to 0.1.26 and reconnect
Dot to refresh its tools. A real 2 GB transfer and HAOS storage observation remain
unverified. Existing recipient approval rules remain unchanged.

Synthetic cloud test schemas and Dot handoff: [acceptance guide](docs/synthetic-cloud-acceptance.md). Gateway 0.0.5 supports explicitly approved, expiring self-chat read scopes; live writes and media remain absent.

Account migration / new Dot setup: [end-to-end account migration](docs/cloud-account-migration.md).

Cloud synthetic acceptance: [verified results](docs/cloud-synthetic-results-2026-12-04.md). Scoped live cloud reads also passed for both accounts: [read evidence](docs/cloud-read-results-2026-12-04.md). Next: [text pilot preparation](docs/cloud-text-pilot-plan.md), requiring separate explicit approval before live writes.

Candidate read setup: [explicit approval and activation](docs/cloud-read-activation.md). Disabled by default; not deployed.

For separate Codex sending permissions, see [Codex-only text destinations](docs/dot-operating-guide.md#codex-only-text-destinations).

For one-time or recurring read-only approvals, see [requesting bounded access to a named chat](docs/dot-operating-guide.md#requesting-bounded-access-to-a-named-chat).

Use **Chat permissions → Pending / Approved** to manage standing shared Read and Write grants. If an agent can read a group but cannot request sending access, see [read versus send permissions and missing cloud tools](docs/dot-operating-guide.md#when-reading-works-but-sending-needs-approval).

[How agents handle simultaneous invocations across accounts](docs/dot-operating-guide.md#simultaneous-invocations-and-queued-slack-wakes)

Version 0.0.82 adds **GrokBot → Automation backups** and **Settings → Active responder**. Both responders use the same portable automation library. Dot via Slack is the default. Configure and rehearse Grok before switching live delivery. [GrokBot setup and handoff](docs/grok-bot-install.md).

The home dashboard bell opens a **Pending chat approvals** popup. Its badge counts outstanding shared chat operations and unexpired named-read requests when the page loads or refreshes. Review the account, chat and operation before approving. An MCP rejection before request creation produces no entry.

**Settings → WhatsApp responder → Switch responder** starts the backup and verification process. Switch to Dot before revoking the saved Grok webhook.

A separate Grok discovery credential on internal port 18122 supports list_accounts, automation_list and bounded automation_get for selected restore records. See the [hosted Grok connector guide](docs/grok-bot-install.md).

For a hosted Grok inventory rehearsal, call `automation_list({"scope":"whatsapp"})` through the discovery connector. An empty argument object still lists all backup summaries. The filtered view selects current account bindings or declared `whatsapp` / `whatsapp.*` capabilities. It returns account prefixes, required and optional dependencies, saved enabled state, structured trigger metadata and checkpoint revision. Null means unrecorded. The responder flag is reported only for an explicit boolean in `extensions.designated_invocation_responder`. The inventory grants no execution or restore access.

For the approved paused restore trial, call `automation_get({"key":"<trial-key>"})` once per selected key on the Grok connector. Only the 12 selected, currently intended-enabled WhatsApp definitions are eligible. Read the full instructions, routes and structured triggers alongside `saved_trigger_details`. Use `ha_invocation_responders` for the configured HA route assignment per account. Missing native subscription details remain unknown. Keep routines paused and leave Dot active.

### Grok runtime access

An operator can promote the separate Grok trial bearer by moving its verifier from `/data/grok-self-trial.sha256` to `/data/grok-runtime.sha256` and restarting the app. The runtime uses Dot’s live catalog, account bindings and permission checks. The discovery credential stays read-only. Moving the verifier back and restarting restores trial scope. Credential changes do not enable routines. Grok receives the verified source text on a newly accepted start.

### Reviewing chat permissions

Open an account and select **Chat permissions**. Pending, Approved, their counts, and search use the selected account. The bell on **All accounts** combines pending requests from every current account. It refreshes when opened and checks its badge every 30 seconds while the dashboard is visible and the popup is closed.

### Which chat did this account send the most messages to?

Discover the account-qualified `rank_outgoing_chats` tool. It uses only the exact chat IDs in the active account-local message-read grant. Pass UTC Unix seconds `since` (inclusive) and `until` (exclusive). The result ranks the active archive grant’s chats by outgoing message count and includes ties. Counts include assistant sends and exclude deleted or expired records. Each chat is bounded by the grant’s latest-message limit. If any row has `limited: true`, describe the result as partial. Even complete interval coverage describes the observed archive only. Named-only read grants are outside this inventory.

For a different account, discover the paired read tool, for example `person_a_on_person_b__rank_outgoing_chats`. Pass the active source invocation’s `chat_jid`, `message_id`, `executor_token` and `epoch`, with `since` and `until` inside `target_arguments`. HA checks the directional Read or Write grant before and after the target read. Report the target account’s rows in descending count order and finish the original invocation in its source chat.

### Request chat access across accounts

For a cross-account chat permission, use the paired request_chat_permissions tool with the verified target alias and operations ["read"], ["write"], or both when requested and authorized. The owner approves standing operations in the dashboard bell until revoked. These requests have no message quota. The same-account bounded named-read workflow remains available separately.

A directional Read role allows read requests. Write also allows text-only and full Write requests. A pending decision appears in the global bell and under **the target account → Chat permissions → Pending**. Approval creates a shared target-account chat grant usable by its authorized clients; it is not exclusive to the requester. Only the HA dashboard owner approves, declines or revokes. Report the returned state in the original chat. After approval check the exact alias and live scope again. Never interpret a pending request as authorization.

Account → Chat permissions → Approved also shows active shared and named-chat approvals available through current directional account grants. Each delegated row identifies its target account and links to its approval controls. Expired or exhausted one-time reads drop out. This view includes eligible existing approvals regardless of which client requested them.

### Directional account permissions in 0.0.111

Choose a directional grant under the requesting account’s **Access to other accounts**. **Read · All chats** covers named archive reads across the target account. **Write · Approved chats only** uses existing target permissions. **Write · All chats** includes account-wide reads and supported writes as the target account. For a named chat resolve its target alias, then use paired list_messages or write_approved_chat. Use the originating invocation to finish the reply. All-chat access has no consumable message quota. Per-call limits and native worker capability checks still apply. Existing grants retain approved-chat scope until the owner changes them. Declining a pending chat request removes it; approving adds it to Approved.

## 0.0.112 · Standing chat access and live approvals

New chat requests offer Read or Write. Either allows reading the approved chat’s available HA archive across all dates. Write additionally allows the linked account’s supported chat writes. A requested message count sizes the result; it does not consume an allowance. Use the paired tool for a delegated account. Pass the returned next_cursor as before_cursor to continue a standing named read (up to 500 per page) until next_cursor is null. Deleted, expired or unsynced messages may be unavailable. Older limited grants keep their original scope until the owner approves standing access. The dashboard refreshes the bell, open inbox and account permission lists every five seconds while visible.

For one-chat and account-wide approvals and revocation, see [Choosing one chat or all chats](docs/dot-operating-guide.md#choosing-one-chat-or-all-chats).

Account dashboards also support [invocation reactions](docs/dot-operating-guide.md#invoking-with-a-reaction). Choose the emoji separately for each linked account.

Settings → **Automation assignments** shows which WhatsApp jobs follow the default responder and which stay pinned to Dot or GrokBot. See [ownership and handoff](docs/dot-automation-library.md#automation-assignments).

[Authorized Users](docs/authorized-users.md) describes the candidate dashboard and member invocation API, including rules, revocation and deployment requirements.

Authorized Users → Default Rules manages the selected account’s member defaults. View rules shows defaults and the full individual list. Edit rules changes only that grant. Existing group topics and individual restrictions appear together in the editor. Saving new defaults expires pending and preparing member invocations on that account. Authorization, source verification and origin-only reply checks remain server-enforced.

Hosted Grok now selects fresh invocations for every current dashboard member grant. The former single-grant and one-event options only preserve existing work during migration; they are no longer runtime allowlists. Account, chat, sender, roster, policy revision, expiry and responder assignment still apply. A new grant requires no webhook edits or restarts. The bot should evaluate each verified event using its attached rules, without a saved list of pilot groups.

Owner responders can check saved rules with the lightweight `automation_revision` tool. See the [automation library](docs/dot-automation-library.md) for cache validation.

0.0.174 adds optional durable queued owner replies with receipt polling, atomic lease release, compact reads and route activation wakes. See the owner invocation round trips section in the Dot and Grok operating guides.

See the [project structure](docs/architecture-review.md#current-project-structure) for the app and worker layout, and the [maintenance review](docs/architecture-review.md#bug-summary-for-the-handoff) for verified fixes, the legacy TLS issue and release checks.

For a new Grok account or HA installation, see [restore and verify SELF continuity](docs/grok-bot-install.md#restore-owner-self-continuity).


### Owner phone enrollment (0.0.200)

On 0.0.233, an accepted `paired_phone__invocation_start` with a fresh `event_ref` returns the verified current SELF owner’s `source_text` and `trigger_kind` (`new` or `edit`) even without managed history. A reaction is separate and cannot authorize pairing. Never retry start or search other accounts to fill missing text.

[Private setup and responder procedure](docs/owner-phone-pairing.md). Only use the discovered account-qualified `pair_owner_phone` for an explicit owner text request. The candidate supports approved chats. Only the invoking account’s verified SELF chat gets the QR. Every other origin gets a short notice after confirmed delivery. Never send a link or use another account. Enrollment is disabled until privately configured. With `include_enrolled` enabled, use `paired_phone__pair_owner_phone` only in the verified enrolled owner’s SELF with the same accepted invocation and current directory account reference and generation stamp. Never substitute another account. Never ask for a target number or slot in this mode. A linked phone needs a ready worker before the introduction. Live scan and reply acceptance are pending.
