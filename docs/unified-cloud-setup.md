# One setup checklist for the WhatsApp cloud connection

The current deployment has three HA apps: Person A, Person B and the cloud
gateway. Use this as one setup entry point while keeping account credentials,
archives, recipients and approvals separate. The authenticated review UI, local installer and private provisioning are
implemented and tested as source candidates, but are not installed or activated.
Executable coordinated upgrades still lack the completed trusted preflight and
activation path. A read-only HA check at December 4,
2026, 22:04 UTC confirmed the installed gateway has no ingress panel or Supervisor
API access. Adding an installer is a future reviewed deployment, not a feature
activated by the offline report below.

See the [supported installation design and rollout planner](cloud-installation-design.md)
for API limits, exact-version checks and partial-failure handling.

Use the [remaining acceptance handoff](cloud-remaining-acceptance.md) to coordinate
owner review, Dot catalog refresh and the remaining Mac-off tests. Its templates
are not live authorization.

The latest prepared operator/integration code artifacts, frozen source and exact
hashes are in [the artifact record](cloud-operator-artifacts.md). They are not
installed, and building them does not supply missing production preflight.

## Installation order

1. Review the supported release and its native test evidence in the
   [implementation plan](ha-cloud-implementation-plan.md). Do not substitute an
   unpublished candidate for an installed release.
2. Install each account app through HA, pair its account through authenticated
   ingress, and preserve its existing recipient settings. Pairing is an owner
   action; do not copy another account's session or database.
3. Install the gateway. Reuse existing approved tunnel identities if present.
   Configure each account route with its own endpoint, cloud credential and
   verified certificate. Keep legacy credentials separate and intact.
4. Bind each cloud policy to its account, reviewed build and actual catalog.
   Validate it with the production parser before activation. A policy file is
   not evidence that the owner approved it. Default to no live tools until approval.
5. Register the private plugins in the intended cloud account/workspace. Check
   actual runtime discovery; a saved description alone does not prove discovery.
6. Run approved independent acceptance separately for both accounts. Preserve
   existing integrations until the full Mac-off flow passes.

