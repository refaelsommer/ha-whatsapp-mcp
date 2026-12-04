# Supervisor integration contract

Reviewed December 4, 2026 against official documentation and Supervisor source.
This is protocol implementation evidence, not a check of the installed HA
version. No HA permissions or connections were changed.

## Verified API behavior

- Install/update uses `/store/addons/<slug>/install` or `/update` with
  `background: true`. Supervisor chooses the store's latest version; a version
  suffix does not pin it. An app cannot update itself. The existing pre-submit
  store check remains necessary. [Store API](https://contributors.home-assistant.io/apps/supervisor-api/store/)
- The reviewed implementation can return no job ID when the operation finishes
  before its background response. An empty successful response therefore must
  not be treated as permission to repeat the mutation. Our current flow records
  an unknown outcome and requires explicit target-state reconciliation under a
  current maintenance approval; it does not invent a receipt or resubmit.
  [Store implementation](https://github.com/home-assistant/supervisor/blob/main/supervisor/api/store.py)
- `/jobs/<job_id>` returns a tree. `done` can be true, false or null; child jobs
  and errors matter. Progress 100 alone does not prove success. Our parser waits
  for every included job to finish, then reports failure if any has errors.
  [Job model](https://contributors.home-assistant.io/apps/supervisor-api/models/#job)
  · [Job endpoint](https://contributors.home-assistant.io/apps/supervisor-api/supervisor/#jobs)
- The manager assigns the app slug as its job reference when installation or
  update starts. The parser requires that reference for a completed result;
  null is accepted only while the root has not started. Job naming has legacy
  compatibility translations, so the adapter binds the persisted UUID and slug
  rather than relying on the display/job name.
  [Manager](https://github.com/home-assistant/supervisor/blob/main/supervisor/apps/manager.py)
  · [Compatibility code](https://github.com/home-assistant/supervisor/blob/main/supervisor/jobs/__init__.py)

## Implemented protocol layer

`supervisor_job_protocol.py` bounds responses to 1 MiB, rejects duplicate JSON
keys and invalid encodings/constants, limits trees to 256 unique nodes and depth
16, and emits only the bound job ID and normalized state. Error messages and
other backend response fields never appear in its output.

`supervisor_rollout_adapter.py` implements the coordinator's submit/poll contract
using an explicitly injected request function. It submits only an already-claimed
install/update for a bound slug and polls only the exact persisted waiting job.
Update requests explicitly disable a new implicit backup because the coordinator
requires a separately verified recovery point. The adapter has no restore,
uninstall, job-delete, options-change or arbitrary-route method.

Observation and preflight providers are injected separately. There is no default transport selection, token discovery, CLI or MCP registration.
An optional `SupervisorTransport` now provides explicitly credentialed HTTP on
HA's fixed internal Supervisor address, `172.30.32.2:80`. This matches the documented
[app network/API](https://contributors.home-assistant.io/apps/guides/communication/).
It must receive the installer's own app token; never borrow Home Assistant Core's
credentials or send these requests through an external/public endpoint. No app
permissions or token loaders have been added.

The transport allows only exact install/update and job-status routes/bodies.
It ignores environment proxies, uses no DNS or redirects, bounds responses to
1 MiB, rejects compressed/ambiguous responses and enforces a maximum 30-second
whole-request deadline by shutting down the connected socket. It never retries,
including when a POST loses its confirmation. Six loopback HTTP fixture tests
cover authentication, path/body rejection, chunked responses, truncated/oversized
bodies, redirects, redacted failures and delayed headers/dripping bodies. This is
not a live Supervisor compatibility or permissions test. Only the approved coordinator may
invoke submission; the protocol adapter is not an independent authorization layer.

Six parser tests and three adapter/coordinator integration fixtures cover raw
Supervisor response shapes, child failures, unfinished children, cross-job/app
denials, malformed trees, missing receipts and ordered Person A/B/gateway updates.
The fixture can change the simulated installed app while returning no receipt;
the next coordinator call still refuses to submit again.

## Evidence still missing for a live adapter

The reviewed app-info interface provides version, state, repository and options,
but does not provide the immutable revision/platform-manifest evidence required
by this project. Options may contain secrets and may be empty under insufficient
permissions. Never fill missing evidence with catalog values or treat an empty
options response as verified preservation.
[App API](https://contributors.home-assistant.io/apps/supervisor-api/apps/)
· [App implementation](https://github.com/home-assistant/supervisor/blob/main/supervisor/api/apps.py)

Backup information identifies included apps, versions and locations. That is
useful inventory, not a restore/integrity test or proof that a decryption secret
is available. A real recovery verifier and maintenance barrier for active media
jobs remain necessary. [Backup API](https://contributors.home-assistant.io/apps/supervisor-api/backups/)

Canonical keyed configuration/tunnel preservation hashing is now implemented
in `cloud_configuration_digest.py`. Explicit private key initialization/loading
is implemented in `cloud_preservation_key.py`, with six fixture tests and no
automatic regeneration. Installer provisioning, protected recovery and
authenticated snapshot collection remain unwired; no live settings or keys
were inspected or persisted.

Remaining: authorized immutable-image inspection, complete live preservation
snapshots, backup verification, job quiescence, wiring the explicitly credentialed
transport behind the coordinator, owner-consent UI and approved HA restart/failure acceptance. None is
silently replaced with a successful version check or a fixture boolean.
