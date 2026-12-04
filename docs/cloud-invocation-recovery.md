# Offline invocation and runtime recovery

This internal operator command is for the default-off maintenance candidate. It
is not installed on HA, exposed to Dot, or a replacement for deployment approval.
It cannot send messages, stop processes, initialize journals, change recipients,
release maintenance or resolve missing-batch outcomes automatically.

Before using it against operational state, obtain the required maintenance
approval, stop **all** participants for the selected account and verify they have
stopped. Preserve a reviewed recovery copy of both journals together. Run from a
trusted checkout under the UID that owns the private journals. Do not copy live
SQLite files independently, change their ownership/modes to bypass validation, or
restore one journal without reviewing the other. The command's offline flag is a
caller assertion, not verification of stopped processes or permission.

Opening existing journals acquires their exclusive owner locks, performs additive
migrations, and classifies interrupted active/claimed records as unknown. The
controller can therefore enter draining state before inspection. There is no
automatic state initialization, replay or admission release, including on error.

## Inspect the selected account

The candidate's provisioned paths are shown below. Verify them against the actual
account instance. For Person B, use `person-b` and that instance's own filesystem;
never point both accounts at one state directory. These commands have not been
run against the live HA installation.

```sh
wa_recovery() {
  python3 scripts/cloud_invocation_recovery_cli.py \
    --account person-a \
    --gate-directory /data/cloud-maintenance/gate \
    --queue-directory /data/cloud-maintenance/invocations \
    --offline-reviewed "$@"
}
wa_recovery inspect --limit 20
```

Use `inspect --after <next_after>` to continue a page. Reports omit JIDs, message
content and credentials. They include phase, active/unknown counts and correlated
queue observations. `execution_authorized` is always false. A null review mode
requires investigation; a missing batch never proves that nothing was sent.

## Review an exact outcome

Review independent outcome evidence first. For `unknown` mode, determine whether
delivery occurred or dispatch never started. For `recorded` mode, the supplied
outcome must match the retained `delivered` or `not_sent` receipt. A local Slack
acknowledgement does not prove that Dot ran or replied.

Prepare a private JSON input with exactly these fields, using current inspection
values and the SHA-256 digest of the reviewed evidence. The placeholders below
are intentionally not executable inputs. Set `recorded` to true only for the
terminal-receipt path.

```json
{
  "work_id": "<exact maintenance work ID>",
  "batch_id": "<exact local work ID>",
  "outcome": "delivered",
  "maintenance_snapshot": "<64-character observed digest>",
  "queue_snapshot": "<64-character observed digest>",
  "evidence_digest": "<64-character reviewed evidence digest>",
  "recorded": false
}
```

```sh
wa_recovery review < /private/review.json
```

The command retains exact inputs before committing the queue review, then clears
only the matching maintenance uncertainty. It returns a `request_id`. It leaves
admission closed. `not_sent` can leave pending work but does not dispatch it.

## Resume after interruption

```sh
wa_recovery saved <exact-batch-id> --limit 20
wa_recovery resume <exact-request-id>
```

Inspection includes up to five saved proposals per matching ticket; `saved`
supports `--after <next_cursor>` for more. A proposal is not an applied review.
Select the independently reviewed original request; do not blindly resume every
proposal. Resume repeats all current binding and snapshot checks. If new arrivals
make a proposal stale, obtain a fresh review instead of editing stored requests.
Historical reviews may lack saved inputs; the command does not invent them.

Exit status 0 means the requested local operation completed, not that the system
is ready for deployment or live operation. Status 2 means preserve the journals
and investigate; errors do not echo private request values. Do not reset/delete
state, repeatedly resend an unknown outcome, or release maintenance merely
because reconciliation succeeded. Operator UI, full maintenance coverage and
physical Pi recovery acceptance remain unfinished.


