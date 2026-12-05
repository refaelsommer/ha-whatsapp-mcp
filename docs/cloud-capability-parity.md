# Full upstream capability parity — required end-to-end scope

Owner requirement: support the full WhatsApp MCP tool set for Person A and Person B
from Dot’s cloud runtime through Home Assistant, without a Mac-local adapter.
This is part of completion, not an optional follow-up after text/media acceptance.
Here “all protocols” means all MCP operations/capabilities exposed by the project’s
pinned Stephan Meijer upstream plus the project extensions; it does not imply
unsupported WhatsApp functionality or arbitrary additional network protocols.

Baseline: upstream commit `cae6b92eb3d750957beebf4b7d7f64c8033f9097` with the
project’s account patches. Future upstream upgrades require a fresh inventory.
Upstream capability is distinct from cloud exposure and owner permission.

Local transport evidence: the actual pinned tunnel runtime now passes complete
catalog equality against both synthetic patched Go MCP fixtures, including
`send_poll` and `send_media`, with no per-tool adapter. A fake text send and read
round trip pass, as do recipient and cross-account bearer rejection. See
`cloud-relay-plan.md`. This establishes a generic transport path; the unchecked
production/Dot acceptance columns below intentionally remain unchecked.

## Per-tool acceptance matrix

Every unchecked row requires verified relay exposure (not a rewritten tool), server-side account
and recipient/source authorization, negative/isolation tests, independent Dot
acceptance for both accounts, and exact schemas/examples in the operator guide.
Conditional tools must be discoverable when their corresponding capability is
explicitly enabled and rejected when disabled. Existing permission differences
must not be erased merely to achieve parity.

| Tool | Origin | Cloud parity accepted A | Cloud parity accepted B |
| --- | --- | --- | --- |
| `check_text_send` | Project extension | [ ] | [ ] |
| `resolve_chat_reference` | Project extension | [ ] | [ ] |
| `message_reactions` | Candidate extension (not installed) | [ ] | [ ] |
| `connection_status` | Pinned upstream | [ ] | [ ] |
| `list_chats` | Pinned upstream | [ ] | [ ] |
| `list_messages` | Pinned upstream | [ ] | [ ] |
| `search_messages` | Pinned upstream | [ ] | [ ] |
| `recent_messages` | Pinned upstream | [ ] | [ ] |
| `list_status_updates` | Pinned upstream | [ ] | [ ] |
| `message_context` | Pinned upstream | [ ] | [ ] |
| `message_receipts` | Pinned upstream | [ ] | [ ] |
| `poll_results` | Pinned upstream | [ ] | [ ] |
| `fetch_older_messages` | Pinned upstream | [ ] | [ ] |
| `get_media` | Pinned upstream | [ ] | [ ] |
| `list_calls` | Pinned upstream | [ ] | [ ] |
| `search_contacts` | Pinned upstream | [ ] | [ ] |
| `check_number` | Pinned upstream | [ ] | [ ] |
| `group_info` | Pinned upstream | [ ] | [ ] |
| `contact_info` | Pinned upstream | [ ] | [ ] |
| `get_profile_picture` | Pinned upstream | [ ] | [ ] |
| `typing` | Project extension | [ ] | [ ] |
| `send_message` | Pinned upstream | [ ] | [ ] |
| `send_media` | Pinned upstream | [ ] | [ ] |
| `send_location` | Pinned upstream | [ ] | [ ] |
| `send_contact` | Pinned upstream | [ ] | [ ] |
| `forward_message` | Pinned upstream | [ ] | [ ] |
| `send_poll` | Pinned upstream | [ ] | [ ] |
| `reject_call` | Pinned upstream | [ ] | [ ] |
| `react` | Pinned upstream | [ ] | [ ] |
| `edit_message` | Pinned upstream | [ ] | [ ] |
| `delete_message` | Pinned upstream | [ ] | [ ] |
| `mark_read` | Pinned upstream | [ ] | [ ] |
| `set_chat_state` | Pinned upstream | [ ] | [ ] |
| `set_disappearing_timer` | Pinned upstream | [ ] | [ ] |
| `post_status` | Pinned upstream | [ ] | [ ] |
| `create_group` | Pinned upstream | [ ] | [ ] |
| `leave_group` | Pinned upstream | [ ] | [ ] |
| `update_group_members` | Pinned upstream | [ ] | [ ] |
| `set_group_info` | Pinned upstream | [ ] | [ ] |
| `group_invite_link` | Pinned upstream | [ ] | [ ] |

The bounded self-chat read and text pilots are acceptance steps, not proof that
all corresponding general upstream routes are complete. `check_text_send` is an
internal preflight helper; test it through the gateway without exposing raw
permission/identity queries unnecessarily. Existing synthetic tools remain test
helpers rather than substitutes for the capabilities above.

