# Independent Dot synthetic acceptance — 2026-12-04

Status: **PASS for Person A and Person B**, from the owner's pasted Dot report.
This is independently executed cloud evidence reported by Dot, not a Codex live
re-run or a packet capture. The deployment tested was pilot 0.0.4.

Dot used only the two private cloud plugins and its OpenAI-managed cloud computer
for fixture generation, base64 conversion and independent hashing. It reported
no Mac, existing WhatsApp connection, personal files, WhatsApp reads/writes,
permission changes, write approval prompts or permission denials.

## Discovery and health

Both runtime prefixes were exposed:

- `mcp__codex_apps__person_a_connectivity_pilot_`
- `mcp__codex_apps__person_b_connectivity_pilot_`

Each exposed `connection_health`, `synthetic_begin`, `synthetic_upload_chunk`,
`synthetic_commit`, `synthetic_status`, `synthetic_download_chunk` and
`synthetic_release`: 14 callable tools total.

Health returned account Person A/B respectively, status `ok`, mode
`pilot_read_only`, `whatsapp_access=false` and exact nonces
`synthetic-cloud-a-20261204` / `synthetic-cloud-b-20261204`.
The health mode describes that action; synthetic writes are available.

## Fixtures and evidence

| Fixture | Size | Independent full SHA-256 |
| --- | ---: | --- |
| UTF-8 `Cloud MCP synthetic round trip` followed by LF | 31 bytes | `09dd24b64f030b21c739f1832ad30fedf9b4dfa5c8ffd79f3cefea119580afa8` |
| `bytes(range(256))` repeated 48 times | 12,288 bytes | `8dec5fb0de8a0b457c0cf7be559e4ef488e9cf39d5ddb0ff7464b23372ab21fa` |

Small fixture base64: `Q2xvdWQgTUNQIHN5bnRoZXRpYyByb3VuZCB0cmlwCg==`.
Each 4,096-byte chunk of the larger fixture has SHA-256
`c8f5d0341d54d951a71b136e6e2afcb14d11ed8489a7ae126a8fee0df6ecf193`.

Both accounts passed both fixtures:

- Repeated begin returned the same job ID; repeated identical chunks did not append bytes.
- Commit returned queued, then polling returned ready.
- Downloaded bytes, independent lengths, chunk hashes and full hashes matched.
- Multi-chunk received counters: `[4096,4096,8192,8192,12288,12288]`.
- Download next offsets: `[4096,8192,12288]`; EOF: `[false,false,true]`.
- Cross-account status was rejected: `isError=true`, reported runtime
  `error_code=INVALID_ARGUMENT`, `Synthetic job not found or expired`.
- Double release succeeded. Post-release download was rejected with
  `isError=true`, reported runtime `error_code=INVALID_ARGUMENT`, `Job is not ready`.

The runtime error code is recorded as reported by Dot. The pilot itself returns
MCP `isError` with text; a client may normalize the error code.

## Expiration

Both expiry jobs began with received 0, size 31 and expires_in_seconds 299.
At approximately **2026-12-04 08:57 UTC**, both later status calls returned
`Synthetic job not found or expired` with `isError=true`.
This proves expiration is enforced at later access for empty uploads. It does
not independently prove that an idle reaper erased uploaded bytes without any
request, nor that a job survives a process restart.

## Scope of the pass and next gates

Proven: cloud discovery, synthetic write availability, small-file two-way
transport, async queued/ready observation, safe identical retries, account
isolation, release behavior and later expiry rejection for both accounts.

Not proven: production WhatsApp access, real sends, large-file throughput or
2 GB transfers, durable jobs, crash reconciliation, physical Mac-off repetition,
pilot-restart recovery, Slack-wake routing, or HA storage inspection.

The full scope remains in [the implementation plan](ha-cloud-implementation-plan.md).
The [next-stage authorization and recovery design](cloud-production-stages.md)
must be implemented/tested and explicitly approved before live access.
