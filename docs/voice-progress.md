# Recording progress on Dot

## Dot seven-minute candidate

0.0.253 built from 0.0.252 at `809a9e7d`. Check [rollout status](multi-account.md) before use. Native Dot owner default staged window only. An 11 s or 300 s clip retains a 1 MiB prepared cap and 4,096-character finish. Above 300 through 420 s the encoder keeps 24 kb/s and permits 1,310,720 bytes. One complete gap-free recognition tied to the same live worker, event, generation and chat allows synchronous delivery through 8,192 Unicode code points including `🤖 `. A 421 s recording does not enter this adapter. Grok and paired accounts retain their previous limits.

- [x] Synthetic preparation, page integrity, timing boundaries and simulated quoted finish. Mixed Hebrew, English, emoji and newlines at 6,988, 8,189 and 8,190 body characters each produce one intact quoted reply when a quote is required. An 8,191-character body produces no send. Existing adjacent-message quote policy remains unchanged.
- [x] Offline instruction and rollback rehearsal using the registry encoder on a synthetic definition. The [protocol appendix](../tests/isolated-note/dot-253-appendix.md) alone cannot upgrade an existing installation. Replace the native owner launch tuple and matching private backup metadata before the first read because duration is unknown at launch. Verify the installed index matches `tests/isolated-note/note.sha256`. Keep the prior tuple for paired routes. Require at most six pages through 300,000 ms or seven through 420,000 ms, with the respective byte caps above. Accept only a checked direct result or the sequential block protocol in the appendix. Keep the original timing limits and delivery gates. Check both copies for stale conflicting instructions before activation.
- [x] Released as 0.0.253 with paused Dot r84. For repeat upgrades verify current private runtime pins and separate candidate installation, actual native and portable parity, revision, record capacity, queue idle and assignment. Capture both originals and the .252 server artifact. With a single designated writer and the target paused, publish the matched server and both instruction copies with version guards. Verify digests, scopes, unchanged assignments and readiness before reopening. These are separate writes. If incomplete, keep traffic fenced, compare versions again and restore the .252 server plus original runtime and instruction bytes with a new portable revision. Never reset checkpoints or replay media.
- [x] All five [Linux release jobs](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49488478915) passed at `19504a1c`, including packaged AMD64 and ARM64. The same candidate on the private hosted worker transcribed a synthetic 420 s recording in one job using seven checked pages. All three anchors matched with zero edits in 940 words. Recognition took 62.734 s and local completion took 72.591 s. The 5,229-character result reached the mock output.
- [ ] Verify actual full-length WhatsApp delivery separately when Dot is assigned. Do not switch responders for this check.

## Proposed owner video transcription

Pending scope approval. Version 0.0.254 binds invocation audio only to an available audio quote or direct audio reaction. Do not route videos to this tool or enable a fallback.

- [ ] Specify explicit transcription intent for a verified video quote, direct reaction or owner-authored video caption. Bind the exact source and media type at start and recheck on every operation. Reject ambiguous targets and preserve existing audio-only checks.
- [ ] Verify isolated audio extraction, missing audio and malformed containers. Test the proposed 800 MiB, 2,700 s and 20 variable-length part limits. Confirm progress, retry hints, digests, continuous coverage and original-chat delivery.
- [ ] Verify local-only recognition and both responder contracts before rollout. Record the actual version, schema and failure codes after validation.

## Multipart duration

The multipart encoder distributes the full decoded recording across at most 20 parts. A 19:36 note averages 58.8 seconds per part. A 45:00 note averages 135 seconds, with up to two seconds of variation for pause selection. The final part ends at the last sample. Preserve the 800 MiB source and 2,700-second duration limits. Each multipart Ogg is bounded at 500 KiB. Follow the returned byte offsets through each part and verify its digest before advancing. Check contiguous timestamps and final duration before claiming complete coverage.

The 0.0.253 synthetic test `python3 -B tests/single_app/check_voice_audio.py -k independent_blocks_cover_entire_voice_once` verified exact total decoded sample counts through 45 minutes. It does not exercise responder inference or delivery.

## Local transcription progress

