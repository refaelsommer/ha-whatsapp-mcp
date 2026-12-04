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
