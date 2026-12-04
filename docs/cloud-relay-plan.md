# Thin MCP relay — full-capability architecture

The desired steady state is Dot cloud → existing Secure MCP Tunnel → account-bound
HTTPS relay on HA → existing WhatsApp MCP. The current upstream already implements
text, polls and other tools. Transporting those operations does not require a new
implementation of each WhatsApp feature. The existing MCP endpoints already use
TLS; the original missing connection was cloud reachability and credential routing.

Current status: the generic scoped original-tool path was installed for bounded
acceptance, and Dot independently passed original reads and text/media pilots.
Those grants are expired. Current candidates and remaining production gates are
summarized in the [main plan](ha-cloud-implementation-plan.md#current-engineering-and-remaining-gates).
Sections describing early candidate choices below are historical design evidence,
not current deployment or authorization instructions.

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
their ledger/outcome evidence through migration. The historic exact self-chat send/read grants have expired. Do not expand or
renew them while replacing transport without fresh owner approval.

## Specialized work still required

Dot's cloud-local file is not a path accessible in the Pi container. Upload/download
transport, expiring credentials or references, measured request-size ceilings,
buffering/cleanup and long-running media jobs need additional support. Keep this
beside the generic relay rather than making ordinary tools depend on media code.
The source's 2 GB document bound is not an end-to-end throughput guarantee.

## Implementation and acceptance

- [x] Confirm the simplest supported tunnel-to-upstream transport configuration,
      including protected authorization headers and certificate trust. Prefer
      existing proxy components if they preserve all required MCP semantics.
- [x] Implement/test the generic account routing and policy boundary offline.
- [x] Compare relayed discovery with the permitted upstream catalog for both accounts in synthetic transport fixtures.
- [x] Test session isolation, TLS/auth failures, schema/result preservation,
      transport errors and absence of write retries.
- [ ] Obtain explicit scope approval for broader live capability exposure.
- [x] Have Dot independently discover/use bounded permitted upstream tools directly; general capability acceptance remains below.
- [ ] Complete the capability matrix and media/cleanup/Mac-off acceptance gates.

The bounded original-tool route was deployed and tested. Existing tunnel identities
and working integrations remain preserved; broader production access is not approved
by that historical deployment.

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

## Backend scope audit — verified patched source

`TestDirectRoutingReadScopeAudit` in the real Go integration suite demonstrates
that a recipient excluded by `AllowRecipients` is refused by `checkRecipient`,
but its archived messages remain available to `list_messages` and global
`search_messages`, with `ReadOnly` either true or false. All five patched Go
packages pass with this synthetic fixture. No HA or WhatsApp connection is used.

This is existing upstream behavior: `AllowRecipients` is documented as a write
guard, not a read-source policy. The alias patch adds invocation recipients to
that write policy but does not add archive read authorization. Source inspection
also shows `forward_message` checks the destination before loading the source
message; a separate cloud source restriction cannot be inferred from that check.

Consequently a direct connection using the current backend credential cannot
preserve the bounded pilot's read scope. Before production, either implement a
separate cloud scope at the backend/relay or obtain explicit account-wide read
authorization. Do not silently reinterpret the write allowlist as a read allowlist
or modify the existing Mac integration's read behavior. Neither option requires
reimplementing ordinary WhatsApp tools.

## Real tunnel runtime acceptance — local synthetic fixtures

`TestDirectTunnelTransportOverTLS` now launches the official v0.0.22 runtime in
`dev proxy --backend go` mode against two separate real, patched Go MCP handlers.
This uses the client's in-memory local control plane, **not** the hosted OpenAI
service or either live account. A fake WhatsApp implementation and temporary
synthetic archives are the only data sources. No real credentials are inherited.

Verified for both fixtures:

- TLS with the fixture CA and environment-resolved static bearer authorization.
- MCP initialization and the initialized notification, then session-based calls.
- Entire `tools/list` result equality against the backend, including descriptions,
  schemas and annotations; `send_poll`, `send_media`, `send_message` and
  `forward_message` are present without individual gateway adapters.
- Exact read-result equality, including content blocks and structured output.
- One successful fake `send_message` dispatch per account, checked by the Go fake.
- Denial for a recipient outside the backend allowlist and an unknown tool.
- Another account's forwarded bearer is rejected; the normal static-header route
  works again afterward. Endpoint selection remains fixed. This does not prove
  arbitrary caller-supplied credentials are safe if an endpoint accepts multiple
  principals; that requires explicit credential/scope design.

All five Go packages passed with the initial transport test. After adding the
cross-account bearer case, targeted `^TestDirect` execution passed both the read
scope audit and transport test explicitly (no skips). The tested macOS ARM64
release archive SHA-256 is
`85541db39120f94203903ee81dffc941d26b1d26b3106c4c0721f1e1d44f2d6a`, checked
against the official release asset metadata before execution.

Reproduce with a verified, platform-appropriate v0.0.22 binary:

```sh
python3 tests/integration/run_cloud_read.py \
  --go /path/to/go \
  --tunnel-binary /path/to/tunnel-client \
  --test-pattern '^TestDirect'
```

Remaining acceptance includes stream cancellation,
session termination/isolation, paginated catalogs, redirects, interrupted writes
and retry behavior, plus native HA architectures and independent Dot calls through
the hosted service. Catalog exposure alone does not test each tool's operation or
grant permission for it. No production routing change is implied by these tests.

### Certificate and uncertain-write fault injection

The same real-runtime integration now also passes these cases for both accounts:

- Without the fixture CA, MCP initialization fails with certificate-validation
  evidence (`x509`). The local control plane may still report itself ready; its
  readiness alone is therefore **not** backend connectivity evidence.
- The backend executes a synthetic `send_message` and then forcibly closes the
  TLS connection before sending any response. The client observes failure, never
  success. The Go fake records exactly one dispatch of that uncertain send; a
  subsequent independent discovery request succeeds. No application resend is
  attempted.

This demonstrates no duplicate dispatch in this specific local lost-response
case. It does not establish exactly-once delivery across hosted queue replay,
runtime restart, every HTTP failure or caller retries. Treat such real write
outcomes as unknown and reconcile before resending. The existing bounded text
pilot's durable ledger is still needed for its one-send grant. Further interrupted
write/restart scenarios remain acceptance requirements.

## Native architecture acceptance

[GitHub Actions run 47315803082](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47315803082)
passed on native Linux ARM64 and AMD64 at source
`cdc423e75009430a386cab167e862b66cc262e44`. Each runner passed the Python suite,
gateway image build, pinned executable check, all five patched Go packages
including the direct-tunnel TLS/failure tests, default container health and clean
shutdown. The direct test uses the actual checksum-pinned binary extracted from
the just-built container. No images were published or HA apps restarted by this
test-only workflow. This adds native-platform evidence, not independent Dot
acceptance or permission to expose general live WhatsApp tools.

## Generic backend scope candidate

`candidates/cloud-scope` now contains an offline Go receiving middleware that
filters discovery and checks explicit expiring tool/argument grants before the
existing handlers run. It is intended for a separately authenticated cloud MCP
server instance, leaving the existing integration unchanged. Its first actual
patched-server acceptance test passes source/global-search restrictions, original
schema preservation, alias/remapping behavior, expiry and existing catalog
isolation. See the candidate README for reproduction and remaining deployment
work. It is not copied by any release Dockerfile and does not yet provision a
cloud endpoint or credentials. This is a generic policy boundary, not a rewritten
set of WhatsApp tools.

The scope candidate now includes `NewCloudEndpoint`, a separate authenticated Go
MCP server factory with its own session namespace. Real HTTPS tests verify A/B and
legacy credential/session isolation; the scoped server also passes the real local
tunnel runtime acceptance and lost-response/TLS failure cases. Route mounting,
secret provisioning, approved policy manifests and upgrade validation remain
unimplemented, so this is still not a deployable live configuration. Native CI is
configured to include the candidate on its next run; previous native CI evidence
does not cover this newer endpoint implementation.

The candidate now validates a strict versioned approval manifest before creating
an exposed handler. It binds account, full reviewed build revision and a digest of
the actual full tool catalog; constrained versus all-argument grants must be
explicit. Duplicate/unknown JSON fields, invalid windows, missing tools and scope
mismatches fail closed. `NewApprovedCloudEndpoint` performs metadata-only local
catalog discovery and applies that manifest before returning a handler. HTTPS
isolation tests now use this constructor. Live mount/provisioning and trusted
build identity wiring are still pending; the manifest must not supply its own
expected account/revision.

Added an unshipped startup hook that mounts `/cloud/mcp` only from validated,
private token/manifest files and trusted account/build identity. Disabled or
invalid configuration leaves legacy routing available without registering cloud
access. Startup tests pass, and the candidate main patch compiles in the patched
source. Release Dockerfiles and HA/TLS configuration still exclude this route;
protected provisioning and build revision injection remain to be integrated.

An isolated build-context assembler now wires the candidate code, startup patch,
compiled checkout revision, account-bound private-file provisioning and exact
Nginx TLS route for both accounts. It does not modify release contexts. Five local
tests pass for private modes, disabled/failure behavior, account separation and
source assembly. Native CI has new A/B image build steps; their first result is
pending. No version manifests, live settings or tunnel targets have changed.

[Native run 47318394365](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47318394365)
passed on ARM64 and AMD64 at `e723685f8a754f2e42e56d17833210b9bf0e312c`:
97 Python tests, actual Go/tunnel integration including the scoped endpoint,
gateway health/shutdown, and both complete generated A/B account image builds.
No images were published or installed. An additional network-isolated container
fixture now checks the generated entrypoint's actual Nginx template for TLS,
disabled/enabled cloud routing, legacy routing and credential forwarding; that
new fixture has not yet run in CI and is not covered by the green build above.

The additional Nginx fixture subsequently passed in native run
`47319155486` at `5c8e2c6` for both A/B images on ARM64 and AMD64. It uses the
assembled entrypoint's actual template and a synthetic loopback backend with no
external network: disabled cloud routing returns 404, enabled routing preserves
the separate credential, wrong credentials fail, legacy routing still works, and
unknown paths remain closed. This is proxy acceptance, not live account access.

The offline gateway candidate now selects `pilot` or `direct` independently per
account while retaining existing tunnel IDs/runtime keys. Direct mode requires
the dedicated HTTPS `/cloud/mcp` endpoint, its own token and valid CA. It refuses
cutover while that account's pilot write worker remains enabled, preserves the
ledger, and never falls back to legacy credentials. Certificate files are private
and temporary; bearer credentials remain in per-child environment values.
`scripts/prepare_cloud_gateway_candidate.py` assembles the supervisor/config
changes outside the release tree. Four focused routing/assembly tests pass;
native container acceptance of this newer gateway candidate is still pending.

The assembled gateway supervisor test also passes with synthetic child processes:
per-account credentials and tunnel IDs stay separate, inherited header settings
are not passed to tunnel children, temporary certificates exist during use and
are removed after shutdown, and an active old write worker prevents any child
launch during a direct cutover. A native gateway candidate image step is now
configured. The concrete next bounded scope and rollback are proposed in
`docs/cloud-direct-cutover-plan.md`; no new approval has been requested yet.

The proposed original-tool read scope is now tested against actual schemas and
synthetic archive boundaries. Identity `chat_ref` aliases are resolved before
authorization, just like message-addressing aliases, and remapping is denied.
Constraint decoding preserves JSON numbers exactly so nearby large integers
cannot collapse into the same approval value. These changes postdate the latest
native run and require its next validation before release.

Native run `47320210157` passed on ARM64 and AMD64 at `76665de`, including the
assembled gateway cutover image and its default pilot-route smoke test, alongside
the A/B images and TLS fixtures. This validates the gateway selector packaging;
the subsequent identity-alias/numeric-constraint fixes are not included in that
run's evidence and remain pending native revalidation.
