# Automatic chat aliases — Person A and B

## Contract

An owner-authored live message or successfully applied edit containing an
`invocation_names` literal registers an unknown chat before emitting:

The AUTO tag in the example is fictional. Substitute the tag from the actual account-qualified event.

```text
DOT-WA-INVOKE PERSONAL_A AUTO_0123456789ABCDEF01234567
```

The account label can be customized. Multiple aliases may be comma-separated.
Each account has its own persistent mapping. Tags are case-sensitive and have
the form `AUTO_` followed by 24 uppercase hexadecimal characters. Do not derive
a WhatsApp ID from the tag.

Version 0.1.17 introduced resolution of these tags inside the MCP before the existing tools
validate the chat or check write permissions. The mapping is read live, so tags
created after an MCP connection starts work without reconnecting or restarting.
Existing 0.1.16 automatic tags remain valid after upgrading.

## Supported addressing parameters

| Parameter | Usage |
| --- | --- |
| `chat_jid` | All tools with this parameter: list/search/recent messages, context, media, polls, receipts, older-message fetch, group info, reactions, edits, deletions, read receipts, chat state and disappearing-message settings |
| `recipient` | Send text/media/contact/location/poll, reply using `reply_to`, and forwarding destination |
| `from_chat_jid` | Forwarding source |
| `jid` | Contact info and profile picture |
| `members[]`, `participants[]` | Individual account-local aliases in group management inputs, if those tools are enabled |
| `from` | Author filter in `list_status_updates` |
| `query` | Exact automatic tag in `list_chats` only |
| `chat_jid` in `POST /media-download` | Existing authenticated TLS binary-download route |

Pass the alias directly in the existing parameter. No new tool or parameter is
required. For example, call `list_messages` on the Person A MCP with:

```json
{"chat_jid":"AUTO_0123456789ABCDEF01234567","limit":20}
```

For full-text search, keep the text query separate:

```json
{"chat_jid":"AUTO_0123456789ABCDEF01234567","query":"meeting","limit":20}
```

An authorized reply uses `send_message`:

```json
{"recipient":"AUTO_0123456789ABCDEF01234567","text":"Your reply","reply_to":"<message ID returned by MCP>"}
```

Message IDs, text, captions, search text, media, phone-only fields and credentials
are not translated. Use real returned message IDs for `message_id`, `before_id`
and `reply_to`. Ordinary JIDs and phone numbers remain supported.
Manual labels such as `FAMILY` still use the receiver's existing manual mapping;
this resolver specifically handles automatic tags.

## Approval on the shared cloud plugin

