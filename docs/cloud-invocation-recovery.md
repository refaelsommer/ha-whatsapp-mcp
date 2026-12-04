# Offline invocation recovery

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
resolving it through the trusted controller recovery procedure. Do not submit it
to this invocation review command or infer a Slack outcome from its presence.
