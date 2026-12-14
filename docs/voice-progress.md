# Recording progress on Dot

## Short voice notes

In the unreleased [early preparation path](voice-whole-note.md#early-preparation), the same confirmed notice can be edited at the start of the worker transfer, on complete download and when the recording is ready. These stages carry no recognition percentage. Only a verified recognition report can advance coverage. A cancelled or expired preparation cannot generate a successful report.

The [whole recording candidate](voice-whole-note.md) keeps the preflight notice while the short recording is prepared. Only the final recognized receipt can move it to 100%. It emits no premature start at zero. Older HA 0.0.249 may still show 0% as soon as preparation finishes. That display does not attest to a running private recognizer.

**Server baseline · 0.0.249.** Dot processes one part at a time until the private controller opts in. The [0.0.249 candidate](#parallel-recognition-candidate) keeps that default. [The legacy 0.0.245 flow](message-fidelity.md#transcribe-a-voice-note) measures only transfer. Grok continues to receive paged text from HA Whisper.

## Private session speedup

Use the [timing and verification plan](voice-performance.md) for long runs. The HA `voice_result` trace separates `page`, `part_ready`, `authorized` and `reported` using fixed categories without audio, transcript or digests. Measure gaps from the previous response to the next request start. A gap includes time outside HA and requires separate private worker timings.

From 0.0.248 install the worker and shared pipeline together. Use one private network-disabled Session across ordered parts of one invocation, never across events. Close it on every exit including cancellation or an uncertain receipt. The child checks the pinned model on load and discards audio and text after each exchange. The model stays warm within its lease. Keep the same model, beam and language settings.

Only after the actual hosted connector and bridge verify both pages of `check_audio_playback(byte_limit=196608)` at offsets 0 and 196608, complete digest, decode and speech, use that limit on staged reads. This selects a separate synthetic fixture of 213220 bytes. The 98304 default and original synthetic sample remain available. Choose before private reads. Never retry an uncertain transfer with another size. Verify every offset and digest, even on one page.

Submit only already released, ordered in-memory pages as a list or tuple. Lazy iterators still need authorization before iteration. Require exact online verification before decode, each retry and release. The last callback can serve as the pre-report check only when immediately followed by that report in the same execution with unchanged authorization, part and digest. Verify afresh after any intervening delay or yield. HA independently checks the report. Keep the pending handle across yields and service callbacks immediately. Record stage elapsed times without identifiers or media. Grok retains its HA transcription provider.

## Parallel recognition candidate

**0.0.249 requires hosted verification before parallel use.** Keep the serial procedure below on 0.0.248 and omit `window`. The candidate still prepares the entire recording before releasing part 0. Its [preparation edits](voice-performance.md#preparation-and-timing-candidate) preserve the first and last measured download and splitting updates. Intermediate edits wait at least three seconds after the preceding edit finishes in that stage. Access checks still run on skipped updates.

After the first authorized preflight, overlap independent synthetic fixture reads with private host attachment and bundle verification when the host supports it. Keep fresh checks on every invocation. Collect the ready head before filling more slots. Service callbacks independently throughout page reads and polling. An outstanding part retains its own deadline even when later calls renew the lease.

The updated private helper tracks FFmpeg children per invocation. Close the session on cancellation, expiry or loss of authority so active decoders are killed and reaped. In a multipart parallel session a confirmed no-speech result is a timestamped recognition gap. Continue only after an exact gap receipt. Exclude the gap from the recognized percentage and identify the missing interval in the final reply. Never claim a transcript if no part produced speech. A single silent part with no other parts remains terminal.

For the optional parallel path, use the same [preflight](#early-status-on-dot), source, lease and [controller checks](#controller-contract) with these changes.

1. Install [the parallel helper](../clients/dot_voice_parallel.py), [worker](../clients/dot_voice_worker.py) and [shared pipeline](../whatsapp_mcp/voice_pipeline.py) together in the private Dot runtime. Verify the pinned bundle, adapter and offline speech test. Use a single `ParallelSession(..., width=N)` for one invocation. Choose a tested width from 2 through 8. This bounds outstanding parts, independent of page size. One child loads a shared model with one CPU thread per worker.
2. Confirm the actual account’s `get_invocation_audio` schema exposes `window`. Pass `window=N` **only** on `progress_action="read"`, unchanged from the first read through every pending poll and continuation. Check the echoed width on pending results and pages. Read sequentially while `session.capacity` permits. Submit each complete list of checked pages with its lease expiry and its own authorization callback. Never fetch pages concurrently or change width mid-job.
3. Service verification callbacks while work runs. HA can verify any fully released outstanding part by its exact index and digest. Only the earliest unreported part can advance progress. Keep the same session when `poll()` returns `None`. When it returns a result or gap, report it immediately in order. Pass the authenticated reply to `session.confirm(report)` before reading more. Require matching stage, part, digest, completed count, gaps, percentage and applicable failure stage. Only a confirmed report frees capacity.
4. Parallel mode omits the per-part sending and ready edits. Recognition still starts at zero and counts confirmed successes only. Keep gaps timestamped. On cancellation, expiry, denial or uncertain outcome, close the session and discard buffered work. Never retry a lost report, send a later result first or start a serial fallback on the same invocation. A `stopped` report requires a valid original lease and the earliest unreported part’s known digest. Close the session on every exit.

Run the offline checks in `tests/single_app/` for `check_voice_window_schema.py`, `check_voice_parallel_service.py`, `check_dot_voice_parallel.py` and `check_voice_parallel_roundtrip.py`. Before enabling, compare serial and parallel timing, memory, speech accuracy and order on the actual private host using synthetic long audio. Check expiry, cancellation, out-of-order completion and revocation with buffered results. A fresh authorized invocation must separately verify visible edits, answer receipt and release. No worker count or speedup is established by schema discovery.

## Early status on Dot

From 0.0.247, after an accepted owner start, check the live route, exact audio quote or direct audio reaction and explicit intent. For transcription or a translation that requires listening, make the first eligible audio call **before** attaching the private computer, loading the model or running the synthetic speech test. Use the same account-qualified `get_invocation_audio` with `progress_action="preflight"`, the original invocation fields and paired identity where applicable. Omit part, offsets, limits, window, digest and failure stage. Do not send notices for unrelated replies, ambiguous requests or mere mentions of audio.

This call verifies the source and media grant and may post the localized preparation notice. It reads no recording bytes, starts no download and does not renew the lease. Require `state="preflight"`. Only `notice_confirmed=true` confirms the initial receipt. False allows normal processing but never a second send by the responder. Stop on denial or uncertainty, with no replay. If setup fails, explain the limitation in the single authorized finish. Never skip private runtime checks. After setup passes, use staged reads on that same event. The first download status edits the same receipt. Older clients can still begin at download. Grok uses its existing HA recognition path.

## One notice in the request language

See [service boundaries](voice-architecture.md) for the shared lifecycle and private recognition providers.

The owner’s verified new or edited message sets the language after removing the configured invocation name. A tie, missing text or reaction uses the chat language supplied to the accepted start. Keep this selection through every edit. A Hebrew request for an English transcript displays Hebrew progress. An English request for a Hebrew translation displays English progress.

| What the owner sees | Exact trigger and unit |
| --- | --- |
| 🤔 | HA accepted the invocation. Dot still needs its private runtime preflight and an authorized audio job. |
| Preparing transcription… | Dot selected the authorized audio request. The private runtime check and transfer have yet to finish. No percentage. |
| Downloading audio… | First authorized staged job, before waiting on the worker. No percentage during upstream retrieval without a trustworthy total. |
| Downloading audio… 53% | Bytes written from the worker response divided by validated Content-Length. No upstream WhatsApp server percentage is available. A missing or invalid length stops the read safely. |
| Decoding audio… | Body complete. HA inspects the single audio stream and prepares PCM. |
| Splitting audio · part 2 of 15 · 13% | Two independently encoded parts. The denominator comes from decoded sample count, with up to 20 parts. Round down. |
| Starting transcription · part 1 of 15 · 0% | The prepared parts are available. No part has been reported recognized yet. |
| Sending for transcription · part 2 of 15 · Transcribed 6% | HA begins releasing a multi-page part. Only part 1 counts. |
| Ready for recognition · part 2 of 15 · Transcribed 6% | HA has prepared the last page. Dot still has to verify, decode and recognize the part. |
| Transcribing · part 2 of 15 · 13% | Dot reports the second fully recognized part. Completion is by ordered part count, not elapsed time. |
| Translating… | Optional explicit handoff after all recognition reports, when translation starts. |
| Final response and ✅ | Use the original finish operation. Verify the final receipt, reaction result and lease release separately. No progress edit claims delivery. |

Keep the initial send and all edits bound to the same approved origin, quote and receipt. Byte updates cross 5-point buckets and may skip values. Do not send a second notice on a missing receipt, expired edit window or ambiguous edit. The final authorized reply can still report the outcome. Inspect only fixed `voice_notice` categories. Never log content, raw errors, identifiers or credentials.

## Controller contract

1. From 0.0.247 send the [early status](#early-status-on-dot) first. Verify the [direct audio prerequisites](message-fidelity.md#direct-listening-on-dot). Only proceed when the matching account-qualified `get_invocation_audio` advertises the staged fields. Maintain the accepted account, generation, event, chat, source ID, token and epoch on every call. HA rechecks visibility, Read or Write, worker identity and the active owner. Continue using the same approved source for every part.
2. Add `progress_action="read"` on every chunk request starting at zero-based part 0. Follow the returned offsets in order. A pending result may include both `error_code="TRANSCRIPTION_PREPARING"` and `state="processing"`. Wait the returned `retry_after_seconds` and poll only that pending request within its verified lease. Keep missing continuation fields absent. Do not insert JSON nulls. Never mix staged and legacy reads. Check lease expiry before each operation. The sliding five-minute lease stays inside the absolute one-hour voice window. Never reclaim an expired invocation.
3. Use [the offline worker](../clients/dot_voice_worker.py) only inside the verified private Dot cloud with network egress disabled. Install the matching dependency-free `voice_pipeline.py` beside the Dot helper on its private host. Restore the authenticated setup manifest, private controller bundle including its IPC adapter, dedicated four-file model directory, pinned weights, dependencies and FFmpeg first. The MCP manifest records hashes. It does not contain the private adapter or the model. Verify the restored files against those hashes before use. Use an importable Python entry point guarded by `if __name__ == "__main__"`. Run the synthetic preflight first. Create one Session per invocation with the absolute model path, verified file hashes and optional spoken language. Pass the ordered in-memory structured chunks for one part to `submit(chunks, lease_expires=expiry, authorize=check)`. Use the latest verified expiry and recheck the exact original authorization through the callback. The controller checks `progress_action="verify"` with the original fence, part and digest before processing and again before reporting. Require `state="authorized"` and exact returned part and digest. This operation supplies no bytes, grant, renewal or progress advance. Bind the offline callback to that current verified authorization and lease, signal revocation to the worker, and revalidate through the controller before a local retry. Keep network access out of the recognition child. Keep the private process and returned handle alive across yields. See [waiting and recovery](#waiting-and-recovery). Never expose bytes in logs or shell arguments.
4. After successful integrity checks, decoding and completed local inference, report `progress_action="recognized"` with the same fence, zero-based `part` and `part_sha256`. Omit byte offsets and limits. On 0.0.247 require `state="reported"` and matching zero-based `part` and `part_sha256` on every recognized, gap, stopped and translating report. The server echoes this pair only after accepting it against the original job. The 0.0.246 response omitted the pair. Stop on mismatch and disclose partial coverage in the original finish. Never replay an uncertain report. For speed, process successive pages of the same part in one hosted loop if supported. Check each returned offset and hash before the next call. Do not parallelize dependent requests. HA verifies the exact fully released part and order, computes the percentage and sends no audio on a report. The recognition signal comes from Dot. A digest cannot independently prove speech recognition or accuracy.
5. After any permitted local recovery, if transfer, decoding or recognition stops conclusively with a known matching digest and valid lease, report `stopped` with that part, digest and the limited `failure_stage` value `transfer`, `decode` or `recognition`. No advance, replay, alternative account or external service. In the final authorized reply, label partial coverage using only completed parts and actual decoded duration. If the report outcome is uncertain, never replay it. When translation starts, report `translating` once using the last part and digest after every part is accounted for and at least one succeeded. Label any gaps in the translation.
6. End the original invocation once and reconcile any uncertainty using its receipt. Delete temporary state. No transcript or media belongs in setup backups.

## Owner finish example

Use the same native A, native B or enrolled prefix. This example builds the arguments from the accepted start and the current lane checkpoint. The caller supplies the actual answer or a truthful reason for stopping. The robot emoji is Unicode U+1F916 followed by a space. The server prepends it to unprefixed owner text before validating the size and calculating the delivery fingerprint. A translated label alone does not identify the bot.

```python
def finish_args(start, checkpoint, answer):
    text = answer.strip()
    if not text or not text.removeprefix("🤖").strip():
        raise ValueError("Empty answer")
    fields = ("chat_jid", "message_id", "executor_token", "epoch", "checkpoint_revision")
    args = {field: start[field] for field in fields}
    return dict(args, checkpoint=checkpoint, release_lease=True,
                text=text if text.startswith("🤖") else "🤖 " + text)
```

For enrolled calls add the verified account reference and generation stamp. Stay within the final message limit including the prefix. Verify the receipt, ✅ and `lease_released` independently. A progress receipt does not confirm final delivery.

## Waiting and recovery

A 56-second controller wait expired during a genuine run before a valid third part was collected. The worker succeeded later. A separate synthetic 57-second section took 69.5 seconds on the private runtime. Do not use a fixed number of polls.

- Call `pending.poll(seconds=5)` on the same handle. A return value of `None` means processing continues. One reader retains the framed response across waits without parsing partial stdout. Never restart or submit again on a short wait. An offline test with a 60-second delay returned one complete 175,000-character synthetic frame. A separate four-part test forced an exhausted third part, preserved part four and reported 75% coverage. Stop at the verified lease deadline less 15 seconds reserved for reporting, with the original one-hour source cap still enforced by HA. No implicit heartbeat or lease reclaim.
- The helper allows up to two extra attempts after a reaped decoder timeout or explicit temporary local inference resource error. Wait 250 ms then 500 ms, checking authorization and time again. Reuse the verified bytes or decoded samples in memory. Never download again. Permission loss, expiry, format or hash mismatch, uncertain outcomes, empty results and broken frames terminate the operation.
- After exhausting those two retries, a fully verified part can return a Gap. Check authorization again. Report `progress_action="gap"` with the exact index and digest and `failure_stage="decode"` for decoder timeout or `"recognition"` for resource exhaustion. Require the matching reported response before proceeding. Never advance an incomplete or unverified part. The server tracks successfully recognized `completed` separately from `gaps`. With four parts and a gap at part three, percentages are 25, 50, 50 and 75.
- Preserve the original `part_start_ms` and `part_end_ms` from the server’s decoded sample boundaries. Mark the missing part number and time range in the single final reply. Keep later verified material in order. Never fill a gap from another source or describe an incomplete transcript or translation as complete. Stop if a live authorization check is unavailable.

## Installation and acceptance

- Keep old clients on the existing default. Back up app and private options. Check every lane for in-flight work before any restart. Verify packaged images and current tool discovery before enabling the new controller.
- A legacy `notice_fixture` suppresses voice updates even after expiry. Preserve the restricted Drive fixture. Only a reviewed `invocation_voice_notices: true` on the existing native worker profile can opt an expired fixture into signed voice edits. Require the signing key, exact invocation routes, send preflight and existing send window. Compare the derived grants before rollout. Do not add generic edit access. Profiles without a key require separate provisioning. Enrolled routes keep their existing checks.
- Verify a long synthetic spoken recording through the actual Dot runtime, including multi-chunk parts, real recognition and a late failure. Test request languages in both directions, 15 and 20 parts, one receipt, revoked access, expired reports and concurrent origins. Check the new Dot instructions against their backup. Only after these pass should a fresh owner request verify real notice visibility, translation and receipt. Do not replay a prior recording.
- To roll back, drain work, restore matching controller and private profile settings, then restore the matching application if needed. Never downgrade or resume a partially reported job.

## Reproduce the offline progress check

Run `python3 tests/single_app/check_dot_voice_worker.py StagedRecording` with FFmpeg installed. The 19-minute 36-second fixture passes through the service, chunk verification, private helper decoder and signed notice renderer. The test simulates recognition and WhatsApp receipts. It injects two transient failures on the third part and verifies 20 completed parts, a single edited receipt, a separate 0–100% recognition counter and a Hebrew translation status for English audio. This checks sequencing and recovery. Use the separate spoken fixture to check recognition accuracy and a fresh authorized request to check WhatsApp delivery.

## Private duplex controller

The optional parallel setup uses two components outside Home Assistant. Keep the matching versions together with the verified model, worker and pipeline in the private installation manifest. Record the local launcher's digest separately. An instruction backup alone cannot restore these files.

1. On the hosted connector side, bind [runVoiceHost](../clients/dot_voice_host.mjs) to one accepted invocation. Supply the exact original lease expiry in UTC seconds, an abort signal, a private duplex adapter and a call function that adds the original verified account and invocation fields. The call must return the normalized HA object for that operation. Never pass the account identity, event reference or credentials to the subprocess. Only a confirmed processing response with a retry interval allows polling the same read.
2. After the preflight and private checks, the existing offline launcher creates one [ParallelSession](../clients/dot_voice_parallel.py) with the verified model path, file digests and spoken language. Use the tested width on both sides. Call [run(session)](../clients/dot_voice_bridge.py) once with private input and output pipes from a guarded main entry point. The launcher must enforce offline execution for spawned children too. Do not use an interactive shell, unverified code, public storage, debug logging or a general-purpose command endpoint.
3. The adapter provides async readLine(), writeLine(line) and close(). Use pipes or a verified raw, non-echoing private stream. Preserve partial UTF-8 frames across yields. An incomplete read must not block later writes. Allow only one request stream per process. Each newline-delimited JSON frame is at most 512 KiB. The worker emits numbered read, verify, result and gap frames and ends with done or failed. The host pairs each response by integer id, including replies arriving out of order. Only read receives a window. Actual audio pages and recognized text stay in the private stream. Never expose raw frames in logs, tool output or a model prompt.
4. Await the controller once. Keep the returned ordered text only for the authorized response, honoring gaps and timestamps. A confirmed recognition receipt advances the cursor. It does not prove final WhatsApp delivery. Translation, any stopped report, invocation finish, reaction and lease release remain the caller's responsibility. On uncertainty close the process, discard unconfirmed work and reconcile the exact receipt. Never launch a second controller to find out what happened.

Check the adapter with generated speech before activation. Exercise the same duplex transport under delayed fetches, callbacks during polling, mixed silence and speech, rejected receipts, stream loss and cancellation. CI uses real codecs with simulated recognition and account access. It cannot verify a connector's private terminal behavior, effective host seal, tool timeouts or WhatsApp delivery.

### Serialized private terminals

**Launcher requirement for the sealed Dot cloud.** Pin `UCX_VFS_ENABLE=n` in the private process environment before Python starts and before importing any native dependency. Verify the setting in the guarded entry point and retain it for child processes. Record the setting and the verified launcher digest in the private restore manifest. The UCX virtual filesystem can otherwise attempt a socket during recognition and emit a diagnostic into the terminal. Keep the socket denial in force. Keep native stderr out of the protocol stream without recording private output. Treat unexpected wire text as a failed frame. Never strip warnings and continue after losing framing. Test actual model import and speech in addition to terminal startup.

On a hosted runner with a single serialized terminal API, use the [terminal pump](../clients/dot_voice_pty.mjs) and [Python peer](../clients/dot_voice_pty.py). A concurrent empty terminal read can hold up every subsequent write.

* Have the trusted launcher disable echo and line editing before any data, attest the pinned private runtime, then call `dot_voice_pty.serve(session)` in the guarded entry point. Require a raw terminal private to one process. Disable tracing and persistent terminal capture. Keep the helper outside HA.
* Supply reviewed declarations of the host module and pump in the same running cell. Hosts without module loading can use the two verified files in that order with the top-level export keywords removed. Never evaluate retrieved text. Bind only the private process and exact account-qualified audio operation. The implementation uses typed arrays and timers without Node or browser APIs.
* The adapter's exchange writes one nonempty physical line to the verified session, then returns the raw output fragment without terminal decoration. Reject a changed session, provider error, truncation or uncertain outcome. Inject a terminate operation that sends the stop line (an exclamation mark followed by LF), checks process exit and uses the launcher’s scoped cleanup on uncertainty. A timer alone does not prove cleanup.
* Each physical exchange has one sequence number and SHA-256 over its ASCII data. Ordinary input carries up to 32,000 characters. Heavily escaped input and all output use at most 15,000 characters per fragment. Both directions cap physical frames at 32 KiB. Logical lines are capped at 512 KiB. Empty payload pings are nonempty wire requests. A question mark followed by LF drains an incomplete response without resubmission. Keep the same running cell across yields and wait on that cell. On cell loss do not reopen, restart or resume from saved private data.
* Feed only numeric timing fields to diagnostics. Never serialize an exception object, which can contain a partial transcript or digest. Use a stopped report only when the original authorization remains current, the exact earliest unresolved part is verified and the controller explicitly returned the stopped arguments. Never guess or repeat a late or uncertain report.

```js
const io = createVoicePTY({
  exchange, terminate, hash: sha256, timeoutMs: 25000, cleanupTimeoutMs: 30000
})
const outcome = await runVoiceHost({
  ...io, call, leaseExpires, width: 8, signal, timing
})
```

The caller supplies the verified bindings above. Keep the outcome private for translation and the single authorized finish. Record phase timings independently and verify the actual hosted path before requesting a fresh owner test.

**Physical timeout handling.** The hosted example allows 25 seconds for a physical exchange including drains. A synthetic hosted write took 12.559 seconds under load, which exceeded the default 10 seconds. This is a maximum wait, never an added delay or lease extension. Keep the independent per-part deadline and reserve, terminal inactivity bound and overall shutdown budget. Pin the verified values in the private restore manifest. A logical timeout stops admission immediately. The original terminal exchange still owns the session until its actual promise settles. Chain one termination to that settlement, including a failed drain. A separate 30-second cleanup budget bounds the wait. If the budget expires, report uncertain cleanup and keep the single deferred termination. Never send a competing stop, repeat the write or assume that the worker exited. Confirm exit on the actual session. The Python terminal peer also stops after 30 seconds without a valid request.

### Startup diagnostic candidate

Separate the preflight receipt, hosted attachment, pinned runtime checks, synthetic page transport, synthetic speech result, first private read and first part response. The [timing follow-up](voice-performance.md#december-14--startup-timing-follow-up) documents the server-visible boundaries. Always honor the actual positive `retry_after_seconds` when the authenticated response explicitly reports processing. The candidate shortens the interval only for negotiated multi-part windows. Keep the exact original request and lease. Never start another job after an uncertain result.

### Candidate failure reporting

The hosted controller exposes a fixed `substage` for failed MCP reads, verification and reports (`mcp_read`, `mcp_verify`, `mcp_report`), private bridge reads, writes, parsing, worker transport or cleanup. Physical terminal categories distinguish timeout, provider, frame, digest, closure and cleanup faults. Record only these fixed categories and the numeric `elapsed_ms`, `accepted_parts` and optional `oldest_slot_remaining_ms`. The latter is remaining time to slot expiry, before subtracting the cleanup reserve. Count an ordered recognition or gap receipt only after verifying its exact response and lease. A count includes gaps and cannot establish successful recognition of every part.

Never log an error object, provider text, audio, answer or identifiers. A transport or cleanup failure does not authorize retry, resubmission, delivery of cached text, or a fabricated stop report. Explain the last verified step and the known category in the request language using the original authorized finish. Validate both private modules and their pins before activating this candidate.

### Staged controller on the private host

The optional [Node entry](../clients/dot_voice_node.mjs) moves the large host state machine into the pinned offline environment. It uses the same [ordered controller](../clients/dot_voice_host.mjs). The [hosted proxy](../clients/dot_voice_proxy.mjs) retains the only binding to the authorized invocation. No MCP credentials, chat references or account identifiers go to the child. Do not change production until the exact guarded configuration passes the hosted tests.

1. After the early notice, attach the approved cloud and verify the approved real Node path, executable digest, version, module digests, Python bundle, model and network denial. Do not search for another binary during the run. Keep the fresh two-page public speech proof and private job in separate processes.
2. The trusted supervisor starts both children under the seal. Node may read only its pinned modules. Deny child spawning. Give Node the raw no-echo terminal on descriptors 0 and 1, private diagnostics discarded, and two independent anonymous pipes. Nonblocking fd 3 reads from the Python bridge output. Nonblocking fd 4 writes to the Python bridge input. Python calls `dot_voice_bridge.run` once for the new private session. Pass exactly the negotiated width and initial authenticated Unix lease expiry as numeric arguments to the Node entry. Require fresh startup attestation, a hard supervisor deadline, and cleanup/reaping of both children.
3. In one retained hosted cell use the reviewed `createVoicePTY` with the existing SHA-256 helper and settled termination. Bind `runVoiceProxy({...io, call, width, leaseExpires, signal})` to the original account audio operation only. The proxy reconstructs read, verification and ordered recognition or gap requests. Ignore no errors. A terminal ping cannot extend authorization. Validate the final ordered result against observed receipts. Keep the translation stage and final WhatsApp finish with the original caller. The 512 KiB logical line limit includes Unicode escapes in the final response.
4. Run the synthetic proxy and bridge tests plus the separate private cloud checks. Verify fresh hosted speech, parallel processing, long output, partials, cancellation and actual exit before activation. Measure attachment, assembly, fixture, first real page and delivery separately. Never replay a failed request.

### Starting under the original owner lease

After the early notice, overlap independent host attachment, pin checks and public fixture fetch where possible. Verify the fresh public speech fixture and its child exit before any private read. Assemble reviewed declarations once per retained cell and use a separate clean private process. Do not repeat proof between parts or reuse it across invocations.

[voiceStartLease](../clients/dot_voice_start.mjs) takes the accepted epoch and UTC-second `lease_expires` and a callback bound to exactly the same responder key, token and epoch. Run it once immediately before private launch. More than 75 seconds remaining covers a 60-second launch allowance and 15-second reserve, so proceed immediately. At or below the reserve stop. Between those thresholds renew once, and only on a still-authorized lane. Validate the matching epoch and increasing `expires` in seconds. The automation tool returns JSON in a single MCP text block. A hosted wrapper may expose structured data. Reject contradictory responses, tool errors, missing fields, late replies and ambiguous outcomes without retry. Never infer a renewal from preflight or verify. A successful staged read supplies its own `lease_expires`. Existing slot deadlines remain independent.

Use the returned part count. One complete page for a short note needs no continuation read or other worker slot. Preserve hash checks, the original authorization checks, an exact ordered receipt, a single final answer and verified release.

### Staged Node timeout profile

Pass `timeoutMs:45000` and `cleanupTimeoutMs:30000` explicitly for the staged Node candidate. Its 80-second inactivity guard covers those two limits plus a five-second margin. The independent job and slot deadlines and the Python terminal profile remain unchanged. The hosted supervisor must confirm the exact session and both child exits before resolving termination. Pass the whole pump adapter including `ptyStatus` to the proxy. Preserve the original failure category, elapsed time, accepted count and earliest remaining slot time separately from physical settlement and cleanup. Never treat a settled exchange as a receipt, successful termination or permission to repeat the call.

### Resolve the renewal key from the accepted route

Only if startup renewal is necessary, select the exact responder key on the verified route from the current authenticated assignment directory. For an enrolled account match the original account and generation, the current registered route and its single `responder_keys` entry. A personal automation handling the wake does not own that enrolled lease. Never derive the key from a name or substitute another account's key. For native routes require an unambiguous match to the configured invocation route. If the binding cannot be confirmed, stop without trying alternative keys. Keep the original token, epoch, source, account and chat. A renewal neither broadens access nor opens another invocation.

### Staged verification and error handling

The private bridge waits for an outstanding verification or report on its original request until the earliest unconfirmed part deadline or job deadline. It includes writing time in that budget. A later renewal or release cannot lengthen an existing wait. A timeout closes the attempt without sending it again. This replaces a separate 60-second cutoff that could expire while the terminal was busy carrying a page.

For inline proxy assembly include the reviewed `voiceFailureDetail` declaration and its fixed `SERVER_CODES` and `SERVER_STAGES` sets from the pinned host module instead of the static import. Keep only a known failure code, stage and corresponding positive byte or duration limit. Preserve them even when cleanup also fails. Distinguish an observed server failure from a dropped connection. Never forward the original error body or an invented reason.

The staged private Dot worker uses a [fixed-temperature beam search](voice-performance.md#fixed-temperature-recognition-candidate). Reverify the exact worker digest, fresh public proof, same-language and cross-language examples, long synthetic inputs, authorization callbacks and cancellation before enabling the new bundle. Keep the previous private bundle and matching restore manifest until the replacement passes.

### Short launcher yield candidate

A verified private launcher can be ready before the terminal returns control. Request `yield_time_ms=1500` on the single initial interactive launch. A yield is neither readiness nor a deadline. For launchers using one printable ASCII attestation line ending in LF, [readVoiceReady](../clients/dot_voice_ready.mjs) checks the session, framing and deadline. Supply the authenticated launcher-specific attestation validator, a synchronous live authorization check, and an absolute deadline in milliseconds that excludes the cleanup reserve. The initial process must already have its independent hard limit. Never accept a generic ready string from an unverified process.

Only an incomplete line may trigger up to two bounded empty drains of the same session. Keep the raw provider result intact and budget enough output tokens to detect truncation. Wait for each operation to settle. Never relaunch on an uncertain response. Require the complete attestation before writing anything to that child. On failure the owning adapter must close and verify the original process after the last exchange settles, or explicitly mark cleanup uncertain. The separate public fixture proof and private launch must each meet these checks.

### Bind startup renewal before public proof

For the staged [renewal binding](../clients/dot_voice_renew.mjs), capture the accepted preparing response and trusted route in the same retained cell **before** starting public work. Bind the real callable even if the original lease currently looks ample. Never substitute a placeholder that throws when the cell reaches private launch.

```js
const renew = bindVoiceRenewal(accepted, route, freshAssignmentSnapshot,
  originalOwnerFenceStillCurrent, automationLease)
// Complete every fresh proof and verify the separate child has exited.
const expiry = await voiceStartLease(accepted, renew)
```

The trusted controller supplies the original executor token, exact native or stable paired prefix, account reference, generation stamp and verified assignment revision in `route`. The live predicate rechecks the original authorized owner, source, destination and active deadlines. The snapshot reader obtains the unwrapped current authenticated `automation_list({}).assignment_snapshot` only when renewal is needed. Reject ambiguous envelopes. Match one configured entry and its single responder key with unchanged revision, effective Dot assignment, route type and generation. The automation lease callback accepts exactly the one renewal request and returns the original tool envelope. Keep all bindings in the private hosted controller and never expose them to the worker.

If startup reports `renew_transport` with `renew.attempted === false`, no lease request was attempted. Report a local inability to establish the renewal binding. If true, submission was attempted but its outcome is unknown. Never infer rejection or retry. This distinction does not change the existing 75-second launch threshold or 15-second reserve.

### Fixed commands for a preinstalled controller (offline candidate)

The existing Node supervisor can select `fixed-v1` as the last argument after width and expiry. Never negotiate a downgrade mid-session. The sealed controller owns page assembly, hashes and worker requests. The trusted caller keeps the original authorized operation, all route credentials and current lease. It builds each request itself from one of four commands, using `voiceAuthority` with the current owner predicate and `runVoiceCourier` with the existing attested terminal. The predicate must be synchronous and fail on revocation. Use the original absolute deadline and independent cleanup reserve in the launcher. Termination must reject without confirmed exit. Keep the public fixture and private child separate.

| Command | Caller checks |
| --- | --- |
| next | Next ordered part, window, offset, preparation delay |
| check | Released part and exact digest, unexpired slot |
| result | Two or more checks, next report, matching recognition receipt |
| gap | Same as result with an explicit decode or recognition failure |

The child has no operation for lease renewal, picking a route, sending a message or reporting translation. The caller retains startup, terminal status and delivery. A timeout never authorizes resending a frame. Wait for the active physical call to settle before the sole stop. Track unverified cleanup separately. See the [build checks](../scripts/dot-voice-build/README.md) before staging. No live binding is approved by these tests.

For the hardened fixed peer, reject malformed responses before restricting returned fields. An ordinary page cannot carry a state or error code. Only an explicit processing response with the exact preparation code and retry interval permits another read. Hold terminal results, including partial text, until the original physical exchange settles, the supervisor confirms process exit, and authorization is checked again. A false exit result or a rejected termination is unverified cleanup. An already committed part receipt is never grounds to repeat the report after cancellation.

### Private service candidate

The [installer](../scripts/dot-voice-build/README.md#install-an-isolated-candidate) pins the supervisor and controller on Dot's private Linux host. Use only the verified host, Python executable and service path. Start one raw terminal with a 1,500 ms initial yield and the existing attestation, deadline and bounded-drain rules.

    env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n PYTHON -I -B BUNDLE/dot_voice_service.py MANIFEST_SHA256 LANGUAGE WIDTH LEASE_EXPIRES DEADLINE NONCE [public-v1]

Use en, he or auto for speech, width 2–8, integer Unix seconds, and a fresh 32-character lowercase hexadecimal nonce. The lease cannot exceed the hard deadline. Preserve the original source deadline and 15 s reserve. Require exact ready fields state, nonce, manifest, language, width, lease_expires and deadline. Only public mode includes mode=public-v1 and it requires en. Never submit data before verifying the entire ready line. The supervisor verifies local files and executable pins and imposes the network seal before loading dependencies. Neither child accepts WhatsApp credentials.

**Public check.** After genuine preflight, fetch fresh wide check_audio_playback pages in order on the hosted connector. Validate both pages and keep their base64 separate. In public-v1 send each page in chunks of 32,000 base64 characters, with only its last chunk shorter. Each line is the zero-based page index, character offset within that page and chunk, separated by colons with one LF. Match each reply's page, cumulative received character count and complete flag. Completion means both pages arrived. The service verifies both exact page digests and the full fixture, runs the normal recognition stack with synthetic callbacks and returns no speech text. Send one P followed by LF per poll, only while pending. Require public_result with reads=2, checks=2, reports=1 and the independent expected phrase_sha256. Normalize lowercase, remove apostrophes, convert non-ASCII-alphanumeric runs to spaces, trim, and convert standalone 7 to seven. Never infer success from a hash supplied solely by the worker.

**Close and private job.** Send one exclamation mark and LF after the last physical operation settles. Require closed, the same nonce, node=0, worker=0 and supervisor exit 0 before using a successful result. Worker exit 2 can confirm interrupted cleanup only. Use a separate fresh process without public-v1 for the fixed-v1 commands. Preserve the hosted authorization checks, exact original lease, per-part verification and reports, separate translation and final delivery. Never use public checks as private receipts. A missing or contradictory result stops the run without replay. This entry point alone does not install the hosted authority adapter.

### Installed relay trial

The optional `relay-v1` launcher argument selects the [isolated service](#private-service-candidate) with an additional sealed Node process. This mode is for acceptance testing. Keep the original service in a separate directory. Do not select it by retrying a failed job.

The relay hosts the existing [part checks](../clients/dot_voice_authority.mjs) and [courier](../clients/dot_voice_courier.mjs). Two anonymous pipes connect it to the fixed controller. The relay alone owns the external terminal after readiness. Only one command can be outstanding on that terminal. The local worker pool can still recognize multiple authorized parts concurrently. No process receives account credentials. The relay has no network access, cannot spawn a process and cannot choose the source or send messages.

- Require the complete launch attestation including mode `relay-v1`. Use the same nonce, original lease and absolute deadline for the whole job. The relay keeps the inner checks, deadlines and per-part receipt order even when the hosted transport is slow.
- Each outer frame is one ASCII JSON line with exactly `seq`, `data`, `sha256`. Start at sequence 1 and verify the matching response and SHA-256 of its ASCII data. Use a maximum 32,000 input data characters, 15,000 output data characters and 32,768 wire bytes including LF. Keep the logical line bounded to 524,288 characters. Drain only a split response on that session. Never resend a command.
- An empty data frame asks for the next command or terminal result. Assemble a complete LF-terminated logical line before interpreting it. Check the strictly increasing logical id. Use only the four [fixed commands](../clients/dot_voice_node.mjs). The host reconstructs every MCP call with the original accepted scope, independent part ledger, current authorization and expiry checks. Check at least two verified grants before reporting a part. Never forward an argument object from a child.
- Send only the projected response fields in a logical line containing `id` and `reply`. The relay accepts exactly one reply for the active id. Complete every fragment before expecting the next command. Keep the same authorized pending read and observe its indicated delay. A denial or uncertain outcome ends the operation.
- After terminal output or cancellation, await the last physical call and send one stop. Require the matching closed nonce, peer and node exit 0, worker exit 0 and supervisor exit 0 for success. Worker 2 is cancellation only. Recheck original authority and exact ordered receipts before consuming text. Never use the relay's own exit as proof of a WhatsApp receipt.

This moves the large internal loop off the hosted caller. The hosted side still owns preflight, fresh public proof, original account/lease binding and renewal, terminal integrity, independent action validation, cancellation and final delivery. Do not use a synthetic command script for private audio.

### Combined caller boundary

[runInstalledVoice](../clients/dot_voice_installed.mjs) uses static imports for startup, the ledger and terminal handling. The [isolated rehearsal](../scripts/dot-voice-build/README.md#combined-synthetic-rehearsal) supplies a synthetic binding only. The caller expects a trusted host to supply an already accepted current scope, exact service manifest, fresh nonces, a clock, a bounded launch and exchange capability, a fresh public sample operation, a same-fence scoped call, and the verified renewal closure. It cannot infer these from a message or from a relay command.

A successful public shutdown precedes a new private process. The caller checks the original authority before and after calls, verifies each page and the full part independently of the relay, validates ordered checks and receipts, and holds the answer until confirmed exit. Bind the final consumer once using `bindVoiceDelivery` after processing. Recheck the current scope, the absolute deadline and remaining lease at use. Loss of scope, expiry or ambiguous consumption must not trigger another dispatch. Real delivery still requires the original invocation finish, matching receipt, reaction and lease release.

### Connected owner caller candidate

The [connected entry point](../clients/dot_voice_connected.mjs) is a candidate for a trusted host that can load the pinned static modules and supply scoped functions. It is not the synthetic launcher. Do not run it inside the sealed recognizer or pass it to a child. Production requires a supported host binding and independent acceptance. Never reconstruct executable code from a message or tool result.

1. Supply the unwrapped accepted owner start, original verified route, account generation, exact quoted audio or direct reaction and explicit listening intent. The [audio binding](../clients/dot_voice_binding.mjs) keeps the invocation source message ID for every call. Only the stable paired route adds account reference and generation stamp to the wire arguments. The hosted connector supplies its own account-qualified audio and finish functions and the existing assignment, lease and public sample operations.
2. The [wake](../clients/dot_voice_wake.mjs) calls preflight once. A refusal prevents even the public check. A valid false notice flag means the notice is unconfirmed. Start verifying the private installation and fetching the first public page in the same cell. Neither can start private processing alone. Preserve the original expiry and bind renewal before checking the public fixture.
3. Keep the exact managed host, Python path and digest, service directory, supervisor digest and manifest in the private installation record. The [terminal adapter](../clients/dot_voice_terminal.mjs) uses that record on every launch. It must never guess a path, follow a different computer, overlap writes, accept a reused session or resend a timed-out operation. The provider must support a non-login command, raw PTY and separate bounded writes. Require different nonces for the two clean processes. Validate both frame integrity and clear reaping evidence.
4. Run the [combined caller](#combined-caller-boundary) with the original accepted scope. A translating receipt must match the last part, digest, completed and gap counts. Translation and user-facing response generation stay with Dot. The host must maintain current access throughout rendering. Only the original checkpoint and matching revision may be supplied at finish. Use one synchronous finish with the required robot prefix and release flag. Confirm provider receipt, completed action, accepted check and released lease independently. On uncertain finish reconcile that invocation. Do not resend.
5. For diagnostics retain only the stage durations, notice confirmation, counters and outcome. Separate coordination-to-entry, attestation, public fixture, first private read, first report, final recognition and finish. Never log source text, credentials, account or chat identifiers, transcript, links or frames.

The synthetic tests in [the binding suite](../tests/single_app/check_voice_binding.mjs), [terminal suite](../tests/single_app/check_voice_terminal.mjs) and [combined suite](../tests/single_app/check_voice_installed.mjs) check the schemas, wrong-route failures, authentication changes and single-delivery behavior with injected providers. They cannot establish live access or end-to-end latency.

The connected caller also holds the original action, triggering kind, reply scope and audio identity through rendering. A failure exposes a bounded disposition to the original responder. `stop` forbids a fallback. `check_original_before_failure_reply` requires revalidating the existing source, current permissions, lease and unresolved delivery state before considering one limitation reply. It grants no authority. `reconcile_finish` means the original finish was submitted and its outcome needs reconciliation. Never repeat it. Only allowlisted error fields may appear in the explanation. The 0.0.249 service distinguishes a valid unconfirmed notice from an authorization error. An unconfirmed notice must never be described as delivered or re-sent.

**Hosting requirement.** On the reviewed Dot surface the terminal can run a pinned local executable, while the hosted tool proxies exist only inside the submitting cell. A filesystem read cannot bind the installed module to those proxies. No supported reusable hosted entry point was found for the exact connected module. Do not promote the synthetic caller, evaluate a source string or hand over the executor token to bridge this gap.

### Personal short-note candidate

For one approved SELF audio request, the [short terminal protocol](../scripts/dot-voice-build/README.md#short-note-terminal-candidate) keeps the existing sealed model and separate fresh public proof. It moves the lengthy local controller out of the generated hosted cell. Dot owns every connector operation, current authorization, original checkpoint and final reply. One complete page must be confirmed from the scoped read. A duration estimate cannot determine page count. Keep the existing preparation polling rule, original deadline, independent digest checks and exact receipts. Stop without replay on an unsupported response. This candidate adds no new HA tool or account permission. Check [acceptance status](voice-and-project-goal.md#short-path-priority--december-14) before use.

### Recognition activity in the staged long worker

The shared pipeline tracks a part's attempt and measured segment count without storing its audio, text or identity in status. A provider signals an increasing segment ordinal over its existing private response pipe, bound to the part and attempt. The reader waits on that same exchange across short caller polls. A signal never increments WhatsApp completion, renews a lease or permits a retry. Only an ordered confirmed recognition report counts. A failed part remains a timestamped gap after its report.

The staged idle limit is 180 seconds between recognition signals, capped by the original outstanding slot deadlines and reporting reserve. This conservative initial bound is uncalibrated on the hosted long workload. It applies during model startup and recognition, never to a completed part waiting for its turn. A hung lane terminates the shared process, with no automatic replay of uncertain work. The local category is recognition_stall and the existing bridge reports recognition. Other unfinished lanes are cancelled. Confirmed transient resource or decode failures still use the shared two-retry budget. Do not switch an active installation to these candidate pins.

Local tests shorten the idle interval and exercise a slow active head, an early completed follower, another lane signaling during a genuine stall, retries, gaps and cancellation. The signed notice tests use synthetic preparation and mock receipts over 20 parts with 45 minutes of timing metadata, including both request languages and zero or partial coverage. This does not measure real 45-minute speech quality or WhatsApp delivery.
