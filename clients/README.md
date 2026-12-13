# Private responder adapters

For a native SQLite worker install [context_worker.py](context_worker.py) alongside the canonical [context_handoff.py](../whatsapp_mcp/context_handoff.py), [context_merge.py](../whatsapp_mcp/context_merge.py) and [context_v5.sql](../whatsapp_mcp/context_v5.sql). The local links in this directory point to the HA implementations. Copy the resolved files when packaging a standalone worker. Version 4 remains a supported input. The merge writes version 5 with separate user and assistant turns. See the [handoff contract and acceptance checklist](../docs/context-handoff.md).

The standby receiver handles authenticated backup, restore and verification notices. A verification notice checks staged files only. The trusted target responder must independently open the candidate using its real data path before requesting a one-time canary from `context_db_preflight` with its dedicated readiness credential. Compare the returned switch, digest and revision to the staged transfer. Pass the canary and that same dedicated transport to `Controller.preflight(sid, canary, responder_call=...)`. The controller reconciles the current switch after this one attempt. Never supply secrets or a canary in a wake, prompt, log or chat. Keep the target paused until `Controller.activate(sid)` rechecks a completed switch, matching assignment and file integrity, then reopen the selected database before accepting traffic. The modules start no listener and contain no production credentials.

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
