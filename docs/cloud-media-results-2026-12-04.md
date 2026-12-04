# Bounded cloud media acceptance — 2026-12-04

Owner-approved window: 13:02:47Z–14:02:47Z, exclusive expiry. Accounts 0.1.30,
gateway 0.0.8, source b2d9f03. Existing recipients/tunnels/credentials preserved.

**Current result:** independent Dot upload and receipt-bound download acceptance
PASS for both accounts. Physical HA storage cleanup remains unverified. The
authorization window has expired; these results do not authorize new calls.

## Download — independent Dot execution PASS

The owner relayed Dot's execution report: all checks completed by 13:48:35Z,
before the 14:02:47Z expiry. Cloud plugins/cloud computer only; no Mac or legacy
connections and no new calls after expiry.

| Account | Receipt | Download job |
| --- | --- | --- |
| Person A | `3EB031A2E351EBCD56C676` | `download_f4e09ef43dbef749b9ccc98ebf6984bb` |
| Person B | `3EB0985FF1225B6A7C2755` | `download_52edd77419df22e06826b6544f756a26` |

UTC sequence for A: begin 13:46:47, identical begin 13:46:54, ready 13:47:16,
chunks 13:47:21/13:47:23, foreign-job denial 13:47:55, release 13:48:01/13:48:09,
post-release denial 13:48:31. For B: begin 13:47:01, identical begin 13:47:08,
ready 13:47:18, chunks 13:47:25/13:47:26, foreign-job denial 13:47:57,
release 13:48:16/13:48:23, post-release denial 13:48:33.

All four decoded chunk responses independently matched the 35-byte UTF-8 fixture
including LF, with SHA-256
`f47c81e30a8810cdfb8fb4821cf4fe0dc02f2d0353e9a4e9bb7894aeb5d18d19`,
`next_offset=35` and `eof=true`. Identical begin returned the same account-local
job. Foreign-job status requests disclosed no foreign metadata. Both releases
returned `released` twice; subsequent chunks returned no bytes. Expected denials
were generic `UNKNOWN: McpServerError: approved download request denied`; do not
claim a more specific account-mismatch code. These results prove bounded cloud
round trips and API release behavior, not physical container/HA cleanup or 2 GB
end-to-end performance. Earlier pending statements below are chronological history.

## Upload — independently reported PASS

Dot used only both private cloud plugins and its cloud computer. It generated
and independently hashed the 35-byte fixture; Base64 and SHA-256 matched the
[approved contract](dot-media-acceptance.md). No Mac or legacy connections.

| Account | Job | Receipt | Calls UTC |
| --- | --- | --- | --- |
| Person A | `media_3f94779e11af878f9a64ecb738e44df2` | `3EB031A2E351EBCD56C676` | 13:08:16–13:09:53 |
| Person B | `media_37fef8bc1dfb4096f988e2103a5c18d7` | `3EB0985FF1225B6A7C2755` | 13:08:18–13:10:00 |

Both health checks connected/logged_in true, pairing false. Identical begin
returned the same job; identical chunk retries kept received bytes at 35.
Commit returned verified, then status succeeded. Repeated commit preserved the
same job/receipt. Codex independently queried each succeeded ledger receipt
before switching phases and confirmed the exact IDs above.

Cross-account status queries at 13:10:11Z and 13:10:13Z both rejected without
foreign job/receipt data. Error was generic `UNKNOWN: McpServerError: media
coordinator request failed; query status before retrying a committed job`, not
an explicit account-mismatch code. Record rejection only, not a diagnostic
classification the server did not provide. Improve safe error taxonomy later.

Both actual namespaces were `mcp__codex_apps__person_a_connectivity_pilot_` and
`mcp__codex_apps__person_b_connectivity_pilot_`. Used suffixes: connection_status,
media_begin, media_upload_chunk, media_commit, media_status. media_cancel was
only discovered. No alternative request keys, downloads or permission changes.

## Download — active, independent acceptance pending

Uploads disabled on both accounts. Exact receipt IDs above bound to separate
account-specific download configurations, max_bytes=35 and exact fixture SHA-256.
The original expiry remains 14:02:47Z; no extension. Brief approved A/B restarts
completed. Direct authenticated discovery exposes only connection_status and
media_download_begin/status/chunk/release, and both connections remain healthy.

Dot must verify downloaded bytes/hash, retries, isolation, release and rejection
of post-release reads. HA payload cleanup inspection and expiry remain pending.
This pilot does not establish 2 GB performance, durable download recovery or
full production acceptance.

## Download metadata propagation delay

Dot discovered all five download-phase tools but reported that namespace
summaries still described uploads. No download execution occurred. Full browser
reload confirmed both persisted summaries explicitly name the download phase,
exact authorized receipt and unchanged expiry; a second refresh was submitted.
This repeats the upload-phase propagation issue. Discovery and saved UI metadata
alone do not establish what Dot sees at runtime.

Follow-up: replace phase-specific prose as the operational status source with a
server-generated, read-only authorization-status contract (no credentials or
unrelated source identifiers). Stable plugin descriptions should point clients to
that contract. This is a future reviewed change, not a claim that such a tool is
currently deployed or permission to ignore a client-side authorization conflict.