**0.0.252.** Verify hosted discovery first. Grok owner invocations use the original account’s `get_invocation_audio` and Grok’s private Faster-Whisper only. No HA Whisper fallback or second recognizer. Preflight once on the accepted fence. Require `state=preflight` and `notice_confirmed=true`. For Grok this initializes downloading at zero. Preserve private runtime checks. Validate both pages of the synthetic `check_audio_playback` control with `byte_limit=196608` on Grok as well as Dot. Use the [whole-note protocol](#whole-voice-notes) with staged reads, two verifications per part and ordered recognized reports. Grok suppresses automatic Dot part notices and supplies measured progress separately. Never mix these with Dot’s automatic notices. A failed local job receives an honest original finish, never a partial success.

Prefer signed edits. Once 15 minutes have elapsed since confirmed notice creation, or the worker explicitly returns `EDIT_WINDOW_CLOSED`, recheck authorization and send one replacement at the current measured point. Subsequent edits use its new receipt. Edits do not restart the clock. An uncertain send or edit blocks further progress writes. Never post a replacement after the final reply.
For one verified owner audio request processed by a local engine, the caller can report measured progress without starting recognition in HA. Use only the same account's `person_a__invocation_audio_progress`, `person_b__invocation_audio_progress`, or registered `paired_phone__invocation_audio_progress`. Do not mix this path with HA recognition, staged Dot notices, Drive progress or separate sends and edits.

Copy the accepted invocation's `chat_jid`, `message_id` (invocation, not recording), `event_ref`, `executor_token` and `epoch`. The paired route also requires the verified current assignment's `account_ref` and `generation_stamp`. Add only `stage` and `percent`. No free text, recipient, recording identifier or notice receipt is accepted.

1. Call `downloading` at 0. Use verified bytes received divided by total bytes, rounded down to a multiple of five. Skip unobserved intermediate values. Send 100 only after full validation.
2. Call `transcribing` at 0, then report completed segment time over duration in the same increments. Send 100 only after the job completes. Do not fabricate progress from elapsed time.
3. HA chooses the stored request language. One quoted notice shows “🤖 Downloading… 0%” or “🤖 מוריד… 0%”, followed by in-place edits such as “🤖 Transcribing… 35%” or “🤖 מתמלל… 35%”. The server validates current owner scope, audio binding, media visibility, Read access, notice capability and lease. Reporting neither reads audio bytes nor extends the lease.
4. Success returns `ok=true` with `state=updated`, `duplicate` or `throttled`. The last two produce no message. Intermediate edits are limited to one every three seconds. Stage endpoints and finalization are exempt. Skip suppressed intermediate steps and do not retry uncertain writes. Stop on scope loss. If notice support is unavailable, continue only already authorized work. Never start another recognizer to get progress.
5. Use the original `invocation_finish` exactly once. After confirmed delivery HA attempts one signed edit of the progress receipt to “Processing ended.” in the request language before releasing the lease. A failed edit must never repeat the reply. Reconcile uncertain finishes through the existing receipt procedure. No automatic deletion or success indication on an abandoned invocation.

Refusal codes include `AUDIO_SOURCE_UNAVAILABLE`, `READ_NOT_GRANTED`, `AUDIO_NOTICE_UNAVAILABLE`, `AUDIO_PROGRESS_INVALID` and `AUDIO_NOTICE_UNCONFIRMED`. A stale account, wrong quote or expired lease cannot authorize another progress send.

## Whole voice notes

From 0.0.250, reply directly to an audio note with the usual invocation and transcription request in an approved owner chat. No test code is needed. Confirm the actual active responder supports this procedure before testing.

1. Maintain the original authorized invocation, quote, account generation, deadline and preflight. Verify the sealed private recognizer and fresh public control before media release.
2. Use staged read with the default window of one and byte limit 196608. The server decodes once. Up to and including 300 seconds it prepares one Ogg/Opus stream capped at 1 MiB. Continue only the supplied offsets on part zero, checking every page and complete digest. A page is not a recognition job.
3. For one part use the verified 300-second local adapter. Authorize before recognition and immediately before the single ordered report. Confirm closure, current authorization and the original same-chat finish. Stop on uncertain authorization or receipt. No substitution of HA transcription.
4. Above 300 seconds the previous multipart flow still applies. Explicit parallel windows and legacy direct reads retain their prior segmentation. No change to Grok. Installation alone cannot verify hosted delivery.

**Earlier server baseline · 0.0.249.** Dot processes one part at a time until the private controller opts in. The [0.0.249 candidate](#parallel-recognition-candidate) keeps that default. [The legacy 0.0.245 flow](message-fidelity.md#transcribe-a-voice-note) measures only transfer. Grok continues to receive paged text from HA Whisper.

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
