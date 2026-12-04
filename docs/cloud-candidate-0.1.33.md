# Candidate bundle: accounts 0.1.33 and gateway 0.0.11

Status: publication queued; not yet registry-verified, installed or approved for
live access. HA version fields remain accounts 0.1.30 / gateway 0.0.8.
The previous fully verified candidate remains 0.1.32 / 0.0.10.

## Exact runtime source and evidence

Runtime source: `df97487f6b3beddd8416926a8246e0a794a107b8`.
Build profile: reactions included, runtime activation default-off.
Native [run 47382569621](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47382569621)
passed both architecture jobs, including 245 Python tests per architecture,
Go/TLS acceptance and image builds, and both PostgreSQL jobs.

Publication [run 47383492521](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47383492521)
uses that exact source. Its workflow revision is a later operator-only commit;
the explicit `source_revision` selects the runtime source above. No success or
digest verification is claimed yet. Add the bundle to the reviewed artifact
catalog only after independently verifying every platform and index digest.

## Changes since 0.1.32 / 0.0.10

- Trusted v2 admission can explicitly configure `job_seconds` from 1 to 86400.
  A job still expires at the earlier of policy expiry or its first acceptance
  plus that duration. Retries never renew it. Existing configurations retain
  their existing configured values; no policy is automatically lengthened.
- Python and Go enforce the same bounds. Exact-file v1 grants remain limited
  to one hour. Longer staging does not change the one-hour provider-send bound.
- The separate archive verification configuration accepts the extended original
  grant while keeping its own read window capped at one hour.
- Job expiration, cancellation, success and process-exit cleanup remain intact.
  Restart loses staged payloads and preserves interrupted/uncertain outcomes;
  it does not recreate bytes or dispatch a second send.

The changes do not prove 2 GB cloud delivery. See the
[timing budget and remaining acceptance](media-transfer-budget.md). Download
size limits are unchanged. The newer operator rollout journal is not part of
these runtime images and has no connected HA execution adapter.

## Rollout and rollback boundary

No deployment is authorized by this publication. Preserve the existing tunnel
identities, account data, options and recipient permissions. New live scopes,
restarts and installation require a separately approved maintenance stage.

Before reverting to code with the one-hour v2 ceiling, drain/cancel active
staging jobs, retain uncertain-send evidence and restore an explicitly reviewed
compatible policy. Old parsers reject an extended policy; do not silently shorten
it or erase the ledger to force startup. The earlier candidate's schema and
reaction rollback boundaries also apply. Supervisor does not support pinning
an arbitrary old image by adding a version to an install/update URL.

Pending: publication success, six platform artifact checks, three index digest
checks, artifact catalog update, approved HA acceptance and independent Dot
large-file tests. None can be inferred from native success alone.
