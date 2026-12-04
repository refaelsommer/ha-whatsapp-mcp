# Scoped cloud WhatsApp read acceptance — 2026-12-04

Status: **PASS for Person A and Person B**, based on the owner's pasted independent
Dot report. This is cloud read acceptance, not live-write or media acceptance.

Dot used only the private cloud plugins and its cloud runtime. It reported no
Mac, local Python client, existing WhatsApp connection, writes, media access,
permission changes or unrelated reads.

## Runtime tools and scope

Both namespaces `mcp__codex_apps__person_a_connectivity_pilot_` and
`mcp__codex_apps__person_b_connectivity_pilot_` exposed `connection_health`,
`approved_chat_identity` and `approved_chat_messages`.

The owner-approved self-chat query interval was 2026-12-04T08:32:57Z inclusive
to 2026-12-04T09:32:57Z exclusive, with limit 20. Grant expiry remains
2026-12-04T10:32:57Z. Passing these tests does not renew or broaden that grant.

| Check | Person A | Person B |
| --- | --- | --- |
| Health nonce | cloud-read-a-20261204 | cloud-read-b-20261204 |
| Health | status ok, approved_read_only, whatsapp_access true | status ok, approved_read_only, whatsapp_access true |
| Identity | Approved reference matched; write_access false | Approved reference matched; write_access false |
| Expected marker | Cloud read test A | Cloud read test B |
| Marker timestamp (UTC) | 2026-12-04T09:29:24Z | 2026-12-04T09:32:09Z |
| Read result | Exactly one expected message; truncated false; isError false | Exactly one expected message; truncated false; isError false |

Private identifiers and boundary message IDs are retained only in the ignored
local source-state file. The table reproduces harmless acceptance markers only.

## Isolation evidence and limits

Both cross-account identity attempts were rejected by the connector's input
schema enum with isError true / INVALID_ARGUMENT. This proves connector-level
rejection. It does **not** independently exercise server-side rejection through
the cloud. Separate local policy/integration tests cover server-side denial.

This establishes scoped live WhatsApp reads from Dot's cloud runtime for both
accounts. It does not prove physical Mac-off/restart/Slack-wake behavior, grant
expiry at runtime, production persistence, live sends, media transfer or 2 GB
support. No permission expansion follows from this result.

## Next gate

Prepare the [text pilot candidate](cloud-text-pilot-plan.md) offline, then request
explicit owner approval of exact recipients, messages, expiry and deployment.
Retain both tunnels, existing integrations and existing recipient permissions.
