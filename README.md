# WhatsApp MCP for Home Assistant OS

Experimental HAOS wrapper for [Stephan Meijer's whatsapp-mcp](https://github.com/StephanMeijer/whatsapp-mcp), pinned to 0.6.1. For authorized personal accounts only. Unofficial companion protocol may cause WhatsApp account restriction. No affiliation with WhatsApp or upstream.

Two separate app slugs run independent archives, sessions and random credentials. The initial release is read-only, with group administration disabled and disappearing-message expiration enabled. Each account holder must authorize linking. Do not use on another person's account without their consent.

## Installation and status

This repository is a local prototype until an HAOS ARM64 runtime build and pairing test has passed. It can be added to the HA app store if the repository is accessible to Supervisor. Install Personal A first, start it, open its HA ingress panel, then scan its QR. Personal B is independent. Neither app publishes an MCP port by default. Version 0.1.2 supports optional TLS-only port 8443 with an explicit local IP in tls_host and a persistent self-signed certificate. Obtain the public certificate via authenticated HA ingress at /certificate, pin it in the client, and keep the network private. Do not open the port to the internet or disable protection. The QR is shown through authenticated Home Assistant ingress.

The upstream MCP endpoint is /mcp with a per-install Bearer token kept in /data/mcp-token. Set a separately generated strong random token in the private HA app configuration if you need to provision a client; the adapter rejects tokens shorter than 32 characters. A secure private transport is required before connecting a client; no direct public endpoint is configured here. The HA ingress panel intentionally never displays the secret or proxies arbitrary MCP requests. Pairing and runtime behavior must be tested on HAOS before enabling a client route. Do not copy credentials or databases to Git.

Historical messages depend on the history returned by WhatsApp; historical attachments may no longer be downloadable. Image/audio behavior needs verification using harmless test files. The upstream archive persists messages in SQLite, and will require a bounded retention policy before production use. No automatic sending or monitoring is enabled in this prototype.

Version 0.1.3 adds opt-in write access restricted to an explicit recipient allowlist (JIDs or phone numbers). Leave sending disabled unless the account holder authorizes it. Group administration stays disabled. The upstream send-enabled mode includes other message actions such as read receipts and deletion; clients must restrict use to approved actions.

Version 0.1.4 builds the pinned upstream MPL-2.0 source with a download-only cap of 64 MiB. Sending remains limited to 16 MiB; size checks remain enforced. The source and exact patch are documented in the Dockerfile. Build may take longer on ARM64; runtime verification is pending.

Version 0.1.5 keeps the 64 MiB inline MCP response cap and supports a separate authenticated, TLS-only binary download route for files up to 800 MiB. The client must stream the response to disk rather than decode a giant JSON payload. Downloads use a private temporary directory, one large download per account at a time, and remove the temporary server copy on completion or on restart. Sending remains 16 MiB. WhatsApp availability and media expiry still apply. No new port, public endpoint, or permission is required. Runtime verification on HAOS is pending.

### Optional Slack event pilot (0.1.6)

The add-on can emit a fixed startup test and a generic, coalesced activity
marker to a Slack Incoming Webhook restricted to a private channel.
Both optional fields are empty by default. Configure only the authorized
account in the Home Assistant app Configuration tab:

- `slack_webhook`: the private Slack Incoming Webhook URL (password field).
- `slack_watch_chat`: an explicitly authorized direct WhatsApp chat JID.

The local read-only MCP query is scoped to that one chat. It scans every
five seconds, excludes outgoing messages, and coalesces notifications to
at most one per minute. Slack receives only `DOT-HA-TEST` or
`DOT-WA-ACTIVITY`, never message text, names, IDs, or media. This is a
pilot; keep existing polling until the receiver proves reliable. No
Slack secret belongs in Git, logs, or chat. Clear the optional fields
and restart to disable. Restarting does not replay old messages.
