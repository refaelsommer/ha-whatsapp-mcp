# Always-on Dot access through HA — research and proposed design

Research date: 2026-12-04. Status: proposal, not deployed. Person A and Person B
remain on the current Mac-mediated client route until a cloud call is verified.

## Recommendation

Prefer an HA-managed gateway app on the Raspberry Pi, connected to Dot through
an approved private remote MCP plugin. Evaluate OpenAI Secure MCP Tunnel first;
use an authenticated public HTTPS gateway only if the private connection is not
available for the target account. Merely copying Python clients to the Pi does
not give Dot a way to execute them.

Proposed route:

```text
Dot cloud → approved MCP plugin → private tunnel → HA gateway
                                               ├─ Person A MCP
                                               └─ Person B MCP
```

Use separate account routes/connections and credentials. Package the gateway as
an HA app with boot startup, health checks and restart handling, rather than
modifying HA Core or keeping a process in an interactive terminal. Preserve the
existing private WhatsApp sessions and Slack invocation signaling. The Mac should
be optional for local files, not part of the service's normal execution path.

## Verified vendor capabilities and constraints

Dot's cloud computer can remain active when local computers are offline. It can
use supported installed plugins; local execution still depends on its connected
computer. [Dot connections](https://learn.chatgpt.com/docs/dots/computers-and-apps)

Secure MCP Tunnel runs an outbound client in the private network. It requires a
tunnel identity, runtime key, appropriate organization/workspace associations and
plugin permission. Defaults include a 10 MiB serialized envelope and a 120-second
absolute request deadline. Progress events do not extend that deadline. It is
for private connections, not public plugin distribution. These conditions make
it a candidate, not proof that this Dot account can use it.
[Official tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

The official release inspected was v0.0.22 and includes Linux ARM64 artifacts.
Actual HA container/libc compatibility and lifecycle behavior still need testing.
[Official releases](https://github.com/openai/tunnel-client/releases/latest)

ChatGPT's custom MCP connection flow supports HTTPS endpoints or a tunnel, subject
to account/workspace restrictions. Confirm write-tool eligibility on the actual
account before building the complete deployment; a working API tunnel alone
is not proof of a working Dot plugin.
[Custom MCP connections](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)

## Alternatives

| Approach | Assessment |
| --- | --- |
| Private MCP tunnel in an HA app | Preferred candidate: no public origin listener; requires account eligibility and media redesign. |
| Authenticated HTTPS gateway through Cloudflare Tunnel | Fallback: outbound connector, but a published hostname needs real endpoint authentication and client compatibility. Do not expose all HA endpoints. |
| HA integration wrapping WhatsApp operations | Possible custom development, but HA's built-in MCP does not automatically publish tools from another app. Avoid granting broad HA administration just for messaging. |
| Copy scripts to Pi and keep Mac SSH access | Still Mac-dependent if Dot reaches SSH through the Mac. Does not meet the goal. |

Cloudflare Tunnel establishes outbound connections and can publish HTTP services;
a tunnel does not itself grant a caller authorization to use the origin.
[Cloudflare documentation](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/)

HA's MCP integration exposes HA AI tool sets. Its MCP Client integration serves
the opposite direction, letting an HA conversation agent consume external tools;
neither is documented as a transparent aggregator for our WhatsApp servers.
[HA MCP integration](https://www.home-assistant.io/integrations/mcp_server/)

## Findings in this repository

- The WhatsApp apps already serve Streamable HTTP MCP, with bearer authentication
  and optional TLS using a private CA/self-signed certificate.
- HA ingress is deliberately restricted to the pairing/status UI. It does not
  proxy `/mcp`. An HA remote-access URL is not automatically a WhatsApp MCP URL.
- The HTTPS nginx configuration has `client_max_body_size 1m`. This conflicts with
  the server/client 16 MiB inline-file allowance: base64 plus JSON exceeds that
  proxy limit well before 16 MiB. Existing dry-run tests do not exercise nginx.
  Correct the bound and test actual HTTP request handling before advertising the
  full inline limit end to end. Avoid proxy request-body spill files as well.
- URL sends currently execute synchronously and can take one hour. A shorter
  cloud deadline can interrupt the caller while delivery continues.
- `/media-download` is a separate binary route; a normal MCP plugin connection
  does not automatically expose it to Dot.
- Person B's extra local recipient/caption checks currently live in Python on
  the Mac. Direct server access would skip those checks unless the gateway or
  server enforces equivalent restrictions. Preserve them before migration.
- App configuration currently says `boot: manual`; verify and explicitly enable
  start-on-boot/watchdog for the deployed services. Do not infer live startup
  settings from defaults alone.

## Proposed media design — requires implementation

Keep file payloads out of the model's text context. Add bounded transfer tools
suited to the chosen client's file capabilities rather than assuming any cloud
artifact URI is an HTTP URL. Test that capability early with a harmless PDF.

For large sends, use a short start call returning a job ID, status polling and
an idempotency key. A caller timeout must not cause a second WhatsApp send.
Persist only small job metadata; on restart mark uncertain outcomes for
reconciliation rather than automatically replaying sends. Continue enforcing
recipient policy at execution time, not just when a job is created.

Prefer approved direct HTTPS sources for large files. If Dot cannot provide one,
a separate bounded file-transfer adapter is necessary; do not claim 2 GB local
file support from a tunnel alone. For downloads, choose a supported artifact or
bounded chunk mechanism, with expiry, cancellation, size limits and automatic
payload cleanup. Files temporarily needed by an active transfer must not remain
as completed payloads in HA storage or backups. Keep message metadata separate.

## Implementation and acceptance sequence

1. Verify the target account can create and use a private MCP plugin with write
   tools, and that Dot can access that plugin in its cloud environment.
2. Build a minimal ARM64 HA tunnel/gateway app, preserve certificate verification
   and account isolation, and test one read-only MCP call from Dot cloud.
3. Port the existing local policy checks into the server-side route before
   enabling writes; validate denied recipients and cross-account alias failures.
4. Correct the proxy size/body-storage issue; add media jobs and a supported file
   transport. Test small PDF, size boundaries, cancellation and ambiguous delivery.
5. Test an authorized real send with the Mac disconnected. Verify recipient-side
   receipt, job status and absence of retained payload on HA.
6. Reboot/restart the gateway, interrupt connectivity and confirm automatic
   recovery without duplicate sends. Verify Slack trigger → Dot → same-account
   reply while the Mac remains disconnected.
7. Document proven limits and publish HA Documentation-tab instructions. Only
   then retire the Mac bridge as the default route.

No tunnel, public route, account permission, HA configuration or running service
was changed during this research.
