# Large-file transfer timing gate

Both account implementations allow 256 KiB raw upload chunks. Published
candidates through 0.1.32 / 0.0.10 cap jobs at one hour; candidate 0.1.33 / 0.0.11 permits
an explicitly configured `job_seconds` up to 86400 (24 hours); v1 remains capped
at one hour. The trusted admission policy can expire earlier;
retries retain the original acceptance time and never renew the deadline.
The 2,000,000,000-byte size ceiling is not evidence that Dot can transfer that
size within this window.

A 2 GB upload requires 7,630 sequential chunk calls. With no other work, the
average must be below 0.472 seconds per call. Reserving five minutes for begin,
commit, provider upload, polling and retries reduces it to about 0.4325 seconds.
Five minutes is an illustrative assumption, not a measured provider budget.
Historic test timestamps include client reasoning and scheduling; they are not
network throughput measurements.

Run the offline calculator with measured or explicitly hypothetical input:

```sh
python3 scripts/media_transfer_budget.py --size 2000000000 --seconds-per-chunk 1
```

Use `--remaining-seconds` for the lesser of the remaining job and authorization
windows. `--overhead-seconds` reserves time for non-chunk operations. Output
reports per-request Base64 padding, calls and timing, never live readiness or
authorization. It makes no network requests or configuration changes. JSON and
transport framing overhead are not included in Base64 character counts.

For a hypothetical approved 24-hour v2 job with one hour reserved for other work:

```sh
python3 scripts/media_transfer_budget.py --size 2000000000 --seconds-per-chunk 10 --remaining-seconds 86400 --overhead-seconds 3600
```

This estimate fits the assumed window; it does not measure Dot performance.
The calculator still defaults to 3600 seconds. Neither example creates a grant.

## Required work before claiming large-file support

- Measure approved cloud sequential-call throughput separately for Person A and
  Person B, including encoding, responses, retries and scheduling overhead.
- Validate the implemented longer v2 ceiling against those results. Coordinated
  Python/Go admission, grant, ledger, payload and archive configuration support
  is in source, with retry/restart and expiry tests. No existing policy is
  extended, and active-job/storage quota accounting remains enforced. The new
  build is reviewed and registry-verified; explicit rollout/scope approval and
  live acceptance are still required.
- Evaluate a separately authenticated bulk path if sequential MCP calls cannot
  meet the target. Do not assume private Library links are Pi-downloadable or
  that a new public upload service is approved.
- Run progressively larger approved cloud transfers and independent hashes,
  including the requested maximum, failure/recovery and physical Pi cleanup.
  A local 2 GB reservation benchmark does not satisfy this requirement.

Incoming transfers have a separate current 800 MiB ceiling. Changing upload
timing alone does not change that limit or prove two-way 2 GB support.