For account/workspace changes, follow the
[portability section](ha-cloud-implementation-plan.md#account-portability). Credentials
belong in protected configuration, never in prompts or public documentation.

## Prepare directly from authorized Supervisor reads

An operator already authorized to inspect the three apps can run one preparation
command inside HA's trusted internal administration environment:

```sh
python3 scripts/cloud_prepare_setup.py < /private/path/setup-request.json
```

The private stdin request contains exactly `supervisor_token`, `bindings` and
`target_bundle`. `bindings` maps exactly `person-a`, `person-b`, and `gateway` to
objects with `slug` and `repository`. Use verified installed/store identities and
a reviewed target bundle from `docs/reviewed-artifact-bundles.json`. The token
must already have permission for those reads; this command grants nothing and
does not discover or copy credentials. Never put the token in argv, Git, a Dot
prompt or shared output. Protect/remove the private input according to the
administration environment's credential-handling procedure.

This wires the existing exact-route read transport, inventory and rollout planner
into one command. It contacts only the fixed internal Supervisor origin and the
six bound app/store GET routes; it does not work as a public remote client or
assume a Mac can reach that internal address. Raw app options are discarded.
There are no installs, updates, backups, restarts, discovery or write retries.

Exit 0 means a plan was prepared from current reads; exit 2 means the offers need
attention or preparation failed. An unavailable/mismatched app or store offer
never produces partial executable steps. A passing plan still has
`execution_authorized=false` and lacks image provenance, preservation/recovery,
held maintenance and owner approval. The command is not an installed ingress UI
or the rollout executor. It must not cause manager authority to be added to the
running gateway merely for convenience.

## One combined setup report

Use `scripts/cloud_setup_report.py` as the single offline review command for all
three components. Supply a private JSON object with exactly two fields:
`configuration` contains the configuration snapshot described below; `artifacts`
contains the artifact snapshot described below. Keep credentials in the input
pipe or a protected temporary file, never command-line arguments or Git.

```sh
python3 scripts/cloud_setup_report.py < /private/path/combined-snapshot.json
```

The default output is a readable Person A / Person B / Gateway checklist. Add
`--json` for the combined machine-readable report, or `--html` for one offline
setup page. The HTML contains no scripts, forms or remote assets; it shows the
three component results and remaining acceptance steps together. For example:

```sh
python3 scripts/cloud_setup_report.py --html < /private/path/combined-snapshot.json > /private/path/setup-report.html
```

Open the generated file locally. It is a snapshot report, not an installed HA
control panel or a live status monitor. Exit 0 means both supplied
snapshots pass their static checks; exit 2 means attention is needed or input is
invalid. A mixed artifact bundle cannot become a pass merely because credentials
and configuration match. Output omits snapshot credentials, recipients, policy
contents, private endpoint addresses and tunnel identifiers.

This entry point runs the existing checks together; it does not install apps,
contact HA, inspect live permissions or run WhatsApp calls. An installer UI and
coordinated approved upgrade execution remain separate unfinished work.

## Offline configuration report

`scripts/cloud_readiness.py` reads a private JSON snapshot from standard input
and emits only fixed check names, pass/attention results and generic remediation.
It performs no network calls or mutations. Input shape:

```json
{
  "gateway": {"state": "started", "options": {}},
  "accounts": {
    "person-a": {"state": "started", "options": {}},
    "person-b": {"state": "started", "options": {}}
  }
}
```

An authorized operator supplies each app's actual private `options` object from
Supervisor, preserving booleans and strings. The empty objects above intentionally
produce an incomplete report. Do not put real snapshots in Git, attach them to
issues, paste them into chat, or pass secrets as command-line arguments. Prefer
an in-memory pipe from an authorized private export. If temporarily saved, use a
private file outside the repository and remove it when no longer needed.

```sh
python3 scripts/cloud_readiness.py < /private/path/setup-snapshot.json
```

Exit 0 means the listed static checks pass; exit 2 means configuration needs
attention or the input is invalid. The checker rejects duplicate JSON keys and
oversized input without echoing content. It checks component state, direct-route
selection, account-to-gateway cloud token equality, separate legacy/account
credentials and tunnel IDs, policy/trust-material presence, HTTPS route shape,
and disabled old pilot write workers. It does not validate certificate bytes,
runtime keys, policy authorization/expiry, version compatibility, DNS reachability,
recipient eligibility, dynamic aliases or actual WhatsApp/Dot access.

Do not automatically apply suggested remediation. Preserve existing working
routes and use the explicit deployment/rollback plan for any state changes.
The report never recommends widening recipient permissions to make a check pass.

## Offline artifact and partial-upgrade check

Run the separate `scripts/cloud_artifact_check.py` against a private artifact
snapshot. It compares exact account roles, versions, source revisions and Linux
platform manifest digests with `docs/reviewed-artifact-bundles.json`. That catalog
contains the recorded 0.1.30/0.0.8, 0.1.31/0.0.9 and 0.1.32/0.0.10 bundles, with links to their
existing evidence documents. Newer source-only work is deliberately not listed.
Do not add an artifact merely because a tag exists or a build passed.

Input shape (placeholders below intentionally fail):

```json
{
  "platform": "arm64",
  "components": {
    "person-a": {"version": "<observed>", "revision": "<observed full commit>", "manifest_digest": "<observed platform digest>"},
    "person-b": {"version": "<observed>", "revision": "<observed full commit>", "manifest_digest": "<observed platform digest>"},
    "gateway": {"version": "<observed>", "revision": "<observed full commit>", "manifest_digest": "<observed platform digest>"}
  }
}
```

Use the platform manifest digest, not the multi-platform index digest or a tag.
An authorized operator must obtain and verify those observations; the script
cannot attest an installed image from supplied text. It performs no network
requests, updates, restarts or permission changes, and accepts no credentials.

```sh
python3 scripts/cloud_artifact_check.py < /private/path/artifact-snapshot.json
```

Exit 0 means `matches_reviewed_bundle`: every supplied component matches one
recorded bundle. Exit 2 means mixed bundles, unrecognized artifacts or invalid
input. A partial rollout of recognized images reports `mixed_reviewed_bundles`,
not a compatible/ready state. Output never echoes arbitrary snapshot values.
All reports keep installed-image verification, runtime compatibility, approval
and authorization explicitly false. Keep the separate static configuration
check and actual policy/catalog/runtime acceptance checks.

During a partial upgrade, preserve account data and outcome records, reconcile
in-flight jobs, and follow the approved completion or rollback sequence. Do not
restore expired grants, recreate tunnels or copy another account's permissions
to make the check pass. The checker provides no automatic remediation.

## Direct automated acceptance boundaries

The [direct delivery probe](direct-delivery-probe.md) now provides a bounded
operator CLI using exact grants and the existing persistent send ledger. Its
synthetic tests are not live acceptance; its direct route cannot prove Dot use.

The owner requested direct A/B tests to reduce manual Dot handoffs. A direct
send/receipt check can prove transport under its approved route and source scope.
It cannot by itself prove Dot discovered or used the cloud plugin. A reply may
come through a legacy route unless execution provenance establishes otherwise.

New-chat invocation is deliberately owner-authored (`from_me=true`). Incoming
A-to-B messages do not qualify as B's owner-authored invocation. Bot-prefixed
messages are excluded to prevent loops. The signal is generated by live message
event handling, not merely by writing an archive row; do not assume an MCP send
produces a same-session owner echo. Registered-chat activity is a separate path.

An automated test must bind a unique marker to exact approved accounts/chats,
send at most once, observe only its approved time window, and reconcile the same
receipt after uncertainty. It must neither change invocation protections nor
create a response loop. A successful delivery is not an invocation pass; a Slack
wake is not a cloud-route pass. Retain separate evidence for delivery, invocation,
wake, Dot tool execution and the reply. Existing expired grants cannot be reused.


## Combined inventory-to-rollout preparation library

For the future trusted HA setup integration,
`supervisor_inventory.collect_rollout_plan(request, bindings, target_bundle)`
now combines exact read-only app/store collection with the reviewed rollout
planner. This avoids manually copying three sets of version fields. The request
function must be authenticated private I/O, such as the explicitly credentialed
`SupervisorInventoryTransport`; bindings contain the three role-specific slugs
and expected repository identifiers. No credential discovery or live entry point
is installed by this helper.

It validates the target against the reviewed catalog before making requests,
collects fresh inventory, and returns `inventory` plus `rollout`. The latter
contains proposed install/update/verify-existing steps or an empty step list with
issues. An unavailable or mismatched offer suppresses the entire sequence. An
uninstalled account is distinguished from an already-targeted gateway; missing
or denied responses never become an install recommendation. The helper performs
no mutation and always returns `execution_authorized: false`.

This is a preparation library, not the unified installer UI. The coordinator
still needs fresh immutable-image, preservation, health, recovery and maintenance
evidence plus owner approval before execution. Plan success cannot substitute
for those missing checks or the independent Dot acceptance stage.


## Experimental gateway review profile (source only)

Developers can assemble the optional read-only panel profile without changing the
root HA app definitions:

```sh
python3 scripts/prepare_cloud_gateway_candidate.py --setup-panel --output /private/new-gateway-context
```

The output directory must not already exist. Omitting `--setup-panel` preserves
the existing candidate profile. The optional profile packages the presentation
process and adds admin-only ingress on internal port 8099, without host ports,
Supervisor/Core API authority or Docker access. It has not been published or
installed merely by assembling/building the context.

The first panel shows only the validated gateway route modes loaded at startup,
with generic Person A/B labels. It does not read account archives, verify account
health or claim cloud acceptance. Only fixed allowlisted modes enter the view;
options, credentials, tunnel IDs and endpoint addresses are not passed to it.
Panel startup failure does not prevent tunnel startup; a failed presentation
child is stopped without automatically restarting it. Parent shutdown reaps the
panel and cleans route certificate files.

The optional profile requires a Linux root parent to launch presentation with
UID/GID 65531, no supplementary groups, restrictive umask, closed inherited file
descriptors and working directory `/`. Failure to establish that identity disables
the panel; it never falls back to a root presentation process. Other gateway
services retain their existing identities. The page still receives only HTML
through stdin and a minimal environment.

Before launching presentation, the optional profile checks `/data` without
following a directory symlink and inspects `options.json` metadata without reading
it. Both must be root-owned with no group/other permission bits; options must be
a regular file with one hard link. The check never changes ownership or modes.
An existing HA installation that does not satisfy this prerequisite keeps its
tunnels running but reports the setup review unavailable. Permission preparation
belongs to the separately reviewed deployment, not an automatic startup repair.

This is not a filesystem sandbox: other world-readable container files and shared
networking remain accessible to that UID. Other credential locations, process
visibility and actual HA deployment still need review. The check is a startup
observation, not a guarantee against a privileged process changing modes later.

This is a gateway route review, not the completed installer. Presentation
filesystem restrictions, trusted full setup observations, external
coordinator/consent wiring and actual HA ingress acceptance remain unfinished.
Local visual checks passed at 1280px and 390px; native profile build/runtime
verification is tracked in the implementation plan. Do not install this profile
or broaden permissions without the reviewed deployment step.


Developer verification: native CI builds this optional profile for ARM64 and
AMD64 and mounts `tests/fixtures/setup_panel_container_check.py` read-only into a
disposable container with networking disabled. The fixture uses synthetic data
only, tests actual presentation identity/capabilities and private-storage denial,
and confirms clean shutdown. Consult the implementation plan for exact-source
results; this fixture does not inspect or modify your installed HA storage.


## Operator preservation collection (not a cloud tool)

`python3 scripts/cloud_collect_preservation.py` joins the source inventory, bound
Supervisor app-info reads, private-file fingerprints and two-pass configuration
collection. Run only in an explicitly authorized administration environment that
already has access to the internal Supervisor API and all three app data roots.
This command is not installed in the gateway, exposed to Dot or a reason to grant
the gateway management/Docker permissions.

Supply one JSON object on private stdin, at most 16 KiB, with exactly these fields:

| Field | Required value |
| --- | --- |
| `supervisor_token` | Explicit authorized credential; never put it in command arguments, logs or source control. |
| `bindings` | Exactly `person-a`, `person-b`, `gateway`, each containing `slug` and `repository`. |
| `roots` | The same three roles, each containing an existing absolute canonical `path` and integer owner UID in `owner`. Roots must be distinct and non-overlapping. |
| `features` | Empty object for gateway; each account supplies all eight booleans: `generated_token`, `tls`, `cloud`, `download`, `media`, `archive`, `managed`, `publisher`. Bind these to the reviewed artifact and actual effective profile; do not disable flags to bypass missing required files. |
| `key_directory` | Existing canonical private directory containing the separately initialized preservation key. Loading never creates/replaces the key; it uses the existing key helper's coordination lock. Keep this operator directory outside app data and source control. |
| `traversable_directories` | Explicit boolean. False requires private directories; true permits read/search bits but still forbids group/other writes. It never relaxes secret-file permissions. |

The source layout expects root-owned startup files and UID-65532 runtime files.
The operator needs legitimate read access to them; supplying an owner number does
not grant filesystem access. Data-root device/inode identity is checked before
and after each collection. No app files are written or permission-repaired.

Exit 0 means collection completed and its two reads matched. Output still marks
source authentication, snapshot completeness, maintenance and execution as
unverified. Exit 2 returns a generic error without partial fingerprints, paths,
backend details or credentials. Compare trusted baselines through the rollout
journal only after verifying image/profile completeness, actual maintenance and
recovery. This command alone does not authorize an upgrade or confirm live health.
No live execution of this command has been performed as part of implementation.

### Local admin review preview (uninstalled)

The candidate module `candidates/setup-admin/panel.mjs` defines
`wa-cloud-setup-review`. It expects HA's `hass` property and
`panel.config.bindings` with exact `person-a`, `person-b`, `gateway` keys, each
containing `slug` and `repository`. It imports the adjacent
`supervisor-read.mjs`. Only explicit refresh invokes read-only Supervisor calls.
It does not install apps, modify permissions or prove WhatsApp connectivity.

For local synthetic preview, copy all four `.mjs` modules in
`candidates/setup-admin/` and
`tests/fixtures/setup-admin.html` (as `index.html`) to a temporary directory, then
serve only that directory on loopback. Never serve the repository or private
configuration directory. The fixture supplies synthetic `hass` data; it is not
a production HA entry point. Actual registration needs an approved HA custom
panel with administrator-only access and compatibility verification. Do not
inject this module into the gateway's static ingress page.

#### Reproducible offline review bundle

Run `python3 scripts/build_cloud_admin_panel.py --output /private/path/review.zip`
with the exact three bindings JSON object on stdin (no token, options or other
fields). Each role maps to `{"slug":"…","repository":"…"}`. Use verified
local bindings, not example identities. The builder makes no network calls.
It refuses an existing output file or symlink and creates the ZIP with mode 0600.

The ZIP contains all four frontend modules beneath a full-content-digest directory under
`www/whatsapp-cloud-review/`, `configuration-snippet.yaml` and `manifest.json`.
The snippet uses JSON syntax, valid YAML, with `require_admin: true`; bindings
remain in HA configuration, not the publicly served modules. The module URL
changes when module contents change, avoiding reuse of old imported code.
Manifest SHA-256 values detect corruption; they are not a signature or proof of
trusted provenance. Obtain the bundle from the reviewed source revision.

During a separately approved deployment, merge the snippet's `panel_custom`
entry into the existing configuration without replacing other panels or keys.
Copy only the ZIP's `www` contents to HA's configured `www` directory; never
place bindings, the snippet, manifest or private configuration under `/local`.
Validate HA configuration before the approved restart. Confirm non-admin denial,
admin discovery, exact bound reads and no requests before refresh in actual HA.
Rollback removes only this panel entry and its exact digest directory, preserving
other panels/files, followed by the approved configuration reload/restart.
This process has not been performed against live HA. The bundle provides review
UI installation inputs, not a full installer, maintenance grant or rollout backend.

### Combined operator installation review

`scripts/cloud_review_installation.py` joins existing Supervisor inventory,
running-image inspection and private preservation collectors. It accepts bounded
private JSON on stdin, never credentials in arguments or environment. Exact keys:

- `supervisor_token`, `bindings`, `roots`, `features`, `key_directory`,
  `traversable_directories`: the same explicit inputs as preservation collection.
- `platform`: `arm64` or `amd64`.
- `expected_bundles`: exact `person-a`, `person-b`, `gateway` → reviewed bundle ID
  mapping for the currently expected installation, including an approved mixed
  intermediate state when applicable.
- `target_bundle`: the reviewed destination bundle for plan preparation.
- `docker`: exact `socket_path`, `owner_uid`, `api_version`, `timeout`, `bindings`.
  Docker bindings use the running-image collector's exact role mapping with
  `container_id`, `container_name`, `image_id`, `expected_started_at` per role.

Use only in an already authorized operator environment that can access the
private data roots and bound Docker inspection socket. The command does not give
HA apps Docker access or obtain such access itself. It loads an existing private
preservation key; it cannot create one. It is not an MCP tool or a browser action.

The review checks installed/running components, performs image inspection and
preservation collection, then repeats inventory, preservation and image checks.
It rejects store/image version disagreements, configuration or inventory drift,
changed run identities, stale preservation timestamps and an overall elapsed
budget over 30 seconds. Reports omit raw options, paths, credentials, container
names and chat identities. Callbacks still require bounded I/O; the review cannot
interrupt arbitrary injected blocking code. The two observations do not lock
out later restarts or changes.

Exit 0 means evidence was collected and the reviewed plan could be prepared;
it does **not** authorize execution. Exit 2 means unavailable/inconsistent evidence
or a plan needing attention. Output explicitly leaves source authentication,
configuration completeness, account health, recovery, maintenance and execution
unverified. A trusted operator must establish those separately. The result is
not accepted directly as `RolloutExecutor` health/preflight evidence. Initial
installation with absent components uses a separate preparation path; this
command intentionally checks existing running components for migration.

### Optional maintenance controls (candidate, not installed)

The panel now supports `panel.config.coordinator_enabled: true` **only** after a
separately approved deployment has registered the trusted HA command bridge.
The generated bundle's default configuration omits this flag and remains read-only.
Including frontend modules does not register server commands or activate consent.

The opt-in section shows an explicit server-plan review, UTC window, per-component
versions/states and consent status. Owner approval requires checking the displayed
plan confirmation and clicking Approve plan. Approval does not run a step. Each
advance/status poll, revocation or uncertain-outcome recheck requires its own click;
server evidence checks remain authoritative. It never changes WhatsApp permissions.

Connection, identity and config changes clear the reviewed plan and confirmation.
A write error or loss of connection during a write leaves the existing view read-only,
even after reconnect/review. The client is not silently replaced to clear uncertainty.
The operator must inspect the durable outcome before establishing a fresh view.
No browser persistence, automatic polling, auto-approval or auto-advance is used.

The synthetic fixture was exercised at 1280×1000 and 390×844, including explicit
review/approval/advance, non-owner denial, write failure, reconnect and connection
loss during a pending write. Both layouts were visually inspected; no horizontal
overflow occurred. All 14 client tests and three bundle tests passed, including
transitive module links and default-disabled controls. This does not prove live HA
WebSocket behavior or trusted backend initialization. The browser/server were closed.


The separate pinned-Core authenticated-session fixture also passed on AMD64 and
ARM64 (run `47451566011`, source `97df3e0`). Real loopback WebSocket token validation
and HA user roles feed the registered bridge and durable controller. Member/admin/
owner gates, authenticated consent identity, unknown retry and revocation passed.
This uses a minimal HTTP test app and synthetic rollout operations, not a deployed
integration or full browser session. Trusted collector initialization, integration
packaging and separately approved live acceptance remain required.


#### Backend shutdown contract

`stop_bridge = ha_bridge.register(hass, controller)` returns an async shutdown
hook. The trusted integration must `await stop_bridge()` on the HA event loop
**before** closing the controller's journal or underlying provider resources.
The hook first stops admission, removes only the commands owned by that
registration, then waits for dispatched executor futures. Already-scheduled
handlers reject new work. Calls are repeatable; another registration's replacement
commands are preserved.

Cancellation of the stop waiter does not cancel a running worker and does not
permit storage closure. Await the hook again before cleanup. A hung provider can
therefore prevent unload; providers still need bounded I/O and unknown outcomes
must remain in the journal. Do not impose an unload timeout that closes storage
while workers are active. Browser disconnection is likewise not proof that a
submitted operation stopped. No automatic retry or resume is introduced.

Pinned-Core run `47452127613` on `d83b032` passed both architectures, including
pending-worker drain, cancelled-waiter recovery, late-handler denial, repeated
stop and replacement-command preservation. Full integration initialization and
approved deployed unload remain unverified.

#### Account connection-health probe (source candidate)

`AccountHealthTransport` in `whatsapp_mcp_gateway/upstream.py` reuses the bounded
HTTPS MCP transport with a closed contract: only `connection_status` and empty
arguments. The trusted operator supplies the already verified account endpoint,
CA and authorized credential; there is no credential discovery or permission
change. It is not registered as a new public tool or called automatically.

`connection_status()` returns exactly boolean `connected`, `logged_in` and
`pairing`, dropping names, JIDs and other metadata. Missing or non-boolean fields
fail. False/disconnected/pairing states are preserved: an HTTP success is not a
healthy-account result. A future observation provider may consider connection
health only when connected=true, logged_in=true and pairing=false, with fresh
collection and independently verified account/endpoint binding. This says nothing
about cloud tunnel discovery, recipient permissions, media jobs or cleanup.
Expired/denied credentials fail; this probe cannot bypass them or renew a grant.

Nine local transport tests passed, including JSON/SSE, TLS/authentication failure,
malformed health fields, restricted calls and redaction. Real Go MCP A/B acceptance
passed in native run `47452778749` on `88e436f` for both architectures. No live
probe was executed.

The read-only `cloud_review_installation.py` command optionally accepts an
`account_health` field alongside its existing private input. It must contain
exactly `person-a` and `person-b`; each has exactly `url`, `token`, `ca_pem`, for
an already authorized and independently bound account endpoint. The tokens must
be distinct. Each probe uses a fixed five-second transport deadline and the
whole joined review retains its thirty-second collection bound. Omit the field
to preserve the previous metadata-only review behavior. Supplying it authorizes
no new access on the server; denied/expired credentials fail the whole review.

Health requests occur between the first and repeated inventory/image/preservation
collections. A detected restart, changed configuration, malformed/failed response
or elapsed collection deadline rejects the review without partial output. The
optional `account_connection_health` report contains only the three boolean status
fields, per-call request/observation times and derived `connected_ready` per account.
Disconnected or pairing states remain visible as false readiness rather than
transport errors. `runtime_health_verified` and `execution_authorized` remain
false: gateway, source provenance, recovery and maintenance evidence are separate.
Exit 0 still means a review/plan was collected, not that health or rollout passed.
The command requires the matching `whatsapp_mcp_gateway/upstream.py` source beside
`scripts`; native verification mounts that exact source read-only.


Joined-review native validation passed in run `47453319637` on `cd913dd` for
AMD64 and ARM64. That fixture uses actual private Linux files/key/HMAC collection
with synthetic Supervisor, Docker and health endpoint responses, including a
visible disconnected account and rejection of changed process identity. The
standalone probe's actual Go MCP/TLS compatibility is separately covered by run
`47452778749`; neither run establishes live HA health or collector provenance.

The operator's shared HTTPS MCP response decoder rejects duplicate object keys
at every nesting level, NaN/Infinity literals and non-UTF-8 JSON. Response IDs must
match both the value and type of the integer request ID, including SSE events.
A malformed initialization response prevents subsequent tool dispatch. A malformed
reply after a write is not evidence that the write failed: retain its uncertain
outcome and inspect persisted status; do not resend automatically. These checks
apply to the shared read/write transport as well as the optional health probe.


Strict response parsing passed all ten TLS tests inside the pinned Core container
on AMD64 and ARM64 in run `47454220553` (`687b208`). Fixture certificates are
created on the CI runner and mounted read-only because Core has no openssl CLI;
TLS authentication/verification still executes normally. This validation does
not imply that the new source is installed on HA.

### Saved Docker inspection provider

The uninstalled operator now supports `cloud_operator_docker_config` for the
read-only Docker inspection provider used by `RemoteInstallationInspection`.
This is trusted installer code, not a Dot tool or config-entry option. It does
not mount a socket, grant Docker permissions, install an integration or approve
maintenance.

`initialize_operator_docker(directory, reviewed)` exclusively creates a private
root-owned directory and `docker.json` (0700/0600). `reviewed` has exactly:
`version: 1`, `mode: "id"` or `"name"`, a canonical absolute `socket_path`, integer
`owner_uid`, explicit `api_version` (for example `v1.45`), and `bindings` for
`person-a`, `person-b`, and `gateway`. Each role binds its reviewed `image_id`
(`sha256:…`) and either `container_id` or `container_name`, matching the mode.
There are no defaults, socket searches or Docker writes. Existing or partial
configuration requires review; provisioning never overwrites it.

`load_operator_docker(directory, reviewed)` compares the saved configuration to
an independently supplied trusted review, validates the private files and socket
metadata, and returns the existing exact-object inspection transport without
connecting. File drift or an account swap is rejected. The transport checks the
bound socket identity again before each request. This is local integrity
checking, not proof of an authenticated HA execution boundary or a live restart
barrier. Such deployment provenance remains a separate requirement.

To use this in `RemoteInstallationInspection`, pass `docker=None`,
`docker_directory` and `docker_reviewed` together. Passing a live transport too,
or omitting half the saved binding, is rejected. Existing explicit in-memory
transport injection remains supported. Trusted review reconstruction and startup
registration still need to be completed; do not treat the file itself as consent.
The module is included through the operator's namespaced dependency packaging.
This newer operator source does not change the published runtime candidate.

### Reconstructing read-only inspection after restart

`RemoteInstallationInspection` can now load its Supervisor client from the
existing private configuration: supply `request=None` and
`supervisor_directory`. It uses `load_operator_inventory`, which returns an
exact `SupervisorInventoryTransport`: GET of app info and store metadata for the
three independently bound slugs only. Install/update requests, job polling,
backup access and unrelated slugs are rejected before opening a connection.
Supplying both a request object and a saved Supervisor directory is an error.
The separate `load_operator_supervisor` API remains reserved for the journaled
rollout coordinator; its mutation capability is not used by this inspection path.

The saved Supervisor, Docker and health bindings can be supplied together with
the observation directory and the independently reviewed profiles, bundles and
role mappings. Construction loads private files and checks local socket metadata;
it does not issue Supervisor, Docker, health or observation requests. Only an
explicit inspection call performs those reads. The existing read authorization
requirements still apply, including to private connection-health probes.

This completes reconstruction of these inspection clients from explicit saved
bindings. It does not yet reconstruct the trusted installer review itself,
register an integration automatically after HA restart, certify a recovery point,
or provide execution/preflight authority. Saved credentials alone never renew
an expired maintenance or WhatsApp grant. This source remains uninstalled.

### Bind saved inspection to the operator initializer

Trusted `initialize_operator` callers may provide `inspection_configuration`
instead of constructing an `inspection` object. This descriptor contains exactly:

- `observation_directory`, `supervisor_directory`, `docker_directory`, and
  `health_directory`: explicit absolute private configuration directories.
- `docker_reviewed`: the independently reviewed saved Docker configuration in
  `name` mode, including exact container names and image config digests.
- `expected_profiles`, `expected_bundles`, and `repositories`: exact maps for
  `person-a`, `person-b`, and `gateway`.
- `health_urls`: the independently reviewed Person A/B health endpoint map.

`open_operator_inspection` validates the rollout plan, derives the account slugs
and target from that plan, and checks each expected image config digest against
its role, bundle and host architecture in the reviewed catalog. Repository names
are supplied by trusted provisioning; they are not inferred from the slug.
Name-based inspection reacquires current container identities only when explicitly
called. It does not silently reuse a previous process identity after restart.

The initializer can combine this descriptor with `saved_plan_directory`; conflicting
explicit `inspection` objects are rejected. Config-entry registration and the
startup manager deep-copy the descriptor, so later caller mutation cannot change
registered paths, repository maps or image expectations. Neither config-entry
`data` nor `options` may supply these fields. Construction performs private-file
and local socket checks but no remote reads or writes, and it creates no consent.

Tests cover account/architecture image mismatches, invalid plans, missing/extra
fields, independent copying and sanitized load failures. The actual HA fixture
also checks saved-plan startup, unchanged inactive consent and absence of remote
provider calls. Native execution of the newest fixture is required before treating
that lifecycle behavior as verified. Persistent trusted provisioning of this
descriptor across a full HA restart, recovery preflight and the setup UI remain open.

### Persist the reviewed inspection descriptor

`initialize_inspection_configuration(directory, configuration, snapshot=…,
bindings=…, platform=…)` now exclusively writes a root-private
`inspection.json` in a new 0700 directory with mode 0600. Its envelope contains
only version 1, the exact validated plan fingerprint and the reviewed descriptor.
Provisioning validates the descriptor without opening its provider files or making
network calls. Existing/partial directories are retained for review, not overwritten.
The returned SHA-256 is a non-secret integrity pin that the trusted installer must
retain separately from this descriptor.

For startup, pass `inspection_directory` and `inspection_digest` together to
`initialize_operator`. They can accompany `saved_plan_directory`; do not also
pass `inspection_configuration` or `inspection`. The loader requires a matching
external pin, exact plan fingerprint, valid role/architecture artifact bindings,
root-owned private regular single-link files and stable reads. It rejects changed
files, mismatched plans, symlinks, hardlinks and unsafe permissions without repair.
Provider construction follows only after this validation succeeds.

This persistence path stores neither approval nor consent, operation history,
credentials or a grant extension. The descriptor references separately provisioned
private clients. Paths, the integrity pin and the approved plan must still come
from trusted integration bootstrap, never from Dot arguments or config-entry data.
Automatic bootstrap registration and the installer flow that persist that trust
anchor remain unfinished; a saved descriptor alone is not an installed integration.

### HA review bootstrap without in-memory registration

The candidate config-entry loader now has a fixed restart path. When there is no
explicit trusted in-memory registration for an otherwise valid empty entry, it
looks only in `hass.config.path("whatsapp_cloud_setup_private")`. It does not
search other directories or accept a path from entry data/options, YAML or Dot.
Explicit existing registrations retain their current behavior.

The trusted installer provisions that directory using
`initialize_review_bootstrap` with the entry's immutable `unique_id`, private
journal/staging/inspection directories, the inspection integrity pin and native
platform. `bootstrap.json` contains exactly those fields and version 1. It must
be root-owned, private, regular and single-linked; its directory is 0700. The
parent HA configuration directory may remain 0755, but must be root-owned,
canonical and not group/world-writable. Nothing chmods the HA configuration root.
Provisioning is exclusive and does not modify existing files or credentials.

On setup the file is loaded in HA's executor, matched to the exact entry identity
and actual host architecture, and checked against the saved plan and pinned
inspection descriptor. The resulting session has a deliberately disabled,
expired review proposal (window 0–1); its update, observation-for-execution and
preflight providers reject calls. It cannot inherit prior execution consent or
acquire rollout consent through the setup panel. Only explicit inspection uses
its separately scoped read-only clients. Startup itself makes no remote calls.

The native fixture exercises two entry reloads from disk with an empty binding
registry, inactive consent, denied approval and no provider calls. This is not
yet physical HA restart evidence. The provisioned-entry config flow is described
below; installer provisioning of this trust anchor, a fresh owner-approved execution proposal and
complete recovery/preflight composition remain required for production setup.
No candidate integration has been installed on the live HA system.

### Review-only status in the setup panel

Server review/status responses include the boolean `maintenance_enabled`, taken
from the server-owned proposal. The browser requires this field, rejects a
contradictory active consent on a disabled proposal and blocks every write when
it is false. A change in the field invalidates the previously reviewed proposal.
Ship the corresponding server, coordinator and panel together; older response
shapes fail closed rather than being assumed writable.

For a restored disabled session the panel displays “Review only. No maintenance
window is enabled.” instead of the placeholder 1970 dates. Confirmation and
maintenance actions remain disabled; review/status and explicit inspection are
still available to an authorized administrator. The server independently rejects
approval and execution even if a client bypasses these presentation controls.

Validation: 22 JavaScript tests and 12 controller tests passed locally. Synthetic
browser checks at 1280×1000 and 390×844 verified the text, disabled confirmation
and write controls, no write requests and no narrow-screen horizontal overflow.
Screenshots and browser evidence are retained locally in
`/tmp/wa-review-ui-20261205-1003`. No live HA browser or service was used.

### Add the provisioned review entry through HA

The custom-integration candidate now advertises a config flow. After a separately
approved installation and trusted private provisioning, use HA's Add integration
flow for **WhatsApp Cloud Setup**. Its confirmation explains that this opens the
prepared Person A/B review without updating apps, approving maintenance, changing
WhatsApp permissions or sending messages. The form contains no credential, path,
recipient or permission inputs.

The flow validates the fixed bootstrap and saved plan in HA's executor before
showing confirmation and again before creating the entry. It binds both the
unique installation ID and exact bootstrap digest across those steps. Missing
provisioning, changed preparation and duplicate identities are rejected. The
created entry has empty data/options; subsequent startup uses the same disabled
private review bootstrap. YAML provisioning remains unsupported. This flow does
not install apps or provision the bootstrap, and it cannot enable maintenance.

The implementation follows HA's [config-flow interface](https://contributors.home-assistant.io/core/integrations/config-flow/),
with unique-ID checking, a confirmation form and translated UI/abort strings.
Five bootstrap and six packaging tests pass locally. The native fixture covers
missing preparation, preparation changed before confirmation, successful empty
entry creation, duplicate rejection and no remote provider calls. Its newest
execution passed on ARM64 and AMD64 in `47507817683`; actual frontend rendering
remains pending. This is not a claim of
an installed user-facing setup. The trusted initial provisioning and approved
execution/recovery flow are still unfinished.

### One integration artifact for server and frontend

The custom-integration builder now includes the four matching frontend modules
under `custom_components/whatsapp_cloud_setup/frontend/<revision>/`, alongside
its Python operator, config flow and translations. `frontend-manifest.json`
records the shared full-content revision, module entrypoint and each file's
SHA-256. Both the integration and standalone panel builders use the same module
reader/revision calculation, so they cannot silently select different client
sources. The integration report explicitly records `panel_registered: false`.

This joins the distribution artifacts only. It does not serve that directory,
register a sidebar panel, add HTTP routes or load JavaScript on HA. Automatic
admin-only panel registration, owned cleanup and serving only reviewed asset bytes
are now wired in the candidate described below; native validation remains pending. Never expose the private
bootstrap directory or the entire integration directory as a static route.
Six packaging tests pass, including deterministic archives and byte-for-byte
frontend matching. Approved deployment and lifecycle acceptance are still required; the candidate
now includes automatic panel registration described below.


### Validate frontend bytes before serving

`cloud_frontend_assets.load_frontend_assets` reads the packaged manifest and
exactly four expected modules, validates their individual hashes and shared
revision, and returns bounded immutable module bytes. It never returns a static
root or loads extra files. Files/directories must have canonical paths, current
runtime ownership, no group/world write access, and regular single-link files.
Symlinked directories/files, hardlinks, oversized modules and drift between read
passes are rejected without repairs. Each module is limited to 1 MiB; the manifest
to 16 KiB. Manifest hashes detect corruption, not independent source authenticity.

Six local filesystem/package tests and all six packaging tests passed, including
loading the actual integration ZIP. This loader is included in the operator
package for the forthcoming HTTP/panel lifecycle wiring. It does not yet register
any route or panel, and no private configuration directory may be served.

### Automatic administrator panel lifecycle — candidate

The custom integration now declares HA's `frontend` dependency and passes its
own installed package directory to the entry loader. When the operator has a
validated inspection provider, startup loads/verifies the packaged frontend and
registers **WhatsApp cloud setup** at `/whatsapp-cloud-setup`, with
`require_admin: true`. Only the trusted role/slug/repository bindings and the
coordinator-enabled flag enter panel configuration. No startup health, message,
Supervisor or Docker reads are triggered by panel registration.

Only the four verified JavaScript modules are served, from memory, at
`/api/whatsapp_cloud_setup/assets/<revision>/<filename>`. They are public code
with content-hash URLs and immutable cache headers; account configuration and
operator results are not public assets. Unknown names/revisions return 404.
There is no static-directory route. The API view remains registered for the HA
process lifetime, but unloading releases its module bytes and makes those asset
requests return 404 until a matching panel is loaded again.

The integration owns the exact registered panel object. It refuses an occupied
panel path, removes only its own object on unload, preserves any replacement
panel, and drains the existing command/runtime owner. If unloading or HA shutdown
starts during the asset read, a late read result cannot register a new panel.
The generated package reports panel-registration capability separately from
actual installation/registration; building the ZIP performs neither.

Six packaging tests pass locally. The expanded actual-HA fixture checks repeated
reloads, admin-only registration, exact public assets, unknown/private-name
handler denial, released bytes, collision/replacement preservation, and stopped
startup during asset loading. Native execution and browser rendering through the
actual HA frontend remain pending. No live integration has been installed.


### Local review provisioning command — candidate

`python scripts/provision_cloud_review.py < /protected/review-input.json` composes
one new review from trusted local input. Run in the intended HA filesystem/UID
context; this is not an MCP operation or a command for Dot. Input is a strict JSON
object (maximum 65,536 bytes): `version: 1`, `ha_config_directory`,
`entry_unique_id`, `snapshot`, `bindings`, `platform` and
`inspection_configuration`. Snapshot/bindings use the reviewed rollout schema;
inspection configuration uses the existing private provider descriptor schema.
Existing private provider files must already be provisioned and valid. Do not
put this private input in chat, command arguments or source control.

The command validates providers locally without contacting them, creates private
`whatsapp_cloud_setup_state` journal/staging/inspection directories, and writes
`whatsapp_cloud_setup_private` bootstrap last. It installs no integration, creates
no HA entry, grants no execution/live scope and restores no old consent. Successful
output says `review_provisioned` with all four installation/authorization flags
false. Failures exit 2 with a redacted error. Existing outputs, including partial
state, are never overwritten or automatically removed: inspect retained private
state before recovery. Five local tests cover round-trip reconstruction, input
mutation, retained failures, retry denial and CLI redaction.

Panel native run `47508652337` failed on both architectures before the new panel
checks because HA could not initialize the frontend dependency. Panel acceptance
is therefore still pending; the focused setup-UI workflow diagnoses this without
running any live integrations. Initial credential setup and execution/recovery
activation remain separate unfinished installer work.


Native setup run `47509656426` at source `4579ebd` passed on ARM64 and AMD64.
The earlier failures were fixture bootstrap omissions: actual HA auth requires
its device registry to be loaded first. The corrected fixture uses real HA auth,
frontend and config-entry lifecycle code. It verifies provisioned empty entries,
duplicate denial, disabled execution, admin-only panel registration, exact asset
handlers, unload cleanup and panel collision/replacement preservation. All five
local provisioning tests also passed in each native container. The full local
suite passed 1,104 tests (76 platform skips). Real loopback HTTP route checks are
being added; actual HA frontend browser rendering remains unverified. No live
integration or permissions were changed.


### Local integration code installation — candidate

After separately approving installation, a trusted operator can run:

```sh
python scripts/install_cloud_integration.py \
  --archive /protected/integration.zip \
  --sha256 <independently-reviewed-archive-sha256> \
  --config-directory /config
```

Use the real HA configuration directory and root execution context. This command
is also included in the operator library. It is not exposed to Dot or as an MCP
tool. The expected SHA-256 must come from the reviewed artifact, not from metadata
inside an untrusted ZIP. The archive's complete per-file manifest is checked as
well: extra files, changed bytes, duplicate names, traversal, links and oversized
content are rejected. Limits are 16 MiB compressed input, 32 MiB total expanded
content, and 512 members.

The command stages verified code privately under `custom_components`, using an
exclusive persistent installer lock. It publishes the complete
`whatsapp_cloud_setup` directory only after writing and syncing all files. It
refuses existing code or existing staging and never performs an upgrade or
rollback automatically. Failure retains staging for deliberate recovery. If the
final directory was published before a sync failure, inspect that directory too;
a failure response is not proof that no code was installed. Do not delete either
location blindly and retry.

Success reports `integration_installed`, with restart, entry registration,
execution authority and live scope all false. This is a filesystem installation,
not a live activation. Complete private provider preparation and the review
provisioning command separately; an explicitly approved HA restart/entry setup is
still required. No existing account app, tunnel, recipient list or credentials
are changed. Five local tests cover exact bundled contents, hash rejection,
malformed archives, existing-installation preservation and failed-publication
retention. Native checks are pending. Credential onboarding, upgrades and complete
recovery-backed execution remain unfinished parts of the unified installer.

HTTP route acceptance run `47509840609`, source
`1b9150bdfba4cc417365a99397ef6022f2f484fc`, passed ARM64 and AMD64.
Requests used HA's actual HTTP stack through an isolated loopback client:
packaged JavaScript matched byte-for-byte, unknown/private filenames returned
404, and unloaded modules returned 404. This adds route-level evidence to the
panel lifecycle tests; it is not a browser rendering or live HA deployment test.


The native setup fixture is being extended to install the actual built ZIP with
`install_cloud_integration.install`, then call the installed namespaced
`provision_cloud_review.provision_review` before HA reloads from disk and creates
its entry/panel. Both commands must return disabled execution/live-scope flags.
This checks their composition instead of using ZIP extraction and manually
constructing bootstrap files. Private service constructors remain synthetic;
no network service, live HA instance or WhatsApp source is used. The composed
native result is pending.


Native run `47510153654` at `ed28f42` passed both architectures, including all
five installer tests and five review-provisioning tests. The expanded composed
fixture is running as `47510255077` at `2cc69aa`; its result is not yet verified.


The composed native run `47510255077` passed on both architectures at exact source
`2cc69aa1c728d738ac920b43682675525db0c249`. The real installation command and
installed provisioning command successfully fed HA's entry/flow/panel/HTTP
lifecycle, with execution disabled and no external provider calls. This verifies
the synthetic composition; credential creation, actual HA browser use, rollout
activation and production WhatsApp acceptance remain separate unfinished gates.


### Combined private provider and review provisioning — candidate

For a new setup with explicitly supplied existing service credentials, use the
combined operator command instead of preparing four provider directories manually:

```sh
python scripts/provision_cloud_setup.py < /protected/setup-input.json
```

Run as root in the intended HA filesystem context. The command consumes strict
JSON from stdin only (maximum 65,536 bytes). Do not put tokens or this input file
in shell arguments, chat, logs or Git. The top-level fields are exactly `version`
(integer 1), `ha_config_directory`, `entry_unique_id`, `snapshot`, `bindings`,
`platform` and `providers`. The plan, account/slug bindings and architecture use
the same reviewed schemas as the individual review command. `providers` contains:

| Field | Explicit trusted input |
| --- | --- |
| `supervisor_token` | Existing Supervisor credential for the reviewed operator context. No environment lookup or new permission is performed. |
| `observation_accounts` | Exactly Person A, Person B and gateway keys (`person-a`, `person-b`, `gateway`), each with `url`, `ca_pem`, `token`, using the observation endpoint schema. |
| `health_accounts` | Exactly `person-a` and `person-b`, each with `url`, `ca_pem`, `token`, using the private operator-health endpoint schema. |
| `docker_reviewed` | Reviewed name-mode socket binding: version 1, socket path, owner UID, API version and exact per-role container name/image digest. The socket must already exist with valid local permissions. |
| `repositories` | Exact role-to-repository identifiers used by the reviewed Supervisor inventory. |
| `expected_profiles` | Independently reviewed observation profile SHA-256 for every role. |
| `expected_bundles` | Independently reviewed installed bundle identifier for every role, from the artifact catalog. |

These inputs are not discovered or attested by this command. Existing backend
service credentials and their matching private TLS endpoints must be prepared
through the approved installation process; supplying values does not activate
those services. Constructor validation opens no network connection. Tokens must
be distinct across Supervisor, observations and health checks.

The command derives all output paths under the HA configuration directory. It
creates `whatsapp_cloud_setup_providers` with mode 0700 and credentials with mode
0600, using the existing strict provider initializers. The observation initializer
also creates a new private preservation HMAC key. It then invokes the review
provisioner, placing the bootstrap last. Existing provider, review-state or
bootstrap directories cause rejection before any replacement. Partial failures
are retained; do not delete or retry blindly, especially once a preservation key
has been created.

Success returns `setup_review_provisioned`, with installation, entry registration,
execution authority and live scope false. Errors are redacted and exit 2. This
command neither installs code nor restarts HA, changes recipient lists, activates
listeners or revives consent. Two local input tests and six packaging tests pass;
three root-only tests require native execution. Those tests use actual private
provider files and a synthetic TLS/socket fixture, with connection attempts
forbidden. Native results remain pending.


Broader native HA regression `47510405270` at `965372a` passed both architectures.
The new combined-provider run `47510678838` did not execute its three root tests:
test certificate creation required an OpenSSL executable absent from the HA
image. The focused workflow now generates that synthetic certificate on the
runner and mounts it read-only, matching the existing TLS-test convention.
Corrected combined-provider acceptance is still pending.


Corrected combined-provider run `47510861397` at `79c73ce` passed ARM64 and AMD64:
all five tests executed, including actual private provider initialization,
disabled bootstrap construction, cross-purpose token/image rejection and retained
partial state with retry denial. Socket connections were forbidden. This closes
the tested local composition step, not live credential provisioning, endpoint
activation or deployment authorization.


### Reviewed device identities for operator recovery

For a trusted operator deployment that binds actual account databases, pass
`recovery_device_jids` to `initialize_operator` alongside the existing recovery
clients/preservation and approved standby bindings. It must map exactly `person-a`
and `person-b` to independently reviewed, distinct WhatsApp device IDs. Keep this
input in private installer state; do not use HA entry data, browser form values,
contact names or chat aliases as identity authority. Startup makes no discovery
calls. Registration and deferred startup copy the map before yielding.

Absent identities mean no account-device verification claim. This parameter does
not enable the disabled review bootstrap, approve a backup, expand recipients or
activate rollout. Complete trusted preflight and production setup remain required.

For a restartable trusted recovery configuration, provision with
`initialize_operator_recovery(..., device_jids=reviewed_devices)` and keep the
returned exact-file SHA-256 separately in trusted installer state. Pass it as
`recovery_digest` together with `recovery_directory`, `recovery_reviewed` and
`recovery_other_tokens` when constructing the operator. Do not also supply
`recovery_device_jids`: two competing identity sources are rejected. Software,
profile and endpoint expectations still come from independent reviewed inputs.
Version-2 saved identities require the pin; the legacy client-only loader will
not discard them to make startup succeed. This is private provisioning, not an
automatic migration or additional live authorization.

### Include recovery in the combined provisioning command

The stdin-only `provision_cloud_setup.py` command now accepts document version 2
for one combined private setup. It retains all version-1 fields and adds exactly
one provider field, `providers.recovery`, containing:

- `accounts`: the three private recovery endpoints, certificates and distinct
  existing tokens, keyed by `person-a`, `person-b`, `gateway`.
- `reviewed`: each role's independently reviewed URL, feature map, artifact digest
  and profile digest, as required by the existing recovery client validator.
- `device_jids`: the two independently reviewed, distinct account-device IDs.

Recovery profiles must equal the corresponding `providers.expected_profiles`.
Recovery tokens must be distinct from each other and from Supervisor, observation
and health tokens. Validation occurs before any provider directory is written.
Version 1 remains unchanged and rejects the additional recovery field rather than
silently ignoring it.

The same command writes the pinned version-2 recovery configuration under the
private providers directory, plus a separate root-private `recovery-startup.json`
containing the reviewed descriptor and exact-file pin. It writes the ordinary
**disabled** review bootstrap last. All public result fields and authority flags
are unchanged; no identity, token or private path is printed.

Trusted startup can call `load_setup_recovery(providers_directory,
expected_profiles, other_tokens)` to validate the retained descriptor and pin and
construct the account clients/device mapping offline. Expected profiles and the
other provider tokens remain explicit trusted inputs. The loader reads only the
fixed child paths and does not discover servers, activate a listener, create
approval or enable the review bootstrap.

No existing files are overwritten. A partial failure retains private state for
review and blocks a blind retry; it must not be repaired by deleting credentials
or resetting durable history. Neither this command nor this extension grants
Supervisor/Docker permissions or makes production preflight complete.

To connect that saved configuration to the trusted HA operator, supply
`recovery_setup_directory` (the combined providers directory), the existing typed
`recovery_preservation` collector and the other provider tokens through
`recovery_other_tokens`. The initializer derives expected profiles from the
preservation clients, checks the saved recovery pin and loads the corresponding
account/device bindings. It does not accept a second direct recovery directory,
client map, reviewed map, pin or device map alongside this combined path.

This removes duplicate manual recovery configuration from trusted startup. It
still requires approved standby bindings and does not activate the disabled
review bootstrap, create an approval, discover an account or read its messages.
The source remains an uninstalled operator candidate until separately reviewed.

## Asynchronous backup-copy review (uninstalled source)

Trusted operator startup may supply `backup_configuration` only together with
the approved recovery source. Its exact fields are `token`, `backup_slug`,
`bindings`, `location`, `created_after`, `created_before`, and `password`.
Keep this mapping private; never put it in browser requests, logs or Git.
The staging directory comes from the existing operator binding. `backup_slug`
must equal the approval's recovery reference, and `bindings` must map all three
roles to their exact reviewed installed `slug` and `version`. First-install
proposals with missing components cannot use this existing-installation path.

The candidate HA bridge exposes owner-only `whatsapp_cloud_setup/backup_review`
with only the existing `plan_fingerprint` and `approval_id` request fields.
It requires active durable consent and an unchanged pending installation plan.
It starts one bounded worker and returns immediately. Repeating the command
returns the existing operation state; it does not start another download.
Administrators can read `whatsapp_cloud_setup/backup_status` with no extra
arguments. Status contains only `state`, the bound `plan_fingerprint` and
`approval_id`, `execution_authorized: false`, `recovery_verified: false`, and
`restart_requires_review: true`.
States are `idle`, `running`, `verified_copy`, `cancelled`, or `failed`.

Consent revocation/expiry signals cancellation. Operator shutdown waits for the
actual acquisition and staging cleanup before closing its journal. Upgrade,
reconciliation and standby commands return `backup_review_in_progress` while
the review runs; revocation remains available. A failed/cancelled operation is
not automatically retried. Restart does not resume a download or retain a
successful evidence record; another explicit review is required. The private
record is available only to trusted in-process code and is historical integrity
evidence, not a recovery certificate or permission to install an update.

After a planned parent replacement, trusted code can use
`ApprovedBackupOperation.recheck_metadata(token)`. It rechecks the original
server-bound backup selection, protected metadata digest and archive size without
contacting retired parents. The result explicitly reports
`held_source_continuity_verified: false`, `archive_content_reverified: false`
and false recovery/execution authority. Consent, concurrent-call rejection and
shutdown draining still apply; no password is retained or accepted by this call.
Combine it with separately verified current maintenance custody and backup-bound
held inspection before constructing final preflight. Metadata alone is never
proof that a replacement preserved state or that a backup can be restored.

Trusted preflight code can call the operation's internal `recheck(token)` method
after successful acquisition. It uses the original frozen backup selection and
the private result, plus a separately supplied credential; the acquisition's
password is not retained or supplied again. It rechecks backup metadata and
approved source/hold continuity, without downloading or rehashing the archive.
Concurrent rechecks are rejected. Shutdown waits for an active recheck and
discards a result that arrives after cancellation or consent expiry. This method
is not exposed to the browser or Dot and still returns non-authorizing evidence.

Successful approved acquisition also retains `approved_maintenance_components`
inside its private record. The component baseline and source-binding digest come
from the same fresh approved-hold observation and must match before and after
the acquisition. Returned dictionaries are detached from the observation source.
The baseline excludes device and parent runtime IDs and is not included in
`backup_status`. It preserves the evidence needed for future replacement-phase
comparison; it does not itself verify a replacement parent, authorize recovery,
or relax the existing exact-source continuity check.

The candidate panel provides **Verify selected backup** and **Check backup
status**, enabled only when the server reports a configured backup provider.
Starting requires owner consent; status remains an administrator read. During
review, update/standby actions are disabled and **Revoke consent** stays available.
The client rejects foreign plan/approval results, extra private fields and claims
that a copy review authorizes recovery or rollout. Desktop (1280 px) and mobile
(390 px) synthetic previews confirmed readable controls without horizontal
overflow; no live HA or backup data was used.

Provisioning this optional private startup configuration and final fresh preflight
composition remain pending. These commands are not Dot
tools and do not change WhatsApp access. The installed HA instances do not yet
expose this candidate implementation.

## Inspection during a partially completed update

Trusted startup can provide `inspection_target_configuration` alongside the
existing original inspection descriptor. The operator freezes both and binds
them to its actual rollout journal. Each inspection reconstructs its expectations:
pending components use the original image/profile; components awaiting final
verification or already verified use the reviewed target image/profile. All
image config digests, revisions and platform manifests must match the artifact
catalog and the exact original/target plan. Profiles remain independently
reviewed inputs; this does not infer them from version strings.

Source and target descriptors must retain the same private provider directories,
repositories, health endpoints, Docker socket/owner/API and exact container names.
The original private Docker descriptor is revalidated before constructing the
selected read-only transport. Ordinary phase reads reject unknown, claimed,
waiting and failed journal states.
It performs no startup network calls, provisioning, image updates or approval.

Trusted reconciliation code can separately call
`RolloutPhaseInspection.inspect_unknown_target(role)`. This selects the reviewed
target image/profile only for the journal's current `unknown` component, whose
submission has no receipt. Earlier verified components remain target-bound and
later pending components remain original-bound. Foreign/later roles, pending,
claimed, running and failed operations are rejected. The probe verifies actual
target observations; it never guesses success, changes the journal or resends
an update. Consent, backup/maintenance checks and durable reconciliation remain
the caller's separate required responsibilities; this is not a browser or Dot
command and is not yet wired into final execution preflight.

Managed standby deliberately stops the backend, so live WhatsApp connection
health is unavailable during that interval. Trusted maintenance code must use
`RolloutPhaseInspection.inspect_held(cycles, supervised_roles=..., reconcile_role=...)`
with explicitly bound maintenance cycles. This brackets image/configuration reads
with fresh held-state checks and rejects changed cycles/state. It does not call
the stopped backend's connection-health endpoint. Reports explicitly contain
`inspection_mode: maintenance_held` and `account_connection_health_observed: false`;
runtime-health, recovery and execution authority remain false. Ordinary inspection
keeps its normal health probes, and the maintenance-only mode is rejected without
hold bindings. A final preflight must verify maintenance custody separately;
this mode never proves that WhatsApp is connected or that cloud acceptance passed.

The private rollout journal now distinguishes two exact observation shapes.
Existing live observations use `healthy` as before. Held observations instead
use `readiness_mode: maintenance_held` and literal `maintenance_ready: true`,
without a `healthy` field. Both retain exact slug, configuration digest,
artifact, store-version and availability checks; mixed shapes or false/nonboolean
maintenance readiness are rejected. Only a trusted preflight/observation provider
may construct this evidence after actual maintenance checks; browser fields or
stored flags are not proof. Executor approval, backup and quiescence gates remain
required. Completing installation observations in held mode does not authorize
resume or prove live health: approved resume, fresh WhatsApp health and independent
Dot acceptance remain separate mandatory stages. Production observation/preflight
construction is still unfinished; this schema alone enables no live operation.

`RolloutPhaseInspection.inspect_backup_held(backup, supervised_roles=...,
reconcile_role=...)` binds that fresh inspection to an `ApprovedBackupOperation`
from the same rollout journal. It compares every role's maintenance cycle,
protected-state digest and inventory digest with the private verified-copy
baseline, validates the baseline's original profile and idle held state, and
rechecks consent and baseline continuity after inspection. Missing or changed
evidence is rejected with a redacted error. A successful report adds
`backup_maintenance_baseline_matched: true`; execution authority remains false.
This internal comparison does not rehash the backup or establish replacement
custody, current backup metadata, live connection health or final preflight.

`inspect_backup_continuity(backup, token, supervised_roles=..., reconcile_role=...)`
composes the held comparison with metadata-only backup checks before and after
the inspection. It enforces one 30-second wall/monotonic budget, rejects old or
changed evidence, and rechecks the private backup record and consent at the end.
Successful reports add `backup_metadata_continuity_verified: true` without
granting execution authority. The token is supplied by trusted operator code;
it is not placed in the report or retained by the inspection provider. This
composition still requires separately verified replacement-parent custody and
final source-authentication checks before rollout execution can be enabled.

The composed check also compares each freshly collected configuration digest
with the exact digest saved in the approved journal, for both accounts and the
gateway. Matching account files alone cannot hide changed HA app options or
other host-owned settings. Missing or changed configuration rejects the check;
success reports `reviewed_configuration_preserved: true`. Replacement standby
preparation requires this result before changing the callback binding.

For the parent identity portion of that handoff, trusted code can call
`StandbyClient.inspect_replacement(previous_runtime=..., target_profile=...)`.
The previous runtime must exactly match this client's established boot pin and
the target profile must be independently reviewed. The method reuses the same
endpoint, TLS trust and credential, reads the new identity twice and rejects an
unchanged boot or a restart between reads. It returns a separately pinned client;
the original client remains bound to the original process and cannot silently
follow a replacement. No standby request, consent change or journal mutation is
performed. This is an internal identity-read API, not a public MCP operation or
proof of custody: rollout phase, image provenance and approved maintenance must
still be checked before using the returned client for an authorized action.

Use `RolloutPhaseInspection.inspect_replacement_parent(backup, client,
reconcile_role=None)` to bind that identity read to the saved rollout. It requires
the exact original client attached to the backup source's approved dispatch,
the same journal/consent/approval, and the original profile and boot identity.
The target profile comes from the frozen reviewed target descriptor. Ordinary
reads require the role to be in `verify` or `verified`; an explicit
`reconcile_role` permits only the current `unknown` role with no recorded job.
Pending, claimed and running updates cannot be treated as completed replacements.
Consent and the private backup record are rechecked after identity acquisition.
The call neither updates the journal nor dispatches standby; obtaining an
identity still does not certify that the replacement is held or authorize resume.

After that approved identity inspection, trusted lifecycle code can call
`StandbyCallbacks.replace_parent(client, previous_runtime=...)` to switch one
existing callback listener to the replacement. It accepts only the original
transport and control credential, keeps the existing listener/TLS/callback token,
and retains the same journal, account and maintenance approval. The RPC discards
an in-flight authorization result if its reader was replaced during the check.
The old process stops matching the callback; the replacement is still denied
until its exact intent is committed and existing consent is active. Handoff does
not create consent, dispatch standby, resume workers or change WhatsApp scope.
This lifecycle method is not yet exposed as a user action or wired into final
rollout execution; callers must use the approved phase inspection first.

`RolloutPhaseInspection.prepare_replacement_standby(backup, client, callbacks,
token)` composes the existing checks for trusted operator lifecycle code. It
requires the callback group to use the same journal file and approval, verifies
backup/held continuity with exactly one replacement supervision ticket, verifies
the replacement identity in its permitted rollout phase, and rechecks consent
within a shared 30-second wall/monotonic budget. It then switches the callback
and returns a `StandbyDispatch` bound to that replacement. Preparation itself
sends no request and creates no standby intent. Retain the returned dispatcher:
its existing `dispatch`/`reconcile` methods own durable request recording and
retry handling. A failed preparation requires inspection of existing state;
do not rebind callbacks or reconstruct dispatchers to retry a possible write.
Trusted HA startup connects this composition to the existing owner-only
`standby` action when all required providers are present: paired phase
inspection, the owned backup operation, private callbacks and original parent
clients. For an updated role in `verify`/`verified`, the controller prepares and
retains one replacement dispatcher. Later standby calls reuse that dispatcher
and its durable intent. Failed preparation stays review-required in that
operator instance instead of being retried. Pending roles retain their original
dispatchers; uncertain or running update phases remain denied. Initialization
only binds providers; it creates no consent or standby request. This does not
complete executor preflight or automatic restart recovery: restart still
requires explicit reviewed reconstruction and must not infer write completion.

The synthetic all-role control-path test exercises real journal consent, parent
identity messages, TLS callback listeners, preparation, one standby dispatch,
identical retry, reconciliation and fresh held evidence. It confirms revocation
denial without contacting HA or WhatsApp. The fixture supplies the image/archive
continuity result; it does not prove physical replacement or production backup
recovery. Those remain separate acceptance requirements.

`RolloutPhaseInspection.inspect_approved_maintenance(backup, token, dispatches)`
checks all three current parent holds before and after backup/configuration
continuity. Every dispatcher must belong to the same journal, consent and
approval, with the profile appropriate to its saved rollout phase. Pending roles
must retain the original dispatcher; updated roles must have a different runtime.
The fresh held observations must match those profiles with no active work. Changed
holds, uncertain phases, revoked consent, clock regression or a combined read over
30 seconds reject the check. Success adds `approved_maintenance_custody_verified`
to the private report, retaining false execution authority and no live-health
claim. This supplies custody evidence for the unfinished final preflight adapter;
it does not itself submit an update, resume services or expand WhatsApp access.

`ApprovedMaintenanceExecutorEvidence(inspection, backup, token, dispatches)`
adapts that complete private report to the existing executor interfaces. Each
`preflight(slug, recovery_reference)` and `observe(slug)` collects fresh evidence;
there is no cached success. It rejects foreign slugs/recovery references, missing
checks, stale timestamps, uncertain phases, changed artifacts/configuration,
non-running containers and enabled automatic updates. Preflight's
`recovery_verified` means the previously authenticated encrypted copy matched
the approved source, its current selected backup metadata still matches, and
current held state/configuration remains preserved. It does not mean archive
bytes were downloaded again on that call or that a physical HA restore was
performed. Those evidence limits remain unchanged. Observations use only explicit
maintenance readiness, never a fabricated live-health flag. Approval is checked
again before returning. The adapter is implemented but not yet installed or
wired into a deployed installation; live resume and cloud acceptance remain required.

Trusted `initialize_operator` startup can now select `maintenance_executor=True`
with `observe=None` and `preflight=None`. This explicit mode requires the complete
backup, paired inspection, private callbacks and original-client configuration;
competing custom providers or incomplete inputs are rejected. The adapter reads
the controller's owned dispatcher map, so approved replacement handoffs are seen
by subsequent preflight calls. The default mode retains existing custom providers.
No browser field selects this mode, and initialization does not grant consent,
start callbacks, verify a backup or submit an update. Persisted activation and
approved resume are still separate unfinished work.

In this mode, omit `recovery_preservation` (or pass `None`): startup uses the
preservation collector from the bound inspection provider. An explicitly supplied
collector must be that same owned instance; a separate reader is rejected even
if it advertises matching profiles. This removes duplicate object wiring and
ensures backup collection and rollout inspection use the same account sources.
It does not infer recovery endpoints, device identities or credentials; those
remain explicitly provisioned and independently validated.

Private restart preparation is available through
`initialize_maintenance_configuration(directory, document, review_bindings=...)`
and `load_maintenance_configuration(directory, expected_digest, review_bindings=...)`.
First load the unchanged, disabled version-2 review bootstrap. The maintenance
document has exactly `version: 1`, `plan_fingerprint`, `approval`,
`standby_private_directory`, `recovery_setup_directory`, `recovery_other_tokens`
and `backup`. `approval` uses the exact `MaintenanceApproval` fields, including
the fixed start/expiry and recovery reference. `backup` contains only `token`,
`password`, `backup_slug`, `location`, `created_after`, `created_before`; installed
role/slug/version bindings are derived from the saved plan, never supplied twice.
Provider directories must already exist privately. Both inspection pins and their
source/target relationship are revalidated before writing or loading.

Provisioning exclusively creates a mode-0700 directory and mode-0600
`maintenance.json`, returning only a SHA-256 pin to store separately. Existing or
partial state is retained for review; no overwrite or repair occurs. This file
contains credentials: never commit it, log it, paste it to Dot or print the loaded
initializer kwargs. Loading preserves the exact stored window, records no consent,
starts no listener and performs no network calls. Expired proposals stay expired;
owner consent and all runtime checks remain required. The original review
bootstrap remains disabled.

To select the prepared record for HA startup, the trusted installer calls
`initialize_maintenance_selection(bootstrap_directory, entry_unique_id=...,
platform=..., maintenance_directory=..., maintenance_digest=...)`.
This exclusively creates private `maintenance-selection.json` beside the existing
bootstrap, pinning its exact bytes and the separately stored maintenance record.
The entry loader uses `load_entry_bootstrap` at the fixed private setup location;
entry data/options cannot supply paths or credentials. With no selection it loads
disabled review mode. Invalid, changed, non-private or dangling-symlink selections
fail startup rather than falling back. Selection does not record consent, renew
the proposal, send standby or execute updates. Existing selections are never
overwritten: changing a proposal requires reviewed private provisioning and an
explicit reload, after existing runtime ownership is safely released. Do not
delete or rewrite selection files to bypass uncertain-operation review. Full
provider provisioning, partial-rollout recovery and approved resume are still
unfinished; this is candidate startup wiring, not a production installation claim.

The bundled stdin-only command combines private record preparation and selection:

```sh
python -m whatsapp_cloud_operator.provision_cloud_maintenance < /protected/maintenance-input.json
```

From a source checkout the equivalent is
`python scripts/provision_cloud_maintenance.py < /protected/maintenance-input.json`.
Run only through the trusted local provisioning environment, with existing private
providers and a paired version-2 review bootstrap. The input has exactly
`version: 1`, `ha_config_directory`, `entry_unique_id`, `platform` (`arm64` or
`amd64`) and `maintenance` (the exact maintenance document specified above).
Credentials belong only in the protected input, never command arguments, shell
history, logs, source control or Dot prompts. The command creates the record in
`whatsapp_cloud_setup_private/maintenance` and its selection beside the bootstrap.
It returns only `result: maintenance_prepared` and false flags for `entry_reloaded`,
`consent_recorded`, `execution_authorized` and `live_scope_authorized`. This is
preparation, not activation: it does not reload HA, start callbacks, approve
maintenance, modify permissions or issue network calls. Inputs are limited to
64 KiB; malformed/duplicate/unknown fields fail with redacted output and exit 2.
Any existing output prevents rerun. A failure after writing the private record
retains that record for review and leaves the original disabled review bootstrap
usable; it never silently repairs or resumes a partial preparation.

Maintenance input version 2 additionally accepts `standby`, an exact map with
`person-a`, `person-b` and `gateway` keys. Each role contains exactly `host`,
`port`, `certificate`, `private_key`, `callback_token`, `parent_control_token`,
`observation_token`, `parent_url`, and `parent_ca`. Certificates/keys are ASCII PEM
strings (at most 16 KiB each). The host is an explicit private/loopback IP and
port is 1–65535; all three callback addresses and parent URLs must differ. All
nine tokens must be distinct. Supply already reviewed credentials matching the
corresponding parent services; this command does not generate or distribute them.
The parent profile is derived from the pinned original inspection descriptor,
never accepted as an input override.

In version 2 omit `maintenance.standby_private_directory`: the command derives
`whatsapp_cloud_setup_private/standby`. It validates the proposal and all endpoint
shapes before writing, then provisions private callback TLS and parent bindings,
checks matching TLS material and loads their actual client types offline before
selecting maintenance startup. A TLS mismatch or later failure retains partial
private files and denies automatic rerun. It does not read parent identity, open
listeners, provision the parent-side callback configuration or request standby.
Those parent-side bindings must already be installed consistently through the
explicit parent provisioning path. End-to-end activation and resume still require
their separately reviewed lifecycle; version 1 continues to use existing provider
directories unchanged.

For each parent (Person A, Person B, gateway), the candidate runtime also provides
this trusted local command; run it only in that parent's reviewed installation
environment, not as a Dot/WhatsApp tool:

```sh
python3 /cloud_standby_callback_config.py < /protected/parent-callback-input.json
```

From source, use `python scripts/cloud_standby_callback_config.py`. Input has
exactly `version: 1`, `data_root`, `account` (`person-a`, `person-b` or `gateway`),
`url`, `ca_pem` (ASCII PEM) and `callback_token`. Use that account's operator
callback credential and pinned CA. `url` must be the operator's reviewed HTTPS
`/internal/standby-consent` endpoint reachable from the parent; a listener bind
address is not necessarily reachable from another container. Do not substitute
another account's token, the parent control token or observation token. Existing
observation/standby private files must already be provisioned and correctly bound
to the selected account; the command validates them before writing.

Success returns only `result: parent_callback_prepared`, `parent_restarted: false`,
`execution_authorized: false`, `live_scope_authorized: false`. It writes private CA
and callback files exclusively, opens no sockets, records no consent, restarts no
service and grants no WhatsApp access. Invalid input or existing/partial output
returns redacted JSON with exit 2; investigate retained state rather than retrying
with different credentials. Keep the protected input out of logs and Git. The
input limit is 64 KiB. Activation requires the separate reviewed parent lifecycle.
This CLI is a new source capability: previously published images are not assumed
to include it; rebuild/review the candidate before choosing the container command.

The candidate local controller now includes `prepare_reviewed_restart`, which
atomically records reviewed gate release and reserves the next supervised runtime.
It requires a stopped, held, inactive runtime and the exact maintenance cycle;
repeated calls cannot create a second reservation. A transaction failure leaves
both admission and reservation unchanged. Losing the owner after this transition
marks that reservation unknown and closes admission on reopen. This is a trusted
internal primitive, not proof of owner approval: an evidence digest records the
caller's review only. It is not exposed through participant RPC, HA actions or
Dot, and starts no worker. The candidate `MaintenanceChild` can explicitly opt in
with `reviewed_restart=True`; the daemon's corresponding `--reviewed-restart`
requires its inherited parent-control pipe. After drain, stopped-worker and hold
acknowledgements, `prepare_reviewed_restart(cycle, evidence_digest)` sends a bounded
private pipe command and waits for the atomic reservation acknowledgement. It
then resets local phase flags for the next supervision cycle. Wrong phase, invalid
fields, multiple commands in one frame and default non-opted-in startup reject
the command. Before sending, the helper marks the outcome uncertain; only the
exact successful acknowledgement clears it. A partial write or lost acknowledgement
blocks repeat reservation and further drain/stopped/hold commands through that
helper, so stale local flags cannot clear the new runtime. Explicit shutdown
remains available; an unconfirmed reservation is retained as unknown on reopen.
Lost acknowledgement must be reviewed, not blindly retried.

The pipe is a trusted local process boundary, not owner authorization. Generated
account/gateway parents do not opt in or start workers through this path yet.
Authenticated resume authorization, fresh rollout evidence, owning-parent worker
startup and post-resume health/acceptance remain required before a production
release action can use it. No network release endpoint was added.

`cloud_resume_consent` provides the separate local `ResumeApproval` and
`ResumeConsent` records needed for that integration. Proposals bind one exact
account, plan fingerprint, profile/runtime identity, held maintenance cycle and
evidence digest to an explicit window of at most one hour; disabled is the default.
Consent is stored in a separate `resume_consents` table with a server-derived
administrator identity. Changed scope/actor, expired or revoked records, foreign
plans and backward/invalid clocks fail closed. Exact retries and reload preserve
the original record and window. Maintenance consent cannot satisfy resume consent.
This library is bundled but has no HA/MCP/CLI action and no dispatch integration.
Recording consent neither verifies the supplied evidence nor checks current
runtime health: fresh held-state, preservation and complete rollout checks remain
mandatory at execution time. No service is released by constructing or recording
one of these proposals.

`cloud_resume_intent.ResumeIntents` supplies the separate durable delivery ledger.
It commits one account/runtime/cycle-bound intent before a trusted dispatcher may
send. Exact retries return `fresh_claim: false`; reconstruction marks unfinished
claims unknown, and unresolved earlier intents block a new claim for that account.
An altered proposal cannot reuse an existing intent. Claims require distinct active
resume consent and all installation steps verified, with consent checked again
after commit. Revocation at that point retains an unknown intent rather than
making it replayable. Historical `status` never delivers or renews anything.
Only a trusted receipt validator may record `reserved`, `failed` or `unknown`;
`reserved` does not mean workers started or account/cloud health passed.

This bundled ledger does not provide a transport or fresh held-state verification.
The future dispatcher must revalidate current evidence and consent immediately
before delivery, validate exact receipts, and reconcile uncertainty without a
second release request. Creating a ledger or obtaining a fresh claim is not by
itself sufficient authorization to call the parent.

For the owning parent to obtain the exact private cycle binding,
`MaintenanceChild.inspect_held_cycle()` uses a bounded read-only command on the
same inherited pipe. It requires the restart opt-in and acknowledged stopped,
held state with no active/unknown work. It returns the actual cycle ID privately,
without opening admission, reserving a runtime or creating consent. Repeated reads
of the same hold return the same ID; a later drain has its own cycle. A lost or
invalid response blocks further controls through that helper because pipe
ordering is uncertain; shutdown remains available. This ID is not a public
observation or a WhatsApp chat ID and must not be placed in public prompts/logs.
Connecting this private identity to the authenticated resume proposal and fresh
evidence checks is still required before live resume can be enabled.

`cloud_resume_dispatch.ResumeDispatch` composes the consent and intent libraries
with explicitly supplied trusted preflight and authenticated request providers.
It checks exact account/plan/profile/runtime/cycle/evidence binding and fresh held
state/preservation evidence before claiming, repeats the checks after the durable
claim, and makes at most one `resume` request. That request carries those bindings,
approval/request IDs and a nonce. The receipt must match every binding and nonce,
protocol 1, phase `reserved` or `failed`, and false worker-start/cloud-acceptance
flags. Timeout or malformed/foreign receipt retains `unknown`; retries return
existing local state without contacting either provider again. Historical status
does not reconcile a parent or permit retransmission.
Expected receipt fields are frozen before transport I/O; a transport that mutates
its request cannot redefine the accepted account, runtime or nonce. Consent is
checked once more immediately before transport, retaining the committed intent
as unknown if its window has expired rather than sending or retrying.

The preflight provider must actually perform the complete current checks; matching
dictionary fields alone are not proof. This candidate dispatcher creates no
transport, endpoint or authority. Production preflight, parent authentication,
receipt reconciliation, HA lifecycle wiring and worker startup remain unfinished.
It is bundled for integration/testing and is not enabled against live parents.

`cloud_parent_resume.ParentResumeRequests` is the corresponding unregistered
parent-local handler. Trusted startup must bind its exact account/profile/runtime,
separate control/observation credentials, a fresh held-target provider, an
authenticated authorization callback and the owning controller's reservation
method. It verifies the held cycle before and after authorization, then records
process-local uncertainty before reserving once. Exact repeats/status queries
return the existing receipt; changed requests and foreign credentials/identities
are rejected. A failed reservation remains unknown and cannot execute again.
Receipts explicitly state that workers have not started and cloud acceptance is
not established. Closure rejects further calls; parent loss requires reconciliation
against the new runtime, not trust in lost in-memory receipts.

The handler has no listener, registration or startup wiring. Current account and
gateway parents do not load it. Synthetic composed tests cover dispatcher→intent→
handler→reservation callback only, not actual HA authorization or worker restart.
The local helper cannot replace the still-required fresh production evidence,
authenticated owner action, callback transport, and post-resume acceptance.

`cloud_resume_reader.ResumeConsentReader` provides an independent read-only
authorization check in the trusted operator process. It opens the pinned private
journal read-only without acquiring the dispatcher's application lock, allowing
a callback thread to check the already committed claim while delivery is pending.
It requires the exact proposal and request, active separate consent, all verified
installation steps, a live journal owner and unchanged private file identities.
It rejects unknown/terminal intentions, expired/revoked consent and orphaned
claims, writes nothing, and bounds its read. Keep the journal on the operator
side; do not mount it in WhatsApp containers. The result is an immediate check,
not a reusable grant or a substitute for fresh held-state/preservation evidence.
Authenticated callback transport and actual HA/parent lifecycle wiring are still
required; this reader alone does not expose or enable a resume action.

The unregistered `cloud_resume_authorization` callback components now provide a
separate `/internal/resume-consent` HTTPS route when explicitly constructed and
started by trusted lifecycle code. The RPC accepts only the exact resume reader
type and distinct callback/control/observation credentials. The parent client uses
a pinned CA, bounded exchange and fresh nonce plus request digest; malformed,
foreign, stale or expired replies deny authorization. It performs a new read for
every check and caches no permission. Closure denies further authorization.
The resume route cannot consume the shorter standby-consent request shape.
Real loopback TLS tests verify read-only authorization while the dispatcher holds
its application lock. No production listener, private configuration selection,
HA registration or parent startup has been added; lifecycle/provisioning and full
fresh evidence composition remain required before use against live services.

For restart, provision each descriptor in a separate private directory using
`initialize_inspection_configuration`, retaining each returned SHA-256 pin.
Pass the original `inspection_directory`/`inspection_digest` and the target
`inspection_target_directory`/`inspection_target_digest` to trusted startup.
The target pair must be complete and cannot be combined with an in-memory target
descriptor. Both are checked against the same saved plan. A changed target file
or digest is rejected before the operator can be registered.

`initialize_review_bootstrap` accepts the optional target directory/pin pair and
stores a version-2 review bootstrap when present. Version 1 remains supported.
Restart validates both descriptors and reconstructs the mixed-version reader,
but retains the deliberately disabled, expired review approval. It never revives
consent, starts a download or resumes an update. No credentials enter this file.

Combined setup document version 2 now optionally accepts `providers.target_profiles`,
an exact `person-a`, `person-b`, `gateway` map of independently reviewed 64-character
lowercase hexadecimal profile digests. The existing `recovery` field remains
required. Version 1 does not accept this option. The command derives target image
config digests and bundle identities from the selected catalog target while
preserving original endpoints, container names and private provider files. It
validates the full original/target pair before any provisioning write and creates
both pinned descriptors before publishing the disabled bootstrap. Invalid target
profiles or changed endpoint bindings create no setup output; partial failures
retain state and block automatic retry.

For already-provisioned private providers, `provision_cloud_review` document
version 2 adds exactly `inspection_target_configuration` to the version-1 fields.
It checks the pair before writing and creates the same two descriptors/bootstrap.
Neither command calculates trustworthy runtime profiles from a version string
or creates new service credentials.

This is candidate read-only inspection wiring. Handling uncertain-operation reconciliation and composing approved maintenance,
backup and final execution checks remain separate unfinished integration work.


### Private resume delivery candidate

`cloud_resume_transport` provides an explicitly constructed `ResumeServer` at
`/internal/parent-resume`, backed by `ParentResumeRPC` and `ParentResumeRequests`.
`ResumeTransport` requires a private literal-IP HTTPS endpoint and pinned CA.
`ResumeClient` requires an independently verified account, profile and parent
runtime plus its private control token; it does not discover or replace identity.
Requests carry the exact approval, plan, runtime, held cycle, evidence digest,
request ID and nonce. Replies must preserve all scope fields and report
`workers_started=false` and `cloud_acceptance_verified=false`. A reservation
receipt is not proof of worker startup. Status reads never reserve again.

Transport failures or invalid/late replies raise a redacted reconciliation error;
there is no automatic retry. The dispatcher retains the durable uncertain intent.
A loopback test composes both TLS hops: operator dispatch to parent, followed by
parent authorization against the operator's independent committed-consent reader.
The test verifies one reservation across identical dispatch retries, status and
wrong-token rejection. Synthetic reservation providers do not start workers.

These components are bundled for explicit trusted lifecycle construction only.
No HA resume action, production listener configuration, generated-parent
activation or worker startup is enabled. Those integrations must bind actual
held-cycle evidence, own listener shutdown and preserve the existing permissions
before separately approved live deployment and cloud acceptance.


The candidate `MaintenanceChild.resume_requests(...)` factory now binds the
handler to its own controller child and account. Trusted parent code must supply
its verified profile/runtime, separate credentials and fresh authorization
callback. Each new request reads the actual held cycle over the private inherited
pipe both before and after authorization; reservation uses that same controller.
Each pipe exchange is bounded to one second. The factory requires explicit
`reviewed_restart=True`; the default remains disabled. It creates no listener,
starts no workers and does not install the required modules into published images.

Process tests cover Person A, Person B and gateway, including acknowledgement
loss after the daemon commits. Repeated resume/status calls do not write to the
pipe again. A lost acknowledgement remains unknown; controller shutdown retains
an unknown supervised runtime rather than claiming clean worker completion.
The factory's authorization provider in these process tests is synthetic. Full
production callback/provisioning and worker startup remain separate work.


### Reconciling an uncertain resume receipt

`ResumeDispatch.reconcile(approval)` reads only an existing `unknown` intent.
It sends `operation=status` with the original request ID, exact saved approval
scope and a fresh nonce to the runtime-pinned parent transport. No intent is
created, preflight run or restart command sent. Missing intents and already
terminal receipts return local state without network I/O. A valid matching
`reserved` or `failed` receipt updates the ledger; timeouts, malformed/foreign
receipts and `unknown` results preserve uncertainty. The same validation binds
all receipt fields for initial delivery and reconciliation.

Historical receipt reconciliation may run after the original consent expires
or is revoked because it cannot authorize execution. It does not renew consent
or establish worker health. Tests reconstruct the operator journal and recover
an acknowledged reservation whose delivery reply was lost, with no second
reservation or authorization callback. If the parent boot was lost, its
process-local receipt is unavailable: do not change the runtime binding or resend
in order to obtain a result. Durable controller/worker-state reconciliation is
still required for that case. No HA action or production endpoint is enabled by
this method.


### Parent ownership of the resume listener

The candidate managed-runtime functions accept an optional `resume_service`.
They check its liveness in both the running and held loops. Coordinated shutdown
closes that listener before requesting controller drain or stopping any worker,
so shutdown cannot leave resume admission intentionally enabled. If listener
closure fails, cleanup still attempts every owned worker/controller, but does
not acknowledge clean worker completion or release external ownership. Listener
loss exits the wait loop for coordinated failure cleanup.

The default remains `None`; generated parents do not yet construct or pass this
service. This lifecycle support is required before enabling worker restart, but
it does not itself start workers or expose a resume endpoint.


### Explicit reserved worker startup candidate

After a successful private restart acknowledgement, `MaintenanceChild` permits
one local `consume_reserved_start()` within five seconds. Initial startup,
unacknowledged/lost reservations, drain, shutdown, expiration and a second
consumer cannot use it. This is a short parent handoff, not a new remote grant.

`RestartedWorkers` in `managed_runtime` consumes that handoff before invoking
trusted, already-configured publisher/media/backend factories. It retains each
returned worker handle before checking liveness. It neither rereads configuration
nor changes credentials, permissions or tunnels. Factory constructors must clean
up any process they spawn if they raise before returning its handle. No factory
is selected from network input. Startup checks the controller and deadline between
constructors; backend liveness is not WhatsApp readiness or cloud acceptance.

On partial failure it closes admission and attempts cleanup of all known workers,
retaining the handles and `failed=True`. No automatic retry or clean supervision
acknowledgement follows. The owning parent must use ordinary managed cleanup with
`failure_pending=True` and retain external ownership if cleanup is uncertain.
On success it must retain and monitor the new handles and perform final cleanup.
Generated parents do not yet select these factories or invoke this startup path;
production lifecycle integration and independently approved acceptance remain open.


The candidate `wait_managed_backend` now accepts the explicitly owned
`restarted_workers` object together with `resume_service`, observation and the
original standby event. While held it polls the same controller's one-use start
handoff. After successful startup it adopts the returned backend, publisher and
media handles and resumes ordinary liveness monitoring. The old standby event
is no longer acted on in this loop: a later maintenance cycle needs a newly
scoped parent lifecycle, not reuse of the completed request.

Pass that same object to `finish_managed_children`. If startup was attempted,
cleanup selects its retained replacement handles instead of the old stopped
workers; `failed=True` automatically prevents a clean completion acknowledgement.
If shutdown is requested after reservation but before startup, no factory runs.
The parent still drains and closes the reserved supervision through normal
cleanup. A missing/mismatched controller owner is rejected before waiting or
cleanup. Default callers remain unchanged. Generated account/gateway startup
still needs explicit construction/configuration of this lifecycle and the real
resume listener before it can be activated.


### Invocation publisher replacement

The publisher owns its event socket after successful startup; the parent copy is
closed. Do not reuse that closed socket in a restart factory. The candidate
`InvocationChild.replacement()` is an explicit one-use factory after confirmed
clean child stop. It preserves the original serialized configuration and process
identity, verifies the old socket and parent directory identities/modes, then
rebinds the same address and restores its ownership/mode before child handoff.
It does not change invocation names, mappings, recipient permissions or Slack
configuration. Caller mutation of the original configuration cannot change the
saved replacement configuration.

Changed socket/directory identity or unclean exit denies replacement. After the
first filesystem mutation, a failure retains the new socket state for review
and cannot be retried from the same old child. A failed child startup is reaped;
no fallback publisher is launched. The replacement object owns the new process.
This factory supplies no resume permission itself; the managed parent must call
it only through the acknowledged worker-start lifecycle. Generated parents have
not yet selected this factory automatically.


### Generated Person A/B resume hook (explicit candidate only)

Generated account `main` accepts a trusted `resume_factory` keyword; the default
is `None`. This is not an HA option or automatic file-based activation. Enabling
it requires the existing managed controller, verified observation and owned
standby handler. The controller opts into reviewed restart only for this explicit
path. The factory receives that controller and a copy of its standby parent's
account/profile/runtime binding, and must return an unstarted `ResumeServer`.
The parent checks the exact server type and matching binding before starting it,
then retains it through both managed shutdown and the startup cleanup stack.
A factory that raises must clean up resources it created before returning.

The generated parent constructs `RestartedWorkers` with a copy-per-call backend
environment/command, the same media configuration/owner, and the stopped
publisher's explicit replacement factory. It passes the same worker owner into
polling and final cleanup. Configuring or regenerating permissions, credentials,
TLS material or tunnel identities is not part of these replacement factories.
Tests execute the generated A/B wiring with synthetic services and verify that
mutating a previously passed backend environment cannot change replacement
settings. Actual controller/process and TLS behavior have separate component
acceptance tests; this is not evidence of deployed cloud access.

The required parent resume modules are included in newly assembled account
contexts. Published images are unchanged. Gateway startup does not yet have this
hook. Production private provisioning/selection, complete fresh evidence and
administrator consent wiring, new reviewed artifacts and live acceptance still
remain. Do not enable this candidate by editing ordinary HA options.