A `supervisor` ticket with a `runtime_` ID records an interrupted managed process
lifetime. It is intentionally not mapped to an invocation queue batch. Establish
actual worker/container shutdown and review account-operation uncertainty before
resolving it through the separate runtime review procedure below. Do not submit it
to the invocation `review` action or infer a Slack outcome from its presence.


## Review an interrupted runtime separately

After independently verifying that all dependent workers and the relevant account
container are stopped, use maintenance-only inspection. Omit `--queue-directory`;
the command rejects mixed scope and never opens an invocation journal in these
actions. Account selection, existing journal ownership, offline assertion and
restart classification rules above still apply.

```sh
wa_runtime_recovery() {
  python3 scripts/cloud_invocation_recovery_cli.py \
    --account person-a \
    --gate-directory /data/cloud-maintenance/gate \
    --offline-reviewed "$@"
}
wa_runtime_recovery inspect-ledger --limit 20
```

Select the exact unknown `supervisor` record whose ID has the generated
`runtime_` format. Retain the independently reviewed evidence and a private JSON
request with exactly these fields:

```json
{
  "work_id": "<exact runtime record ID>",
  "expected_snapshot": "<64-character snapshot from maintenance inspection>",
  "evidence_digest": "<64-character digest of reviewed worker-exit evidence>"
}
```

```sh
wa_runtime_recovery review-runtime < /private/runtime-review.json
```

The gate must have closed admission and no active work. The operation records only
`reviewed_workers_stopped`, bound to the selected account/record/snapshot/evidence.
An identical retry is accepted; conflicting evidence or another account's snapshot
is rejected. Other unknown work remains unknown and admission remains closed.
A digest is an audit reference, not proof that a worker stopped. The command does
not inspect or stop processes itself and cannot authorize a restart or new live
scope. Old supervisor records without the generated runtime identity need manual
investigation; this action does not guess their purpose.

## Inspect retained runtime history

After verifying that the account runtime is stopped, an operator can inspect the
retained supervision records without opening its invocation queue:

```sh
python3 scripts/cloud_invocation_recovery_cli.py \
  --account person-a --gate-directory /private/person-a/gate \
  --offline-reviewed inspect-supervision --limit 20
```

Use the corresponding account/path for Person B. Do not supply `--queue-directory`.
Use `--after` with `next_after` to page by work ID. This ordering is lexical,
**not chronological**: neither the last row nor a matching `runtime_` format proves
which container run it represents. Opening the existing gate retains its standard
restart classification (active work becomes unknown); this is not a read-only
SQLite connection and still requires exclusive offline ownership.

Each item distinguishes `active`, `unknown`, `recorded_completion` (done without
review evidence), or `reviewed_completion` (done with a retained review digest).
The latter must not be reported as an observed clean runtime shutdown. Digests
record caller review, not independent evidence that the review's claims are true.
Older IDs remain visible with `managed_identity=false`; no identity is invented.

Account totals include unrelated unresolved work. This action never reconciles,
releases, restarts or sends anything. `container_binding_verified`,
`live_barrier_verified` and `execution_authorized` remain false. Correlating exact
pre-stop Supervisor/container identity with these records is still required;
normal HA container removal does not supply that correlation automatically.

New managed reservations also include `run_sequence`, an account-ledger-local
creation sequence committed atomically with the runtime ticket. It survives
normal controller restarts and differs from lexical work-ID order. A sequence
means a reservation was recorded; startup may still have failed before workers
started. It is not a wall-clock timestamp, HA container ID, stop receipt or grant.

Existing records and records created without the managed reservation path have
`run_sequence=null`. The additive `supervision_runs` table is created only after
account validation; migration does not assign invented sequences to old work.
Do not infer ordering across missing records, a recreated/restored ledger, or
separate accounts. Preserve this table with the rest of the gate database during
backup/recovery. Older code does not write sequence rows, so any downgrade-period
reservations must be treated as unsequenced rather than inferred from surrounding
numbers. Pagination still orders by work ID, not by sequence.
