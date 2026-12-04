# Dot handoff — original MCP route acceptance

**Expired:** the approved window ended at 2026-12-04T12:12:53Z. Do not run
the historical prompt below now or renew it without new owner approval. Codex
subsequently called each cloud `connection_status`; both returned `isError=true`,
“Operation is outside the approved cloud scope”. This confirms expiry denial,
not independent Dot acceptance of the earlier read window.

**Dot report received:** “Not run.” Dot found no original-tool execution records
for either account before expiry; discovery alone was not execution. Earlier
text-send/archive results do not verify this separate route. Identity, emoji and
negative-query acceptance remain unverified. Dot made no new calls after expiry.

Owner-approved activation: **2026-12-04T11:12:53Z–12:12:53Z**, end exclusive
(13:12:53–14:12:53 local). No automatic renewal. A/B 0.1.29 and gateway 0.0.7
are installed. Existing private plugins were refreshed and each visibly exposes
only `connection_status`, `resolve_chat_reference`, and `recent_messages`.
Independent Dot execution on this new route is still pending.

## Prompt to paste to Dot

Run the approved original-tool cloud read acceptance for both Person A and Person B.
Use only their existing private cloud plugins, never the Mac, local clients or
legacy WhatsApp tools. Do not send messages, use media, alter permissions, or
repeat the completed text-send pilot. Access expires **2026-12-04T12:12:53Z**
(14:12:53 local). If already expired, report that and stop; do not renew it.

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

## Codex deployment evidence

- Installed A/B 0.1.29 and gateway 0.0.7; all three started after configuration.
- Existing account options other than new cloud fields compare unchanged.
- Existing tunnel IDs/runtime keys compare unchanged; both routes are `direct`.
- Both previous pilot write grants are disabled; their ledger was not removed.
- Separate cloud credentials and build/catalog-bound policies were provisioned
  through HA app options. No credentials are included in this document.
- Each live endpoint exposes exactly three tools. Direct TLS checks verify
  paired self identity, other-account identity denial, missing-scope denial and
  rejection of the other account's credential with HTTP 401.
- Both private plugin catalogs visibly show **Read 3**, with the three original
  tool names above and no write tools. UI refresh needed a page reload to discard
  stale client-side inventory. Plugin identities were retained.
- These are deployment checks, not independent Dot cloud acceptance. No live
  WhatsApp messages or media were sent by this deployment.

## Renewal proposal — awaiting owner approval

Re-use installed Person A/B 0.1.29 and gateway 0.0.7 (all inspected started).
No new images, media tools, sends, recipients, credentials or tunnel identities.
Reissue only the three original read grants for one hour after activation, with
exactly the same verified self-chat and 2026-12-04T10:46:00Z–10:47:00Z interval,
limit 20 and include_from_me=true. Briefly restart the two account apps to load
the protected manifests; retain the gateway routes and all legacy options.
Update the handoff/expiry metadata for the fresh window, then let Dot execute the
same positive/negative checks. Rollback restores the expired manifests and
restarts the account apps. No renewal occurs until explicitly approved.
