# Thin MCP relay — full-capability architecture

The desired steady state is Dot cloud → existing Secure MCP Tunnel → account-bound
HTTPS relay on HA → existing WhatsApp MCP. The current upstream already implements
text, polls and other tools. Transporting those operations does not require a new
implementation of each WhatsApp feature. The existing MCP endpoints already use
TLS; the original missing connection was cloud reachability and credential routing.

## Preserve existing capabilities instead of rebuilding them

- Relay MCP discovery and permitted calls with upstream schemas, descriptions,
  annotations, content blocks, structured results and error semantics intact.
- Bind endpoint, credentials and trust certificates to the server-selected account.
  Never accept caller-selected upstream URLs, bearer tokens or account overrides.
- Preserve protocol version negotiation, session lifecycle, supported notifications,
  HTTP/JSON/SSE behavior and tool-list pagination. Test these against the actual
  upstream handler and Dot's cloud runtime before claiming transparent support.
- Do not silently retry writes after transport failure. A thin relay cannot promise
  exactly-once execution if the upstream lacks a stable idempotency mechanism.
- Ordinary `send_message`, `send_poll`, reactions and other short calls reuse
  upstream implementation. The per-tool matrix records coverage/permission evidence,
  not a requirement to write a separate adapter for every operation.

## Permissions are a separate concern

An authenticated transport is not authorization for unrestricted account access.
Existing upstream write recipient checks and optional capability flags remain.
Current upstream reads and legacy Mac-client restrictions do not necessarily have
identical scope; audit those before broad exposure. Implement generic, declarative
account/tool/source/recipient policy where necessary, preferably at an authoritative
server boundary. Filter discovery consistently with dispatch. Unknown/unapproved
new tools must not acquire permission just because an upstream upgrade adds them.

The temporary text pilot wrappers and exact grants remain valid acceptance
scaffolding, not the mandatory architecture for all future operations. Preserve
their ledger/outcome evidence through migration. Do not expand the current live
grant while replacing the transport: only two exact self-chat messages and their
one-hour read verification are approved at present.

## Specialized work still required

Dot's cloud-local file is not a path accessible in the Pi container. Upload/download
transport, expiring credentials or references, measured request-size ceilings,
buffering/cleanup and long-running media jobs need additional support. Keep this
beside the generic relay rather than making ordinary tools depend on media code.
The source's 2 GB document bound is not an end-to-end throughput guarantee.

## Implementation and acceptance

- [ ] Confirm the simplest supported tunnel-to-upstream transport configuration,
      including protected authorization headers and certificate trust. Prefer
      existing proxy components if they preserve all required MCP semantics.
- [ ] Implement/test the generic account routing and policy boundary offline.
- [ ] Compare relayed discovery with the permitted upstream catalog for both accounts.
- [ ] Test session isolation, TLS/auth failures, schema/result preservation,
      transport errors and absence of write retries.
- [ ] Obtain explicit scope approval for broader live capability exposure.
- [ ] Have Dot independently discover/use permitted upstream tools directly.
- [ ] Complete the capability matrix and media/cleanup/Mac-off acceptance gates.

No ordinary-tool relay has been deployed yet. Existing tunnel identities and
working integrations must remain intact during the switch.

## Direct tunnel configuration evidence — 2026-12-04

The pinned tunnel-client **v0.0.22** already supports the required transport
configuration, according to its [versioned official configuration reference](https://github.com/openai/tunnel-client/blob/v0.0.22/docs/configuration.md):

- `--mcp.server-url` accepts the existing HTTPS MCP endpoint.
- `--mcp.extra-headers 'Authorization: env:MCP_UPSTREAM_AUTHORIZATION'`
  resolves a protected environment value, keeping the bearer value out of argv.
- `--ca-bundle` adds the backend CA to system trust; TLS verification stays enabled.
- `--mcp.oauth-discovery=disabled` supports a static-credential backend.

This supports a simpler candidate: one existing tunnel process per account
connects directly to its WhatsApp MCP endpoint. No Python tool adapter is needed
for ordinary operations. Keep a policy relay only if the backend cannot enforce
the approved cloud scope itself.

`candidates/direct_tunnel.py` prepares isolated process specifications, performs
no network or subprocess calls, and is deliberately absent from the app Dockerfile
and supervisor. It validates account/tunnel/endpoint/token separation, HTTPS IP
endpoints, secret values and CA paths. It supports additional generic accounts.
Five focused unit tests pass (`python3 -m unittest discover -s tests -p
test_direct_tunnel.py -v`). These verify configuration isolation and rejection;
they do **not** establish tunnel connectivity, actual certificate validity, MCP
session behavior or WhatsApp authorization.

### Required before activation

1. Audit the backend's authorization for every exposed read/write capability.
   Direct routing cannot express the current exact-message, expiring pilot grants.
   Existing shared backend credentials must not silently expand cloud read scope.
2. Resolve header precedence: the pinned client documents that connector-forwarded
   headers override static MCP headers. Verify that caller-controlled Authorization
   cannot select another account; enforce fixed server credentials at an
   authoritative boundary if necessary. Also test redirect credential isolation.
3. Test the real pinned client against a synthetic HTTPS MCP with separate account
   credentials/CAs, failed TLS/auth, discovery, sessions, content/error preservation
   and failure during writes. Do not claim no retries without transport evidence.
4. Provision CA files securely and integrate the selected transport only after
   approval of its exact live scope. Preserve the active pilot and its ledger.

No HA options, tunnel identities, live plugin catalogs, or permissions were changed
by this candidate. Direct configuration support is verified in upstream source;
the choice between direct routing and a small policy boundary remains open until
the authorization audit and transport acceptance pass.
