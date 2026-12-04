# Cloud connectivity pilot — Person A and Person B

This experimental HA app tests a private connection from Dot cloud to the Pi.
It exposes only `connection_health`. It has no WhatsApp credentials, recipient
list, file transfer or messaging actions. Existing WhatsApp apps are unchanged.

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
