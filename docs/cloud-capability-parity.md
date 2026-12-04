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

- [ ] Add `send_poll` to the cloud capability registry and supported dispatcher.
- [ ] Enforce exact approved account/destination, question, 2–12 distinct options
      and multiple-choice setting; use durable deduplication and uncertain-outcome handling.
- [ ] Expose `poll_results` only for approved chats/polls, with scoped output.
- [ ] Test both accounts and obtain approval for concrete live poll fixtures.
- [ ] Give Dot actual discovered tool names and examples; no Mac Python allowlist dependency.

## Additional completion gates

- [ ] Inventory comparison catches added/removed upstream tools at upgrades.
- [ ] Broad read tools are restricted to approved sources; no accidental global history disclosure.
- [ ] Forwarding checks both source-read and destination-send permissions.
- [ ] Group administration, status audience, edits/deletes, receipts and call rejection
      retain operation-specific authorization and live-test approval where needed.
- [ ] Account selection cannot be supplied to override a plugin’s bound identity.
- [ ] Feature parity is distinguished from measured media/transport limits.
- [ ] Document supported constraints and upstream limitations rather than promising
      capabilities the pinned server lacks (for example placing/answering calls).
- [ ] Complete Mac-off invocation/edited-invocation and approved reply workflows
      without breaking existing integrations.

No broad live access is granted by this roadmap. The current approved activation
remains the exact two self-chat text messages and one-hour verification scope.
