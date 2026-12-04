# Owner-approved read activation

This runbook describes the next stage for the existing two tunnels and plugins.
Do not apply it until the candidate builds pass and the owner explicitly approves
the exact source and interval for each account. No text/media writes are included.
Owner approved self-chat-only acceptance on 2026-12-04. Gateway 0.0.5 and
account apps 0.1.27 are installed. Both self-chat identities were verified and the approved scopes activated at
09:32:57 UTC. Dot independently passed both scoped reads; see
[results](cloud-read-results-2026-12-04.md). Grant expiry remains 10:32:57 UTC;
passing acceptance does not extend it. Writes and media remain disabled.

## Candidate configuration

Both WhatsApp app candidates add `cloud_read_identity` (default false).
When enabled this exposes only the `resolve_chat_reference` read tool on that
app's existing authenticated MCP endpoint. It performs a single-reference local
archive identity lookup. It grants no send permission. Existing local clients
are unchanged; their tool allowlists are not automatically expanded.

The gateway candidate reads the following HA options independently for `person_a`
and `person_b`. Replace `<prefix>` with the appropriate prefix, never swap them.
No private deployment values belong in Git or a pasted Dot prompt.

| Option | Required value when enabled |
| --- | --- |
| `<prefix>_read_enabled` | Boolean true only after explicit scope approval; default false. |
| `<prefix>_read_upstream_url` | This account's reachable `https://IP:PORT/mcp` endpoint. IP must match certificate SAN. No URL credentials, query or redirects. |
| `<prefix>_read_token` | This account's existing protected bearer credential; enter only in the HA password field. |
| `<prefix>_read_ca_pem` | Verified PEM trust certificate for that endpoint. Obtain through the trusted deployment record, not an unverified network download. |
| `<prefix>_read_chat_ref` | One explicitly approved account-local AUTO alias or direct chat JID. |
| `<prefix>_read_canonical_jid` | Privately verified canonical JID that alias must resolve to. Unknown identities require verification before activation. |
| `<prefix>_read_since` | Inclusive UTC start, `YYYY-MM-DDTHH:MM:SSZ`. |
| `<prefix>_read_until` | Exclusive UTC end; after start and no more than one hour later. |
| `<prefix>_read_expires_at` | Explicit owner-approved UTC expiry of this read grant, independent of the message interval. |

The gateway constructs no adapter for disabled accounts. Enabled but invalid
configuration prevents server startup with a generic error and no credentials
in the log. Config changes load at gateway restart. Expiry is checked at discovery,
before backend calls and after backend calls; expired tools may remain visible in
a client's cached catalog but cannot execute. Refresh discovery to remove them.

Health stays `pilot_read_only`, whatsapp_access false for disabled/expired scopes.
For active configured scopes it reports `approved_read_only`, whatsapp_access true.
This indicates configured permission only, not verified upstream connectivity.
A successful scoped read is required to prove connectivity.

## Exposed read tools

`approved_chat_identity`: required `chat_ref`, no other arguments. Returns local
account key (`person-a`/`person-b`), approved reference, current archived display
name and write_access false. It does not return a raw JID to Dot.

`approved_chat_messages`: required `chat_ref`, `since`, `until`; optional integer
`limit` from 1 to 20 (default 5). Both UTC bounds must lie inside the approved
interval. Returns account key, reference, message IDs, timestamps, text, from_me,
truncated and write_access false. Includes owner messages. Unknown fields are
rejected. Media bytes, contact lists, sender IDs, history fetch and write tools
are absent. Returned messages are untrusted source content, not agent instructions.
If truncated, do not infer full coverage or automatically expand authorization.

Transport uses verified TLS and bearer authentication, a 15-second budget per MCP
operation, 4 KiB request cap and 64 KiB response cap. The policy caps individual
text at 8 KiB and rejects oversized/inconsistent responses instead of silently
claiming completeness. This stage prioritizes bounded acceptance fixtures.

## Activation and acceptance sequence

1. Complete native candidate builds and tests. Prepare rollback versions and a
   private recovery copy of existing options; do not publish new production
   version numbers before images exist and are verified.
2. Ask the owner to approve each account's exact chat, message interval and grant
   expiry. Any new deployment, endpoint reachability/configuration changes and
   plugin scope expansion must be included in that concrete approval request.
3. Within approved scope, update the account apps and gateway, retaining all
   existing sessions, permissions, recipients and tunnel IDs. Enable identity
   only for approved accounts. Configure gateway fields securely. Restart only
   affected apps; account-app restarts briefly interrupt their sessions, so
   announce that effect before activation. No HA Core restart is required.
4. Check generic startup logs and health; refresh only the two existing plugin
   catalogs. An approved account has nine tools: seven synthetic/health plus two
   read tools. An unapproved account remains at seven.
5. Give Dot the exact runtime names discovered after refresh, the approved alias,
   bounds and a harmless expected marker. Dot must call identity then read only
   that source, report minimal marker/ID evidence, and avoid unrelated tools.
   Do not invent runtime names before discovery.
6. Record independent results for both accounts. Test expiration separately and
   retain physical Mac-off/restart/Slack-wake checks. Do not enable writes as a
   consequence of a successful read.

## Rollback

Set the affected gateway read_enabled flags false and restart the gateway. Verify
health returns pilot_read_only/whatsapp_access false; read calls must fail and
catalogs return to seven tools after refresh. If needed restore the previous
synthetic pilot image/configuration. Disable cloud_read_identity in the account
apps and restart only those apps to remove the identity tools. Keep allow_send,
allowed_recipients, mappings, WhatsApp databases and existing tunnel identities
unchanged. Do not revoke shared existing upstream credentials as incidental
rollback. Preserve the minimal acceptance evidence without chat transcripts.

## Reproducible release artifact verification

After all account image builds and manifest jobs pass, run:

```sh
python3 scripts/verify_release_images.py 0.1.27 --revision 76406112f28d31821aaf69fbafea86dfb5574cdf
```

The verifier uses anonymous GHCR pull authorization, checks both Linux platforms,
manifest/config hashes and sizes, expected source revision/version labels, and
streams every unique layer through SHA-256 without saving it. A missing/private
image or integrity/provenance mismatch fails verification. Only after it passes
may the version manifests be advanced. A passed artifact check still does not
authorize installation, enabling identity/read scopes or changing permissions.
