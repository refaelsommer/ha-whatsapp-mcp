# Reviewing uncertain media outcomes

Candidate-only operator workflow. It is not a Dot tool and does not grant live
WhatsApp access. Existing installations may not contain the review command.

## Preserve the original intent

Keep the account, request key and job ID from `media_begin`. After a timeout,
query the same job; do not replace the key, change the caption or switch accounts.
`verified` means queued, `dispatching` means a send may be in progress,
`succeeded` has a provider-validated receipt, and `unknown_outcome` means the
receipt is unavailable. Neither cancellation nor a missing archive entry proves
that an already-dispatched send failed.

V2 blocks a new key for the same recipient/file binding while an older delivery
is unknown. Changed filename, caption or policy does not clear that block. A
legacy unknown record without a target binding blocks new v2 admission for that
account conservatively. These records are retained across expiry, compaction and
restart. Never delete the ledger, companion tables or individual rows to retry.

## Read-only offline inspection

For an approved maintenance window, first stop/drain the account coordinator using
its normal lifecycle. This task does not authorize a live restart or outage.
Inspect only that account's private ledger directory:

```sh
python3 /media_review.py --directory /data/cloud-media/ledger --account person-a --limit 20
```

Use `person-b` for Person B's own container. For a local development fixture, run
`python3 candidates/media_review.py` with the fixture directory. Do not run this
against an unrelated account or publish its output in Git.

The command requires owner-only directory/file permissions and a released
coordinator ownership lock. It opens SQLite read-only, creates no missing files,
does not perform restart reconciliation, and reports only the selected account.
Output includes stored state counts and at most 100 unresolved job/request IDs,
sizes, expiries and whether delivery binding exists. `truncated=true` means the
review is incomplete. `recovery_required=true` identifies stored dispatch claims;
it does not rewrite them. Errors use fixed text instead of dumping database data.

The report explicitly states `automatic_resend_allowed=false` and
`permissions_changed=false`. It provides no recipient, payload, credentials or
proof of delivery. It cannot mark a job successful or unlock replacement sends.

## Evidence and next action

Within a separately authorized read scope, compare the original account and
recipient, exact provider receipt if available, send interval, sender ownership
and file metadata/hash against the WhatsApp archive. Matching content alone may
describe another identical file send. An absent entry, delayed synchronization,
or an expired/disappearing message cannot establish non-delivery.

Keep inconclusive cases unknown. Do not infer that a restart, lost HTTP response
or storage cleanup means it is safe to send again. An operator-reviewed mutation
that records verified outcome evidence is still pending implementation; this
inspection command intentionally cannot substitute for it. Any proposed
replacement needs an explicit owner decision and appropriate current permissions,
without silently erasing the original uncertainty or its deduplication history.

Ordinary upstream write tools do not inherit the media job ledger. For a timed-out
poll, text, reaction or other upstream mutation, inspect authorized evidence first
and avoid automatic retries. This distinction must remain in Dot's instructions.

## Exact-attempt identity work in progress

The pinned WhatsApp library accepts a caller-chosen message ID through
`SendRequestExtra.ID`. The current upstream media path does not supply it. A new,
unwired Python/Go helper calculates the same `3EB0`-prefixed ID from an immutable
grant fingerprint. Local parity and invalid-input tests pass. This helper is not
in the published 0.1.31 candidate and changes no dispatch or recovery behavior.

The candidate ledger now provides an opt-in atomic claim/ID reservation and a
trusted account-bound lookup. Its separate companion table preserves the existing
transfer table layout. Existing controllers do not enable the option, so neither
new nor historical jobs acquire this binding through the current send path.
Concurrent claims, collision rejection, transaction rollback, restart and
compaction preservation, and refusal to backfill historical claims are tested
locally. The lookup is not exposed through MCP or RPC.

Before using this for reconciliation, implementation must:

1. Persist an account-bound ID before dispatch, atomically with the claim; reject
   collisions and preserve the binding through restart and compaction. The
   ledger primitive is implemented; controller/provider integration is pending.
2. Make the media provider pass that exact ID to WhatsApp and verify the returned
   receipt. A calculated or stored ID alone is never evidence of a send.
3. Keep historical jobs without this binding distinguishable. Never assign a
   calculated ID retroactively to an attempt sent by older code.
4. Use a separately approved read scope to verify the exact account, recipient,
   message ID, sender ownership and attachment metadata. Expired send permission
   does not authorize an archive read.
5. Record verified evidence without erasing the original uncertain outcome. An
   absent archive entry must leave the case unresolved, with no automatic resend.

The existing replacement-intent guard remains necessary until these steps are
implemented and tested. Ordinary upstream writes remain outside this mechanism.