## Poll implementation priority

- [x] Preserve upstream `send_poll`/`poll_results` through the generic cloud relay;
      inventory and synthetic exact-argument tests verify unchanged schemas.
      No bespoke poll dispatcher is required. This is not live acceptance.
- [x] Synthetic scope tests reject altered destination/question/options/multiple
      settings and omitted constrained fields before fake dispatch; preserve Unicode.
      A/B regressions also reject alternate case spellings of recipient, question,
      options and multiple-choice fields before the real tool handler runs.
- [ ] Complete production write authorization, durable deduplication and uncertain-outcome
      handling. Upstream poll creation is not an exactly-once job API.
- [x] Synthetic `poll_results` scope test permits only the exact chat/poll and
      rejects missing or different sources. Independent live read acceptance remains open.
- [x] Person A live creation: on December 5 the owner confirmed that Dot created the multiple-selection shopping poll in the verified self-chat. No receipt ID was supplied.
- [ ] Person B: Dot verified tool discovery and recipient-scope wording. A live send remains untested.
- [ ] Give Dot actual discovered tool names and examples; no Mac Python allowlist dependency.

## Emojis, quoted replies and reactions

Required for Person A and Person B, added at the owner's request on 2026-12-04.
Source inspection of the pinned upstream and both account patch sets establishes:

- Message `text` carries Unicode; the independent bounded cloud text tests already
  preserved `🤖` in both sent and archived messages. This is not yet coverage of
  every multi-code-point emoji or caption path.
- The project's identical `reply-context.patch` exposes `reply_to`, the original
  message ID in the same chat. Dot can retrieve an archived, permitted original
  with `message_context`. Missing/deleted originals must be reported as unavailable;
  quoted text must not bypass source or time-window authorization.
- Upstream `react` sends an emoji, or removes the account's reaction with an empty
  emoji. Sending remains subject to write permissions.
- Incoming reactions are deliberately not archived in pinned upstream
  `internal/wa/events.go` and `internal/store/models.go`; the exclusion is tested
  in `internal/wa/actions_client_test.go:TestOnMessage`. The last verified deployed accounts do not enable reaction reads. Generic relay exposure alone cannot fill this gap.

Required implementation and acceptance gates (not yet complete):

The published, not installed 0.1.33 [storage candidate](../candidates/reactions/README.md) now
implements latest-observed state, removal tombstones and deletion/expiration
cleanup, with synthetic live/history reaction-message ingestion tests passing.
Canonical chat/reactor identity migration also has a regression test covering
removals and deleted targets. An opt-in `message_reactions` tool now has synthetic
MCP/expiry/exact-message-scope tests; it is not deployed. Embedded history snapshots now pass synthetic ingestion and stale-replay tests.
Default-disabled candidate HA activation and cloud-only registration are now
implemented; production deployment and independent cloud acceptance remain pending; the checklist below
is intentionally not marked complete on storage-only evidence.

- [ ] Preserve exact Unicode text and captions through archive, MCP JSON and Dot:
      ordinary emoji, skin-tone modifiers, variation selectors, flags, ZWJ family
      sequences and mixed RTL text; include edited messages and quoted replies.
- [ ] Add shared A/B reaction ingestion/storage and structured read output linked
      to the original chat/message, with reactor identity, emoji and available
      event time/provenance. Keep reactions separate from ordinary message text.
- [ ] Handle reaction addition, replacement and removal, replay deduplication,
      out-of-order delivery and account/JID normalization. Test restart persistence
      and deletion/expiration cleanup without resurrecting removed content.
- [ ] Enforce the original message's account/source/read scope on reaction reads;
      define event-time versus message-time filtering explicitly. Do not expose
      unrelated chats or imply that unknown historical reactions mean no reactions.
- [ ] Verify permitted sending/removing reactions through `react`, separately from
      reaction reads; no new live write scope is granted by this requirement.
- [ ] Independently test both cloud plugins with owner-approved fixtures covering
      incoming reactions, replacement/removal, emoji-only replies and quoted text.
- [ ] Document actual output schemas and Dot usage: read reactions as metadata,
      follow permitted `reply_to` references, and distinguish unavailable history
      from an empty verified reaction set. Stickers/custom image content are media,
      not Unicode emoji, and follow the separate media acceptance gates.

## Other completion gates

- [x] Inventory comparison catches added/removed tools against the pinned full
      39-tool profile, including polls and conditional group administration.
      `TestPinnedFullCapabilityInventory` checks the real SDK catalog using fake
      backends for both account labels; the integration runner verifies identical
      A/B patches. It runs in existing native CI. This is discovery evidence,
      not live dispatch/permission acceptance.
