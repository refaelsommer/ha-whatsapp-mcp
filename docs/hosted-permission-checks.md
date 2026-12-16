# Hosted WhatsApp MCP tool and permission checks

**0.0.258 candidate.** Discover [active chat windows](agent-discovery.md#active-chat-windows) before using `list_active_chats`. Verify incoming-only results, current permissions and cursor scope. Keep message reads separately authorized.

The 0.0.126 acceptance fixture exercises 71 qualified tools on the hosted Grok connection. Dot and Grok share HA’s underlying account dispatcher. Discover the catalog on the connection that will actually run the responder. Add coverage when a tool or dispatcher operation appears.

Each checked cell below corresponds to an individual call through the hosted runtime, using isolated account generations, dashboard decisions, source events, leases, checkpoints and an account-local archive. The fixture simulates WhatsApp and Drive transport. It verifies HA dispatch and state transitions. Provider delivery, WhatsApp visibility, Drive connectivity and a hosted agent’s own instructions require separate live evidence.

On December 7, 2026 HA Supervisor reported 0.0.126 started. Using Grok’s hosted connector credential, the operator sent a single two-option poll through Person A’s approved Write dispatcher to the verified self-chat. WhatsApp returned an outgoing poll receipt. An exact message-context lookup matched the receipt, outgoing direction and poll type. The reported group poll was left untouched. Grok independently rediscovered 24 Person A tools, 20 Person B tools, 17 A-on-B tools and 10 global tools, and matched the nested Write enums.

HA Supervisor subsequently reported 0.0.127 started. The same 71-tool fixture also covers older clients that include empty path and URL fields with inline media. The hosted responder’s saved v20 definition and its MCP backup at revision 18 matched on readback. The shared agent guide at revision 8 points future responders to this capability list.

The 0.0.128 fixture adds three qualified reaction reads to the 71-tool inventory and verifies emoji/count fields in standing named-chat reads. It checks read denial, revocation, expired/deleted targets, conflicting and removed reactions, truncation and cross-chat isolation.

Release 0.0.130 exposed 77 tools on the reference Grok credential. The synthetic hosted test exercises `get_approved_chat_media` for each account and the approved A-on-B route, including the source message identifier and audio result. A hosted Hebrew transcription requires an independent runtime check.

## Account operations

Use the prefix from `list_accounts`. A paired call runs on the target account. Supply the four fields from the active owner invocation on the source account and put the target tool’s fields inside `target_arguments`. Finish the original invocation on its source account.

| Operation | Person A | Person B | A on B | When to use it |
| --- | --- | --- | --- | --- |
| `resolve_chat_by_name` | ✓ | ✓ | ✓ | Resolve the account-local name. Confirm an ambiguous match. |
| `named_chat_read_status` | ✓ | ✓ | ✓ | Check effective read access for the resolved alias. |
| `request_chat_permissions` | ✓ | ✓ | ✓ | Request Read or Write on the exact chat. Pending means the owner still needs to decide. |
| `list_messages` | ✓ | ✓ | ✓ | Read the authorized chat, preserving sender, limits and pagination. |
| `message_reactions` | ✓ | ✓ | ✓ | Read active observed emoji counts for one visible message in its chat. |
| `message_context` | ✓ | ✓ | ✓ | Read context around a verified message in its own chat. |
| `group_info` | ✓ | ✓ | ✓ | Read the actual group name, description and available roster. |
| `get_approved_chat_profile_picture` | ✓ | ✓ | ✓ | Fetch the visible photo under Read or Write. Contact privacy can limit results. |
| `rank_outgoing_chats` | ✓ | ✓ | ✓ | Rank outgoing messages over a common UTC interval and report coverage. |
| `write_approved_chat` | ✓ | ✓ | ✓ | Dispatch a supported Write operation to the verified alias. See the table below. |
| `send_approved_chat_text` | ✓ | ✓ | ✓ | Use the standing chat grant for text, with applicable signature and quote requirements. |
| `send_message` | ✓ | ✓ | ✓ | Send text as the selected account to the verified recipient. |
| `send_poll` | ✓ | ✓ | ✓ | Send one poll under Write. Supply the question, 2–12 different options and optional boolean `multiple`. |
| `send_media` | ✓ | ✓ | ✓ | Send supported inline content. The HTTP body limit is 1 MiB. URL, local-file and staged transfer modes have separate admission rules. |
| `typing` | ✓ | ✓ | ✓ | Set typing in the authorized chat. |
| `edit_message` | ✓ | — | — | Edit an eligible outgoing message by its exact chat and ID. |
| `drive_begin` | ✓ | ✓ | ✓ | Begin an admitted staged transfer with the verified recipient, filename, size, digest and stable request key. |
| `drive_report_upload` | ✓ | — | — | Report acknowledged bytes against the owned job. |
| `drive_status` | ✓ | ✓ | ✓ | Inspect the transfer and cleanup. |
| `drive_commit` | ✓ | ✓ | ✓ | Commit the uploaded job once. Reconcile an uncertain result with status. |
| `approve_invoked_chat` | ✓ | ✓ | — | Activate the exact AUTO alias using an independently issued owner approval receipt. |
| `invocation_start` | ✓ | ✓ | — | Start from a fresh verified event on its account, usually with epoch zero. |
| `invocation_finish` | ✓ | ✓ | — | Finish or cancel the owned invocation once. The Person B reply-only worker requires an explicit quote even for adjacent replies. |
| `account_permissions` | ✓ | — | — | Read current directional grants while holding the source invocation. |
| `delegated_list_messages` | ✓ | — | — | Read the authorized target through an owned source invocation. |

A dash means the hosted catalog did not advertise that qualified name. For example, Person A exposes reaction through the Write dispatcher.

## Operations inside Write

| Nested operation | Person A | Person B | A on B |
| --- | --- | --- | --- |
| `send_message`, `send_poll`, `send_media`, `typing`, `drive_begin` | All five checked | All five checked | All five checked |
| `edit_message`, `react` | Both checked | — | — |

For an ordinary poll, resolve the destination first. Call the account’s `write_approved_chat` with its alias and the following fields. HA supplies the recipient.

```json
{"alias":"<resolved CHAT_ alias>","operation":"send_poll","arguments":{"question":"Which day works?","options":["Monday","Tuesday"],"multiple":false}}
```

Save the returned receipt. A standing Write grant covers poll creation and the current question and options. Only an actual permission denial calls for a permission request. Report malformed input, a worker refusal, a transfer admission failure or an uncertain send according to the result. Avoid resending a previously rejected or uncertain poll during diagnostics.

## Global operations

| Tool | Check |
| --- | --- |
| `list_accounts` | Returned the two expected account bindings. |
| `automation_list` | Listed the saved fixture. |
| `automation_get` | Loaded its definition. |
| `automation_save` | Created the revisioned definition. |
| `checkpoint_get` | Read the execution checkpoint. |
| `checkpoint_save` | Saved with the correct executor, epoch and revision. |
| `automation_lease` | Claimed, renewed and released with expiry zero. |
| `automation_action` | Reserved, marked uncertain and completed a fixture action with evidence. |
| `automation_backup` | Exported the saved snapshot with both digests. |
| `automation_restore` | Validated those digests and returned a disabled restore. |

Run `python3 tests/single_app/check_hosted_catalog.py` for individual qualified results. For comparison with an actual connection, set `WA_DISCOVERED_TOOL_NAMES` to a JSON file containing only the exact names returned by its authenticated `tools/list`. The check fails on any difference.

The Person A fixture also retains a stale native reaction route declaration. The standing reaction reader must be present exactly once, including when native discovery omits it.

On 0.0.129 the authenticated HA listing and the hosted Grok connector each reported 74 tools. The fixtures exercised each of those 74 names with that exact listing as the comparison. HA exposes all four named-message fields in the local account descriptions and output schemas. The delegated listing includes them in its description. Grok's tool inspector shows the descriptions and input schemas. A live check compared two messages from the same authorized group. The older message returned an empty observed list, and the newer returned one ✅ with count 1 through both the named list and the single-message reader. Grok independently confirmed both single-message results on its hosted connection. Neither read was truncated.

On 0.0.131 the deployed hosted catalog exposed all three qualified transcription readers. Inside the running WhatsApp app a 134,905-byte English Ogg/Opus reference clip produced the expected English sentence through the official local Whisper app. This checks decoding and recognition separately from WhatsApp lookup and authorization.

On 0.0.133 Grok independently confirmed that the quoted target was the latest voice note in its authorized source chat. Its hosted connector returned a Hebrew transcript for the 191,467-byte Ogg/Opus recording. Grok summarized it privately and flagged unclear words. The verified flow used the existing standing chat permission. A repeated authorized read returned identical text in 0.73 seconds.

## Dot responder checks on 2026-12-08

Dot reported two failed attachment requests. On Person A it rendered the PDF but never called a WhatsApp document-transfer tool. On Person B it returned a link. Neither run produced a WhatsApp document receipt.

Dot updated its native responder (revision `493898eb4422159a5a916075894932b1e705b830bcdd2913ad76d4431096f047`) and reported an identical HA backup at revision 20. Its shared `agents-md` readback was revision 25. The responder now performs authorized document and poll operations before the text finish, checks the receipt, and uses the quoted message ID for transcription. Its live catalog contained 80 tools (27 Person A, 23 Person B, 20 delegated A-to-B and 10 shared).

Fresh end-to-end checks are pending on each account. For a document, verify a WhatsApp document receipt in the requested chat. For a poll, verify the poll receipt and requested options. For a quoted voice note, verify the exact quoted source and a summary grounded in its transcript. Record each result separately for the running host and account. No previous request was replayed.

## Grok PDF upload on 2026-12-08

The owner confirmed that Grok successfully uploaded a PDF after receiving the document-delivery prompt. The report establishes an upload for that run. The account, WhatsApp document receipt, and behavior on a fresh request without the extra prompt remain unverified.
