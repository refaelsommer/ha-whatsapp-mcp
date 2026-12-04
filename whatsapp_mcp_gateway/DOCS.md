# Cloud connectivity pilot — Person A and Person B

This experimental HA app tests a private connection from Dot cloud to the Pi.
Version 0.0.4 exposes `connection_health` plus six bounded synthetic transfer
tools. It has no WhatsApp credentials, recipient list or messaging actions.
Existing WhatsApp apps are unchanged. Synthetic writes touch only test memory.

## Required setup

Create two separate Secure MCP Tunnel identities for the intended ChatGPT
workspace/account and grant each runtime key only the tunnel access it needs.
Verify custom MCP plugin availability and write-tool eligibility before planning
the later messaging phase. Enter credentials only in the HA app's protected
Configuration fields, never in chat or commands. HA stores options on disk;
protect backups as they can include configuration secrets.

| Option | Purpose |
| --- | --- |
| `person_a_tunnel_id` | Tunnel serving Person A's pilot endpoint. |
| `person_a_runtime_key` | Runtime credential authorized for that tunnel. |
| `person_b_tunnel_id` | A different tunnel serving Person B's endpoint. |
| `person_b_runtime_key` | Runtime credential authorized for Person B's tunnel. |

Both accounts must be configured; duplicate tunnel IDs are rejected. Start the
app and enable HA start-on-boot/watchdog as appropriate. The app opens no mapped
port and uses no HA Core/Supervisor API. It initiates outbound HTTPS to the tunnel
service. Its MCP routes bind only to loopback inside this container.

In ChatGPT, create two private MCP plugins using the corresponding tunnel IDs.
Name them Person A Connectivity Pilot and Person B Connectivity Pilot. Review
and authorize the connections through the product UI. Do not choose a different
workspace just to bypass a restriction.

## Test from Dot cloud

1. Discover `connection_health` in each plugin.
2. Call with `{"nonce":"person-a-cloud-check"}` on Person A and an independent
   nonce on Person B.
3. Check `account`, the exact nonce, `status: ok`, `mode: pilot_read_only` and
   `whatsapp_access: false` in the result.
4. Disconnect the Mac and repeat; then repeat from a Slack-triggered wake.
5. Restart this HA app and verify that both connections recover.

The local `/health` endpoint reports only that the Python HTTP server runs; it
does not prove OpenAI polling or Dot connectivity. Only successful remote calls
complete the pilot. Keep nonces non-sensitive; do not include names, JIDs or keys.

## Failure and rollback

Missing credentials: the app exits with a generic configuration message. If a
child process exits, the supervisor stops the other children rather than leaving
one account silently disconnected. HA watchdog/restart behavior needs live testing.
For missing tools, verify tunnel readiness, workspace association and plugin
connection; do not change WhatsApp recipient permissions.

Rollback: stop this app and disable the two pilot plugin connections. Revoke
unused tunnel keys if desired. Existing WhatsApp apps and Mac clients continue
to operate independently. No account session or message database is migrated.

The tunnel implementation is pinned to v0.0.22 with build-time SHA-256 checks.
Upstream licensing: https://github.com/openai/tunnel-client/blob/master/LICENSE
Architecture and implementation tracking are in the repository's
`docs/ha-cloud-implementation-plan.md`. This is a pilot, not a completed
always-on WhatsApp deployment.

## Startup readiness

Version 0.0.2 waits up to 30 seconds for the local health server before launching
either tunnel client. A running HA container alone does not prove connectivity.
If logs report `startup catalog failed; control-plane polling disabled`, check
local server readiness and update the pilot before attempting plugin registration.
Use separate restricted runtime keys with Tunnels Read/Use only, and record their
expiration privately. Renew before expiration; never paste keys into Dot or docs.

Version 0.0.3 explicitly disables upstream OAuth discovery for this health-only
loopback server and polls only the MCP channel. This does not disable tunnel
authentication or grant WhatsApp access. Select No authentication in the private
plugin for this pilot only; production upstream authentication is a separate step.

# Synthetic cloud acceptance — Person A and Person B

Version 0.0.4 adds test-only writes to the existing pilot plugins. It has no
WhatsApp credentials, recipient list, HA API access, external download URLs or
filesystem payload storage. Existing production apps are unchanged. Successful
tests do not authorize live WhatsApp reads or writes.

