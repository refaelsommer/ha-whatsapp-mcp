# Large-file transfer timing gate

Both account implementations currently allow 256 KiB raw upload chunks and a
maximum one-hour upload job. The trusted admission policy can expire earlier;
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

## Required work before claiming large-file support

- Measure approved cloud sequential-call throughput separately for Person A and
  Person B, including encoding, responses, retries and scheduling overhead.
- Choose and implement a transport/time-budget design based on those results.
  An explicitly configured longer v2 job ceiling is an option, not implemented
  or authorized by this note. It would require coordinated Python/Go admission,
  grant, ledger, payload and recovery changes, restart tests, quota accounting
  and fixed deadlines. Preserve the existing v1 pilot bounds and owner policy
  expiry; do not extend an existing job on retry.
- Evaluate a separately authenticated bulk path if sequential MCP calls cannot
  meet the target. Do not assume private Library links are Pi-downloadable or
  that a new public upload service is approved.
- Run progressively larger approved cloud transfers and independent hashes,
  including the requested maximum, failure/recovery and physical Pi cleanup.
  A local 2 GB reservation benchmark does not satisfy this requirement.

Incoming transfers have a separate current 800 MiB ceiling. Changing upload
timing alone does not change that limit or prove two-way 2 GB support.
