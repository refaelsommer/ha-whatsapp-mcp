# Local media adapter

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

The current installation has completed these steps. See the
[operating guide](../docs/dot-operating-guide.md) for commands and exact policy
behavior. No HA release bump is required for local client changes.

Tests: `python3 -m unittest discover -s tests -q` from the repository root.