## Authentication and limits

Requests use the existing private Secure MCP Tunnel and workspace-bound plugin.
The HTTP server binds only to container loopback; there is no public upload URL.
“No authentication” in the pilot plugin means no additional upstream OAuth,
not public access. Never publish or map the local port. Tunnel keys remain in
protected HA options. Separate routes select the account on the server; callers
cannot supply an account field to switch accounts.

Each account has at most four jobs (including released/failed tombstones until
expiry), each at most 65,536 bytes. Chunks contain at most 4,096 decoded bytes;
the HTTP request cap remains 16 KiB. Responses contain at most one chunk. The
five-minute TTL starts at creation and is never extended by reads/retries. A
one-second background sweep removes expired jobs. Release erases payloads
immediately; hash failures also erase payloads. In-memory jobs disappear on
process restart. This is deliberate test behavior, not production recovery.
Python/runtime copies are not a cryptographic memory-erasure guarantee. No
payload is written by this app to container or HA files; host swap/core dumps
and copies retained by the client are outside this guarantee.

The short calls and job polling avoid relying on long MCP requests or giant
base64 envelopes. This stage proves only small-file transport, not 2 GB support.
Production needs separately approved authorization, persistent metadata-only
job recovery, uncertain-send reconciliation, resource limits, and cleanup tests.

## Tool discovery and permissions

Keep both existing tunnel identities. After updating this HA app, refresh the
MCP action catalog for BOTH existing private plugins in ChatGPT Settings. Review
and approve only the six synthetic tools below. Do not create duplicate tunnels
or use a local client fallback if discovery fails. A write approval prompt is
expected for synthetic_begin/upload_chunk/commit/release when the client policy
requires it. Do not bypass it or change unrelated permissions.

`connection_health` remains unchanged for compatibility. Its `pilot_read_only`
mode describes that health operation; the full catalog now includes synthetic
writes. All results explicitly report `whatsapp_access: false`.

Tool names below are exact server names. Dot's runtime names are discovered,
not assumed: use the Person A / Person B Connectivity Pilot namespaces. The
previously proven health runtime names are
`mcp__codex_apps__person_a_connectivity_pilot_connection_health` and
`mcp__codex_apps__person_b_connectivity_pilot_connection_health`.

## Exact schemas

### `synthetic_begin`

Create a synthetic upload job. Same request_key and metadata reuse the job until expiry. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "request_key": {
      "type": "string",
      "pattern": "^[a-zA-Z0-9_-]{1,64}$"
    },
    "size": {
      "type": "integer",
      "minimum": 1,
      "maximum": 65536
    },
    "sha256": {
      "type": "string",
      "pattern": "^[a-f0-9]{64}$"
    }
  },
  "required": [
    "request_key",
    "size",
    "sha256"
  ],
  "additionalProperties": false
}
```

### `synthetic_upload_chunk`

Upload up to 4096 decoded bytes in order. Identical chunk retries are safe. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    },
    "offset": {
      "type": "integer",
      "minimum": 0
    },
    "data_base64": {
      "type": "string",
      "maxLength": 5464
    }
  },
  "required": [
    "job_id",
    "offset",
    "data_base64"
  ],
  "additionalProperties": false
}
```

### `synthetic_commit`

Queue asynchronous SHA-256 verification. Poll synthetic_status; does not send any message. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

### `synthetic_status`

Read upload, queued, ready or failed state. Unknown and expired jobs are not found. Read-only: true.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

### `synthetic_download_chunk`

