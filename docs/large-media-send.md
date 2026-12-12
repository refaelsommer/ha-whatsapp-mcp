# Sending large files with Dot — Person A and Person B

This guide describes the historical **0.1.26 direct-client release**. For the current hosted connector and Drive transfer procedure, see [Send files from the cloud or legacy computer](dot-operating-guide.md#6-send-files-from-the-cloud-or-legacy-computer).
Both account builds include the same `large-media-send.patch`. Installed 0.1.25
images do not expose `source_url`; update both apps to 0.1.26
and reconnect Dot so it refreshes the MCP tool schema.

For the installed Python bridge, local PDF commands and account restrictions,
start with the [Dot operating guide](dot-operating-guide.md). The bridge supports
`send_media --file` for local files up to 16 MiB without an HTTPS URL.

## Known proxy limitation discovered during remote-access research

The current HTTPS proxy sets `client_max_body_size 1m`. Consequently the 16 MiB
inline limit below is a server/adapter limit, not a verified end-to-end HTTPS
limit. Larger inline requests can receive HTTP 413. Local dry-run validation
does not test that proxy. The small JSON `source_url` route avoids this request
size issue. See the [research findings and follow-up plan](ha-always-on-research.md).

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
[one-time Dot chat approval](auto-chat-aliases.md#historical-direct-client-approval-0119) apply.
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

> When I ask you to send a file, select the correct Person A or Person B MCP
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

## Dot sees the server tool but cannot call it

A successful raw `tools/list` request proves server discovery, not that Dot's
active runtime exposes the tool. An assistant's statement about a "local approved
actions list" is not itself evidence of a particular setting or policy denial.
Do not repeatedly change HA versions or recipient settings when the server
already advertises `send_media` and sending is enabled.

Diagnose these layers separately for Person A and Person B:

1. **Server:** `tools/list` includes `send_media` and its `source_url` input.
2. **Client runtime:** the actual callable tool catalog includes this account's
   namespaced `send_media`. Record its exact callable name, or the concrete
   discovery/import error. A raw HTTP probe does not satisfy this check.
3. **Client policy:** distinguish a tool absent from the catalog from a visible
   tool whose invocation was denied. Capture the non-secret denial reason. Do
   not change global approvals or bypass the client through direct HTTP calls.
4. **File access:** identify the requested PDF's actual bytes and size. Small
   files can use base64 `data` within client request limits and the server's
   16 MiB limit. Larger files require a direct public HTTPS download URL.
   A Dot/cloud artifact URI or local file path is not automatically such a URL.
   `path` refers to a server-configured media folder; these HA apps do not
   configure one. Do not copy files into HA to work around this.
5. **Execution:** after discovery and approval are resolved, make only the
   user-requested send, record its returned message ID, and reconcile unknown
   delivery outcomes before retrying.

For local Codex-host MCP connections, the supported configuration includes
`enabled_tools`, `disabled_tools`, and `tool_timeout_sec`. If an allowlist is
present, preserve it and explicitly include `send_media`; a denylist is applied
after the allowlist. Approval modes are separate from tool visibility. Restart
or refresh the appropriate connection after a configuration/schema change.
For long URL uploads the client timeout must accommodate the one-hour server
limit. These settings must be checked on the host Dot actually uses, not assumed
from another Codex session.

Workspace-managed custom MCP plugins have separate tool controls and a Refresh
action. Newly discovered write tools may need administrator enablement. That is
a different setup from a direct local MCP connection; identify the actual setup
before giving UI instructions. A server cannot grant itself client permissions.

Official client references:
- [MCP connections and local configuration](https://learn.chatgpt.com/docs/extend/mcp)
- [Workspace plugin discovery and tool controls](https://learn.chatgpt.com/docs/enterprise/apps-and-connectors)
- [Dot computers and connected apps](https://learn.chatgpt.com/docs/dots?nav=overview)

Diagnostic prompt for Dot:

> Identify which computer/environment and connection provide Person A and B.
> For each, report whether `send_media` appears in your actual callable runtime
> catalog, its exact namespaced tool name if present, and any concrete discovery
> or policy error. Do not count a manually fetched `tools/list` as runtime access.
> If a filter is involved, identify its real configuration location and the
> relevant non-secret `enabled_tools`/`disabled_tools` entries or plugin tool
> setting. Do not invent a setting or change global permissions. Separately,
> confirm whether you can supply the requested PDF's bytes or a direct HTTPS URL.
> Do not send a test document or retry the pending PDF during this diagnosis.
