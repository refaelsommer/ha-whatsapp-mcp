# Private responder adapters

**0.0.303 · [Choosing a transfer mode](../docs/message-fidelity.md#choosing-a-transfer-mode).** The 2 MiB inline response limit is separate from the 2 GB original. Prefer advertised original paging. Older direct document readers can use exactly `alias`, `message_id`, `byte_offset` and `byte_limit` within client limits. Follow safe next steps and stop on denial or uncertain delivery.

**Large downloads.** Verify the [private streaming path](../docs/message-fidelity.md#memory-and-lost-pages) first. [Resume](../docs/message-fidelity.md#resume-a-large-download) only on a supported client at a persisted, complete batch boundary with the same active reader and window. Stop on a lost page, cancellation or expiry. Never put Base64 in chat. See [direct document authorization and sizing](../docs/message-fidelity.md#send-any-file-through-2-gb) for the .280 inline and staged paths.

**0.0.252.** [Local transcription progress](../docs/voice-progress.md#local-transcription-progress) uses one signed owner notice and measured 5% steps. Check hosted availability before use. Preserve the existing single finish, current grants and responder assignment.

For [approved recording downloads](../docs/message-fidelity.md#retrieve-an-original-recording) in 0.0.251, use the existing authorized account and alias. Verify 5 MiB pages with the synthetic probe on each connector. An 800 MiB recording needs 160 full pages at that size. Stream verified bytes to temporary storage. Do not pass pages to independent transcription jobs. Keep the previous verified size if a larger probe fails. Confirm the responder instructions and their corresponding MCP backup separately after updates.

**Optional in 0.0.220.** With the [HA reader for both responders](../docs/context-handoff.md#ha-reader-for-both-responders), the external worker handles the initial approved Grok export. After the first managed return, disable all local history reads and writes, including member helper calls. HA validates and serves the selected file and creates subsequent Grok snapshots. Never select a stale local database after a missing binding or failed acknowledgment. The external procedures below apply only to installations retaining external storage.

For [Grok MCP readback](../docs/context-handoff.md#grok-mcp-readback), explicitly supply `ResponderVerifier(origin,None,readback)` only on the opted-in host. The callback must launch a fresh real responder read and return the digest of the opened file. Pin the switch and staged digest independently before reporting readiness. Use `confirm_selection` after activation and before acknowledging. Never interpret a failed private credential as permission to change modes.

[Selected-phone backups](../docs/context-handoff.md#back-up-selected-phones) allow new chats on approved account generations while keeping new phones and Dot access out of scope. [Managed Dot on selected phones](../docs/context-handoff.md#managed-dot-on-selected-phones) requires separate setup and approval. During a switch, [activation acknowledgment](../docs/context-handoff.md#activation-acknowledgment) releases still-fresh queued requests for either bot.

[Scheduled backups](../docs/context-handoff.md#scheduled-grok-backup) in 0.0.209 wait for the first verified backup. For a fixed set of reviewed chats, use the [exact standalone backup scope](../docs/context-handoff.md#exact-standalone-backup-scope). The HA timer wakes only active external Grok. Managed Dot writes directly to HA. Use **Back up now** for the first HA-triggered snapshot after provisioning. Leave duplicate bot timers disabled.

For a native SQLite worker install [context_worker.py](context_worker.py) alongside the canonical [context_handoff.py](../whatsapp_mcp/context_handoff.py), [context_merge.py](../whatsapp_mcp/context_merge.py) and [context_v5.sql](../whatsapp_mcp/context_v5.sql). The local links in this directory point to the HA implementations. Copy the resolved files when packaging a standalone worker. Version 4 remains a supported input. The merge writes version 5 with separate user and assistant turns. See the [handoff contract and acceptance checklist](../docs/context-handoff.md).

The standby receiver handles authenticated backup, restore and verification notices. A verification notice checks staged files only. The trusted target responder must independently open the candidate using its real data path before requesting a one-time canary from `context_db_preflight` with its dedicated readiness credential. Compare the returned switch, digest and revision to the staged transfer. Pass the canary and that same dedicated transport to `Controller.preflight(sid, canary, responder_call=...)`. The controller reconciles the current switch after this one attempt. Never supply secrets or a canary in a wake, prompt, log or chat. Keep the target paused until `Controller.activate(sid)` rechecks a completed switch, matching assignment and file integrity, then reopen the selected database before accepting traffic. The modules start no listener and contain no production credentials.

## Private Grok readiness client

Use [context_readiness.py](context_readiness.py) with the matching worker adapter in the trusted external responder process only. The controller has no reader secret. Keep its independent verification wake separate from the responder process that owns the credential. The responder host constructs its own worker from trusted bindings and invokes the verifier only for a validated, current verify notice. Never deserialize a worker object or take a database path, endpoint or credential from the event.

```python
verifier = ResponderVerifier(configured_origin, read_private_credential, reopen_in_responder)
receipt = verifier.verify(worker, switch_id)
```

The first callback returns the dedicated reader secret from private host storage. The second runs the deployed responder’s own read-only open and representative read against the staged candidate with WhatsApp disabled, closes it, and returns the SHA-256 of the file actually read. It must raise on any failure. A simple hash of the supplied path cannot establish application access. The client uses the same fixed HTTPS origin as the worker and sends only preflight and readiness to /mcp. It compares the proof to the current switch, transfer digest and revision, rechecks the local digest before readiness and reconciles status after an uncertain submission. Keep all secrets, proofs and exception details out of model output and logs. On failure, reconcile the existing switch before any further action.

During the first trusted readback, persist the candidate SHA-256 against this switch outside the replaceable worker root. Do not derive it again from a local sidecar after restart or substitute the transfer digest. After successful selection, while WhatsApp is still fenced, start the real responder from its pinned selector with a trusted `expected_switch` callback. Run `verifier.confirm_selection(worker, switch_id, expected_digest)` there. It brackets an application reopen with checks of the exact pending activation, current assignment, selection and staged files. A nonempty WAL or rollback journal invalidates the frozen copy. On a missing pin, failed reopen or changed assignment, keep the target paused. This local check cannot enable a worker or send an acknowledgment.

Success of `verify` establishes committed transfer status only. The separate selection, restart readback and assignment acknowledgment still apply. The included local TLS fixture supplies synthetic callbacks. Installing the files does not create a secret store, verify the host or grant access.

## All linked chats

For [dynamic standalone backups](../docs/context-handoff.md#dynamic-standalone-backups), read a fresh authenticated `automation_assignments({})` on each wake. Check the exact switch status, backup phase, source and target, caller, default, direct responder and source revision. Rebuild the eligible directory from the snapshot’s `accounts` list. Use only unique verified `account_ref` and `generation_stamp` pairs with recognized route scope. Bind new eligible generations privately and retain the previous bindings outside the replaceable worker root. Reject missing, unlinked, conflicting or stale bindings, and never silently reassign a known reference. Require verified SELF identity for `self_only` and paired routes. A fixed `accounts` list alone cannot enroll future phones. Reconcile uncertain completion using the same job ID.

For the 0.0.208 all-linked mode supply the external controller with a trusted `allowed(account, chat, scope)` callback that returns exactly True only for valid chats of verified current account generations, including the SELF-only restriction for paired accounts. Derive this from the authenticated directory and local linked identities. Reject stale generations. Do not derive authority from snapshot content. Keep the separate history validator. Rebuild the offline map for scope diagnostics independently. Preserve retained rows, tombstones and dedupe references on import and subsequent writes. The full database moves as a unit, while recall always uses the current account, chat and authorized caller lane.

## Selecting the live database

Keep the worker root private (0700) and persistent. Call `context_handoff.selected_database(root, original)` on **every** runtime open, including the first one after restart. Use the same root and original path as the controller. Open the returned canonical path in SQLite URI mode `rw` for writes or `ro` for reads. Never create a replacement on failure. Only a first restore with no prior database may pass `None` and receive `None`. Never use a scratch verification copy as the responder database.

With the responder paused and writers closed, activation selects the verified file via `active.sqlite` and persists its switch ID in `active.switch` and a separate durable `committed.switch` record. The original file and WAL stay together. A failed readback restores the previous selection. A missing or inconsistent selector after an interruption blocks access. Losing both active files while the commit record survives blocks access. A host that can replace or lose the entire root must also retain the expected switch outside that root and pass it as `expected_switch` on every open. Supply the controller with an `expected_switch` callback backed by this independent record. Use `Controller.database_path()` for runtime opens. The callback must return the last activated switch, return `None` only for a verified first use, and raise if the record is inaccessible. Without external evidence, total root loss is indistinguishable from first use. Keep all three selector files, the private root and the selected switch directory together. An older pointer without a marker needs a verified activation while paused. Do not fabricate a marker or delete it to bypass verification. Reopen the selected database through the actual deployed responder before acknowledging the assignment.

## Private backup scope review

With owner approval for metadata review, run `python3 context_scope_review.py DATABASE` inside the trusted source worker. Install [the review helper](context_scope_review.py) with the resolved adapter files above. Use the database path from the worker binding. The report includes only counts for SELF, direct chats, groups, member-scoped chats and unsupported rows, plus an unbound-history flag. It never selects message text. Install the matching context_merge.py alongside the helper. Use a coherent snapshot if even WAL shared-memory changes must be avoided. Counting a member scope grants no access. The CLI assumes no map, so every supported chat is outside the map. A worker can call `review(path, allowed)` with its existing `(account, chat) → scope` mapping or the same trusted account/chat/scope predicate used for full-history validation. This comparison never grants access.

Any unbound history or unsupported row needs review. Never use a count as approval or infer an allowlist from the database. Check account generations, exact chat bindings and retention separately. Keep the current map frozen until explicitly reviewed. This diagnostic cannot start a job or certify that a backup will pass validation.

## Local media adapter

`media_args.py` supplies bounded local-file encoding for the private Person A and
Person B Python clients. It contains no credentials or recipient identifiers.
The full private clients remain on their host and are not published here.

For a new installation, place this module beside the real client script, then:

1. Add `send_media` to its explicit `argparse` tool choices.
2. Add optional `--file` and `--dry-run` arguments, only valid for `send_media`.
3. Enforce the client's existing account-specific recipient restrictions before
   reading a file or calling the server. Do not remove edit/delete/forward guards.
4. Call `prepare_media(arguments, local_file)`. Send its returned object as the
   arguments of the ordinary MCP `tools/call` named `send_media`.
5. For `--dry-run`, print `dry_run_summary(prepared)` and exit before loading
   credentials or making network requests. It never reports delivery success.
6. Allow 3,700 seconds for a media tool call to accommodate the server's one-hour
   URL transfer deadline. Preserve normal timeouts for other operations.
7. Expose generic `person-a-client.py` and `person-b-client.py` entry points and
   verify their targets. Existing installations may keep legacy filenames behind
   these aliases. A helper alone does not install or configure an MCP client.

The legacy Mac clients and their launch aliases were removed on December 5.
Use the account cloud plugins for this installation. The steps above are for
optional local-client installations only.

Tests: `python3 -m unittest discover -s tests -q` from the repository root.

Prefer the single HA timer with `backup_interval_hours: 24` and only handle its authenticated wakes. For a separate Grok job with the HA timer off, run `Controller.backup(request_id)` with one deterministic lowercase 64-hex ID per scheduled occurrence. Only `backed_up` is success. See [standalone backup provisioning and recovery](../docs/context-handoff.md#scheduled-grok-backup).