Download at most 4096 bytes from a verified synthetic upload. Returns chunk SHA-256. Read-only: true.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    },
    "offset": {
      "type": "integer",
      "minimum": 0
    }
  },
  "required": [
    "job_id",
    "offset"
  ],
  "additionalProperties": false
}
```

### `synthetic_release`

Erase synthetic payload immediately. Repeat calls succeed. Metadata stays until expiry for deduplication. Read-only: false.

```json
{
  "type": "object",
  "properties": {
    "job_id": {
      "type": "string",
      "pattern": "^test_[a-f0-9]{32}$"
    }
  },
  "required": [
    "job_id"
  ],
  "additionalProperties": false
}
```

## State and retry contract

`synthetic_begin` returns account, job_id, state=uploading, size, received=0,
sha256=null, expires_in_seconds, whatsapp_access=false. Reusing request_key
with identical size/hash returns the same job until expiry; conflicting metadata
fails. After expiry, the key can create a new test job. Do not use that behavior
as a production send-deduplication contract.

Upload is sequential; offset equals received. An identical already-written
range is accepted without appending again; a changed retry or gap fails.
Commit requires all expected bytes, returns queued and starts a worker. Status
returns ready with the actual SHA-256, or failed for mismatch. Repeated commits
in queued/ready/failed states do not schedule additional work. Released jobs
cannot be uploaded, committed or downloaded. Release is idempotent even for an
unknown or wrong-account ID and never changes the other account's job.
Download requires ready, returns offset, next_offset, eof, data_base64,
chunk_sha256 plus job status fields. Poll status at most once per second until
ready/failed or expiry. Tool validation failures return isError=true; do not
blindly retry bad arguments. Unknown, expired and cross-account jobs yield the
same not-found error. Job IDs are opaque; retain their account qualification.

## Prompt to paste into Dot after refreshing both plugins

```text
Use only your cloud runtime and the existing Person A Connectivity Pilot and
Person B Connectivity Pilot plugins. Do not use the Mac or existing WhatsApp
connections. These are synthetic tests only; do not read or send WhatsApp.
Discover and report the actual runtime names for connection_health and all six
synthetic tools documented below. If missing or denied, report the exact error
and stop the affected account; do not substitute another connection.

For EACH account independently:
1. Call connection_health with a distinct non-sensitive nonce.
2. Materialize this harmless UTF-8 fixture on your cloud computer, compute its
   byte count and SHA-256 yourself, and base64 encode the actual bytes:
   Bytes: b'Cloud MCP synthetic round trip\n'
   Expected size: 31
   Expected SHA-256: 09dd24b64f030b21c739f1832ad30fedf9b4dfa5c8ffd79f3cefea119580afa8
   Expected base64: Q2xvdWQgTUNQIHN5bnRoZXRpYyByb3VuZCB0cmlwCg==
3. Call synthetic_begin with a fresh account-qualified request_key (ASCII
   letters/digits/underscore/hyphen, max64), size and sha256. Save the job_id.
   Repeat the identical call and verify the same job_id.
4. Call synthetic_upload_chunk with job_id, offset=0 and data_base64. Repeat
   identically and verify received did not grow. Only harmless fixture bytes.
5. Call synthetic_commit with job_id. Record queued; poll synthetic_status
   until ready or failed (at most once per second). Verify account, size,
   SHA-256 and whatsapp_access=false. A fast completion is valid; do not invent
   a pending state beyond the actual commit response.
6. Call synthetic_download_chunk with job_id and offset=0. Decode and save the
   returned bytes on the cloud computer; independently verify exact contents,
   size, full SHA-256 and chunk_sha256, eof=true and next_offset=size.
7. Call synthetic_status for this job_id through the OTHER account; expect
   isError=true, not found. Do not use real chat IDs or any private file.
8. Call synthetic_release twice through the correct account. Both should
   return released. Download must then fail with isError=true.
9. Repeat with a 12,288-byte harmless fixture: bytes(range(256)) repeated 48
   times. Compute its SHA-256 locally; upload/download in 4,096-byte chunks,
   verifying every chunk and the complete reconstructed file; release at end.
10. Create one small expiry-test job. Retain its account-qualified ID and
    return on a later wake after >300 seconds. Expect status not found/expired.
    Report this separately as pending until the later call actually runs.

Provide actual tool names, inputs except large base64, outputs, hashes and
execution location for both accounts. Report any write approval prompt and its
outcome. Never claim that these tests prove WhatsApp permissions or 2 GB support.
No live WhatsApp stage is authorized by this test.
```

## Following acceptance

Codex records independent results for both accounts and fixes failures before
requesting owner approval for live scope. Repeat health and synthetic reads
with the Mac powered off, after a pilot restart, and from a Slack wake. A restart
must make old test jobs unavailable; a new request_key starts a new test. Do not
restart either existing WhatsApp app for this test. The later authorization
migration must snapshot exact account-specific allowlists and local policy into
private deployment state, test parity without widening access, and preserve
AUTO alias account scope and invocation/edited-message routing. Only then
present the proposed live scope for explicit owner approval.