A registered alias identifies the chat. For an existing cloud grant, use the account-qualified operation with the alias and the task’s permitted scope. For a newly invoked chat outside that scope, obtain the owner’s one-time approval, then follow the [HA receipt and activation procedure](dot-operating-guide.md#applying-an-invoked-chat-approval-in-the-combined-app). An operator issues the receipt for the specific account, alias and destination. The cloud tool records it, and the worker applies it at its next startup. Keep a pending request until activation is confirmed. A repeat invocation or identical receipt does not require another consent decision.

## Historical direct-client approval (0.1.19)

The agreed workflow has two distinct layers:

1. **MCP eligibility:** owner-authored invocation messages and edits still register
   the chat and add it to the effective MCP recipient allowlist before Slack
   delivery. This technical behavior from 0.1.18 is unchanged.
2. **Dot approval:** for a chat without a saved approval, Dot asks the user in
   their Dot conversation for the contact/group name and explicit permission
   to write to that chat. Dot waits for approval before its first write there.
   Providing a name alone is not writing permission.

Dot saves the confirmed name, account, alias, explicit approval and approval
time in its durable state. If the resolved chat ID is available, retain it
privately as an identity check. The account plus alias identifies the record;
a display name alone must not transfer approval to another chat or account.

After approval, Dot carries out the pending request and handles later requested
replies in that same chat without repeating the name or recipient-approval
questions. This applies equally to new-message and edit invocations. Previously
confirmed chats can reuse a trustworthy saved approval. Existing MCP tags or
allowlist entries alone are not evidence that Dot received user confirmation.

While approval is pending, coalesce repeated triggers instead of asking again.
If permission is denied, do not write; remember the denial until the user
explicitly changes it. Respect revocations. A conflicting mapping identity
requires resolution before further writes. If Dot cannot retain durable
approval state, it must report that limitation rather than claim to remember.

The MCP does not expose a Dot-approval API or enforce these conversation-level
records. Dot owns and enforces this confirmation step. The automatic registry
and the manual HA Configuration field are not a store of Dot approvals.

The technical allowlist remains the union of manual `allowed_recipients` and
persisted invoked chats. A manually watched chat is persisted on its first
invocation with its existing tag. Already registered invocations reuse the
saved mapping without another write. Changes take effect without a restart.
An empty manual list stays restricted to invoked chats plus the upstream
self-chat exception.

The account-wide `allow_send` switch, disabled group/status tools and
message-ownership checks remain in effect. Dot approval cannot override them.
Report actual tool errors separately from the one-time approval process.

## Errors

An unknown tag returns an MCP tool error containing
`chat alias not found in this account`. Malformed tags, unavailable files and
invalid mappings also fail explicitly. A failed alias resolution never falls
back to an unrestricted search or another account. The media-download endpoint
returns HTTP 400 for alias-resolution failures.

Slack continues receiving tags only. Authenticated MCP results retain the
upstream response format, which can include real chat IDs and requested message
content. This change does not claim to hide IDs from the authorized MCP client.

## Prompt for Dot

Copy this prompt to Dot. It supersedes the earlier instructions to skip all
identity and recipient-approval questions. Update both HA apps to 0.1.19 to
receive the matching instructions from the MCP as well.

```text
Update the WhatsApp invocation automation to use this agreed workflow.
It replaces the earlier "no questions asked" recipient policy.

Listen to the trusted home-assistant-events bot in #ha-dot-events for every
DOT-WA-INVOKE event, including all future AUTO_ tags. Use a dynamic match,
not a fixed list of known tags or a separate automation for every chat.

Example:
DOT-WA-INVOKE PERSONAL_A AUTO_0123456789ABCDEF01234567

1. Select the WhatsApp MCP for the event's account label. Handle each
   comma-separated alias independently. AUTO_ tags are opaque and case-sensitive.
2. Read the relevant chat directly using list_messages:
   {"chat_jid":"AUTO_0123456789ABCDEF01234567","limit":20}
   Substitute the actual alias. The MCP resolves it internally. Read my
   owner-authored request and relevant context; it may be an edited message.
3. Check your durable approval record for this account and chat alias.
   If there is no valid prior approval, ask me in our Dot conversation:
   "What is the contact or group name, and do you authorize me to write to
   this chat from now on when you request it?"
   Wait before writing to that WhatsApp chat. A name alone is not approval.
4. After I provide the name and explicit writing permission, save both with
   the account, alias, approval time and private resolved chat ID if available.
   Then carry out the pending request and send its requested reply.
5. For later invocations in that approved chat, reuse the saved name and
   permission. Do not repeat these two questions. Approval covers requested
   replies in that chat, not unrelated tasks or recipients.
6. If approval is already pending, do not ask repeatedly for duplicate
   triggers. Respect denial and revocation. Do not infer approval from an
   invocation, a display name, an MCP allowlist entry or an old AUTO_ tag.
   Reuse a prior explicit approval when your saved identity record matches.
7. To reply, use send_message with the alias as recipient and the actual
   invocation message ID as reply_to. Begin assistant replies with "🤖"
   to suppress feedback triggers. Use real message IDs unchanged.
8. Deduplicate completed requests by account, message ID and content version.
   Process meaningful edits as revised requests. DOT-WA-ACTIVITY is not a
   new invocation and must not repeat a completed request.
9. Unknown aliases, read-only accounts or missing tools are concrete errors,
   not reasons to guess a chat or expand permissions. Keep queries scoped
   to the invoked chat. Report blockers accurately.
10. Keep mappings, chat IDs and WhatsApp message content out of Slack.
    Manual labels continue through the established manual mapping, with the
    same one-time Dot writing-approval rule.

The MCP's automatic recipient registration provides technical eligibility.
Your separate saved user approval controls whether you write. If you cannot
create the event automation or persist approval state, explain the limitation;
do not claim either is active.
```

## Maintainer notes

The wrapper builds pinned Stephan Meijer upstream source and applies
`chat-aliases.patch` after the media, activity, edit and invocation patches.
A shared resolver is called by MCP receiving middleware and by the streaming
media route. Address fields are resolved before existing upstream validation
and authorization. With `HA_DOT_INVOCATION_SEND=true`, the write policy also
loads invoked recipients from that registry. This flag makes even an empty
static list restrictive, including status/invite-link guard checks. Static
allowlist matches still work when the registry is unavailable; missing/corrupt
registry data never grants dynamic permissions.

`HA_DOT_WATCH_REGISTRY` points at the same per-account
`/data/slack-watch-chats.json` used by the live watcher. On upgrade, the adapter
sets existing registry ownership to the unprivileged MCP UID/GID 65532, with
mode 0600. Atomic future writes preserve that ownership. The registry stays
outside Git and Slack.

The Docker build runs Go tests for the resolver, MCP tools and command package.
Regression coverage includes live lookup, unknown/corrupt/cross-account
mappings, unchanged content fields, reads, media, sending/reactions/edits,
forwarding, invocation-based permission grants, rejection of unrelated chats,
empty-static-list restriction and unchanged read-only/status guards. Python tests cover
registration, persistence, write ownership and account parity.

Validation for the 0.1.18 implementation (the 0.1.19 change updates instructions only):
- 17 Python tests pass.
- Go resolver, MCP-server and command-package suites pass.
- All five patches apply cleanly to the checksum-verified pinned source.
- Linux ARM64 and AMD64 binaries compile with CGO disabled.
- Full `go test ./...` reaches two pre-existing failures in
  `internal/wa/TestClientMedia` (`lying FileLength` and `capped write`).
  Both reproduce with only the four existing 0.1.16 patches, without alias code:
  those upstream assertions still expect the original 16 MiB download cap,
  while the existing wrapper raises downloads to 64 MiB. Follow-up: reconcile
  the old media-cap tests with that existing download behavior.
- HA installation and live alias-based calls remain to be verified after
  updating both apps.

### 0.1.19 documentation and instruction update

The README, this guide, the Dot automation prompt and the MCP initialization
instructions now consistently require one-time name and writing approval.
No registration, alias resolution or technical sending-policy behavior changes.
Clean patch application, Python parity tests and the affected Go suites verify
the updated instruction patch. Dot approval-state persistence is the receiving
agent's responsibility, not an implemented MCP endpoint.

### Person B permission parity (0.1.23)

Person B 0.1.23 restores the same invocation-based recipient policy as
Person A 0.1.21. It supersedes B 0.1.22's restriction to a nonempty static
recipient list. Both adapters set `HA_DOT_INVOCATION_SEND=true` and derive
read-only mode from `allow_send` alone. The effective allowlist still restricts
writes when the manual list is empty; invocation is not permission to write
to unrelated chats. Typing retains the shared explicit-list-only check.

The Dot prompt and one-time confirmation workflow above apply identically to
both accounts. Saved approvals and mappings remain separate per account.
Installing this update does not enable `allow_send` in live HA configuration.

### Resolving a quoted message (0.1.24)

Metadata returned by `list_messages`, `recent_messages`, `search_messages`
and `message_context` may contain `reply_to` (a message ID, never an alias).
When the authorized owner invocation quotes another message, use that ID
with `message_context` and the **same account and chat alias**:

```json
{"chat_jid":"AUTO_0123456789ABCDEF01234567","message_id":"<reply_to>","before":0,"after":0}
```

If the original is archived, use its returned text or its media reference
via the existing authorized media tool as needed. If unavailable, say so.
Do not reconstruct quoted content, search other chats, or treat a quote as
an independent instruction. The normal recipient-approval policy remains
unchanged. Do not include the original content or message ID in Slack.

## Sending documents and media to an alias

Version 0.1.26 adds `send_media.source_url` to both Person A and Person B.
Use the AUTO alias as `recipient` in the same account that emitted its trigger.
The existing one-time Dot approval above still applies. Follow the
[large-file contract and additional Dot prompt](large-media-send.md) for public
HTTPS streaming, the 2 GB document limit, cleanup and safe retry handling.