### Metadata-only plugin publication

After repeated tool refreshes, Dot identified the stale scope paragraph inside
individual tool descriptions. The plugin editor exposed a separate Save and
publish workflow. Both plugin manifests already contained the correct download
scope and app binding. Only manifest version changed: Person A 1.0.1 → 1.0.2;
Person B 1.0.0 → 1.0.1. Both publication dialogs reported "New version published",
and installed settings show those versions with the exact download receipts.
No app/tunnel identity, permissions, credentials, server image or expiry changed.
Runtime propagation and download acceptance still require Dot's independent check;
do not claim publication itself fixed the runtime descriptions.

Dot confirmed metadata publication did not fix its current runtime descriptions.
Do not repeat blind refresh/publication attempts. Next diagnostic: a fresh Dot
conversation with the same two plugins, checking tool descriptions before any
call. This is a hypothesis about runtime metadata lifetime, not a verified fix.
Server grants and expiry stay unchanged; no permission conflict is bypassed.

### Codex conversation metadata-only observation (13:25 UTC)

Inspection of the available tool metadata, without executing any WhatsApp tool,
found only `connection_status`, `resolve_chat_reference` and `recent_messages`
for each account. Neither namespace exposed `media_download_begin`. Their scope
paragraphs still specified the original read expiry `2026-12-04T12:12:53Z` and
"No cloud writes or media." Neither contained the DOWNLOAD phase, either approved
receipt, or the expected `14:02:47Z` expiry. Both were reported STALE, with the
qualification that the requested download tool itself was absent.

This observation is specific to this existing Codex conversation. It does not
verify a fresh Dot conversation, change the server grant, or establish the cause
of metadata propagation delays. No live call, download, or permission change
was performed.

### Runtime metadata subsequently refreshed in this Codex conversation

After the earlier stale observation, the tool inventory was dynamically updated.
A fresh metadata-only lookup found `media_download_begin` in both namespaces.
Both descriptions explicitly identify DOWNLOAD, the unchanged 13:02:47Z–14:02:47Z
window, and their correct authorized receipts: Person A
`3EB031A2E351EBCD56C676`, Person B `3EB0985FF1225B6A7C2755`. Both now MATCH
in this conversation. No WhatsApp tool was executed during this check.

This proves metadata propagation here; it does not establish which prior UI
action caused it, what Dot currently sees, or any download execution outcome.
Independent Dot acceptance remains pending within the original window.

### Dot still stale after Codex runtime matched

The owner subsequently relayed that Dot still sees the upload-only paragraph,
without receipt IDs, in both accounts; expiry remains correct and no calls ran.
Thus matching metadata in Codex is not evidence of propagation into Dot's runtime.

Official [plugin connection guidance](https://developers.openai.com/plugins/deploy/connect-chatgpt#refresh-metadata)
requires checking refreshed advertised metadata and starting a new conversation
before rerunning affected tests. A fresh Dot conversation with these same private
plugins remains the next diagnostic; the supplied report does not establish that
this step occurred. Do not claim conversation caching as a proven root cause or
that a new conversation is guaranteed to fix it. Do not recreate tunnel identities,
weaken scope, or extend expiry as a metadata workaround. No live calls were made.

### Correction: fresh-chat guidance is not verified for Dot

The owner reports no way to start a new Dot conversation. The prior instruction
applied the general custom-MCP ChatGPT new-conversation workflow to Dot without
verifying that Dot exposes that control. Do not repeat it as a required user step.
[Dot documentation](https://learn.chatgpt.com/docs/dots) describes the same persistent
dot across contact methods; [app guidance](https://learn.chatgpt.com/docs/dots/computers-and-apps)
describes installed/connected plugins but does not establish a runtime-metadata
reset command. Available plugin-management tools here have permission inspection,
permission updates and uninstall, but no targeted metadata-refresh operation.
Permission changes, uninstall/reinstall and deleting the dot are not justified
workarounds. Dot runtime metadata remains unresolved despite matching Codex metadata;
no downloads or approval extensions are implied.

### Independent Dot metadata MATCH — existing conversation

The owner relayed Dot's independent metadata-only confirmation: Person A names
DOWNLOAD and receipt `3EB031A2E351EBCD56C676`; Person B names DOWNLOAD and receipt
`3EB0985FF1225B6A7C2755`. Both have the correct `2026-12-04T14:02:47Z` expiry and
explicitly disable uploads/sends. No conflicting paragraph remains. Dot confirmed
this happened in its existing conversation, with no WhatsApp tool calls.

The metadata blocker is resolved for this reported runtime. A new conversation
was not necessary. The causal refresh mechanism/delay is not established. Actual
download execution, hashes, release and physical cleanup remain pending; continue
only the existing receipt-bound handoff within the unchanged window.

The owner later reported pausing and resuming Dot before repeating the same prompt
that returned MATCH. This is a temporal association, not causal proof: delayed
propagation is another possible explanation. The operating guide records
pause/resume as an optional operator workaround with metadata-only verification
and preservation of any existing job IDs, not a guaranteed reset or a new grant.
