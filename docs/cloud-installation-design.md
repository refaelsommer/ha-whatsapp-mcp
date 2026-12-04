# Unified HA installation and upgrade design

Status: supported-API research and offline rollout planning implemented. The
installer UI and live execution remain unfinished. This does not authorize an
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
planner is not the executor, an atomic installation or proof of a safe rollback.
The remaining UI, operation tracking, approved HA failure/retry tests and physical
Mac-off acceptance stay in the main plan.
