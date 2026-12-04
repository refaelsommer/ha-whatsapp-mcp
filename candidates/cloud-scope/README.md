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

`NewApprovedCloudEndpoint` is the intended deployment constructor. It creates the
server, discovers its full catalog through a temporary in-memory MCP session,
validates a manifest against that actual catalog and the server-supplied account
and revision, then installs the restrictions before returning an HTTP handler.
The local validation session calls no WhatsApp tools. `NewCloudEndpoint` remains
a lower-level fixture/helper API; production route wiring must use the manifest
constructor. Nothing currently mounts either factory in a release.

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
- Wire the manifest's account/revision checks to trusted build/runtime identity.
  Never obtain the expected account or revision from the manifest itself. Use the
  full reviewed project build revision, including patches, not only upstream SHA.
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

## Manifest format and validation

Version 1 contains `version`, `account`, `approval_id`, `backend_revision`,
`catalog_sha256` and `grants`. Each grant contains `tool`, `starts_at`, `expires_at`,
`argument_scope` and `arguments`. Exact times use RFC 3339. Each constrained
argument maps to an array of permitted JSON values.

`argument_scope: constrained` requires a nonempty constraints map. Account-wide
arguments require explicit `argument_scope: all_arguments` and no constraints;
omitting constraints alone never grants broad access. The grant must name an
actual tool in the current backend catalog. Empty grants provide no tool access.

The parser rejects unknown fields, duplicate keys at every nesting level,
trailing JSON, oversized/deeply nested input, duplicate tools, invalid windows,
account/build mismatches and catalog changes. The catalog digest includes complete
tool definitions sorted by name, so schema, annotation, description and enabled
feature changes require review. A manifest records an approval decision; it is
not itself proof of owner approval and contains no authentication credentials.

Tests pass for manifest binding, explicit scope, ambiguity rejection and catalog
drift, plus HTTPS credential/session isolation through the manifest-based factory.
Changing permissions/revision requires a new reviewed manifest and restart until
an explicitly tested reload/revocation mechanism is implemented.

## Candidate server startup hook

`main.patch` adds the optional startup hook to the patched Go executable when
`--cloud-scope` is selected by the integration runner. It is not applied by release
Dockerfiles. The hook requires `HA_DOT_CLOUD_ENABLED=true`, a configured
`HA_DOT_CLOUD_ACCOUNT`, and `CloudBuildRevision` injected into the binary at build
time. An empty build revision cannot activate it. The expected revision must come
from the reviewed build, never from the approval file or an untrusted request.

`MountCloudEndpoint` reads `/data/cloud/token` and `/data/cloud/policy.json` through
a confined filesystem root. The directory and regular files must be private
(normally mode 0700 and 0600); reads and sizes are bounded. Disabled mode performs
no file access. Missing/invalid settings return a generic error, register no cloud
route, and the startup caller preserves the legacy integration. It never falls
back to the legacy credential. A valid configuration registers only `/cloud/mcp`.

Tests verify valid protected startup, missing/unsafe files, missing build identity,
disabled mode and legacy route preservation. The direct-tunnel process candidate
accepts the dedicated `/cloud/mcp` URL. The HA entrypoint, protected file
provisioning, image revision injection and exact Nginx TLS route still need wiring;
the current released proxy does not expose `/cloud/mcp`. No live access has changed.

## Isolated HA build contexts

`scripts/prepare_cloud_account_candidate.py` now assembles temporary Person A/B
build contexts without editing either release directory. It copies the shared
candidate Go code and startup patch, embeds the CI checkout revision, adds private
configuration provisioning to the entrypoint, and adds an exact `/cloud/mcp`
Nginx route only when provisioning succeeds. Both candidates default to disabled.
The account binding is fixed in each generated entrypoint and cannot be supplied
by a caller, display label or policy file. Existing recipient/send settings and
legacy TLS routes are unchanged.

Candidate options are `cloud_endpoint_enabled`, `cloud_endpoint_token` (HA
password field) and `cloud_endpoint_policy` (manifest JSON string). Credentials
must be entered through protected HA configuration, never prompts or source.
The helper rejects legacy-token reuse, wrong-account/ambiguous input and symlinked
storage, writes private files atomically, and disables cloud activation on any
failure. Go then independently checks the actual catalog/build and full manifest.
HA options remain on disk and may be included in backups; protect those backups.

Five local provisioning/assembly tests pass for both accounts. Native CI now
builds both generated images on ARM64 and AMD64 without publishing or installing
them; results for this new step are pending. These directories are **build-only
candidates**, not installable release packages: copied release metadata/image
references are not a new version announcement. Do not install them in HA or point
working tunnels at them before concrete scope approval and release verification.

## Unambiguous scoped arguments

The source candidate rejects duplicate JSON object keys before alias rewriting,
limits nesting to 32 levels and rejects alternate case spellings of constrained
argument names. Go's struct decoder accepts case-insensitive field names; allowing
both `recipient` and `Recipient` could make a handler interpret a different target
from the exact policy comparison. The policy now rejects that shape before
backend dispatch. Nested arbitrary metadata retains its case-sensitive keys;
exact duplicate keys are rejected at every depth. Valid original arguments and
upstream tool schemas remain unchanged. Local tests reproduce the decoder
mismatch and verify denial plus a valid control; all five Go suites pass.
This change is newer than published account candidate 0.1.31 and is not deployed.
