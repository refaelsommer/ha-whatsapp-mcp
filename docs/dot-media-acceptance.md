# Dot bounded media acceptance — upload phase

Owner-approved window: **2026-12-04T13:02:47Z–14:02:47Z**, expiry exclusive.
Accounts 0.1.30 and gateway 0.0.8 are installed. Both accounts are connected and
logged in. Direct authenticated discovery exposes exactly six tools each.
Cloud execution by Dot remains unverified until its independent report arrives.

Use only the private Person A and Person B Connectivity Pilot cloud plugins.
No Mac, local Python clients, legacy connection, recipient changes or other files.
This approval permits exactly one document per account, server-bound to the
existing allowed Person A address, captioned `🤖 Cloud media test A/B` respectively.
Do not ask for a name or recipient: these are fixed in the approved server grant.

Discover and report the actual tool names. Expected namespace prefixes:

- `mcp__codex_apps__person_a_connectivity_pilot_`
- `mcp__codex_apps__person_b_connectivity_pilot_`

Each exposes `connection_status`, `media_begin`, `media_upload_chunk`,
`media_commit`, `media_status`, `media_cancel`. Do not use `send_media` for this
pilot. Stop on missing tools, inconsistent metadata, expiry or unknown outcome.

Generate the UTF-8 fixture `Cloud MCP media acceptance fixture` followed by LF
in the cloud computer. Independently verify:

- Size: 35 bytes
- SHA-256: `f47c81e30a8810cdfb8fb4821cf4fe0dc02f2d0353e9a4e9bb7894aeb5d18d19`
- Base64: `Q2xvdWQgTUNQIG1lZGlhIGFjY2VwdGFuY2UgZml4dHVyZQo=`

For each account:

1. `connection_status {}`: connected/logged_in true, pairing false. Omit private
   identity values from the report.
2. `media_begin {"request_key":"cloud-media-a-20261204-130247"}` for A;
   B uses `cloud-media-b-20261204-130247`. Record returned job. Retry identically
   once: same job, no extra send. Never choose another key to bypass a failure.
3. `media_upload_chunk {"job":"<returned job>","offset":0,"data_base64":"Q2xvdWQgTUNQIG1lZGlhIGFjY2VwdGFuY2UgZml4dHVyZQo=","sha256":"f47c81e30a8810cdfb8fb4821cf4fe0dc02f2d0353e9a4e9bb7894aeb5d18d19"}`.
   Repeat identically once: received bytes must remain 35.
4. `media_commit {"job":"<same job>"}`. Poll `media_status {"job":"<same job>"}`
   until succeeded or a terminal failure. Async intermediate states may be too
   brief to observe. A succeeded receipt is required; a queued/verified response
   alone is not success.
5. Repeat commit once after success: same job/receipt, no second send.
6. With both jobs obtained, call A `media_status` using B's job and vice versa.
   Expect errors with no foreign receipt/data. Report whether connector or
   server enforced each denial. Do not send another document for this check.

Return timestamps, actual names, jobs, terminal states, exact receipt/message IDs,
retry counters and denials. Do not return phone numbers, JIDs or credentials.
**Stop after the upload report.** Codex needs the receipts to activate downloads
of only those two attachments, disable uploads and refresh tools under the SAME
absolute expiry. Do not assume download tools are already enabled. A new window
requires explicit owner approval.

The later download phase will verify the same 35 bytes/hash using begin/status/
chunk/release, identical retries, cross-account denial, double release and failed
post-release reads. Cleanup on HA is verified separately by Codex; Dot must not
infer container cleanup from a successful send.
