# Message fidelity for Dot

Keep account identity attached to every chat/message reference. Text, captions,
reply references and reactions are different pieces of information and may have
different read grants. A permitted message does not grant access to every quoted
message, reaction sender or attachment.

## Text and captions

`recent_messages` and the other original message tools return Unicode in `text`.
Preserve the returned string exactly, including emoji modifiers, variation
selectors, zero-width joiners, combining marks, line breaks and RTL text. Do not
strip these characters or normalize them to infer a different message. A client
font may render a sequence differently; preservation does not prove identical
visual rendering on every device.

Document/image captions appear as the message text with the corresponding
`media_type`. Reading that text does not download the attachment. Private media
references, keys and download URLs must not be exposed as message text.

`edited_at` identifies an observed edit. The candidate preserves the newer edit
when older history is subsequently replayed. This does not guarantee detection
of every edit missed while disconnected; incremental reading must retain that
coverage limitation.

## Replies and quoted messages

`reply_to` is the quoted message ID in the same chat, not copied quoted content.
When currently authorized, request `message_context` with that exact chat and
message ID and the permitted `before`/`after` bounds. Do not expand context or
switch chats merely because a reply points somewhere interesting. A separate
scope may be needed for a quote older than the permitted recent-message window.
Missing, deleted or unarchived quoted content must remain unavailable; do not
invent it from a reply or a stale local excerpt.

## Reactions

In a reviewed reaction-enabled candidate, `message_reactions` is a separate
read tool. It requires both runtime registration and an explicit grant for the
chat/message/limit. Ordinary message-read access does not enable it. `react` is
a separate write operation and is not needed to view received reactions.

Preserve each returned `emoji` and its sender event time. `coverage: observed_only`
means the archive can lack history or missed events. Empty results do not prove
that nobody reacted. Newer source hides conflicting payloads that reuse the
same event identity until a newer event resolves them. Removal/conflict markers
are retained internally for replay protection rather than shown as reactions.

## Current evidence and limits

- Dot independently verified the simple `🤖` character through original cloud
  message reads in the completed bounded A/B pilot.
- `TestCloudMessageFidelityOverTLSBothAccounts` passes locally through the real
  MCP SDK and TLS endpoint for both account fixtures: Hebrew, ZWJ family/profession
  emoji, skin tones, flags, variation selectors, combining marks, caption edits,
  older-history replay, exact reply IDs, separately scoped quote reads, rejected
  scope expansion, deleted quotes and absence of private media references.
- Reaction storage/cloud tests cover exact Unicode, replay/removal, conflicts,
  identity merges and target cleanup. See [reaction candidate evidence](../candidates/reactions/README.md).
- These synthetic fixtures do not prove live ingestion, complete historical
  coverage, client rendering or independent Dot execution of complex replies,
  captions and reaction tools. Those remain bounded live acceptance items after
  owner approval. No new live scope follows from this document or a test pass.
