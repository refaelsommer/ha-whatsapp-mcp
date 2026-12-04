# Dot exact-receipt download acceptance

Run only through the same private Person A and Person B cloud plugins. Owner
approval expires **2026-12-04T14:02:47Z** (16:02:47 local), unchanged. No Mac,
legacy clients, new sends, uploads, unrelated reads or recipient changes.

Each account now exposes connection_status and these four suffixes under its
existing `mcp__codex_apps__person_a_connectivity_pilot_` or
`mcp__codex_apps__person_b_connectivity_pilot_` namespace:

- media_download_begin: `{"request_key":"cloud-download-a-20261204-130247"}`
  for A; use `cloud-download-b-20261204-130247` for B.
- media_download_status: `{"job":"<returned download job>"}`
- media_download_chunk: `{"job":"<same job>","offset":0,"limit":35}`
- media_download_release: `{"job":"<same job>"}`

Source IDs are fixed server-side: A receipt `3EB031A2E351EBCD56C676`, B receipt
`3EB0985FF1225B6A7C2755`. Do not pass a chat ID, message ID or URL to the tools.
Do not reuse upload-job IDs as download-job IDs.

1. Discover actual names and confirm current download scope/expiry. Stop on
   conflicting stale metadata or a missing tool; report exact conflict.
2. Call connection_status {}. Begin one download per account, repeat the same
   request_key once, and verify the same job ID. Poll status until ready or a
   terminal failure. Do not invent a replacement key or restart a failed job.
3. Read offset 0, limit 35; repeat the identical range. Decode Base64 in the cloud
   computer and independently compare both results, chunk hash, full hash and
   size. Expect next_offset=35 and eof=true. The bytes must equal UTF-8
   `Cloud MCP media acceptance fixture` plus LF, size 35, SHA-256
   `f47c81e30a8810cdfb8fb4821cf4fe0dc02f2d0353e9a4e9bb7894aeb5d18d19`.
4. Query each account's download status using the other account's job. Expect
   denial without foreign metadata. Record whether schema or server rejected.
5. Release each job twice. Verify a subsequent chunk request is rejected; no
   refetch and no bytes. Always release your own job after a verification error
   if the release tool is available within the approval window.
6. Report actual tools, timestamps, job IDs, status/size/hash, independent byte
   equality, retry results, isolation and post-release errors. No private JIDs,
   phone numbers or credentials. Do not infer HA storage cleanup from tool success;
   Codex verifies that separately.

Stop after reporting. This tests only the approved 35-byte fixtures, not arbitrary
media, production permissions, 2 GB performance or restart persistence.
