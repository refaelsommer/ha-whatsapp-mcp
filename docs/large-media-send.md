# Sending large files with Dot — Personal A and Personal B

Status: released as **0.1.26** for both accounts; live HA transfer verification pending.
Both account builds include the same `large-media-send.patch`. Installed 0.1.25
images do not expose `source_url`; update both apps to 0.1.26
and reconnect Dot so it refreshes the MCP tool schema.

## Tool contract

Use the selected account's existing `send_media` tool:

```json
{
  "recipient": "AUTO_EXAMPLE",
  "kind": "document",
  "source_url": "https://files.example.com/report.pdf?temporary-download-token=EXAMPLE",
  "file_name": "report.pdf",
  "mime_type": "application/pdf",
  "caption": "Requested report"
}
```

Replace the example alias and URL with real values. `recipient` also accepts a
verified WhatsApp JID or international phone number. Aliases resolve within the
selected account only. Existing send permissions and the
[one-time Dot chat approval](auto-chat-aliases.md#one-time-dot-approval-0119) apply.
Do not infer that a Slack trigger authorizes an unrelated file transfer.

- `source_url`: public HTTPS URL returning HTTP 200 and the actual file bytes.
  Signed download URLs are supported; HTML preview/login pages are not files.
  Private, loopback and link-local destinations are blocked, including redirects.
  URL user/password credentials are not supported. Keep signed URLs private.
- Supply exactly one source: `source_url`, inline base64 `data`, or existing
  configured `path`. The URL route is the large-file route.
- `kind: "document"`: up to **2,000,000,000 bytes**, checked against declared and
  actual streamed size. Large images/videos must be sent as documents; this
  preserves their original bytes rather than promising native video playback.
- URL images/videos/audio and existing `data`/`path` sends remain capped at 16 MiB.
  Existing download limits are unchanged.
- `file_name` is required for URL documents; provide a basename, not a path.
  Supply an accurate MIME type when known; otherwise content detection is used.
- One URL send at a time per account; no automatic queue. The total deadline is
  one hour. The download URL must remain accessible long enough for the transfer.
  Dot's MCP client timeout must also permit a long-running call.

## Storage and cleanup

The URL response streams directly into encryption. The MCP does not save a
plaintext source file, base64 payload or full file in memory/SQLite. WhatsApp's
upload protocol requires a seekable encrypted spool: it temporarily consumes
local disk space up to the file size plus encryption overhead. Allow more than
2 GB free for a maximum-sized document, plus space for other running transfers.

The spool's pathname is removed **before any payload is written**. Its open file
descriptor is closed on success, upload/send failure and cancellation. Process
termination also releases the unlinked file. Startup removes any empty named
upload artifacts left by a crash between creation and unlinking. No completed
transfer payload remains as a file in the MCP container or HA add-on storage;
there is no media cache to copy into a subsequent HA backup. This is cleanup,
not a claim of forensic secure erasure of underlying storage blocks.

Message history, captions, filenames, sizes, IDs and WhatsApp media references
remain in the archive. The MCP does not delete the user's source URL/file or
WhatsApp's sender/recipient/device/server copies. It cannot guarantee that only
one copy exists globally. The no-retained-payload guarantee concerns this new
URL upload path; it does not delete user-owned files supplied through `path`.

## Prompt for Dot

> When I ask you to send a file, select the correct Personal A or Personal B MCP
> and the approved recipient JID or AUTO alias. Preserve the existing one-time
> chat-name and writing-approval workflow for a newly unapproved chat; reuse a
> valid saved approval thereafter.
>
> For a large file, call `send_media` with `source_url` pointing to the actual
> publicly reachable HTTPS file, `kind: "document"`, a meaningful `file_name`,
> optional accurate `mime_type`, and the requested caption. The document limit
> is 2,000,000,000 bytes. Send large images/videos as documents. Do not put a
> multi-GB base64 value in an MCP request or stage a copy in Home Assistant or
> the Raspberry Pi container. If no supported source URL is available, obtain
> one through an authorized source workflow; do not invent a URL or upload a
> private file to a new third-party service without authorization.
>
> Let the call finish; allow up to one hour and run at most one URL send per
> account. The MCP streams and encrypts the file and releases its temporary
> storage automatically. Do not issue a separate cleanup or message deletion.
> On success, save the returned message ID and report completion once.
>
> Do not blindly retry a timeout, disconnection, or send/archive error: delivery
> may have succeeded despite a missing response. Inspect the target chat and
> reconcile the outgoing message first. A source/validation/upload error before
> sending can be corrected, but do not queue repeated sends automatically.
> If the tool schema lacks `source_url`, report that the MCP needs its updated
> release and a tool-schema refresh; do not substitute a giant inline upload.

## Validation

The patched Go tests cover byte limits, cancellation, unlinked spool behavior,
cleanup on success/upload failure/send failure, blocked local addresses and
unsafe redirects. The Go suites passed in all four native ARM64/AMD64 image builds, and all 18
Python regression tests passed. Both published image manifests and every payload
layer were fetched anonymously and hash-verified. A real 2 GB WhatsApp send and HAOS disk/restart observation remain release
acceptance checks; unit tests do not prove live delivery or transfer speed.