- [ ] Broad read tools are restricted to approved sources; no accidental global history disclosure.
      Added synthetic A/B TLS checks for `list_messages` and `search_messages`:
      foreign chats and duplicate message IDs, same-second cursor paging, edited
      Unicode, deleted text, foreign-only cursors, constrained arguments, alias
      remapping and expiry. These test exact chat grants, not time-bounded search:
      search has no date window, and list has no lower time bound. Full-text
      matches are relevance-ranked and cannot advance a contiguous checkpoint.
      All five local Go package suites passed. Independent general cloud
      acceptance remains required.
      Sixteen additional A/B TLS metadata cases cover contact/group identity,
      number checks and exact profile-image bytes, alias remapping, expiry,
      case-variant/missing constraints and blocked broad-lookup fallback.
      Contact/profile/number recipient gates and group-info's distinct read
      policy are tested separately; synthetic fixtures grant no live access.
      Additional A/B TLS flows exercise original `get_media`, `message_receipts`
      and `fetch_older_messages`: exact document bytes, same-ID foreign chat
      rejection, own-message receipts/timestamps, distinct history states, bounded
      request arguments, alias changes and expiry. Read grants are independent
      of the send-recipient list. Small synthetic attachments do not prove
      production media limits, delivery or history completeness.
- [ ] Forwarding checks both source-read and destination-send permissions.
      Synthetic SDK acceptance now passes for both accounts: exact source chat,
      message ID and destination constraints; omitted/changed fields denied before
      fake provider dispatch; backend recipient denial retained despite a cloud
      grant; expiry enforced. This proves exact bounded grants, not general
      multi-source production authorization or independent live forwarding.
- [x] Add synthetic A/B original-tool dispatch and authorization coverage for
      `react`, `edit_message`, `delete_message` and `mark_read` (32 subcases).
      Tests retain upstream schemas, recipient and read-only restrictions, enforce
      exact cloud arguments and expiry, reject deleted/missing targets and editing
      or deleting incoming messages, and preserve complex Unicode edits/reactions.
      A simulated lost confirmation returns an error after exactly one provider
      attempt; the relay does not retry or infer delivery. Empty-emoji reaction
      removal is covered separately. All five local Go package suites passed.
      These results do not establish live/cloud acceptance or safe automatic retry.
- [ ] Group administration, status audience, edits/deletes, receipts and call rejection
      retain operation-specific authorization and live-test approval where needed.
      Added 44 synthetic A/B group-admin subcases across all five original tools:
      explicit capability/read-only gates, backend recipient/member restrictions,
      exact cloud action/argument constraints, invite-links flag, expiry and
      partial name/description failure without automatic repetition. All five
      local Go package suites passed. This does not approve or prove any real
      group administration.
      Sixteen additional synthetic A/B status/call subcases cover the separate
      status-audience option, caller recipient permission, read-only mode, exact
      content/call IDs, blocked listing fallback, expiry and lost confirmations
      without retries. Status coverage here is text-only, not media-status or
      actual WhatsApp audience verification.
- [x] Add 42 synthetic A/B subcases for location/contact sends, chat flags,
      disappearing timers and typing: exact arguments, write/recipient gates,
      expiry, one dispatch on lost confirmation, archive/unpin behavior and
      explicitly configured typing recipients. All five local Go suites passed.
      This is local integration coverage; live acceptance and real provider behavior remain open.
- [ ] Account selection cannot be supplied to override a plugin’s bound identity.
- [ ] Feature parity is distinguished from measured media/transport limits.
- [ ] Document supported constraints and upstream limitations rather than promising
      capabilities the pinned server lacks (for example placing/answering calls).
- [ ] Complete Mac-off invocation/edited-invocation and approved reply workflows
      without breaking existing integrations.

No broad live access is granted by this roadmap. The latest
[bounded 35-byte media pilot](dot-media-acceptance.md) expired at 14:02:47Z on
2026-12-04; text/read scopes are also historical. Any new live scope requires
owner approval and independent acceptance under that specific scope.


Directory/activity coverage now includes eight A/B synthetic TLS flows for
`list_chats`, `search_contacts`, `list_calls` and `list_status_updates`.
Fixtures exercise explicit listing scope independently of the write allowlist,
multiple matches, call metadata/order, author/time exclusion, exact arguments
and expiry. No production acceptance boxes are changed by synthetic evidence.


Original `send_media` now has eight additional A/B synthetic TLS cases for inline
bytes/metadata, backend recipient/read-only gates, exact cloud arguments, aliases,
expiry and confirmation loss after dispatch. This is distinct from the durable
job-based media protocol: no automatic retry or original-tool idempotency is
claimed. Live full-size/cloud-provider acceptance remains open.
