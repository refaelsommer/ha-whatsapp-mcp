# Generic cloud permission middleware — offline candidate

This candidate adds a permission boundary to a **separate instance** of the
existing Go MCP server. It reuses original tool definitions and handlers. It does
not forward through Python or implement WhatsApp text, polls or other operations.
No release Dockerfile or HA supervisor loads this candidate.

`NewCloudEndpoint` constructs an independent MCP server/session namespace and
wraps it in the existing constant-time bearer authentication middleware. It
requires a separate cloud credential and rejects reuse of the legacy token. The
factory does not mount an HTTP route or provision credentials. Its caller must
configure HTTPS and route registration; account selection is never a tool argument.

Each explicit `CloudGrant` names one tool, a start/expiry time and optional exact
JSON argument constraints. Every constrained argument must be supplied and match
one permitted value. A grant with no constraints deliberately permits the tool's
whole upstream argument scope; it is not a safe default for broad archive reads.
Unknown/unlisted tools are refused even if a caller bypasses discovery. Allowed
tools retain upstream schemas, descriptions, annotations and results. Discovery
filters each page while retaining its cursor. Methods other than tools and basic
MCP lifecycle operations remain denied pending an explicit protocol audit.

Address aliases are resolved before constraints and the resolved arguments are
passed downstream. Store verified canonical destinations in grants, not mutable
aliases. A remapped alias cannot retain access to the old approved source. The
backend's own recipient/feature/schema guards still apply. Grants are deep-copied,
so later mutation of the configuration object does not alter active permissions.

The test uses the actual patched Go server, in-memory MCP sessions, a temporary
synthetic store and a fake WhatsApp implementation. It verifies unchanged allowed
tool schemas, read-source restrictions, refusal of a global search without its
required source, normal sending through the original handler, upstream recipient
denial despite a broader cloud argument grant, alias remapping, expiration,
configuration-copy isolation and an unchanged existing-integration catalog.

Real HTTPS tests also pass for both accounts: missing/wrong/cross-account tokens
are rejected, cloud and legacy credentials cannot cross endpoints, and valid
credentials cannot reuse another endpoint's session. Invalid credential
configuration fails before returning a handler.

The scoped endpoint passes the actual v0.0.22 local tunnel runtime fixture:
original schema/read-result preservation, fake send, scope denials, cross-account
bearer rejection, untrusted TLS rejection and no duplicate after a lost write
response. This is local emulation, not hosted service or Dot evidence.

```sh
python3 tests/integration/run_cloud_read.py --go /path/to/go \
  --cloud-scope --test-pattern '^TestCloudScope'
```

## Before deployment

- Integrate the tested separate cloud endpoint/server factory for each
  account; never attach these restrictions to the existing Mac-facing instance.
  A tool argument must not select credentials or the upstream account.
- Define an audited, explicit policy manifest for every tool. For forwarding,
  constrain both source and destination. Broad list/search/status/contact tools
  need appropriate account-wide approval or a deliberately limited equivalent;
  a write-recipient list is not read authorization.
- Pin the approved upstream catalog/version and detect schema/semantic changes
  before upgrades. Listing the same tool name does not prove unchanged scope.
- Add separate authenticated credential provisioning, policy validation and
  revocation/reload. This candidate compiles immutable grants at construction;
  expiry stops new dispatches but cannot undo an operation already in flight.
- Bind media data routes to the same account/source policy. This middleware does
  not authorize the separate `/media-download` HTTP route.
- Preserve durable uncertain-send outcomes. The middleware performs no retry and
  does not implement idempotency, quotas or a one-send approval ledger.
- Verify through the real tunnel on both native architectures, then obtain
  exact live-scope approval and independent Dot acceptance.

No live permissions are granted by this candidate or its fixtures. The existing
bounded self-chat pilot remains the only approved live test scope.

Run all scope/endpoint cases with a verified native tunnel binary:

```sh
python3 tests/integration/run_cloud_read.py --go /path/to/go \
  --cloud-scope --tunnel-binary /path/to/tunnel-client --test-pattern '^TestCloud'
```
