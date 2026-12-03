# Automatic chat aliases — Personal A and B, version 0.1.18

## Contract

An owner-authored live message or successfully applied edit containing an
`invocation_names` literal registers an unknown chat before emitting:

```text
DOT-WA-INVOKE PERSONAL_A AUTO_668698A590F004E919B60AFF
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
required. For example, call `list_messages` on the Personal A MCP with:

```json
{"chat_jid":"AUTO_668698A590F004E919B60AFF","limit":20}
```

For full-text search, keep the text query separate:

```json
{"chat_jid":"AUTO_668698A590F004E919B60AFF","query":"meeting","limit":20}
```

An authorized reply uses `send_message`:

```json
{"recipient":"AUTO_668698A590F004E919B60AFF","text":"Your reply","reply_to":"<message ID returned by MCP>"}
```

Message IDs, text, captions, search text, media, phone-only fields and credentials
are not translated. Use real returned message IDs for `message_id`, `before_id`
and `reply_to`. Ordinary JIDs and phone numbers remain supported.
Manual labels such as `FAMILY` still use the receiver's existing manual mapping;
this resolver specifically handles automatic tags.

## Invocation authorization (0.1.18)

An owner-authored invocation is standing authorization to add that specific
chat to the effective recipient allowlist and perform the requested WhatsApp
reply without another recipient-approval question. The live allowlist is the
union of manual `allowed_recipients` and persisted invoked chats. Supervisor's
manual Configuration field is not rewritten.

New automatic chats are authorized in the same atomic save that creates their
tag, before Slack delivery. A manually watched chat is also saved on its first
invocation, using its existing tag. A watch entry or ordinary incoming message
alone grants no new sending permission. Later invocations reuse the saved tag
and authorization without another write.

Existing automatic registrations from 0.1.16/0.1.17 already record owner
invocations and therefore become authorized after upgrading. The map remains
account-local and persistent. Changes take effect on existing MCP sessions.
An empty manual recipient list is supported and stays restricted to invoked
chats (plus the upstream self-chat exception); it never allows everyone.

The account-wide `allow_send` switch still applies: if false, write tools remain
unavailable. Group administration and status changes remain disabled by the
wrapper; message-ownership checks still apply. On an actual tool error, report
the error rather than asking for the chat's identity or routinely requesting
the same recipient authorization again.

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

Copy the following prompt after updating both HA apps to 0.1.18:

```text
WhatsApp MCP now resolves automatic chat aliases internally (version 0.1.18+).

When a trusted Slack event says:
DOT-WA-INVOKE PERSONAL_A AUTO_668698A590F004E919B60AFF

1. Select the MCP connection for the account label in the event:
   PERSONAL_A or PERSONAL_B (or its configured custom label).
2. Treat the AUTO_... token as an opaque, case-sensitive chat alias.
   If the event contains comma-separated aliases, handle each independently.
3. Call list_messages on that account's MCP with:
   {"chat_jid":"AUTO_668698A590F004E919B60AFF","limit":20}
   The MCP resolves it internally. You do not need a mapping file, a lookup
   tool, a new manual alias entry or a guessed WhatsApp chat ID.
   Do NOT ask me which contact/group this is. The account and alias identify it.
4. Find the owner-authored invocation in the returned messages. An invocation
   can come from a message edit. If necessary, page within this same chat using
   returned message IDs; do not search unrelated chats.
5. Use the same alias in chat_jid for search_messages, message_context,
   get_media, fetch_older_messages and other tools accepting chat_jid.
   For search_messages, query remains the actual search text.
6. My owner-authored invocation is standing consent to add this chat to the
   recipient allowlist and carry out the requested WhatsApp reply. The MCP
   persists this authorization before the trigger. Do NOT ask me to approve
   adding this recipient or reconfirm sending the reply I requested.
   Use the alias as recipient in send_message and the returned message ID
   as reply_to. This does not authorize unrelated actions or other chats.
   Forwarding accepts aliases in from_chat_jid and recipient. Profile tools
   accept them in jid.
7. Reuse existing message IDs unchanged. Do not put an AUTO_ alias in
   message_id, before_id, reply_to, message text or a phone-only field.
8. If the MCP reports an unknown alias, verify the selected account and app
   version, then report the error. Do not guess, switch accounts to hunt for
   the chat or broaden the search. If write tools are unavailable because the
   account is read-only, report that concrete limitation; do not ask who the
   recipient is or treat it as missing recipient approval.
9. Existing manual labels continue through your established manual mapping.
   Keep chat IDs, private mappings and message content out of Slack.

Automatic tags are saved before Slack delivery and remain valid across app
restarts. Newly registered tags work immediately on existing MCP sessions.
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

Validation for this release:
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
