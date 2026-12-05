# WhatsApp MCP for Home Assistant OS

<img src="whatsapp_mcp/icon.png" width="96" height="96" alt="Codex connected to WhatsApp through MCP">

One Home Assistant app manages up to ten isolated WhatsApp accounts. The two migrated accounts share one tunnel. Dot independently discovered both account catalogs through one plugin. The [dashboard migration plan](docs/multi-account.md) records cutover and remaining acceptance checks.

**Automation recovery:** [Back up all definitions, restore them disabled, and reconnect Slack](docs/dot-automation-library.md).

**New Dot setup:** Start with [First connection from a new Dot](docs/dot-operating-guide.md#first-connection-from-a-new-dot) for account selection, tool discovery, invocation handling, and file transfer. For event-driven operation, follow the [end-to-end Slack trigger setup](docs/dot-slack-trigger-setup.md).

Cloud migration remains in progress. Both accounts independently passed bounded
cloud read, text and 35-byte media upload/download tests; those historical grants
have expired. Full tool parity, physical HA cleanup, production media/recovery and
the invocation/reply flow with the Mac off still need acceptance. See the
[current engineering status and remaining gates](docs/ha-cloud-implementation-plan.md#current-engineering-and-remaining-gates)
and [recorded media results](docs/cloud-media-results-2026-12-04.md).

The newer [0.1.36 account / 0.0.14 gateway candidate bundle](docs/cloud-candidate-0.1.36.md)
is published and fully registry-verified, but is **not installed**. The account add-ons have since advanced to 0.1.40. Historical acceptance windows do not authorize
new live calls, and 2 GB synthetic storage tests do not prove 2 GB cloud transfers.
This candidate additionally supports explicitly configured v2 upload jobs
up to 24 hours; existing v1 limits and live policies are unchanged. See the
[large-file timing gate](docs/media-transfer-budget.md) before selecting limits.

The published candidate includes optional managed shutdown and durable
supervision. Activation remains default-off and uninstalled. The separate offline
invocation recovery/operator tools are not cloud tools or an automatic installer.
Git updates alone do not update HA images or Dot's approved tool inventory. The
[operator-only recovery guide](docs/cloud-invocation-recovery.md) is an offline
maintenance reference, not a set of cloud tools or permission for Dot to run them.

Unpublished source also includes an optional gateway review panel and
[operator preservation collection](docs/unified-cloud-setup.md#operator-preservation-collection-not-a-cloud-tool).
The collector compares bound Supervisor settings and explicitly inventoried
protected files without emitting their contents. Native synthetic checks exercise
file drift refusal through the rollout journal. These additions do not install
a panel, expose a new Dot tool or supply live deployment approval.

Experimental HAOS wrapper for [Stephan Meijer's whatsapp-mcp](https://github.com/StephanMeijer/whatsapp-mcp), pinned to 0.6.1. For authorized personal accounts only. Unofficial companion protocol may cause WhatsApp account restriction. No affiliation with WhatsApp or upstream.

## Start here — current behavior

**For Dot and other assistants: [read the operating guide](docs/dot-operating-guide.md).**
It documents Person A / Person B selection, exact local commands, discovery,
permissions, invocation aliases, text, media, cleanup and troubleshooting.

Installed account release: **0.1.40** for both accounts, with gateway
**0.0.8**. The owner-approved 35-byte cloud media pilot expired at
2026-12-04T14:02:47Z; [independent results](docs/cloud-media-results-2026-12-04.md).
Uploads and receipt-bound downloads passed for both accounts. Physical HA cleanup
acceptance remains pending. Legacy media support was introduced in **0.1.26**. Local client media support
also requires the updated Python bridge and `clients/media_args.py`; updating HA
alone does not update a client-side command list. Local PDF validation and
server discovery passed for both accounts; no media was sent during that check.
Both live HA endpoints expose the private Drive begin, commit and status tools. A real 2 GB cloud-to-WhatsApp transfer remains unverified.

- [Complete Dot operating guide](docs/dot-operating-guide.md)
- [Pinned tool inputs and complete schemas](docs/pinned-tool-reference.md)
- [Unified cloud setup and offline readiness checks](docs/unified-cloud-setup.md)
- [Always-on HA connection research](docs/ha-always-on-research.md)
- [Active implementation plan and acceptance tests for both accounts](docs/ha-cloud-implementation-plan.md)
- [Invocation aliases and one-time approval](docs/auto-chat-aliases.md)
- [Large-media protocol and storage contract](docs/large-media-send.md)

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

Tests: `python3 -m unittest discover -s tests -v` checks the watch map and local socket routing without contacting WhatsApp or Slack.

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
