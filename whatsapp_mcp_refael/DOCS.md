# WhatsApp MCP account setup

Each account app owns one WhatsApp session, archive, recipient configuration and
AUTO-alias registry. Use generic Person A / Person B labels, and keep these
identities separate. Never copy another account's session, token, archive or
approval to make a request work.

## Release and scope status

The last verified installed account release is 0.1.30 with gateway 0.0.8. The
reviewed 0.1.33 / 0.0.11 candidate is published but not installed by updating these
docs. Historical live pilot windows have expired; successful past tests grant no
new access. The [current engineering status and remaining gates](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/ha-cloud-implementation-plan.md#current-engineering-and-remaining-gates)
distinguish runtime candidates, operator libraries and independent acceptance.

## Start here

- [One setup checklist](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/unified-cloud-setup.md)
- [Dot operating guide and reusable prompt](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md)
- [Full pinned tool schemas](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/pinned-tool-reference.md)
- [Alias and invocation behavior](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md#3-handle-invocation-signals-and-auto-aliases)
- [Media contracts and practical limits](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-media-next-stage.md)

Pair this account through authenticated HA ingress. Preserve its existing
recipient settings and local connections. A cloud connection requires a separate
cloud credential, trusted HTTPS route and account/build/catalog-bound policy,
plus the corresponding private plugin. Tunnel connectivity does not itself grant
read or write access. Follow the approved release and rollout instructions;
documentation alone does not install an unpublished candidate.

## Cloud and legacy access

The legacy MCP endpoint and optional cloud endpoint are separate execution paths.
The cloud gateway routes scoped original tools; Dot must discover their actual
names and schemas. A Mac-local Python client is not required for the cloud path.
Do not fall back silently to a different account, local client or expired grant.

Keep AUTO references account-qualified. Resolve identity through the authorized
MCP tools rather than guessing a contact from an AUTO tag. Follow the owner's
one-time chat identification/write-approval agreement; registration and discovery
do not override that agreement or server permissions.

## Files

An approved cloud job route can accept bytes from Dot's cloud computer without a
public URL. Inspect `media_begin`: v1 takes only a request key and uses an exact
server-bound file grant; candidate v2 declares recipient, filename, MIME type,
caption, size and SHA-256 as well. Only use v2 after a release containing it is
installed and its catalog/scope is approved.

Upload bounded chunks, retain the original job/key, commit, and poll for a
successful receipt. An uncertain outcome is not permission to resend with a new
key. Download only an approved source, verify bytes/hash and release the download.
Temporary payload cleanup retains outcome metadata; never erase a ledger to
clear an error. See the [outcome-review runbook](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/media-outcome-review.md).

The original `send_media` tool can also be exposed directly through an approved
cloud plugin. It is separate from the durable job API and returns a message, not
a job ID. For small inline files use actual base64 bytes subject to the runtime's
request ceiling; `path` is a server media-folder path, not Dot's local filesystem.
An uncertain original-tool send must not be retried automatically or repeated
through another API. See the [original-media contract](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md#original-send_media-through-a-cloud-plugin).

`send_media(source_url=...)` needs a suitable authorized direct HTTPS URL;
a private Library link or path on Dot's computer is not such a URL. The server's
2 GB document ceiling does not prove that the complete cloud route supports a
2 GB transfer. Do not advertise symmetric 2 GB upload/download support.

## Updates and recovery

Review candidate versus installed status in the
[implementation plan](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/ha-cloud-implementation-plan.md).
Back up privately, drain transfers before an approved restart, preserve tunnel
identities and exact recipient lists, and use the documented rollback.
Never publish runtime keys, tokens, private configuration or account databases.
