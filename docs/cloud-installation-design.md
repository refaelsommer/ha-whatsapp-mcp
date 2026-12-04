# Unified HA installation and upgrade design

Status: supported-API research, offline rollout planning and durable operation
journaling implemented. The installer UI and live adapter remain unfinished. This does not authorize an
installation, restart, backup restore, permission change or cloud access.

## Supported platform boundaries

Checked against official documentation on December 4, 2026:

- Supervisor's app install/update endpoints operate on the store's latest
  version. Adding a version suffix does not pin the operation. They support
  background jobs, and an app cannot update itself. A three-app rollout must
  inspect each offered version and track each operation independently; it cannot
  be described as one atomic transaction. See the [store API](https://contributors.home-assistant.io/apps/supervisor-api/store/).
- Managing other apps through Supervisor requires broader access than the
  gateway currently needs. The documented `manager` role includes store/app
  operations and many other system operations. Keep the running gateway's
  privileges unchanged. Use the existing authorized HA administration interface
  for installation until a separately reviewed installer is implemented. See
  [Supervisor permissions](https://contributors.home-assistant.io/apps/supervisor-api/).
- HA ingress can provide one authenticated setup panel without a public host
  port. The server must accept the Supervisor ingress source only and use
  relative paths. Ingress authentication does not itself grant permission to
  manage other apps. See the [ingress guide](https://contributors.home-assistant.io/apps/guides/ingress/).

These are platform facts, not proof that the current HA instance has a particular
API version or that any proposed update has been exercised on it.

## Product flow

One setup entry point should present Person A, Person B and Gateway together.
Account pairing, private tunnel provisioning and initial recipient approvals
remain explicit owner steps. The setup panel must distinguish missing, installed,
configured, independently tested and active; a running process is not readiness.
Never copy account options or credentials to make status indicators green.

The existing offline combined report is available now. Before any approved
maintenance, prepare a rollout using `scripts/cloud_rollout_plan.py`, with the
reviewed target bundle and observations for all three roles. The input contains
no credentials or private options:

```json
{
  "target_bundle": "accounts-0.1.32_gateway-0.0.10",
  "components": {
    "person-a": {"installed_version": "0.1.30", "store_version": "0.1.32", "available": true},
    "person-b": {"installed_version": "0.1.30", "store_version": "0.1.32", "available": true},
    "gateway": {"installed_version": "0.0.8", "store_version": "0.0.10", "available": true}
  }
}
```

This is an example, not an observation of the live store. Root HA metadata still
advertises the older installed releases. Use `null` for an uninstalled component;
obtain `store_version` and availability from the actual store. Run:

```sh
python3 scripts/cloud_rollout_plan.py < /private/path/rollout-snapshot.json
```

The command returns proposed install/update/verify-existing steps in account A,
account B, gateway order, with exact reviewed source/platform expectations. It
runs no network calls or mutations. Exit 0 means a plan was prepared from the
supplied observations; it never means execution is authorized. Exit 2 suppresses
all steps when an update offer mismatches, an app is unavailable, an installed
version is unreviewed or a downgrade is requested. Already-targeted components
require verification and are not reinstalled merely to repeat the workflow.

## Durable coordination core

`scripts/cloud_rollout_journal.py` supplies the internal `RolloutJournal` library.
It has no CLI, HA connection, credentials or ability to install an app. The
future trusted executor must authorize the exact maintenance operation and
obtain current observations before using it. Its returned
`execution_authorized` field is always false: recording an intent is not approval.

The journal binds one reviewed rollout, platform and three distinct app slugs.
Each role also binds a SHA-256 digest of the preserved configuration, including
account-specific options and tunnel identity. A future adapter must define and
implement that canonical digest consistently; the library does not read or hash
live secrets. It stores only supplied digests, not options or credentials.
Never include the mutable message database in this configuration digest.

The adapter must supply observations with exactly `slug`,
`configuration_digest`, `artifact`, `healthy`, `store_version` and `available`.
`artifact` is the observed `version`, `revision` and platform `manifest_digest`,
or null for a fresh installation. These must come from authenticated inspection,
not a version tag, model inference or untrusted MCP caller. Equality with supplied
observations is not independent attestation of the live system.

The intended integration sequence is:

1. Inspect fresh state and call `claim(role, observation)` before the approved
   Supervisor mutation. A full SQLite commit records the claim first.
2. Submit the operation once, then persist its exact job ID using `record_job`.
   A timeout without a receipt calls `record_unknown`; a crash while claimed
   also becomes unknown on reopening. Neither path permits another submission.
3. Poll that same known ID and use `record_result` with `running`, `succeeded`
   or `failed`. A failed operation stops progression. Conflicting receipts or
   terminal results are rejected.
4. On successful completion, inspect the installed artifact, configuration
   preservation and health, then call `verify`. Only then may the next role
   advance. Already-targeted apps take only this verification path.

The journal has an exclusive process lock and a private database. Reopening it
with a different plan, platform or binding fails. Unknown operations with no
receipt require an independently reviewed reconciliation procedure; no unsafe
"reset and retry" method is supplied. A target image observed after a lost
receipt is insufficient to prove the old operation is no longer running.
No automatic restore, uninstall, tunnel recreation or WhatsApp retry exists.

Eight local tests cover ordered completion, receipt loss/restart, known-job
recovery, observation mismatch, failure, no-op verification, immutable binding,
exclusive ownership, abrupt process exit without closing the journal and fresh installation. They use supplied fixture
observations only. A live Supervisor adapter, permission/maintenance enforcement,
recovery-point verification, supported job-state translation and HA acceptance
remain to implement and verify.

## Executor requirements still to implement and accept

1. Bind all three observed app slugs to the intended repository/account roles.
   Confirm the actual installed image provenance, not only version strings.
2. Obtain exact owner approval and a maintenance window, inspect active jobs and
   preserve account-specific options/data, tunnels and a usable recovery point.
3. Immediately before each approved install/update, refresh its store offer.
   Abort a mismatch. A plan cannot pin Supervisor's choice through a version URL.
4. Record the returned operation/job ID durably. On a timeout, inspect that same
   operation and installed state; do not issue another update blindly.
5. Verify the installed image and account health before advancing to the next
   component. Preserve unknown send outcomes across all restarts.
6. Stop on partial failure. Never auto-uninstall, delete data, restore backups,
   recreate tunnels or invent an old-version endpoint for rollback. A downgrade
   needs its own supported recovery procedure and explicit approval.
7. Keep new live scopes disabled until the approved acceptance stage. Refresh
   plugin metadata, then obtain independent Dot evidence for both accounts.

A guided user experience can coordinate these stages; the current offline
planner/journal is not the executor, an atomic installation or proof of a safe rollback.
The remaining UI, operation tracking, approved HA failure/retry tests and physical
Mac-off acceptance stay in the main plan.
