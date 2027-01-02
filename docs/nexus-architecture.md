# Nexus AI Hub architecture proposal

**Planning only.** The current package is WhatsApp MCP for Home Assistant OS. [Choose your installation](install-options.md) or [return to the README](../README.md). The architecture, tools and performance targets below are proposals. The standalone packages are still in planning.

Nexus would link each person to their own accounts, assistants and automations. A person could connect WhatsApp, Pocket and Gmail without granting those services to another profile. Integrate Grok and Dot first. Gemini and Claude would become options only after individual qualification. Dot represents OpenAI. Codex remains an interactive development chat.

Keep the existing WhatsApp service independently restartable. Preserve the current MCP endpoint, local live permission checks and receipts. Move automation management, scheduling, backups and assistant selection into Nexus progressively. Changes to bot assignments must invalidate old authority before enabling a new executor.

[Installation](#choose-the-installation-that-fits-the-host) · [Assistants](#ai-assistants-dashboard) · [Storage](#give-every-record-one-owner) · [Memory](#a-shared-database-with-private-search) · [Permissions](#memory-permissions-by-person) · [Memory Spaces](#memory-spaces) · [Interfaces](#what-each-integration-receives-and-returns) · [Recovery](#back-up-the-hub-and-restore-it-safely) · [Acceptance tests](#what-must-pass-before-release)

## AI assistants dashboard

Open **AI assistants** in Nexus and select a profile. Each provider card shows its connection state, verified capabilities and current assignment. These are illustrative states for one profile.

| Assistant | Provider | Example state | What the dashboard offers |
| --- | --- | --- | --- |
| Grok | xAI | Active | Review the active assignment and allowed integrations. |
| Dot | OpenAI | Standby | Check the available tools and preview the change of assistant. |
| Gemini | Google | Planned | Show qualification requirements and keep assignment disabled. |
| Claude | Anthropic | Planned | Show qualification requirements and keep assignment disabled. |

Before switching, compare the incoming assistant's supported operations with the profile's linked accounts, allowed memory spaces and active routines. Show any missing capabilities and affected tasks. Changing the assistant leaves the person's saved facts in Nexus. Each assistant needs its own authorization to retrieve them.

Wait for active work to finish, revoke the outgoing executor's authority and verify the new assignment before accepting work. Leave unavailable operations disabled. Preserve historical receipts and the identity of the assistant that performed each action.

## Delivery order

1. Measure the existing request path and rehearse an offline restore. Collect at least 500 comparable samples per operation and path under cold and warm conditions. Use fixtures for writes.
2. Build a portable core with a read-only WhatsApp directory, separate hub recovery and an optional HA shell. Pilot Pocket with one consenting profile. Verify authorized reads, cross-profile denial, cancellation and cleanup.
3. Validate the Linux bundle and guided Windows setup without HA. Qualify the Mac installer and a Pi 5 image separately.
4. Compare routine revisions and checkpoints in read-only mode, then move one idle routine at a time. Keep existing assignments and pause states until an explicit handover.
5. Only expand after matching or improving performance and verifying each provider. Pilot Gmail reads before adding any outbound mail.

## One hub across five setups

```mermaid
flowchart LR
  Admin["Dashboard"] --> Hub["Nexus AI Hub"]
  Hub --> Data["Profiles, grants, vault, memory and automations"]
  Hub --> Pocket["Pocket adapter"]
  Hub --> Gmail["Gmail adapter"]
  Hub -.->|Versioned assignments| WA["WhatsApp service"]
  Bot["Assigned assistant"] <-->|Authorized integration calls| Hub
  Bot <-->|Direct WhatsApp calls| WA
  WA --> Local["Phone sessions, chat permissions and receipts"]
```

Keep the same application, data model and admin screens. Only startup, login and secret storage depend on the host.

**Home Assistant OS**

Supervisor manages the app. Use protected admin ingress and preserve the existing WhatsApp data directory.

**Standalone host**

Windows, Mac, Linux or a dedicated Pi. A local admin account replaces HA login. HA features are optional.

**Nexus core**

Profiles, permission rules, assistant selection, schedules, memory and backups share one application. Use in-process calls and a durable local queue. Start without a separate message broker or database server.

**WhatsApp service**

Keep the Linux worker and its session files isolated. Preserve the direct MCP endpoint.

**Pocket and Gmail**

Load only configured adapters. Use separate credentials for each linked account.

**Assistant connections**

A provider adapter checks the tools an assistant actually supports before it takes a task.

**Home Assistant is optional. An identity is required.**

Nexus must run without a Home Assistant address, login or token. Every installation creates its own owner and keys. Pairing a device or linking a bot requires a separate decision.

## Choose the installation that fits the host

Today the repository ships WhatsApp MCP for Home Assistant OS. These Nexus distributions are proposed release targets.

| Setup | Path available today | Standalone plan |
| --- | --- | --- |
| Home Assistant OS | Install the existing WhatsApp MCP app from the repository on ARM64 or AMD64. | Add Nexus as a separate HA app. Reuse the installed WhatsApp service. Do not start a second phone worker. |
| Windows 11 x64 | Run Home Assistant OS in a supported VM if HA is acceptable. | First desktop pilot. A signed wizard installs a local server with a managed Linux runtime and optional startup service. |
| macOS | Use the official UTM route on a supported Apple silicon Mac. | A signed and notarized wizard installs the local server and manages its Linux runtime. Qualify Apple silicon first. Test Intel independently. |
| Linux server | Use an HAOS VM. The HA Container by itself has no app store. | Ship a versioned Docker Compose bundle, pinned amd64 and arm64 images, private networking and persistent volumes. |
| Raspberry Pi 5 | Write the official Pi 5 HAOS image to spare boot media. Install the app and enable startup. | Start with ARM64 Compose on a supported 64-bit Linux host. Later publish a signed, bootable Pi image with first-run setup. |

**Why use a Linux runtime on desktops?**

The existing worker checks the account user ID against the live socket in /proc/net/tcp. Preserve that check inside Linux. Do not remove it to make a native desktop build start.

## Desktop server lifecycle

The [Windows and Mac wizards](install-options.md#desktop-setup-wizards) should install a background server with the same private dashboard. Keep setup independent of HA and avoid requiring the user to configure Docker or a VM. Preserve the worker’s Linux identity checks inside a managed runtime. Validate the runtime separately on each supported OS edition and CPU family.

- **Install.** Check virtualization support, available space, ports and existing instances. Explain any required host approval and verify signed components. Never start a second worker for an existing account.
- **Start.** Offer automatic startup through a Windows service or an approved macOS background service. Keep the dashboard on loopback by default. Open the browser only after a local readiness check. Show a specific repair step if the service fails to start.
- **Verify.** Test closing the browser, signing out, rebooting, unlocking the credential store and waking from sleep. Distinguish startup before sign-in from startup at login. Display that distinction in the installer. Never weaken credential storage to start a locked integration.
- **Maintain.** Provide local status, start, stop and update controls. Preserve persistent data on uninstall by default. Rehearse rollback and restore without dispatching pending work twice.

## First boot on a PC, server or Raspberry Pi

The wizard and Docker deployment should produce the same protected local dashboard.

**Windows and Mac**

Check CPU, virtualization, runtime version, disk space and ports. Explain any prerequisites before installation.

**Docker server**

Check the release signature, image digests, writable volumes and available storage. Start the pinned stack.

**Pi 5 boot image**

Verify the image and target media. Warn before erasing. Generate fresh device keys on first boot.

**1   Claim this installation**

Start on loopback. For a headless host, display a one-time setup code on its local console and open setup through a private tunnel. Create an admin account, expire the code and store the recovery key separately.

**2   Connect a profile**

Create Personal A, select one integration, authorize it and confirm the linked identity. Start with all sharing disabled. Offer a read-only readiness check. Display missing bot credentials and unsupported features separately.

**3   Prove it survives**

Restart with no jobs running. Verify the same profile and data, then run a backup and restore rehearsal. Desktop sleep or logout may suspend service. Prefer an always-on Home Assistant host, server or Pi for unattended schedules.

**Release checklist for each package**

Keep persistent data outside replaceable containers. Preserve it on uninstall by default. Test offline startup, port conflicts, updates, rollback and host reboot before adding a download button.

## Give every record one owner

Use local SQLite files for separate lifecycles. Start with one memory file for the installation and one private space per person.

| Storage | Authoritative records | Write and recovery rule |
| --- | --- | --- |
| nexus_core.db | Profiles, identities, account links, grants, policy versions and bot assignments. | Commit policy changes and their outgoing notices together. Reject older revisions. |
| nexus_vault.db | Encrypted credential records, key version and rotation status. | Only the secret service can open them. Other tables hold references. Keys stay outside the files. |
| nexus_memory.db | Conversation turns, personal facts, shared spaces, source links and deletion records. | The memory service checks every query. Rebuild search indexes from permitted records. |
| nexus_automations.db | Definitions, versions, schedules, runs, task leases, approvals and action receipts. | Keep each job transition and its delivery intent in one transaction. Retain the original executor. |
| nexus_activity.db | Redacted timing, health and audit projections for the dashboard. | Bound retention and disk usage. Never infer delivery from a log or use logs to retry. |
| WhatsApp storage | Phone sessions, chat grants, messages, live invocations and send receipts. | Only the service writes here. Nexus references its IDs and requests authorized results. |

**Database boundaries**

Use short transactions and a single writer queue per file. Never hold a write lock during a provider call. Across files, persist the intent, apply it once by ID and reconcile interruptions. Do not assume a single atomic commit.

## How profiles, accounts and jobs fit together

Use opaque IDs for relationships. A display name, an email address or a phone number can change.

For example, Person A → Pocket connection → Recording 42 → private summary.

**Core links**

A person can own many connections. Each stores provider, external subject, generation, state and secret reference. Enforce one active binding per provider and external account within the installation. Delegate with a grant.

**Grant and assignment**

A grant names the person or space, bot, connection, action, resource, expiry and policy revision. An assignment selects the executor for a task. Both must be current. A new assignment cannot grant access.

**Memory and source**

Each item has one space, type, source reference, revision, created time and retention deadline. Index by space and time. Deduplicate by connection generation, source scope, event ID and item type.

**Job and action**

A job records task version, owner, original event, executor and lease epoch. Give each intended effect a stable action ID across retries and handoffs. Store the target, body digest and provider receipt against it.

**Enforce integrity on every connection**

Enable foreign keys inside each database. Validate external IDs and revisions at service boundaries. If a linked account changes identity, suspend dependent jobs and keep prior history separate.

## A shared database with private search

Cross-platform search combines sources a person may already read. Cross-person access requires a separate grant.

**Personal A**

Private WhatsApp turns, approved Pocket summaries and selected mailbox records.

**Family space**

Only approved facts or extracts. Membership can allow reading without allowing edits or further sharing.

**Personal B**

A separate private space. Access to a family event never grants access to the sender’s private inbox.

**Collect only what is needed**

Keep the canonical conversation history and reply links. Save new facts with source, visibility, confidence and expiry. Mark inferred facts as suggestions. A corrected fact supersedes the earlier version.

**Search within permissions**

Resolve the authenticated person, bot, purpose and audience before searching. Apply permitted spaces, account generations and source rules before ranking, snippets or counts. Recheck results before returning them.

**Share a minimum extract**

For example, the owner approves a school trip date for the family. Publish a separate dated fact without the email body or private link. Record lineage. If consent is withdrawn, hide the copy and purge derived indexes.

**Keep the first release small**

Retain FTS5 and test Hebrew with and without niqqud, quoted text and older pages. Index in the background. Add semantic search only after measuring its recall, privacy and resource use.

### How Nexus Memory helps

A user asks about a school trip. A Pocket meeting mentions 08:00 and a packed lunch. A Gmail notice gives a consent deadline. A later teacher message on WhatsApp explicitly changes the meeting time to 07:45. An authorized private brief can combine the lunch reminder, the corrected time and the deadline, with a source for each. It cannot claim that the user submitted the form without evidence. Conflicting or ambiguous updates need clarification.

Show the source history, corrections, visibility and expiry of each saved item. Forgetting a saved fact removes its derived entries and prevents automatic reimport of that item while leaving the original provider records intact. On a switch from Grok to Dot, a saved preference such as putting deadlines first is available only if the new assistant independently has access. Avoid loading unrelated memory on simple requests.

### Everyday memory examples

These fictional examples show how a single installation could serve several people.

- **Private meeting.** Person A approves a confidential Pocket summary for private memory. Grok can find it. After Claude qualifies, Person A can authorize Claude to use the same summary. Person B has no access by default.
- **Family trip.** An approved automation extracts the date and meeting point from a school email in Person B's Gmail. It publishes only those details to Family memory. When Person C asks “מתי הטיול של הילדים?” the assistant can cite the shared fact. The private email and its link stay hidden.
- **Summer plans.** For “מה סיכמנו לגבי החופשה בקיץ?” the assistant could combine permitted WhatsApp messages, Pocket summaries, Gmail confirmations, a linked calendar, Family memory and explicitly saved AI conversations. Cite the sources for each claim. A hotel receipt can confirm the dates while a draft train itinerary still leaves the departure time open.

### Memory permissions by person

Open **People → profile → Memory permissions**. Select a space, set the role and preview what the selected assistant can read or change. Shared access defaults to **Disabled**. This example shows the result after deliberate grants.

| Memory | Person A | Person B | Person C |
| --- | --- | --- | --- |
| Own private memory | Read/write | Read/write | Read/write |
| Family | Read/write | Read/write | Read |
| Parents’ | Read/write | Read/write | Disabled |
| Work | Read/write | Disabled | Disabled |

The first row refers to a different private space for each person. Person C can read the trip date but cannot edit it, open Person B's mailbox or search Work. Apply the intersection of person, assistant, purpose, source and destination permissions before retrieval, including semantic matches, counts and cached results. Revalidate before passing any excerpt to the assistant and again before sharing an answer.

### Memory on Raspberry Pi 5

Use a shared SQLite memory database with explicit owner and space IDs. Keep private and shared records separate from hub configuration, credentials and raw WhatsApp history.

1. **Index in the background.** Preserve source text. Normalize Hebrew for FTS5 so a search can match text with or without niqqud. Limit indexing work during live requests.
2. **Retrieve selectively.** Search the authorized subset. Supply only relevant excerpts and permitted source references. Keep local vector search optional and require the same access filters before ranking. If a search engine cannot enforce them, leave it off.
3. **Keep files outside SQLite.** Store large recordings, video and documents separately with access and expiry controls. Index only approved extracts, metadata and references.
4. **Export and restore one profile.** Export the person's authorized records and source references without another person's data or provider credentials. Stage restores privately, check ownership, deletions and current grants, then rebuild indexes. Rejoin shared spaces only under current permissions.

### Memory Spaces

**Future feature.** One installation can hold multiple personal accounts. Each account has its own profile, linked services and private memory. A shared space is a named collection of approved facts. Use a many-to-many membership table so a person can join multiple spaces with different roles. Never share a provider login by adding a member.

| Dashboard setting | Proposed behavior |
| --- | --- |
| Name and description | Give the space a purpose and a stable ID that survives renaming. |
| Members | Invite named accounts, designate an owner and support removal. |
| Read and write permissions | Assign rights per member. Keep sharing and administration separate. |
| Authorized assistants | Enable only named assistants and actions. Require both current user and assistant authority. |
| Integration sources | Restrict collection to approved account connections and resources such as one Gmail label or WhatsApp chat. |
| Retention | Set expiry per space and respect shorter deadlines on the source. |
| Automatic collection | Default off. Let the owner define filters and review suggested facts before publishing. |
| Backup and restore | Control the encrypted backup schedule and retention. Restore privately, reconcile deletion records and recheck grants before sharing. |

For example, Person B may read Family and edit Project Orion. Person C can read Project Orion without seeing Family. Scope queries, caches, exports, indexes and counts to the selected space. Require separate approval to copy data between spaces. Keep private source links hidden from members who lack access to the original. Invalidate cached access on membership changes.

Start with private memory. Enable shared spaces only after testing overlapping memberships, cross-space denial, source revocation, correction, expiry and restore. For businesses that require independent administrators and recovery keys, use separate installations until tenant isolation is implemented and verified.

## What each integration receives and returns

Nexus publishes one tool directory. Each adapter declares its version, scopes, limits, supported results and health checks.

| Component | Input and transport | Output and boundary |
| --- | --- | --- |
| Dashboard and HA | Admin login via local HTTPS or HA ingress. Use a separate optional HA connection for device actions. | Profile and policy revisions, redacted health, change receipts. No device access follows from dashboard login. |
| WhatsApp | Authenticated MCP calls reach the existing service directly. A private channel delivers versioned policy changes. | Account-scoped data, invocation state or a send receipt. Acknowledge policy updates before enabling new assignments. |
| Pocket | A scoped tool call selects a linked connection. The adapter uses that account’s Pocket API token over HTTPS. | Recording references, authorized summary or private audio stream. Keep temporary URLs inside the adapter. |
| Gmail | Use OAuth per mailbox. Search first, fetch only selected messages. Track a separate sync cursor per mailbox. | Return minimal fields with source IDs. A read grant never permits sending. Leave outbound mail off in the pilot. |
| Assistant providers | Send only the task context allowed for this provider. Bind all subsequent calls to its authenticated identity. | Receive a proposed answer or tool request. Enforce permissions locally before effects. Never accept a model’s claimed identity. |
| Schedules and events | A timer or verified provider update enters the durable inbox. Store a unique event ID and connection generation. | Return acceptance after durable storage. Workers claim jobs by lease. Checkpoints advance after verified outcomes. |

**One adapter contract**

Use direct module calls inside Nexus. Across services, authenticate both ends and reject unknown versions. New integrations implement discovery, authorization, execution, cancellation, health and result validation.

## One request, one trace, one clear outcome

This proposed internal example uses fictional IDs. Existing WhatsApp tools keep their public arguments and responses.

**Request after authentication**

```json
{
  "v": 1,
  "request_id": "req_72",
  "job_id": "job_8",
  "action_id": "act_3",
  "connection_id": "pocket_a",
  "generation": 4,
  "policy_rev": 12,
  "operation": "pocket_get",
  "input": {
    "recording_id": "rec_42"
  },
  "deadline_ms": 10000
}
```

**Successful scoped read**

```json
{
  "v": 1,
  "request_id": "req_72",
  "action_id": "act_3",
  "state": "succeeded",
  "data": {
    "summary": "Call moved to Monday."
  },
  "source_ref": "rec_42",
  "next_cursor": null,
  "elapsed_ms": 224
}
```

**Trusted fields**

Derive identity and policy from the authenticated task. Check the input schema and original deadline. Use a fresh request ID per attempt and preserve the action ID.

**Failures and paging**

Return a code, safe reason, next step and retry policy. Bind opaque cursors to profile, generation, filters and grant. Recheck on every page. Keep credentials private.

**A successful read cannot confirm a send**

A write needs its own target, action ID and receipt. A timeout after possible dispatch returns uncertain with automatic retry disabled. Keep the original reference for reconciliation.

## From a Pocket recording to a WhatsApp reply

Example request  /  “Summarize my latest Pocket recording here.” Assume the owner has already connected both services.

**01    WhatsApp accepts**

Verify the owner, chat and active bot. Issue the original invocation lease and carry its deadline through the task.

**02    Nexus selects**

Match the owner to an authorized Pocket connection. Ask for the account if more than one is eligible.

**03    Pocket reads**

Request the newest permitted recording by time. Retrieve only the summary when that is sufficient.

**04   Check the audience**

Permission to read Pocket does not authorize disclosure in a group. Check the destination and sharing policy before sending content to a model or chat. If approval is missing, pause without posting sensitive details.

**05   Reply once**

Use the existing WhatsApp finish operation with the original lease. Recheck scope and cancellation, record the exact send receipt and release the task. Use a generic explanation on denied reads if a reply remains authorized.

**06   Leave minimal data**

Delete temporary media and URLs. Record outcome, duration and IDs without the transcript. Only retain a summary in memory when its own retention and sharing policy permits it.

**Audio follows a separate path**

When audio is requested, stream bounded chunks with backpressure, verify length and available hashes, then clean up. Apply the smallest supported limit across source, client and destination before starting a transfer.

## Handle a failure without sending twice

Persist the intended action before dispatch. A crash between a provider accepting it and the local receipt leaves an uncertain result.

| State | Decision | Next step |
| --- | --- | --- |
| Received | Deduplicate by provider, connection generation and original event. Reject invalid input before creating work. | Store the job and its pending work together. An identical event returns the original status. |
| Ready | Validate current grants and the single executor lease. Keep queues bounded per person and connector. | Reserve capacity for replies. Delay background jobs under load. Return a retry time only for safe reads. |
| Dispatching | Commit the action record and body digest. Check lease epoch, current policy and stop state before the external call. | Send once. A duplicate action with different content is a conflict. A restarted worker consults the existing record. |
| Succeeded | Link the provider receipt to the exact action and destination. Mark the job complete with its checkpoint. | Publish the status from the stored event. A repeated status request returns the existing outcome. |
| Cancelled or denied | Stop unclaimed work on cancellation, revocation or expiry. Block new effects and discard temporary data. | Acknowledge intentional stops silently. Never promise a confirmed external action was undone. |
| Uncertain | A write may have reached the provider. Keep its action ID and freeze automatic delivery. | Check only supported receipt or status evidence. If unresolved, flag for review. Never send again to find out. |

**Make recovery observable**

Trace queue time, adapter time and response write separately. A socket write alone cannot establish client receipt or delivery. On loss of current authority, pause affected actions even if the task is still running.

## Keep credentials outside assistant memory

The hub owns connections and grants. Each adapter gets only the access it needs for the current operation.

**Enroll privately**

Enter a Pocket key in the protected admin UI. For Gmail, use provider consent. Verify the account before saving.

**Use by reference**

The bot sees a connection ID and approved results. Only the adapter can request use of its secret for that account.

**Revoke promptly**

Disable the connection, invalidate cached access, stop work and revoke the upstream grant where supported.

**Protect stored secrets**

Use an established encryption library with authenticated encryption and a versioned key per connection. Bind the ciphertext to tenant, connection and version. Protect the wrapping key independently of the database.

**Choose a host key store**

Use the OS key store through a restricted desktop helper where available. For servers, mount a protected key separately. Require an independent recovery key. Explain the limits of unattended unlock on a stolen host.

**Prevent disclosure**

Restrict connectors to their provider domains. Treat mail, transcripts and attachments as untrusted data. Redact errors and telemetry. Never export token values, raw media URLs or phone sessions with automation definitions.

**Rotation test**

Replace the credential, verify the linked account still matches and revoke the old key. If the identity differs, stop and require a new binding. Test that a disabled bot cannot continue an in-flight transfer.

## Back up the hub and restore it safely

Offer a routine export for portability and an encrypted recovery set for rebuilding a host. Keep phone recovery separate.

| Step | Required action | How to verify it |
| --- | --- | --- |
| 1   Select scope | Export automation versions, schedules, bindings and checksums without secrets. For host recovery include the core, vault, memory and automation databases. | List exclusions and external dependencies. Rebuild views. Exclude active leases, temporary files and login sessions. |
| 2   Take one snapshot | Pause new mutations and drain writes. Use the SQLite backup API on each file while the barrier holds. Record a common set ID, schema versions, revisions and hashes. | Release the barrier promptly. Reject incomplete sets. Use WhatsApp’s own service to snapshot its separate data. |
| 3   Protect the set | Encrypt for a separately held recovery key. Authenticate the manifest and store a protected copy off the host. | Read back and verify integrity before pruning. Bound retention by age, count and disk budget. Keep a last verified copy. |
| 4   Restore offline | Start with delivery disabled. Validate the manifest and keys, restore to a new directory, migrate and run integrity and foreign-key checks. | Compare counts, hashes, owner links and schedules. Revalidate consent, revocations and deletions against current state. If unavailable, keep access disabled. |
| 5   Return to service | Invalidate old leases. Reconnect accounts individually. Keep restored routines paused. Reconcile pending sends and preserve completed receipts. | Run a read-only preview, then activate one confirmed executor. On failure return to the prior data directory with outbound work paused. |

**Recovery drill**

Rehearse on an empty host with a missing key, a corrupt set and an older snapshot. Confirm that revoked data stays hidden, phone links remain isolated and no scheduled send runs twice.

## Move the existing context without losing history

Copy and compare in read-only mode. Switch one responsibility at a time with an explicit rollback point.

**Current WhatsApp history**

Keep the account and chat ID, event reference, original bot, reply links, deduplication records and coverage gaps.

**Nexus memory**

Map each verified source to its owner and private space. Keep raw WhatsApp records under the service’s control.

**Automation history**

Retain revisions, paused state, schedules, checkpoints, executor identity and original receipts when moving definitions.

**1   Map and compare**

Keep the existing v5 context schema intact. Import only authorized references and selected facts into a new schema. Rebuild search. Compare per-account counts, sampled thread links, source digests and denied queries.

**2   Expand assistant support**

The current execution-history constraint and assignment logic recognize Grok and Dot. Migrate to a validated provider registry before adding Gemini or Claude. Preserve the historical executor. Dot is the OpenAI responder.

**3   Hand over idle work**

Record a final change boundary, drain writes and check the delta. Retire the prior writer before starting the new one. Keep an independent rollback copy. Never restore an old lease or replay a job with an unresolved outcome.

**A release must preserve existing permissions**

Test mixed accounts, a relinked phone, a disabled connector, downtime, concurrent stop and handoff. The existing prohibition on WhatsApp group creation and participant changes remains in force.

## What must pass before release

Keep the current service available until the candidate passes these checks on the intended host.

**Latency and throughput**

Keep ordinary WhatsApp requests at zero added network calls. Target 20% faster median reads and simple replies. Require no regression in p95, timeouts or throughput under load. Compare cold and warm paths separately.

**Scope and delivery**

Test two private profiles and one shared space. Revoke access during a read and a write. Inject duplicate events, cancellation and lost responses. Verify one authorized effect or a clear unresolved result.

**Install and recovery**

Pilot the server bundle and Windows setup first, then qualify Mac and Pi 5 hardware. Test fresh installs, clean removal, interrupted upgrades, reboot, offline restore and rollback. Verify each bot with its own real tool catalog.

### Existing implementation

- [Home Assistant app manifest](../whatsapp_mcp/config.yaml) and [worker connection checks](../whatsapp_mcp/worker_http.py)
- [Context schema](../whatsapp_mcp/context_v5.sql) and [handoff checks](../whatsapp_mcp/context_handoff.py)
- [Assignment rules](../whatsapp_mcp/assignments.py) and [automation state](../whatsapp_mcp/automation_state.py)

### Provider documentation

- [Pocket API](https://docs.heypocketai.com/docs/api) and [temporary audio URLs](https://docs.heypocketai.com/docs/api/recordings/get-audio-download-url)
- [Gmail authorization scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)
- [Home Assistant app configuration](https://contributors.home-assistant.io/apps/reference/configuration/)

### Technical references

- [Windows VM](https://www.home-assistant.io/installation/windows/)
- [Mac VM](https://www.home-assistant.io/installation/macos/)
- [Linux VM](https://www.home-assistant.io/installation/linux/)
- [Raspberry Pi 5](https://www.home-assistant.io/installation/raspberrypi/)
- [Docker on Windows](https://docs.docker.com/desktop/setup/install/windows-install/)
- [Docker on Mac](https://docs.docker.com/desktop/setup/install/mac-install/)
- [Compose on Linux](https://docs.docker.com/compose/install/linux/)
- [Docker storage](https://docs.docker.com/engine/storage/volumes/)
- [SQLite backup](https://sqlite.org/backup.html)
- [WAL transactions](https://sqlite.org/wal.html)
- [Full-text search](https://sqlite.org/fts5.html)
- [Foreign keys](https://sqlite.org/foreignkeys.html)

**Suggested first milestone**

Run a read-only Pocket pilot and compare WhatsApp timings with the same machine under load. Publish a standalone download only after its platform passes a clean setup and recovery drill.
