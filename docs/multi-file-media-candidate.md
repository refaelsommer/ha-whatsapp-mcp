# Multi-file media coordinator candidate

Status: local candidate only. Not installed, not exposed to Dot, and not an
authorization to send. Person A and Person B use separate immutable policy
identities. Existing exact-file pilot clients retain their v1 contract.

## Implemented boundary

`MediaAdmissionPolicy` comes from trusted configuration. It fixes the account,
approved canonical recipients, policy interval, maximum file bytes, active-job
cap, per-job lifetime and optional caption prefix. The atomic ledger records the
first accepted time and policy fingerprint; retries cannot renew a deadline.
`MediaManager` retains private file metadata only in memory and reuses the
existing exact-file controller for each admitted job.

The explicitly selected v2 Unix socket accepts `POST /v2/call`, with JSON:

```json
{
  "tool": "media_begin",
  "arguments": {
    "request_key": "stable-intent-key",
    "recipient": "31600000001@s.whatsapp.net",
    "filename": "fixture.txt",
    "mime_type": "text/plain",
    "caption": "fixture",
    "size": 35,
    "sha256": "<64 lowercase hexadecimal characters>"
  }
}
```

The number above is synthetic documentation data, not a configured recipient.
The recipient must already be in the trusted policy. AUTO alias resolution is not
implemented at this boundary. No account, approval, expiry, URL or filesystem
path is accepted from callers. Unknown fields and old v1 begin arguments fail.
The original v1 listener still uses `/call` and only accepts `request_key` for
begin; there is no implicit protocol upgrade or fallback.

Both protocols retain the short operations `media_upload_chunk` (job, offset,
canonical data_base64, sha256), `media_commit`, `media_status` and `media_cancel`
(job). A commit verifies and queues data; a background worker performs provider
I/O. A successful commit alone is not a delivery receipt. HTTP bodies remain
bounded to 384 KiB and decoded chunks to 256 KiB. Sockets require a private 0700
parent and use 0600 permissions. This is an internal interface, not a public
HTTP endpoint or a replacement for cloud authorization.

## Retry and cleanup behavior

- Reuse the same request key and identical metadata for one send intent. Changing
  metadata with the same key is denied. A different key declares a new intent;
  never create one merely because a committed request timed out.
- Successful, cancelled, expired, interrupted and uncertain jobs retain durable
  outcome metadata but release payloads and in-memory private controllers.
- Restart does not reconstruct payloads or resend. Previously receiving/verified
  jobs become interrupted; dispatching jobs become unknown_outcome. Inspect and
  reconcile unknown outcomes before authorizing any replacement send.
- Multiple managers in one process may share one payload pool and its combined
  quota. This does not reserve storage across independent container processes.
- The provider must recheck its own current permissions. Admission is not proof
  of delivery authorization at dispatch time.

## Validation and remaining integration

Local tests exercise A/B socket requests, same-key/chunk retries, simultaneous
file admission caps, shared pool limits, foreign-job rejection, policy changes,
hash failure, expiry, lost responses, restart reconciliation and status calls
while provider I/O is blocked. RPC tests inject a provider that must never run
synchronously. Existing v1 socket tests also pass.

Still required: trusted v2 configuration/provisioning, matching Go provider
validation and MCP schemas, service lifecycle integration, cross-process storage
budgeting, uncertainty reconciliation, native validation of this revision, and
owner-approved rollout followed by independent Dot acceptance. Do not configure
the installed v1 service to use this contract until those components are ready.
