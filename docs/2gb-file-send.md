# Focused 2 GB file sending

**0.0.276 · [Send any file through 2 GB (2,000,000,000 bytes)](message-fidelity.md#send-any-file-through-2-gb).** For ZIP, PDF, a 120 MB video or any other file, use staged `write_approved_chat` with `operation=send_media` and `kind=document`. Use the returned `chunk_bytes` up to 5 MiB per upload call on a verified client. One original file, no Google Drive required. Use the real MIME type or `application/octet-stream` for unknown data. For original downloads through 2 GB use `get_approved_chat_media` with `file_output=original` and verify every page and the full hash. The 1 MiB JSON/preview and 16 MiB native limits do not cap this route. Verify the account, standing grant and recipient policy first.

The direct and approved-chat Drive begin routes preserve ordinary document display names such as `Meeting notes (final).pdf`. Drive staging and payload storage use generated IDs. Supply the matching MIME type. ZIP display names such as `Meeting notes (final).zip` require `application/zip`. Use one stable request key per authorized transfer.

## Hosted media capabilities by direction

On HA 0.0.129 both accounts advertise inline `send_media`, the approved-chat write wrapper, `drive_begin`, `drive_commit`, `drive_status` and `get_approved_chat_profile_picture`. Person A also advertises `drive_report_upload` for eligible jobs. On the Person A to Person B route, use the paired tools and the originating invocation fence. Discover the exact tools, limits and schemas on each connection.

The 2,000,000,000-byte Drive acceptance below covers sending a document to WhatsApp. The worker also implements attachment retrieval and older fixed-receipt download pilots. At 0.0.129 the hosted runtime exposed neither a general incoming attachment export to private Drive nor a voice transcription tool. A profile-picture read cannot retrieve an incoming attachment. Verify retrieval of bytes and successful audio interpretation separately before reporting that a hosted responder can answer a voice note.

For [original recordings up to 800 MiB](message-fidelity.md#retrieve-an-original-recording) in 0.0.251, use the authorized account’s `get_approved_chat_media` with the verified alias, exact message ID and `audio_output="base64"`. Verify the hosted client with synthetic `check_audio_transfer`, then start at `byte_offset=0` with `byte_limit=5242880` (5 MiB) or a smaller verified size. Verify each page and the complete file before processing. Preserve any delegated invocation fields. Automatically enrolled phones retain their narrower voice tools.

From 0.0.240, use the same reader with the exact alias and video message ID for approved MP4 clips up to 800 MiB. To recover an existing `CHAT_` alias under standing access, pass the exact verified canonical chat JID as `name` to that account’s `resolve_chat_by_name` with `chat_type` set to `contact` or `group`. No display name is needed.

On `VIDEO_PREPARING`, wait `retry_after_seconds` and repeat only the identical authorized read while the lease remains valid. Never start another invocation or request a grant to poll. Prepared results expire 120 seconds after completion. Inspect the chronological JPEG samples. The original accompanies them only up to 1 MiB. Explain gaps between samples and distinguish any separate voice-note transcript from visual evidence. See [incoming video checks](message-fidelity.md#inspect-an-incoming-video).

For current owner voice requests use the [Dot and Grok voice workflows](message-fidelity.md#transcribe-a-voice-note). The generic attachment limits above apply separately.

The requested large reverse transfer through Drive remains open. Acceptance requires a Read-authorized WhatsApp source, a private downloadable Drive object, byte-count and integrity verification, cleanup and a large-file test independent of outbound delivery.


## Send a PDF with an approved chat Write permission

A small PDF can use the same private Drive workflow as a large document. Keep one agent responsible for delivery through receipt and cleanup.

1. Resolve the exact destination on the authorized account. With an approved Write role, call its `write_approved_chat` with the resolved alias and `operation="drive_begin"`. The wrapper supplies the recipient. The account's media policy also checks the recipient, time window, file size and required caption prefix.
2. Supply the fields below inside `arguments`. Choose a stable request key for this delivery. Replace the example byte count and digest with the exact local file values. For PDFs use `application/pdf`. The transport filename accepts 1–128 ASCII letters, digits, dots, hyphens or underscores, excluding `.` and `..`. Use a filename such as `action-plan-he.pdf` for a Hebrew document. Keep the original bytes and intended Hebrew caption. Captions allow up to 2,048 UTF-8 bytes and must satisfy the account’s configured prefix.
3. Save the returned job ID and upload the original bytes to its private Google resumable session. Keep the session URL private. After Google acknowledges the full upload, call the same account’s `drive_commit` once. Poll `drive_status` for that job until delivery and cleanup are known. On the maintenance branch, failure to start the local fetch worker leaves the original job in `awaiting_upload`. Check that same job before deciding on any retry.

```json
{
  "alias": "<resolved chat alias>",
  "operation": "drive_begin",
  "arguments": {
    "filename": "action-plan-he.pdf",
    "mime_type": "application/pdf",
    "size": 98878,
    "sha256": "<64 lowercase hexadecimal characters>",
    "caption": "מצורפת תוכנית הפעולות לעיון.",
    "request_key": "example-action-plan-v1"
  }
}
```

| Observation | Agent action |
| --- | --- |
| Inline `send_media` reports “outside the approved cloud scope” | Check the exact operation and its argument constraints. A rejection alone cannot identify a missing recipient grant. Use the private Drive workflow only when authorized for the same file and destination and the first attempt definitively did not send. |
| Request key contains punctuation such as a dot | The automation journal key and the media request key have different formats. Choose a deterministic media key made of 1–128 ASCII letters, digits, hyphens or underscores before the first begin, for example `media-<sourcehash>-1`. Keep that media key for reconciliation. A dot is valid in the filename only. |
| `drive_begin` reports `REQUEST_DENIED` or “Media request denied” | Check the filename, byte count, SHA-256, request key, caption and account media policy. The error covers several checks. A confirmed invalid filename fails before this call reserves a key or creates a Drive session. When this was the first attempt for the key, correct the filename and reuse that key with the same account, alias, caption and bytes. |
| Begin timed out or a job already exists | Preserve the key and original metadata. Reconcile the existing job or repeat begin with identical metadata to recover its status. A missing job ID in a client response alone does not establish rejection. |
| Ordinary job received a progress-report denial | Upload reporting is optional. An account may expose `drive_report_upload` while restricting it to a job created by a specific progress-test grant. Continue the existing ordinary job through commit and status. |
| `media_state=succeeded`, receipt present, `drive_state=reconcile` | The document was sent. Poll status only. Report cleanup confirmed once `drive_state=deleted`. Never resend to force cleanup. |

On December 6, 2026 a 98,878-byte Hebrew PDF passed this recovery on a shared Write route. Changing only the transport filename preserved the file digest, produced one WhatsApp receipt and ended with confirmed Drive deletion.

## Reading progress after an interruption

Check the original job with the account-qualified `drive_status`. The three stages have separate evidence.

| Stage | What confirms it |
| --- | --- |
| Dot to Google Drive | Google confirms the full resumable upload with its final HTTP 200. When authorized, the optional MCP upload report can also record the acknowledged byte count. |
| Home Assistant fetching from Drive | When present, `ha_fetch_bytes` and `ha_fetch_percent` report progress reading the staged document. From 0.0.61, HA retains the first observed whole percentage between 1 and 99 in `ha_fetch_sample`, with `received_bytes`, `percent` and `observed_unix`. Small or historical jobs may have no sample. |
| WhatsApp delivery and Drive cleanup | `media_state=succeeded`, a WhatsApp receipt, and then `drive_state=deleted`. |

On December 6, Dot checked its accessible transfer history and found no ordinary transfer with a retained HA fetch sample. The streaming regression test captured 50%. Live verification remains open until an authorized transfer returns an intermediate sample.

In release 0.0.43, `drive_state=verifying_deletion` means Google accepted the delete with HTTP 204 and HA recorded that acknowledgment. HA retries the metadata lookup after a transient failure or restart. A subsequent 404 completes verification. An initial 404 without a recorded delete acknowledgment cannot prove this cleanup succeeded.

If the result is `upload_percent=100`, `media_state=interrupted`, `receipt=null` and `drive_state=review_required`, report “Uploaded to Drive; WhatsApp delivery unconfirmed; staged file retained.” Keep the original job ID. Do not start a replacement or delete the staged file. Version 0.0.41 periodically checks reviewed jobs for a confirmed receipt. That check can finish cleanup if delivery is subsequently confirmed. It does not resume a stopped send.

## Accepted transfer results — December 5, 2026

Dot verified private Drive document delivery of a 2,948,433-byte PNG from A, a 100,000,000-byte document from both A and B, and one 2,000,000,000-byte document from A with a WhatsApp receipt. The owner confirmed the 2 GB document in WhatsApp and waived a second full-size send from B. The Mac was outside the transfer path. All jobs reported Drive deletion through MCP status. Independent checks subsequently returned HTTP 404 for the staged Drive objects and found empty account scratch directories (details below). On December 6, an opted-in Person A self-chat transfer also produced a quoted progress message. The archive recorded an edit on that message 49 seconds after creation, with final text “🤖 ✅ Delivered to WhatsApp.” Only the final text and edit timestamp were verified from the archive. In the second Person A demonstration, Dot confirmed all twenty upload increments, including reconciliation at 75%. That job reached 100% at Google and was interrupted before a WhatsApp receipt was recorded. Its staged object remains retained for review. The owner waived the Person B live progress test.


Owner narrowed the task on December 5: permanent file sending on Person A/B
without the Mac. Broader migration and restart infrastructure are out of scope.
Owner re-enabled HA notifications on December 5 for needed input and Dot tests;
respect quiet hours. Owner is available for test handoffs again.

## Live size acceptance

Dot verified the cloud → private Drive → HA → WhatsApp path with the same
100,000,000-byte document on both accounts. Its SHA-256 was
`3b5558ac805df50059b8f03cc1c36c8c74791c4f974fb8d145d7b3a88ca6f97f`.
Each upload used 12 acknowledged chunks and returned HTTP 200. Each account
produced a WhatsApp receipt from one commit. Person A took 134 seconds and
Person B took 143 seconds. Both jobs reported `media_state=succeeded` and
`drive_state=deleted`. Dot removed the generated cloud fixture. The later independent cleanup check below covered both 100 MB jobs.

Person A also delivered exactly 2,000,000,000 bytes. Google acknowledged the final upload, the account endpoint returned a WhatsApp receipt and confirmed Drive deletion, and the recipient screenshot showed the 2 GB document. The later inspection found the account staging areas empty. Person B size testing concluded at 100 MB as requested.

Dot reported fixture SHA-256 `f87f0b02f90a36ee4c4b7a81a370d2e7165159e63630646b6856d6a0c75f1549`. The cloud-only transfer took approximately 44 minutes including interruptions, recovery within the same resumable upload session, and delivery. Google returned HTTP 200, and one commit produced one WhatsApp receipt. Dot verified removal of its generated fixture and temporary session artifacts.

## Earlier implementation and checks

- HA reports A/B 0.1.30 and gateway 0.0.8 started. Both accounts allow sends;
  their existing recipient lists must remain unchanged.
- Both HA cloud endpoints expose inline media sending and polls. Drive staging still awaits deployment and end-to-end acceptance.
- Existing account source supports HTTPS document streaming up to
  2,000,000,000 bytes and unlinked encrypted temporary upload storage.
- Secure MCP Tunnel has a 120-second absolute request deadline and 10 MiB
  serialized envelope limit: https://developers.openai.com/api/docs/guides/secure-mcp-tunnels
- Dot verified a 29-byte Library upload, but cookie-free download returned 401.
  At the initial check Dot reported no service with verified 2 GB upload, temporary
  download links and deletion. Its cloud computer has approximately 19.9 GB free.
- Earlier live cloud acceptance proved only small-file sends/downloads.

## Focused implementation

Prepared whatsapp_mcp_gateway/file_send.py, reusing the existing streaming
sender, TLS transport and durable send ledger. It returns a job immediately,
keeps one active send per account and records uncertain outcomes without resend.
Only explicit configured recipients are accepted; the account server still
enforces its own permissions. URLs/file bytes are not stored in the job ledger.
Six focused file tests pass, including real loopback HTTP on both routes and
restart uncertainty. Sixteen existing pilot/read/write configuration tests also
pass. Startup, tool dispatch and image packaging now include the module; both
accounts default to disabled. No image was built/deployed and Dot has not seen
these tools. No new HA permissions have been applied.

## Remaining work

1. Owner approved private Google Drive staging for both accounts. Route by raw
   byte length: 1–10,000,000 through MCP in chunks of at most 262,144 bytes;
   10,000,001–2,000,000,000 through Drive. Check empty-file support separately.
   Test the Drive path with a small fixture before attempting large transfers.
2. Local background tools and disabled configuration are integrated. Build and
   deploy only after the transfer route is approved; configure each account with
   its existing allowed recipients and pinned private upstream. Preserve tunnels
   and legacy integrations.
3. Refresh plugin tools/descriptions and verify Dot's actual discovery.
4. After the small fixture, send 100,000,000 bytes from each account. Once both
   pass, send 2,000,000,000 bytes from Person A only to the approved destination. Verify WhatsApp receipt, size
   and content integrity; do not infer success from synthetic tests.
5. Verify deletion of temporary transfer objects and HA upload payloads.

Do not claim completion until the Person B 100 MB test, the Person A 2 GB test and cleanup are verified.

Acceptance requires the Mac powered off for the small-file and full-size tests.
Verify permanent deletion of each staged Drive file and cleanup on HA.
Neither the production routing nor the 2 GB sends have been verified.

## December 5 — Dot's private Drive acceptance

Dot reported a cloud-only round trip of 100,000,000 bytes. Upload using a local
file reference took 17.95 seconds. Source and downloaded bytes matched, with
SHA-256 a993f8c574e0fea8c1cdcbcd9408d9e2e107ee6e4d120edcfa11decd53fa0cae.
Permanent deletion was followed by a file-ID lookup returning 404; Dot verified
both local copies were absent. Retention of the connector's temporary readback
reference is unverified. Next acceptance covers a private authenticated HA
download, WhatsApp delivery and cleanup before full-size A/B sends.

Dot subsequently generated exactly 2,000,000,000 bytes. The connector rejected
the upload before file creation because its local-file input limit is 536,870,912
bytes. Dot removed the fixture. Use a Google Drive resumable upload session
or split the input into private parts below the connector limit and verify the
reassembled stream; neither alternative has passed the 2 GB test yet.

December 5: both account policies now grant send_media for inline document or
image data to the same explicit recipients as send_poll. Supply path="" and
source_url="" explicitly. Both apps restarted and both plugin descriptions and
tool catalogs were refreshed. Dot discovery and delivery under this grant remain
unverified. Base64 and protocol overhead count toward request limits; this
single-call route does not cover the full 10 MB range or the planned 2 GB route.

The owner subsequently confirmed receiving a PDF sent by Dot after the Personal A
self-chat test prompt. Receipt ID, tool invocation and byte count were not supplied.
Personal B delivery under the permanent grant and the Person A 2 GB send remain unverified.

Dot reported HTTP 413 sending an approximately 2.95 MB PNG inline. No image
message was accepted. The pinned MCP HTTP handler allocates a request limit
based on base64-encoding the media ceiling plus 1 MiB; the exact hop issuing
the 413 is unknown. A successful small PDF does not establish the inline limit.
For a preview, encode a smaller JPEG locally before calling send_media.
Preserving the original bytes requires the chunked or staged transfer path.

The owner confirmed that the smaller JPEG reached the Personal A self-chat.
The exact delivered size and receipt were not reported. This verifies image
delivery for that example; the original PNG and the inline limit remain unverified.

Private Drive fallback implementation in progress: drive_staging.py validates
a file ID against its account-specific staging folder, owner, size and SHA-256
before retrieval or deletion. A successful delete requires HTTP 204 and a
subsequent 404. This helper has no live OAuth binding or exposed tool yet.
Dot should use a fresh temporary copy, never an original document. Fall back
only on an explicit size rejection before acceptance; reconcile ambiguous sends.

The gateway must initiate the Drive resumable upload with its own app-scoped
OAuth grant so it can access and delete the object. Dot uploads the bytes to
the returned session URL; the URL is confidential and must never be logged.
This design avoids the connector's 512 MiB local-file ceiling. The source
contains an offline OAuth bootstrap and Drive session allocator. Their live
integration, delivery and cleanup tests are pending. For one-time consent,
supply a Google Desktop OAuth client JSON outside the repo, with Drive API
enabled; scripts/authorize_drive_staging.py opens Google's consent page and
writes an exclusive 0600 credential file. Never paste credentials into chat.

The dedicated project OAuth grant passed a private upload, byte-for-byte
readback and deletion check on the setup Mac. The account coordinator adapter
now feeds verified Drive bytes into the existing media controller and separates
cleanup from dispatch. Local tests cover chunk boundaries, corrupt content,
ambiguous send outcomes and cleanup failure after a receipt. These are
component tests; no deployed Drive MCP job or Mac-off delivery has passed.

Candidate account builds now include drive_begin, drive_commit and drive_status
when v2 account media and a private Drive configuration are enabled. Sending
uses the account's existing admission policy and provider. Candidate runtime
and cleanup verification are pending; production tool discovery is not yet ready.

December 5: created distinct private staging folders for A and B. A setup-host
test uploaded 100,000,000 bytes using resumable PUTs to the Person A folder,
read the bytes back (SHA-256 5775b33226f152a0b1640906a59c1081149f8832aa4f7d0113453d0a864e8a22),
and verified permanent deletion. Dot-to-WhatsApp delivery from HA remains pending.

The v2 admission policy accepts explicitly configured long-lived service windows. Each file still has a separate deadline of at most 24 hours and a fixed account, recipient, byte count and checksum. Existing expiry timestamps are respected.

December 5 deployment: Person A and B now run verified accounts 0.1.40. Authenticated HA tool discovery returned drive_begin, drive_commit, drive_status, group_info, typing, send_media and send_poll for each account. Requested both private plugin refreshes. Drive delivery and cleanup acceptance from Dot is pending.

December 5 acceptance: Dot sent an original 2,948,433-byte PNG as a document from Person A through private Drive using its cloud computer. Google returned HTTP 200. Dot reported a WhatsApp receipt, media_state=succeeded and drive_state=deleted. Cleanup was confirmed through MCP status only. Independent Drive inspection, physical Pi cleanup, Person B delivery, 100 MB and the Person A 2 GB send remain unverified.

## Planned WhatsApp upload progress

This optional feature is planned for future transfers on both accounts. The active 2 GB acceptance test continues under its original workflow.

- At job creation, Dot can request updates in the language of the original request. HA checks permission to post progress in the exact account and chat before creating one status message. Store its WhatsApp message ID with the job.
- For a direct upload to private Drive, Dot reports the cumulative byte offset acknowledged by Google. The job ID alone carries no byte count. Bind reports to the authenticated account and job, validate against the declared file size, and ignore repeated or older offsets. Edit the status message at each new 5% threshold reached. If several thresholds pass between reports, show only the latest.
- Once Drive confirms the complete upload, show “Sending to WhatsApp…” in the request language. Show “Sent” only after a WhatsApp receipt. Keep delivery, failure, uncertain outcomes and Drive cleanup distinct. Delete the staged file after confirmed delivery under the existing cleanup policy.
- Limit the MCP’s edit authority to the status message it created for that job and chat. Dot needs no general edit grant. If WhatsApp rejects an edit because its window expired, stop intermediate updates and post at most one final status. Persist progress and reconcile uncertain sends before retrying to avoid duplicates.

Acceptance tests should cover both accounts, localized wording, disabled progress, duplicate and out-of-order reports, skipped thresholds, restart recovery, expired edits, cross-account and wrong-chat denial, and delivery failure. Verify that reaching 100% on Drive never announces WhatsApp delivery and that retries produce at most one final status.

Implementation started in the worker build sources: Drive fetch progress records cumulative HA-accepted bytes at five-percent boundaries and records the final byte count after full size/hash verification. Existing jobs without observations omit these fields. This tracks the Pi fetching from Drive; it does not measure the preceding cloud upload or establish a WhatsApp receipt. Worker release integration, localized in-chat reporting, message ownership and live acceptance remain open.

Shared HA app 0.0.20 includes the fetch-progress implementation in both account coordinators. Packaged socket checks passed for ARM64 and AMD64 in [CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47573646866), including an existing job without progress and isolation from the other account. HA confirmed 0.0.20 started. A live file transfer has not yet independently verified these fields. Chat status messages and cloud-to-Drive upload progress remain open.

### Independent cleanup check, December 5

On the running combined HA app, an operator reopened the account-local Drive job databases read-only, obtained the exact file IDs for all six rows marked deleted, and issued a fresh authenticated Google Drive metadata GET for each. All six returned HTTP 404, including the PNG, both 100 MB jobs and the 2 GB job. The two account scratch directories contained zero files; neither coordinator root contained unexpected entries. Under the respective worker UID and GID, the descriptor scan inspected three processes per account (including the inspector), without permission errors or matching temporary payload descriptors. This is a point-in-time check of the running app and its staging areas. It does not inspect WhatsApp device storage, old HA backups or forensic disk remnants. No payload content was read or deleted by this check.

Release source 0.0.22 adds optional account-qualified drive_report_upload to record Dot's acknowledged Drive offsets. It requires a successful native status lookup and checks the server's job size; the high-water mark persists per account generation. Local tests cover a restarted reporter, older offsets, oversize offsets and a denied foreign job. Activation, in-chat progress publishing and live acceptance remain pending.

The transfer notice coordinator has synthetic coverage for English and Hebrew, five-percent edits of its own receipt, one final replacement after a confirmed edit-window rejection, and suppression of duplicate sends after an uncertain result or restart. It still requires a job-bound production WhatsApp provider and live acceptance before enabling it.

The shared gateway now supports an opt-in adapter for accounts already authorized for the relevant scoped text send and edit. On such a route add drive_begin_with_progress and drive_sync_progress together. Begin uses the normal Drive declaration plus progress_language (en or he) and a verified same-chat reply_to. Later offset reports and commit attempt updates; drive_sync_progress({job}) observes the native status and updates the job’s own notice. Plain drive_status is read-only. No live route has been enabled. Accounts without scoped edit access still require a dedicated job-bound provider.

With both progress routes explicitly enabled, HA polls opted-in jobs every ten seconds for up to 24 hours from opt-in. The monitor resumes after an app restart, skips uncertain notice reservations and stops polling after a terminal notice. Dot still reports Drive upload offsets while it owns the upload session. Fetch and delivery updates then continue on HA.

The native worker candidate adds an internal edit_transfer_notice operation for accounts with a separate private 32-byte notice signing key. HA signs the exact job, account, recipient, quote, returned notice receipt, replacement text and short expiry. The worker checks the signature, the archived outbound text message, its quote and the native recipient policy. The shared gateway rejects configurations that would expose edit_transfer_notice directly. Person B's generic edit_message denial still applies. Activation requires a worker image containing the handler, a reviewed account catalog and a constrained native grant before enabling progress notices.

For a bounded acceptance test the operator can configure notice_fixture with one chat_jid, reply_to, request_key, starts_at, expires_at and reviewed catalog_sha256. The time window must fit within one hour and the current quoted-send grant. The gateway binds the notice to that exact Drive request key and suppresses later notices after expiry. The worker separately verifies the exact chat and quote on signed edits. Set the same reviewed combined catalog hash when running the reaction fixture alongside this test.

### Shared app storage audit

Run the operator script `scripts/audit_media_payloads.py` inside the Linux app namespace with `--account person-a` (or the actual worker slot) and `--proxy-dir` for each verified proxy temporary directory accessible in that namespace. The account option checks the worker’s media-tmp directory, its Drive coordinator directory, shared temporary files and open file descriptors. The default uses the legacy layout. Missing directories or incomplete inspection produce an inconclusive result. Record the timestamp and result after delivery. Check external proxy storage and Google Drive separately.

The coordinator source checks the media ledger before validating a completed Google upload. If the media job has left the receiving state, commit returns the existing job for reconciliation. An interrupted job without a receipt retains the staged file for operator review. This guard requires a worker image containing the change.

The coordinator periodically rechecks jobs held for review. If the same account's media ledger later confirms successful delivery with a valid receipt, the coordinator resumes cleanup of that job's original staged Drive object. A missing receipt leaves the object under review. This reconciliation path does not dispatch a WhatsApp message.

### Cancel an uncommitted Drive upload

An HA administrator can call `hassio.addon_stdin` for the WhatsApp MCP app with JSON input containing `operation: drive_cancel`, the account reference and the exact job ID. Cancellation fences commit and releases the receiving job. It closes the upload session, deletes only the verified staging object, and checks that Google returns 404. Read the account's `drive_status` and confirm `cancelled_deleted` with an empty receipt. If cleanup is pending, repeat the cancellation for that same job. A committed job is ineligible. Preserve the replacement request key.

An assistant with the account's full Drive transfer tools can call `person_a__drive_cancel({"job":"<job ID from drive_begin>"})` (or the Person B equivalent) when the user cancels an uncommitted transfer. It deletes that job's private staged object. Success is `drive_state=cancelled_deleted` with an empty receipt. On an uncertain result, check `drive_status` for the same job. An already committed transfer is ineligible.
