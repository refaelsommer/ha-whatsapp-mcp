# Proposed owner invocation media contract

Design for review against HA 0.0.176. No release number has been assigned. Responders must discover the deployed schema before using these fields.

## Start and authorization

An accepted owner start would include a media object such as the following. The server advertises only supported transports for the verified destination.

```json
{"media":{"contract_version":1,"destination_alias":"CHAT_…","transports":["inline","drive_document"],"inline_request_max_bytes":1048576,"drive_file_max_bytes":2000000000,"expires_at":"<UTC timestamp>"}}
```

HA binds the verified source event, account generation, executor, destination and allowed operations. An origin with text-only approval remains text-only unless the owner has enabled media replies there. A named destination needs its own verified alias and Write or explicit destination-specific approval. A name in a message alone cannot authorize delivery. Member invocations retain their separate rules.

## Prepare, deliver and finish

Extend the existing account-qualified write_approved_chat with an optional invocation object. For inline send_media or drive_begin, the responder supplies the original event_ref, epoch and executor_token and one stable action_key. HA checks those against the active reservation, rechecks the destination grant, and atomically reserves one delivery. Duplicate requests for identical content return existing status. Conflicting content or destination for the same action is rejected. Omitting invocation preserves existing standing-Write behavior.

Inline carries real base64 bytes, MIME type and kind. The 1 MiB limit includes the entire serialized JSON-RPC body. Use a decoded image budget of 700 KiB to leave room for encoding and metadata. Larger files use the existing resumable Drive document workflow, up to 2,000,000,000 file bytes. A file sent as a Drive document is displayed as a document. Upload completion and queue acceptance are intermediate states. Report delivery only with a sent state and WhatsApp receipt.

For a background build, extend invocation_finish with an explicit defer_media choice mutually exclusive with text, cancel and queued. Example input addition:

```json
{"defer_media":{"action_key":"<stable key>","destination_alias":"CHAT_…","kind":"document"}}
```

Return job_id, a secret delivery_token and expires_at only after atomically handing off the reservation and releasing the responder lease. Only the designated worker receives the restricted token. Its sole authority is to deliver that job through the same inline or Drive APIs and inspect its status. Bind the content hash on first submission. Use the existing invocation-window constant (30 minutes) as the maximum handoff lifetime starting at issuance. Only one handoff per reserved action, with no token renewal. Recheck assignment, current grant, revocation and expiry before dispatch or Drive commit. A previously finished text invocation cannot issue a handoff retroactively.

## Errors and acceptance

Expose machine-readable errors for destination denial, expiry, invalid format, oversize requests, content conflict, and uncertain dispatch. On an uncertain send, reconcile the same job. Never submit an alternative transport to obtain a second receipt. Expire unused jobs and clean abandoned staging files through Drive cancellation. Keep status and receipt evidence after expiry.

Release gates include both accounts, existing clients, fresh and expired leases, wrong destination/account, revoked or reassigned access, inline and Drive boundaries, duplicate workers, restart during upload or dispatch, and confirmed cleanup. Verify hosted schema discovery before updating live responders. A synthetic fixture pass and a genuine delivery receipt are separate acceptance milestones.
