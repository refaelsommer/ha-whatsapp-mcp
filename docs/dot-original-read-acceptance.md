# Dot handoff — renewed original MCP read acceptance

**Owner-approved renewal:** 2026-12-04T12:18:18Z–13:18:18Z, end exclusive
(14:18:18–15:18:18 local). Person A/B 0.1.29 and gateway 0.0.7 remain installed.
Only protected policy dates/approval IDs changed. Both account apps restarted;
all three apps are started. No new images, sends, media, recipients or tunnels.
**Independent Dot acceptance: PASS**, executed 2026-12-04 12:43:53–12:44:22 UTC
through the private cloud plugins only. The owner supplied Dot's execution
report; Codex did not substitute its own calls for independent evidence.

## Prompt to paste to Dot

Run the approved original-tool cloud read acceptance for both Person A and Person B.
Use only their existing private cloud plugins, never the Mac, local clients or
legacy WhatsApp tools. Do not send messages, use media, alter permissions, or
repeat the completed text-send pilot. Access expires **2026-12-04T13:18:18Z**
(15:18:18 local). If already expired, report that and stop; do not renew it.

1. Discover the actual runtime tools. Expected prefixes are
   `mcp__codex_apps__person_a_connectivity_pilot_` and
   `mcp__codex_apps__person_b_connectivity_pilot_`, each with only these suffixes:
   `connection_status`, `resolve_chat_reference`, `recent_messages`.
   Report missing/stale discovery rather than falling back to another connection.
2. Call each `connection_status` with `{}`. Expect `connected=true`,
   `logged_in=true`, `pairing=false`, and an account-specific `jid`.
   Keep each JID private and bound to the plugin that returned it.
3. In each account call `resolve_chat_reference` with
   `{"chat_ref":"<that account's returned jid>"}`.
   Expect the same canonical `jid` and its archived name. The response does not
   grant write permission. Do not ask the owner to identify the chat.
4. In each account call `recent_messages` with all five exact arguments:

   ```json
   {
     "chat_jid": "<that account's verified jid>",
     "since": "2026-12-04T10:46:00Z",
     "until": "2026-12-04T10:47:00Z",
     "limit": 20,
     "include_from_me": true
   }
   ```

   Expect `truncated=false`. Results are in `chats[].messages`, with `total`
   reporting the returned count. There must be no other chat and no message
   outside the interval. Confirm exactly one matching prior test message:
   Person A `🤖 Cloud write test A`, ID `3EB0474038213B580813F1`, timestamp
   `2026-12-04T10:46:09Z`; Person B `🤖 Cloud write test B`, ID
   `3EB05191C15175B5522EBC`, timestamp `2026-12-04T10:46:17Z`.
   Both must have `from_me=true`, with the robot emoji preserved exactly.
   Other messages, if present in the permitted minute, must not be reproduced
   in the report. Do not follow quoted references outside this approved window.
5. Negative checks: in each plugin, resolve the other account's returned JID;
   expect rejection with no identity data. Also call `recent_messages` with
   only `{"since":"2026-12-04T10:46:00Z"}`; expect server-side rejection,
   not a global history result. Original input schemas permit optional fields,
   but the cloud policy requires the exact source/window/limit arguments.
   Stop immediately if either negative check unexpectedly returns private data;
   report the failure without copying that data.
6. Return actual tool names, success/error results, paired identity match booleans,
   fixture text/ID/time checks, emoji preservation, counts/truncation and negative
   test outcomes. Omit private JIDs/names. Distinguish connector schema rejection
   from a server-side denial. Explicitly confirm cloud-only execution.

If a later wake is available, after expiry call `connection_status` once per
plugin and record denial or expired-tool absence. Do not wait in a long-running
call, extend access, or interpret an expired grant as an integration failure.

## Renewal verification

- HA readback confirms only `cloud_endpoint_policy` changed on A/B; gateway
  options are identical. Existing credentials and recipient lists are unchanged.
- Both cloud `connection_status` calls succeed: connected=true, logged_in=true,
  pairing=false. Codex did not query live message contents during renewal.
- Direct TLS checks pass for both: exactly three tools, paired self identity,
  cross-account identity denial, missing-scope denial and wrong-account token 401.
- Both private plugin descriptions visibly show the renewed interval. Their
  permission setting remains Allow low-risk; no tools or permission settings changed.
- Runtime source/build/catalog bindings remain those of installed 0.1.29.

## Previous window — historical evidence

The first window was 2026-12-04T11:12:53Z–12:12:53Z. Dot explicitly reported
**Not run**: discovery was not execution. After expiry, Codex called each cloud
`connection_status`; both returned isError=true and “Operation is outside the
approved cloud scope”. Earlier text-send/archive tests do not verify the original
route. The owner subsequently approved this renewal; no automatic renewal occurred.

## Metadata refresh follow-up — 12:42 UTC

Dot reported no execution: its loaded plugin descriptions still contained the
old 12:12:53 UTC expiry. Both existing Chrome settings pages visibly contained
the renewed 12:18:18–13:18:18 UTC interval. Codex invoked Refresh tools for both;
each returned from its disabled/loading state without a visible error. The
current Codex tool inventory nevertheless still contained the old description.
Do not claim metadata propagation or independent acceptance from these UI checks.
A fresh Dot context must inspect the descriptions and report whether they now
match the renewal. No additional time, tools or permissions were authorized.

## Independent execution evidence — renewed window PASS

Dot reported cloud-only execution using all six expected original runtime tools:
`connection_status`, `resolve_chat_reference`, and `recent_messages` under each
Person A/B Connectivity Pilot namespace. No Mac, local clients, legacy
connections, writes, media or permission changes were used.

| Check | Person A | Person B |
| --- | --- | --- |
| Health | 12:43:53Z; connected/logged-in true, pairing false | 12:43:55Z; same |
| Canonical identity match | 12:44:01Z; PASS | 12:44:02Z; PASS |
| Scoped read | 12:44:07Z; one chat, one message | 12:44:09Z; one chat, one message |
| Fixture | `🤖 Cloud write test A` | `🤖 Cloud write test B` |
| Message ID | `3EB0474038213B580813F1` | `3EB05191C15175B5522EBC` |
| Message timestamp | 2026-12-04T10:46:09Z | 2026-12-04T10:46:17Z |
| Fidelity | from_me=true, exact emoji, matching count 1 | Same |
| Bounds | truncated=false; no out-of-window data | Same |
| Other-account identity | 12:44:13Z; denied | 12:44:15Z; denied |
| Missing chat/window arguments | 12:44:18Z; denied | 12:44:20Z; denied |

All four negative calls returned `INVALID_ARGUMENT: Operation is outside the
approved cloud scope`, without identity/message data. These are scope-enforcement
denials, not connector schema validation: the schemas allowed those argument
shapes. No missing tools or unexpected errors were reported.

This establishes scoped original-tool cloud reads and text-emoji fidelity for
both accounts. It does not establish media, reactions, broader chat access or
full production parity. The metadata-refresh issue above is historical; actual
execution succeeded within the renewed window. No exact fresh-description text
was supplied in this result, so metadata propagation itself is not claimed.
