# Measuring and improving Dot transcription speed

The r82 owner request reached start after 17.655 s from Slack and the connector returned in 6.544 s. The exact owner audio row matched, but the composite timestamp check failed before marker consumption, preflight or audio access. The original failure reply, reaction and release were confirmed. The date was not retained. Offline reference checks now distinguish missing or malformed time, at or before release, after wake and age limit without logging dates. No live change or repeat.

**December 14** · [r82 readiness](multi-account.md#r82-short-note-cutover) was checked separately from speech recognition and delivery. No end-to-end speed claim follows from the installation or the synthetic results.

## Quote clock contract

The worker source pinned in the base Dockerfile (upstream cae6b92e, archive SHA verified) routes message_context through toMessages and formatUnix. It formats the stored integer Unix seconds in UTC with RFC 3339. The quote therefore has second precision. The portable revision timestamp can have fractional seconds. The verified native r82 rule requires the authenticated wake received_at_utc. Slack message_ts and event_ts are not the receipt clock.

The stock dispatcher now calls stockClockBounds after authenticating the wake. It parses the pinned release updated_at and native received_at_utc as zoned timestamps. A conflicting received_ms or missing native receipt stops before start. The ordinary dispatcher is unchanged. An invented 10:00:00.380Z release, 10:01:02Z quote and 10:01:03.123Z receipt passed independently on both hosts. The previous live execution cell could not be recovered. No unit error is proven. Never use current time in place of receipt, guess units or shift a timestamp to compensate for skew. Enforce the original strict lower bound and inclusive upper bound. The unmodified 0.0.249 code with a temporary journal passed using an invented second-resolution quote and converted wake. This proves compatibility of the reference handler only. The actual failed comparison was not logged.

## Ordinary short request on December 14

At 20:08 Israel time the ordinary SELF route on r81 could not locate the exact r74 private manifest. The request stopped before worker launch and private audio access. The failure reply, completion reaction and lease release were confirmed. No transcription time was recorded.

| Interval | Observed seconds |
| --- | ---: |
| Slack receipt to start call | 12.151 |
| Start call to confirmation | 8.819 |
| HA handler through typing, inside that call | 0.457 |
| Start confirmation to confirmed preflight | 41.997 |
| Slack receipt to confirmed preflight | 62.967 |

Only 0.457 s of that start call is attributed to the HA handler. The other 8.362 s includes unmeasured overhead and transit. No trace identifies a narrower cause. Earlier failures under other selectors occurred at different stages.

The [stock proposal](dot-note2-self.md) addresses the installation mismatch for one separately authorized note. Its reference handler passed against both the current source and the unmodified 0.0.249 server code at `02ce0ead`. A disposable SQLite journal exercised the actual marker, preflight, one-page preparation, two authorizations, recognition report, original finish and lease release. The provider, source grants, recognizer and delivery were simulated. The start quote omits its timestamp. The compatibility handler checked one exact quoted row before admission and rejected missing or stale evidence, a mismatched quote, a revoked grant and extra rows in offline tests. The separate [private worker measurements](#managed-private-worker) and [combined trial](#combined-synthetic-check) cannot predict native orchestration time. On the installed server the model can warm during the authorized read. Download cannot begin at preflight.

## NOTE1 owner result · December 14

The r81 trial was consumed. It stopped before process launch, private read, decoding, model loading or speech recognition. The only final receipt was a failure reply. The final reaction, no remaining process and original lease release were confirmed. No transcript, retry or new admission.

| Milestone | Step, seconds | Elapsed from Slack receipt, seconds |
| --- | ---: | ---: |
| Dot attempted invocation start | 52.068 | 52.068 |
| Start returned | 12.719 | 64.787 |
| Preparation notice confirmed | 69.253 | 134.040 |
| Host code began | 151.673 | 285.713 |
| Failure receipt | ~20.357 | ~306.070 |

The start round trip included 11.869 s before handler entry, 0.452 s through HA typing acceptance and 0.398 s on return. The trace cannot apportion the pre-handler time or the 151.673 s between notice and entry any further. It does not measure the earlier device-to-Slack interval.

The outer host applied a 90 s admission threshold with 78.208 s left. The [installed launcher](../clients/dot_voice_note.py) separately requires more than 75 s to start and the procedure requires more than 75 s before reading. Its 15 s cleanup reserve is within the fixed deadline. The original lease was still valid. Dropping the outer threshold alone would leave 3.208 s above the read gate, less than the ~10 s public check in the stock-format rehearsal. That comparison is illustrative, not a live measurement.

## Short note startup evidence

**Recommendation, December 14.** Prioritize the [trusted first-action handler](voice-whole-note.md#early-preparation). The two live intervals before the start call and between notice and host entry add up to **203.741 seconds**. The 69.253 seconds between start return and the notice must also be measured independently. There was no private model load in the failed trial. Shortening recognition alone cannot recover these intervals.

### Managed private worker

Commit `7d513a4c` passed a hosted PTY check on an isolated installation with the pinned service and model. The public check used fresh hosted pages and a separate local public child. The 11-second generated recording used the stock 24 kb/s mono Opus format, 34,071 bytes, one page, two terminal fragments and automatic language selection. The original read, both authorizations and report were simulated.

| Stage | Measured time | Scope |
| --- | ---: | --- |
| Launch to public ready | 5.982 s | Actual sealed public proof and exit |
| Read and first authorization | 2.000 s and 2.002 s | Injected waits, no live download |
| Private model loading | 1.697 s | Started 7 ms after private fork and ready by 1.705 s |
| First authorization from fork | 4.016 s | Model already ready for 2.311 s. Zero additional model wait |
| Decode and recognition | 0.101 s and 3.857 s | Actual worker. First grant to recognition took 3.982 s |
| Launch to verified result and exit | **13.994 s** | Correct known phrase. Excludes the owner wake and real connector or delivery |

The intervals overlap. This single trial demonstrates that loading can be hidden during a wait for authorization. It does not establish the amount saved on WhatsApp. An independent cancellation after transfer and before the first grant produced zero verifications, reports or results and no remaining children. The harness used the scoped parent process ID check because the host lacked its expected process list file.

### Local dispatch and server integration

Commit `8422c318` connects a synthetic event to the actual dispatch code, temporary HA action journal, scoped tools, generated 11-second speech, FFmpeg, digest verification, progress edits and original finish. HTTP download, host confirmation, recognition and the WhatsApp provider were simulated. One local sample took 0 ms at millisecond resolution from event entry to calling start, 8 ms for start including 5 ms in the HA handler, 19 ms for the notice and 0 ms from notice return to initiating host setup. The in-memory download took 1 ms, preparation took 174 ms and its callbacks took 37 ms. The mock finish call took 418 ms, including 412 ms to simulated acceptance. The whole fixture took 776 ms. **Do not add this duration to the hosted result or treat it as a live forecast.**

Five further runs each launched a fresh local test process. From synthetic event entry to start dispatch took 0–1 ms, and notice return to the host callback took 0 ms at the same resolution. The simulated receipt took a median 770 ms overall, range 761–798 ms. These clocks begin after the handler has been loaded. They exclude any time waiting for Slack or for Dot to schedule the handler.

The trusted host reports bounded durations only. The start round trip minus HA time includes both directions and any unmeasured queueing. Never label it one-way bridge latency. The server logs aggregate worker download, preparation and callback milliseconds. The child exposes numeric model, handoff, decode and recognition intervals. The dispatcher checks the final digest, exit, receipt, reaction and lease release. Tests reject duplicate triggers, changed quotes, revoked or expired authority, late results and mode changes after restart.

### Combined synthetic check

The isolated managed Linux check joined the server fixture at `8422c318` to the sealed worker at `7d513a4c`. It used a temporary HA journal, blocked network access for the local processes, a mock provider and the previously verified 11-second speech sample. The independent hosted public pages were checked separately. From local start to simulated reply receipt took **12.990 seconds**. This excludes native scheduling, real connector calls, the external public page fetch and WhatsApp. The JavaScript ingress adapter was tested separately.

| Operation | Observed time |
| --- | ---: |
| Local start through confirmed preparation notice | 43 ms |
| Background preparation acknowledgment | 30 ms |
| Single simulated download, actual preparation, callbacks | 2 ms, 527 ms, 42 ms |
| Public recognition and close, overlapping preparation | 5,779 ms |
| Ready read, terminal transfer, first verification | 26 ms, 1 ms, 13 ms |
| Authorization to recognized result | 6,594 ms |
| Second verification, ordered report, checked exit | 17 ms, 38 ms, 36 ms |
| Same-chat mock finish | 413 ms |

The 13,978-byte source yielded one complete 13,939-byte Opus recording with the full 11,000 ms duration. The private model loaded once in 1,544 ms. Authorization arrived 47 ms after the private fork and the model was ready at 1,554 ms, leaving **1,507 ms** of model wait. Decoding took 101 ms and recognition took 4,963 ms. The exact speech anchor matched. The original lane recorded the mock receipt, final reaction and zero lease expiry. No child remained. This case had a fast handoff, unlike the earlier deliberately delayed authorization. Never assume warmup will be completely hidden.

### Before using the early preparation handler

Prove that authenticated ingress actually invokes this prebound handler and selects the approved private host without waiting on a model turn. The current Slack subscription alone does not supply that binding. Compare repeated warm and cold synthetic events from ingress through the same-chat receipt. Include private host verification, the original one-use journal operation and bridge time. Release only after a separate review and owner authorization. No previous recording or marker may be reused.

## Whole note comparison · December 14

Local preparation only. Three alternating runs per length with generated 16 kb/s mono Opus, FFmpeg 9.0.1 and a synthetic worker. Timings are medians. The new path kept identical decoded samples on these inputs.

| Duration | Previous → whole | Recognition parts | Transport pages | Prepared bytes |
| --- | --- | --- | --- | --- |
| 11 s | 247 → 207 ms | 1 → 1 | 1 → 1 | 34,070 → 23,012 |
| 60 s | 789 → 342 ms | 4 → 1 | 4 → 1 | 185,512 → 124,785 |
| 120 s | 1,497 → 487 ms | 8 → 1 | 8 → 2 | 370,997 → 249,405 |

Separately, the offline 0.0.249 reference at `02ce0ead` returned one 34,070-byte page for an 11-second generated tone. The installed-entry parser accepted the unmodified response, both authorization shapes and the ordered report. Source, grants and server time were simulated. No time saving from Slack wake, the hosted connector or WhatsApp delivery is inferred.

This design covers the [staged owner workflow](voice-progress.md) and [service boundaries](voice-architecture.md). Version 0.0.248 adds optional wider pages and a per-invocation model. The additional profiling and future optimizations below need separate validation. Grok retains its separate HA recognition path.

## Where the time goes

A 1,176-second clip split into 20 parts averages 58.8 seconds of source audio per part. A pause near a boundary can change that length. At 24 kb/s a typical part contains about 176,400 encoded bytes plus container overhead. Page count depends on the actual byte size.

In a limited 0.0.247 trace, seven calls per part spent about 15 seconds inside HA in each of two parts. The second part took 180.27 seconds between report responses. HA handled 14.56 seconds, the interval around inference lasted 124.49 seconds excluding the following request, and six other gaps added 41.21 seconds. The private host breakdown remains unknown. It can include scheduling, moving data, loading the model, inference, waiting for the controller to resume or a combination. It cannot be attributed to recognition alone. HA's ten-second pending poll interval applies to preparation. The wait for a ready result can return immediately.

| Serial work per ordinary part | 0.0.247 observed pattern | 0.0.248 target |
| --- | --- | --- |
| Read encoded pages | 2 | 1 if the part fits and wide transport passed |
| Verify authorization | 4 | 2 for in-memory pages and immediate reporting |
| Report the result | 1 | 1 |
| Load the private model | Once per part | Once per live session while the child stays healthy |

At a hypothetical constant 2.1 seconds per RPC, 20 parts would still take **168 seconds inside HA alone** at four calls each. Full .248 completion time remains unmeasured. The mix of calls changes and a notice edit can take longer than a verification. For a 60-second end-to-end target, 80 sequential calls would have to average below 750 ms even with zero recognition and setup time. Recognition alone would need to sustain more than 19.6 audio seconds per wall second. Establish throughput on the actual private CPU before setting an ETA. An unrelated machine's application time does not establish the same workload, processor, acceleration, model, accuracy or delivery cost.

## December 14 live timing and parallel work

In one interrupted 0.0.248 run, preflight to first private read took 68.22 seconds. Attachment, verification and the synthetic check accounted for 54.54 seconds, leaving 13.68 seconds to attribute. First read to first part response took another 84 seconds. Separate download, inspection, encoding, synchronous notice edits and pending poll waits in the next trace. From report 1 to report 2, 125.218 of 157.44 seconds fell around private inference outside HA. The remaining 32.222 seconds include all other work between those reports. Part 3 was cancelled. This sample gives neither a complete job time nor a pure inference measurement.

**Overlap preparation first.** In .248, `voice_audio.prepare` encodes every part before `VoiceJobs.read` releases the first. A future two-slot producer can encode the next part on HA during private recognition of the current one, after the full source and decoded duration are verified. Keep only two encoded parts queued, apply backpressure and wake on cancellation. Preserve ordered release, the private preflight before media reads and one monotonic notice. This can shorten startup. It cannot remove the long interval inside Dot.

**Version 0.0.249** adds independent release and commit cursors for a window of 2–8 parts. The [private session](../clients/dot_voice_parallel.py) shares one model within one invocation. It bounds outstanding results, verifies each exact part before processing and again at ordered release, and requires a matching server receipt before freeing capacity. A slow head can block subsequent commits. Service authorization callbacks independently while polling. Stop on expiry, cancellation or uncertain outcomes. No lease or grant carries over to another request.

An initial private-host trial used the same eight synthetic clips totaling 75.47 seconds. Outputs matched the sequential control after ordering. This measured local processing with a shared model, outside the live WhatsApp path.

| Workers × threads | Wall seconds | Peak MiB |
| --- | ---: | ---: |
| 1 × 2 | 37.30 | 595 |
| 2 × 1 | 52.02 | 1,012 |
| 3 × 1 | 34.43 | 1,159 |
| 4 × 1 | 27.64 | 1,515 |
| 6 × 1 | 20.94 | 1,589 |
| 8 × 1 | 20.28 | 1,770 |

Eight saved 0.66 seconds over six at a cost of 181 MiB. Eight clips cannot distinguish higher concurrency. The longer comparison below is also limited to synthetic audio. Keep each slot within its verified five-minute lease and 15-second reporting margin. Never push a deadline forward on a pending or ambiguous response.

### Second comparison and staged controller

On eight longer generated clips totaling 129.055 seconds, six workers took 30.299 seconds and eight took 22.910 seconds. Ordered text matched. The candidate used eight slots for a second comparison of 20 generated parts totaling 151.9 seconds, with eight parts spanning multiple wide pages.

| Controller | Wall seconds | CPU seconds | Peak child MiB |
| --- | ---: | ---: | ---: |
| Serial, two threads | 91.425 | 189.904 | 602.5 |
| Eight workers, one thread each | 47.400 | 300.088 | 2,273.8 |

This is a 1.93× throughput increase on the private CPU at nearly four times the peak child memory. The ordered outputs matched exactly. Six later parts sometimes waited behind the first unfinished part. All 40 callbacks were simulated locally, so these timings exclude live HA authorization, notice edits and final delivery. Cancellation and invalid receipt tests stopped without reporting. The private host traced a shutdown warning to the default tqdm multiprocessing lock. Using a process-local threading.RLock before loading the model eliminated semaphore registration in cancellation and invalid-receipt trials. A short 20-part comparison retained identical text. On a separate 60.605-second sample an event-driven loop eliminated 216 polls but wall time remained essentially unchanged (26.830 versus 26.636 seconds).

Do not extrapolate these short runs to a sustained lecture. Verify dense long speech, authorization deadlines, first-use setup and shutdown independently. The packaged tests for 1,176 and 2,700 seconds cover audio processing and ordered reports with synthetic data. A full decoder run with simulated recognition verified 18,816,000 and 43,200,000 samples respectively. Neither test establishes long speech accuracy.

### Long synthetic runs on the private host

December 14, 2026. Eight workers recognized 20 ordered parts with zero gaps in each trial. All page and part hashes passed. Each trial used 40 simulated authorization checks and no lease renewal.

| Generated audio | Pages | First report | Wall time | Peak child RSS |
| --- | ---: | ---: | ---: | ---: |
| Continuous speech, 21 min 50.14 s | 49 | 35.506 s | 99.012 s | 2,375 MiB |
| Speech anchors and deliberate silence, 45 min | 60 | 9.755 s | 21.070 s | 2,262.8 MiB |

Mean normalized word similarity was 0.9779 for continuous speech. The boundary fixture tested length with sparse speech. Neither duration measures hosted transfers, real grant checks, translation or WhatsApp delivery. Both long trials preceded the lock change. Repeat the preflight on the exact private bundle before live use. Retain fresh authorization and measure runtime attachment and proof time separately.

## Preparation and timing candidate

The candidate keeps the early notice and every authorization check. During download and splitting, display the first positive measurement and the final count. Limit intermediate edits to one per three seconds after the previous edit finishes. There is no background edit backlog. Every accepted recognition report continues to update the same notice. Verify monotonic percentages, phase changes and revocation before rollout.

The private adapter can opt into `Session(..., timing=True)` and read `session.last_timing` after a part finishes and before the next submit. The numeric fields measure assembly, authorization, decoding, exchange, model load, recognition and total time. Recognition includes consuming the segment iterator. CPU measurements include child threads. Exchange includes model and recognition, so do not sum them. Counts of segments with positive temperature give a diagnostic clue only. No sample, text, path, token, identifier or precise timestamp belongs in diagnostics. Missing child measurements on interrupted work cannot establish zero computation.

Keep the synthetic proof bound to the verified host, current runtime, pinned model, adapter, worker, manifest and playback contract. Repeat it on a missing or stale proof, first wake after changes, or restore. Verify live readiness and scope on every request. Overlap only independent validation work and keep private reads behind successful verification. Measure until the first live read and through final delivery separately.

## December 14 synthetic results

The sealed private host blocks socket pairs. Two anonymous one-way pipes passed startup, cancellation, incomplete-frame cleanup and a 20-part run under the existing restriction. A single model load served two dense parts (58.085 and 57.505 seconds) and eighteen 2.52-second parts. The run took 141.26 seconds including 129.36 seconds of recognition, 2.87 seconds loading the model, 4.55 seconds decoding and about 42 milliseconds of local page transfer. Polling overlapped inference. These durations exclude WhatsApp, hosted authorization and final delivery.

Dense parts took 58.415 seconds combined versus 58.603 seconds with fresh processes. This difference is too small to establish an improvement. The short sample took 4.827 seconds versus 7.855 cold. All three output hashes matched their cold controls. This checks consistency only. The mixed fixture contained about 161 seconds of audio.

In a separate transport test the 1,176-second synthetic source took 20 wide reads versus 40 default reads. At 2,700 seconds it took 60 versus 100. Both paths reconstructed every encoded part exactly. Full-duration recognition and delivery timing remain separate tests.

## Fast path and measurements

Use monotonic elapsed times within each host. Measure every interval between controller operations including yields, plus the elapsed time inside each remote call. Reconcile the invocation total against **non-overlapping** controller intervals. Record nested HA and recognizer durations separately. A call's elapsed time minus HA service time includes transport, queues and dispatch. Do not sum nested spans, subtract absolute timestamps across unsynchronized hosts or label an unexplained interval as CPU time.

| Stage | Owner and measurement boundaries |
| --- | --- |
| Wake and acceptance | Record source-to-wake and wake-to-start separately when reliable. Time the accepted owner start, reaction, intent check, immediate preflight and first confirmed notice. Never wait for private setup to request that notice. |
| Private setup | Time host attachment, manifest verification, network isolation and the synthetic phrase check. Keep this gate ahead of private reads. Use a separate live session after it passes. |
| Source and preparation | On HA measure permission and source checks, actual download, format inspection, PCM decode, split and each Opus encode. Record time spent in notice edits and pending poll waits. [Preparation](../whatsapp_mcp/voice_audio.py) currently finishes the entire tuple before release. |
| Transport | Measure hosted read start through response, checksum verification, secure bridge write, receiver acknowledgement and any controller resume delay. Record page counts and sizes. Negotiate 196608 bytes only after the full synthetic wide fixture survives the actual transport with matching hashes. Otherwise select 98304 up front. Never resend an uncertain read. |
| Private recognition | Time assembly, live verification, local FFmpeg, child spawn, model integrity and load, and first through last segment. Measure both child process CPU time and elapsed wall time around **consumption of the segment iterator**. Count segments, retries, model loads, CPU quota and throttled time without recording content. Multiple threads can consume more CPU seconds than wall seconds. |
| Return and progress | Time result ready to controller pickup, release verification, report RPC and confirmed edit separately. Keep one pending handle across yields. Report only after a current same-part verification. Reverify on delay, yield or uncertainty. Require the exact echoed part and digest before advancing. |
| Translation and delivery | Time translation, reply construction, original finish, receipt, final reaction and release separately. Measure end-to-end through the receipt and disclose any later cleanup failure. Preserve explicit timestamped gaps and partial status. |

Keep timing data ephemeral within one invocation. Export aggregate durations, counts and fixed stage codes only. Never export messages, audio, text, hashes of private media, credentials, route identifiers or event references. Leave an unobserved span marked unknown. For synthetic runs flag unexplained waits over one second and total unattributed time above 5% for investigation. These are diagnostic targets, never retry triggers or extensions of the lease.

## Optimization order

1. **Use the current bounded controller.** Keep one [private session](../clients/dot_voice_worker.py) per invocation, ordered pages in memory, and one uninterrupted hosted loop while the runtime permits. Service authorization callbacks immediately. Wait on the same handle instead of starting a model turn for each page or polling with fixed sleeps. Close the session on every exit. Keep the model private, offline and separate across invocations.
2. **If scheduling dominates**, prioritize prompt wake-up on completion and eliminate controller round trips between a verified result and report. If CPU dominates, benchmark two threads against available effective cores on the same pinned model with identical beam, speech boundaries, language and quality controls. Separate real-time waiting from CPU throttling. Never silently reduce quality or send audio to a Mac, HA recognizer or third party.
3. **If HA dominates**, profile [source verification](../whatsapp_mcp/paired_audio.py), [attachment checks](../whatsapp_mcp/voice_service.py) and [notice edits](../whatsapp_mcp/voice_progress.py). Even a verify call checks the source at selection, before work and before return. Each attachment query currently starts an [isolated reader](../whatsapp_mcp/archive_client.py). Consider a per-account reader under the same worker UID with bounded requests, fresh database reads, no permission cache and immediate invalidation on worker or generation change. Keep checks on both sides of work. Coalesce only superseded intermediate edits before reservation, with monotonic stages and one receipt. Never retry an uncertain write.
4. **If preparation dominates**, benchmark producing the next encoded part on HA while Dot processes the first. This requires a new bounded producer and an ordered notice contract. Maintain independent preparation and recognition counters. Limit releases to the negotiated window. Only the next contiguous report may advance the commit cursor. Stop and discard pending data on cancellation, expiry or revoked access. Current [job ordering](../whatsapp_mcp/voice_stages.py) must remain intact.

## Acceptance plan

- Compare identical non-private natural speech on the same hosted environment, including a dense minute, a 20-part recording near 20 minutes and a 45-minute boundary case. Measure cold startup separately. Compare the old and candidate controller with the same input and settings. Record hardware quota and which calls used simulated receipts.
- Report elapsed time divided by audio duration for recognition and end-to-end separately, time to first confirmed notice and first recognized part, median and slowest part, page and callback counts, and unexplained intervals. Compare at least three paired runs before making a typical-speed claim. An offline worker run provides no evidence of WhatsApp receipt time.
- Require complete ordered coverage and no quality regression against the reference. Compare whole-recording and per-part word error, beginning and ending anchors, numbers and omissions. Use full sentences and include quiet speech. A successfully decoded file or a short clip with long silence cannot establish sustained throughput.
- Verify delayed success, bounded transient retries, timestamped gaps, stale replies, tampering, expiry, revocation, cancellation, loss of the child and uncertain receipt. A real failure must never inflate progress. Verify a fresh authorized owner run separately, with no replay. Recognition progress counts completed parts only. Readiness, transfer, translation and final delivery are separate observations.

### Hosted terminal conformance on December 14

In one retained hosted cell, the sealed width-eight test launcher returned eight ordered results from nine pages and sixteen synthetic authorization checks. An intentionally delayed page overlapped a verification. The first report took 13.733 seconds and all eight finished in 33.607 seconds. The terminal performed 99 exchanges. The slowest took 385 ms. Active cancellation was requested at 6.658 seconds, the outstanding exchange settled at 6.956 seconds and the single stop confirmed exit at 7.055 seconds.

All eight normalized outputs matched the sequential recognizer on the same generated inputs. Only one of four distinct strict speech anchors passed in either mode. Matching recognizers can share errors. These timings and accuracy results cover the generated test only. The acceptance launcher had a 55-second cutoff and cannot be installed for production.

The controller's simulated clock tests cover work across lease renewals, the 15-second release reserve on an older outstanding part and the one-hour upper bound. Renewing another page cannot extend an earlier outstanding part. A production launcher still needs its own verified environment and deadline configuration.

### Long hosted profiling

The private launcher accepted English, Hebrew and automatic language selection in an isolated environment. Language admission alone says nothing about recognition quality. The connector's 213,220-byte synthetic control matched the sequential transcript through the guarded launcher. One run took 27.158 seconds, including a 12.408-second terminal call. Keep the [physical timeout and cleanup rules](voice-progress.md) separate from authorization deadlines.

A continuous 20-minute 10-second synthetic trial reached 13 ordered simulated receipts and 37 of 40 pages before its 470-second test cutoff. First receipt arrived at 92.086 seconds, fifth at 275.394 and tenth at 411.725. All 1,245 physical exchanges stayed within budget. The 95th percentile was 345 ms and the longest exchange was 5.911 seconds. The child exited cleanly. The test did not establish full coverage. The private recognizer and terminal can work concurrently, so multiplying a percentile by a call count cannot explain the elapsed time.

For a synthetic benchmark, wrap only the per-session terminal exchange with [profileVoiceExchange](../clients/dot_voice_profile.mjs) and pass its exchange to the existing pump. Take a snapshot after cleanup. The four numeric buckets separate page fragments, control replies, empty-payload pings and partial-response drains. Input and output count ASCII wire characters including framing. A ping can carry a useful response. Failures count rejected calls, excluding subsequent validation errors. Compare these timings to the host's read, verify, verify-to-result and report measurements on matched inputs. Never add overlapping intervals, persist raw frames or forward provider exceptions. This optional probe was tested offline and is separate from the pinned production modules.

### Completed hosted trial and limits

The December 14 follow-up used the same 25-second exchange and 30-second cleanup limits with an 18-minute synthetic test budget. The sealed eight-worker controller processed 1,210 seconds of continuous generated English from four repeated clips in 566.019 seconds (0.468 wall seconds per audio second). First simulated receipt took 127.879 seconds, last 564.948. All 20 arrived in order from 40 pages with 40 simulated authorization callbacks, zero gaps, observed overlap and clean exit. The 20 strict speech anchors matched. Normalized text matched the sequential controls on 16 parts. Four repeats of one clip produced 206 words versus 208. This measures neither exact parity nor word error rate.

340 data writes occupied 185.470 seconds in aggregate (p95 383 ms, max 23.415 s). 902 pings occupied 325.042 seconds (p95 305 ms, max 21.207 s). Both overlap recognition. First-result latency remains significant. Compare event-driven wake and adaptive ping timing against the same inputs before attributing potential savings. No live speedup, recognition quality on private material or WhatsApp delivery time can be inferred. The 45-minute boundary used sparse speech and separate simulated transport tests.

### December 14 · Startup timing follow-up

A later 0.0.249 owner invocation spent 13.145 seconds between the accepted start response and confirmation of the preflight notice. The interval from that confirmation to the first private audio request was **247.091 seconds**. The first complete part response followed 85.168 seconds later. These intervals use server response timestamps and subtract the first read's 11.656-second duration to estimate its arrival. They do not establish how much time went to client scheduling, code generation, the public fixture, recognition, media preparation or notice delivery individually.

The staged listener distinguishes synthetic fixture requests from generic calls. An accepted synthetic page produces a fixed `voice_fixture` state of `page` or `last_page`. Never treat it as proof of recognition or associate it with a specific owner's lease solely by timing. For an opt-in parallel read that still reports processing after the ten-second event wait, the candidate requests a one-second retry interval. The old value was ten seconds. This affects the wait between reads only. It cannot accelerate startup before the first request.

The same run returned nine ordered reports out of twenty before the controller returned a generic transport error. The first two reports were 93.414 seconds apart. Between release of the first part and the eighth report, 364.276 seconds elapsed and the 42 subsequent HA voice calls had 76.695 seconds of aggregate server time. External waits and local compute cannot be separated from these numbers alone. A global lease still had time left. The original slot deadlines and physical error were not recorded. The worker exited cleanly and the failure reply, reaction and lease release were confirmed. Do not replay the source. A missing executable path was corrected during the public check and the control phrase passed. This does not establish the cause of the later failure.

### Short-note renewal and staged transport

A short owner request spent 150 seconds between the confirmed preflight and the final failure response. No source read occurred. The responder attempted renewal with 222 seconds remaining and examined only structured fields. The automation library returns the JSON result in a text block. The original raw reply was unavailable, so this is a confirmed parser omission without evidence of a server denial. The public recognizer check took 9.489 seconds locally. Neither the elapsed setup time nor the failure measures recognition of the private note.

In a separate synthetic hosted trial, the staged Node controller accepted two of twenty simulated receipts. A terminal exchange took 32.437 seconds. The 25-second exchange limit and 30-second Node idle timer were both shorter than this delay. The supervisor did not confirm orderly shutdown. The revised local single-page fixture survived a 32.5-second artificial pause with one read, two checks, one report and a clean exit. The fixture simulates recognition. It does not establish the cause of the earlier production transport failure or a hosted latency improvement.

### Short-note live result after the renewal change

The first verified revision 75 owner test returned the same-chat transcript, completion reaction and release without any renewal. End-to-end latency from accepted start was **248.3 seconds for 11.85 seconds of audio**. This closes the renewal failure only. Rounded timings from the client and HA are shown below. They exclude delivery of the initial wake to the responder.

| Interval | Seconds |
| --- | ---: |
| Accepted start to preparation confirmation | 19.5 |
| Preparation confirmation to first private read request | 159.2 |
| HA read to available page | 9.1 |
| First page to recognition report | 44.7 |
| Recognition report to verified finish | 15.6 |

Only one part and one page were needed. The 44.7 seconds included three authorization checks and reporting. No inference-only measurement was recorded. The hosted cell measured 54.626 seconds from entry to first page including public proof, private launch and the read. This leaves about 114 seconds before cell entry after the notice. It includes orchestration and assembly, with no separate assembly timer. The public fixture worker took 10.735 seconds and private readiness took 10.210 seconds within the cell. No competing dense benchmark was running. Measure the entire interval again with the proposed preinstalled entry before claiming a speedup.

### Staged terminal response timing

With a synthetic worker and simulated authorization, the Node entry previously sent an empty response even when a callback would be ready on the next event loop turn. When only the worker can progress, the candidate now wakes the current response on the first callback or terminal result, within 200 ms. Partial input, pending hosted calls and ready output bypass that wait. Keep one terminal owner and all original deadlines.

The one-page fixture needed 6 physical exchanges versus 10 and the 20-part fixture needed 104 versus 183 on the local controller harness. With 300 ms of simulated response latency per exchange, one short test took 1.963 seconds versus 3.353 seconds using the previous Node entry. To repeat, run `DOT_TEST_RTT=1 node --test --test-name-pattern=11-second tests/single_app/check_voice_node.mjs`. This excludes live setup, ASR, HA and WhatsApp. The test does not establish a faster hosted run.

### Separate prepared-worker measurement

An isolated test of a prepared command reached the benchmark cell after 96.677 seconds including other queued work. From cell entry, the fresh public fetch and staging took 6.405 seconds. The separate sealed public and short synthetic processes then took 9.805 and 7.061 seconds. Their 23.271-second combined interval excludes the earlier queue, final provider polling and live authorization or delivery costs. The hosted caller cannot import a module from the private computer directly. Do not copy credentials into that computer to avoid the hosted boundary.

### Hosted transport follow-up

The isolated 20-minute 10-second generated test with the staged Node entry, 45-second physical budget and 80-second idle guard completed in 592.949 seconds. All 20 reports were accepted in order with matching digests, 40 reads, 40 verifications and no gaps. The median simulated read, verification and report delays were 1.901, 2.001 and 2.101 seconds. All 1,640 exchanges completed (p95 344 ms, maximum 8.006 seconds). Shutdown confirmed both child exits. A separate cancellation during a live terminal exchange waited for settlement and confirmed one stop and no reports.

The 20 speech anchors passed but four normalized transcripts differed from the serial controls. One contained 342 words against the control's 234. Neither count establishes accuracy without the known reference. No promotion. This run predates the staged callback timing and Python deadline changes. It did not test WhatsApp or actual long-message delivery.

### Fixed-temperature recognition candidate

A sealed comparison used the same 60.5-second generated English clip and verified the same cropped input for both settings. The four-seed trial's earlier 342-word outlier did not recur. The cause of that one result remains unknown. On the 232 fully spoken reference words, both serial runs had a 2.586% word error rate. The default took 72.734 seconds and the fixed zero-temperature run took 15.404 seconds. The latter retains beam size five, the same model, language, silence handling and shared transient recovery. It disables the recognizer's fallback to progressively higher sampling temperatures.

One eight-lane comparison with five copies of that clip and three controls took 189.080 seconds at default settings and 29.672 seconds at zero temperature. Four of five default copies and all five fixed-temperature copies matched the serial primary transcript. The three controls had equal or lower word error with the candidate. These are single ordered comparisons on synthetic speech. They exclude the WhatsApp path, hosted transfer and setup. Check sustained performance, end coverage and Hebrew before promotion. Grok's recognition provider is unchanged.

### Hosted fixed-temperature follow-up

The staged controller processed 20 minutes 10 seconds of dense generated speech in 270.308 seconds. It delivered 20 ordered simulated reports with 40 reads, 40 verifications and all 20 phrase anchors. First page took 12.412 seconds and first report 48.550 seconds. All 20 matched same-setting controls. Against the previous serial defaults, 15 matched exactly. The other five were repetitions of the same seed whose word error fell from 1.905% to 0.952%. The previously anomalous input produced 234 words on all five repeats. Terminal exchange count was 721, p95 384 ms and maximum 7.424 seconds. Both children exited cleanly. The earlier 592.949-second trial also used a different terminal adapter. This comparison cannot isolate each change's contribution.

The public control and 11-second English synthetic test under automatic language detection took 31.054 and 28.424 seconds separately, including the old ten-second launch yield. Cancellation confirmed one stop, zero receipts and both exits. Three separate admission-only trials using a [shorter yield](voice-progress.md#short-launcher-yield-candidate) returned complete readiness in 1.727, 1.708 and 1.709 seconds. Each stopped cleanly. The shorter yield cannot remove time spent before launch. No production latency, Hebrew recognition or private audio accuracy follows from these measurements.

### Hosted duration boundary and Hebrew comparison

The revised hosted transport carried exactly 2,700 seconds in 20 ordered parts with 40 reads, 40 authorization checks, 20 simulated receipts and no reported gaps. Each 135-second part contained two copies of a 60.5-second generated clip followed by 14 seconds of silence. Independent decoding confirmed both copies before recognition. The first report took 64.880 seconds and total wall time was 303.256 seconds. The guarded process shut down cleanly. All five repetitions of one input returned only one exact marker against a required minimum of two. Word count alone cannot establish whether speech was omitted. The duration and transfer check passed, while marker coverage remains unresolved.

Four blind results for a separate 13.82-second Hebrew TTS fixture were identical. Splitting on punctuation and hyphens yielded 29 reference words, with three substitutions (10.34% word error) and no insertions or deletions. This compares one synthetic speaker only. It does not establish general language accuracy.

### Reading the timeline

For an owner-initiated check, compare the accepted start, confirmed notice, entry into the retained controller cell, first private request, first ready page, first recognition report and confirmed finish. Keep host and server elapsed times separate unless their clocks have been reconciled. Subtract the initial read duration from its response time to estimate request arrival. The reported state alone can also represent a gap, a translation step or a stop.

The staged listener records only a fixed `report_kind` for each `reported` result. Count `recognized` toward speech coverage. Keep `gap`, `translating` and `stopped` separate. A missing or inconsistent part, digest, phase or action gives `unclassified`. No digest, message, part index or transcript is copied to the trace. Older logs lack this field. Use the hosted controller's confirmed receipts before drawing conclusions about older runs. A report cannot establish delivery of the final reply.

### Compact startup candidate

The [offline builder](../scripts/dot-voice-build/README.md) reduces the four pinned r77 JavaScript sources from 27,954 to 14,038 bytes before host bindings. The output SHA-256 is `72fff220b9832fd911c49032709eb79ae2c25b31d9ebc41a49a63796f5c8e30f`. The local suite passed 37 checks including source-only assertions. Hosted assembly time, transport and production timing remain unverified. The latest short trial stopped before admission and provides no measurement of the shorter launcher yield.

### Start admission diagnostics

The staged listener adds three markers to authenticated native A, native B and enrolled starts. Match the random HTTP request ID and monotonic elapsed milliseconds. No source identifier, caller arguments or reply content are included.

* `dispatch` follows authentication and request parsing, before the catalog call. A missing marker alone cannot locate a network failure.
* `catalog_returned` indicates a tool result, which may still be a rejection. An exception can go directly to the error response. Context attachment can occur after the catalog returns.
* `response` precedes the HTTP write. `write_returned` means the local write returned. `write_failed` means the write raised an I/O error. Neither proves the remote client obtained a usable receipt.

On the deployed 0.0.249 listener only finish had the dispatch marker. A missing start response on that version cannot establish whether the call reached HA. Queue reminders can repeat every 45 seconds until admission or expiry. Never infer a new invocation or retry a start from a reminder.

Dot independently reproduced the exact compact digest with its existing offline compiler. Ten alternating clean processes gave median synthetic startup checks of 95.9 ms for the full declaration and 94.0 ms for the compact declaration. The ranges overlapped. No reliable execution gain was demonstrated. Static embedding preserved the literal bytes offline, but the hosted cell has no verified build-time binding for these declarations. Do not hand-copy minified code or execute data as code. Keep this candidate offline. A hosted comparison requires a trusted static template or pinned callable with no arbitrary script input.

### Suppressing idle terminal exchanges

The staged Node proxy can wait on the outstanding MCP reply before polling the terminal while part zero is still being fetched or once the server confirms exactly one part. After 20 seconds it resumes reading with the original request outstanding. It never resubmits that request. Other parts can need verification during a fetch, so multi-part processing retains its concurrent reader after the initial release. Cancellation and lease timers remain independent.

An 11-second single-page synthetic peer, with 300 ms terminal delay and simulated read, verify and report delays of 1.9, 2.0 and 2.1 seconds, took 10.497 seconds before and 9.969 seconds after this change. Terminal exchanges fell from 31 to 6, including 26 and 1 empty replies respectively. Both cases requested one read, two verifies and one report. Run with `DOT_TEST_RPC=1 DOT_TEST_RTT=1 node --test --test-name-pattern '11-second' tests/single_app/check_voice_node.mjs`. This is transport timing only. It excludes model inference, initial admission and WhatsApp delivery. The deployed r77 launcher remains separate.

Dot Cloud independently compared the exact staged proxy against the prior candidate on a local raw terminal with sealed recognition, identical synthetic audio and simulated RPC delays. The 11-second test took 12.733 seconds versus 12.888 seconds and used 22 versus 219 local exchanges. Both recognized the expected marker. The separate public fixture took 14.414 seconds. Cancellation during the initial pending RPC left no children, no data reply and no recognition report, even after the delayed mock settled. Hosted admission alone took 1.720 seconds. The audio tests used a local adapter on the private cloud and exclude the hosted provider's per-frame latency and the time before the controller starts. The exchange reduction alone does not justify activation.

### Worker allocation for short recordings

The staged private worker uses the part count validated by the existing assembler before starting its model process. It creates at most one execution lane per part, bounded by the authorized window. A one-part recording with window eight needs one model worker thread and two one-way pipes instead of eight threads and sixteen pipes. The server window, per-page checks, CPU threads per lane, model settings, deadlines, authorization and ordered completion rules stay unchanged. Synthetic process tests cover 1, 2, 3, 8 and 9 parts at width eight, including slot reuse. The allocation count alone gives no latency or memory guarantee.

The same staged dispatch and write markers cover an explicit `preflight` on the three exact direct-audio operations. Only the fixed `voice_action=preflight` tag is emitted at dispatch. Check `voice_result` for the server's notice confirmation and the client for a usable receipt. A later successful finish cannot establish whether an earlier preflight reached the listener. On one hosted trial the start response took 633 ms and the failure reply request took 1,076 ms. In between, Dot reported a roughly 90-second failed preflight with no usable result. No intervening MCP response was visible on the deployed listener, while scoped typing calls continued. No speech processing took place.

The sealed private cloud comparison used identical 11-second generated input in five fresh processes. With window eight, two simulated authorizations and a single confirmed result, allocating one lane took 5.716 seconds versus 5.585 for eight. No single-note speed improvement was shown. Separate direct model instrumentation measured 5.524 seconds for eight one-thread lanes, 5.309 for one single-thread lane and 4.334 for one two-thread lane. All five transcripts matched exactly. The two-thread variant was an isolated experiment only. Memory usage was unavailable.

The next staged worker selects two CPU threads only when the verified part count is one. Every multi-part recording retains one CPU thread per lane. Offline process tests verify the exact model arguments, the original window and two authorization callbacks before each successful ordered result. The previous isolated timing above is a design input. The combined change still requires a matched hosted check.

### Revision 78 pre-cell failure

An owner audio attempt confirmed the preparation notice. Dot recorded 162.737 seconds from preflight return to retained-cell entry, followed immediately by a local source parity refusal. Complete file hashes on disk were correct. No public fixture, renewal, private audio, or recognition operation followed. The original failure reply and lease release were confirmed. The aggregate refusal did not identify a particular module. The [offline literal comparison](../scripts/dot-voice-build/README.md#full-literal-parity-diagnostic-for-r78) checks each static wrapper separately before executing any factory.

### 2026-12-14 · Short-note startup and fixed commands

The latest r78 attempt spent 162.737 seconds between the confirmed preflight return and retained cell entry. The literal check failed before public proof or private audio. No per-declaration mismatch was retained. Offline checks confirmed the source files and canonical spans pass, and one extra space inside a span can fail the comparison. The whole delay cannot be assigned to source assembly.

The [fixed-command candidate](voice-progress.md#fixed-commands-for-a-preinstalled-controller-offline-candidate) shifts orchestration to the sealed process. The static hosted peer measures 16,482 bytes versus 24,092 bytes for the original installed host and terminal source files, excluding shared startup and provider bindings on both sides. This is a code-size comparison. The local one-page synthetic controller test used six exchanges with injected provider and RPC delays, one read, two verifications and one receipt. The mock worker does no speech recognition. Measure dispatch, preflight, cell submission, readiness, recognition, acknowledgment and delivery separately before claiming a latency gain.

**Independent sealed check at e00ad020.** On the managed Dot Cloud, the fixed peer was built and invoked as an offline Node declaration. The wide public fixture took 14.940 s and the generated 11 s clip took 12.499 s, each with two simulated authorizations, one ordered receipt, the expected speech anchor and verified process exits. Cancellation during a pending mock read and denial during verification released no text or reports. The physical exchange was already settled for this cancellation. These local PTY checks exclude the hosted connector, wake, source assembly, and final delivery.

The hosted caller accepts raw source and exposes no verified way to bind the reviewed file as a static callable in the retained cell. A file read supplies data only. Keep the candidate offline until a trusted static cell template or a pinned callable with the original invocation callbacks is available. Do not use dynamic execution, pass credentials to a worker, or rely on model reproduction of the source.

**Post-review peer.** The revised static declaration is 17,050 bytes after adding pre-projection response checks and a final authorization check after process exit. The preceding sealed timing applies only to the earlier build. The 42 local authority, courier, controller and settlement cases included original-session preparation delay, denial before transfer, cancellation during exit and continued ordered delivery after a timestamped gap. No backend timing is implied.

### Hosted physical transfer check

For b1b5547b, the private cloud built the 17,050-byte peer offline, then used actual hosted terminal calls to a fresh sealed receiver. Each exchange checked sequence, frame size and digest. The receiver independently checked decoded size and digest.

| Synthetic payload | Data writes | Transfer including acknowledgments | Including readiness and exit |
| --- | ---: | ---: | ---: |
| 13,978 bytes | 1 | 1.090 s | 2.879 s |
| 196,608 bytes | 9 | 11.506 s | 13.289 s |

A corrupted digest was rejected with zero accepted frames, no resubmission and a confirmed exit. Both successful sessions closed cleanly. Select fragmentation by actual encoded frame size, never clip duration. These samples exclude connector page retrieval, authentication, controller preparation, inference and delivery. Do not add these samples to offline recognition results to estimate an end-to-end time.

The next integration needs a pinned executable wrapper supplying local callbacks and a trusted retained caller validating each current operation independently. Merely forwarding arbitrary child requests or credentials would violate the authorization boundary. Hosted physical transfer works separately. No supported direct executable binding or end-to-end hosted peer has been demonstrated.

### Combining archive verification

In the staged HA implementation, each eligible verification uses one account-local reader process for the two related queries. See [authorization boundaries](voice-architecture.md#staged-combined-archive-check). In 30 locally interleaved comparisons using a disposable synthetic SQLite fixture and fresh isolated Python 3.14.6 readers, the median for two process launches was 73.997 ms versus 37.579 ms combined. This Mac benchmark used the same operating-system user. It does not measure HA worker UID changes, connector delay, pre-cell assembly or speech recognition. Compare the actual server-side verification intervals separately after rollout.

### Matched short-note worker comparison

At 22688457 the private cloud tested the hardened 17,050-byte peer in four otherwise idle, sealed processes with a generated 13,978-byte, 11-second clip. The one-part setting was the only difference. Authorization and receipts were simulated locally. Each run had one read, two verifications, one ordered recognition report and one confirmed stop. All four raw and normalized transcript hashes matched.

| Run order | CPU threads | Total seconds | First grant to next verification request, seconds |
| --- | ---: | ---: | ---: |
| A1 | 1 | 13.301 | 4.154 |
| B1 | 2 | 11.348 | 2.488 |
| B2 | 2 | 11.419 | 2.542 |
| A2 | 1 | 12.834 | 3.921 |

Two threads saved 1.684 seconds on average across the integrated synthetic worker and 1.523 seconds between the grant and next verification request, including bridge handling. Keep two threads for the staged single-part configuration. These results do not measure attachment, hosted controller assembly, HA calls or WhatsApp delivery. After a separate simulated revocation immediately after verified process exit, the peer withheld the result despite an earlier mock receipt.

The trusted hosted caller must still validate commands, authority, deadlines and ordered receipts independently. A second local process cannot provide the caller's live authority. The observed host surface has no authenticated static template or version-pinned callable that binds those callbacks to the preinstalled peer. Do not promote by forwarding arbitrary requests or copying the controller into a new invocation.

### Installed service launcher checks

Commit c2bf5fcd uses the service runtime from 6f8140d2. The Linux test creates a private read-only Node copy with the same executable digest and defines clip boundaries in PCM bytes. The first fixture mistakenly passed 1,000 as an end byte offset for 32,000 bytes of PCM, so the duration check refused the result. No runtime integrity check was relaxed.

All six service launch tests passed on Linux. They include one local audio transfer through the real Node/Python bridge with simulated model inference, a stop during a pending read, a corrupt digest, bad startup parameters, writable or redirected model weights and source tampering. Both packaged CI architectures also passed. Production still needs independent service verification on the selected host, a current authorized caller and confirmed reply delivery.

### Private service trial on Dot Cloud

All five jobs passed at 9d5d5f0b. The seventh Linux launcher test feeds the official two-page synthetic sample through ten acknowledged fragments and the actual decoder, substitutes inference and checks the resulting phrase digest and final process exit.

On December 14 the same runtime from 6f8140d2 was staged separately on the approved cloud. The installer rejected a model directory containing an extra entry. The existing verified four-file view with identical model digests passed. Active files, automation and its MCP backup remained unchanged. The candidate keeps files installed between jobs. Each job starts an isolated process that shares one model across its parts and exits. The public check uses a separate process.

| Measurement | Seconds | Coverage |
| --- | ---: | --- |
| Fresh hosted public sample fetch | 7.105 | Two pages, 213,220 bytes, both page hashes and full hash |
| Hosted service ready | 1.713 | First call with 1,500 ms yield |
| Hosted terminal upload | 11.204 | Ten acknowledged fragments |
| Recognition through proof | 6.296 | Two checks, one report, expected phrase digest |
| Hosted close | 0.110 | Confirmed clean exit |
| Public check including fetch | 26.428 | Sum of fetch and 19.323 s launch through exit |
| Separate 11 s generated sample | 5.379 | Local cloud terminal including 0.678 s to ready and 4.330 s recognition with pipe handling |
| Separate cancellation | 0.655 | Pending synthetic read, zero reports and confirmed interrupted worker exit |

The short sample used simulated authority callbacks without hosted terminal round trips. The public result cannot authorize a private read. Neither measurement includes WhatsApp dispatch or delivery. A production caller must independently enforce the original owner, account, source, lease, ordered checks and receipt, without constructing the full controller by hand.

The subsequent hosted fixed-v1 trial used the same installed bundle and 13,978-byte generated sample. The retained cell verified all ten frames, one simulated read, two checks, one ordered report and the independent expected phrase. One stop confirmed all processes exited successfully. No drain or resend was needed.

| Hosted short trial | Seconds |
| --- | ---: |
| Coordination request received to cell entry | 82.509 |
| Cell preparation | 0.169 |
| Launch to ready | 1.709 |
| Launch to first read, including readiness | 2.758 |
| Page to first check | 1.119 |
| First to second check | 5.245 |
| Second check to report | 1.047 |
| Report to terminal proof | 2.095 |
| Close | 0.146 |
| Launch to exit | 12.411 |
| Whole cell | 12.580 |

The initial interval includes test-specific approval, context checks, environment transition and coordination. Timing does not isolate each contribution. The 12.411 s result excludes the separate public check, actual MCP authorization, translation and WhatsApp delivery. The synthetic sequence has a known single page. It cannot replace a live caller that validates variable responses and current access.

### Installed relay measurements

Dot independently verified all eleven pins from 83529014 in a second private directory. A single hosted cell used the real [installed relay](voice-progress.md#installed-relay-trial), sealed recognizer and the same generated 11-second input. The synthetic caller saw one read, two checks and one ordered report. All eleven physical frames and the normalized phrase digest matched. The stop confirmed peer, controller, worker and supervisor all exited successfully. No live account, private recording or assignment was involved.

| Interval | Seconds |
| --- | ---: |
| Coordination notice to cell entry including source review, staging and other work | 294.467 |
| Cell preparation | 0.233 |
| Launch to ready | 1.713 |
| Launch to first read including readiness | 4.963 |
| Page to first check | 1.118 |
| First to second check including recognition | 7.340 |
| Second check to report | 1.049 |
| Report to terminal proof | 1.048 |
| Close | 0.103 |
| Launch to exit | 15.622 |

The previous fixed-v1 sample took 12.411 seconds. The additional 3.211 seconds in this trial warrants an independent timing breakdown. Neither trial measured ordinary owner wake latency. This proves operation without recreating the full controller in hosted source. A fixed synthetic sequence does not prove the authorized production binding.

CI at 54d58a0d passed ten Linux service cases, including split frames, page continuation, cancellation and refusal of altered modules. A separate faulty-controller test caught a diagnostic race. Rejecting a premature report closed the local authority gate, so the monitor could emit a lease error before the original refusal surfaced. Revision 32edb743 preserves the specific refusal. Both local fault cases passed ten consecutive runs and all five CI jobs passed. The private trial used the earlier revision. The diagnostic change still needs hosted verification.

### Combined static caller rehearsal

On December 14 the private host verified all seven caller files from 751a275a and the separate retained 83529014 service. One static [synthetic command](../scripts/dot-voice-build/README.md#combined-synthetic-rehearsal) ran both checks. This avoided reconstructing the controller in the hosted cell. All five CI jobs passed for 751a275a. Fourteen simulated caller tests covered denied proof, altered bytes, cancellation, exit checks, expiry and one-shot delivery.

| Measured stage | Seconds |
| --- | ---: |
| Receipt to cell entry including source checks and environment transition | 120.221 |
| Staging caller | 0.337 |
| Fetching two hosted public pages | 4.901 |
| Preparing and verifying temporary public sample | 1.354 |
| Whole runner | 17.518 |
| Public recognition inside runner, 31 local frames | 4.770 |
| Short synthetic recognition inside runner, 7 local frames | 11.304 |
| Whole cell with cleanup | 24.250 |

The two recognition rows are included in the runner total. Both phrase digests matched. The 300-second mock lease covered one read, two verification calls and one report with simulated delays of 1.9, 2.0, 2.0 and 2.1 seconds. Both sessions and the runner closed cleanly. Revoking the mock scope after recognition prevented consumption. The temporary public input was removed.

This result measures real hosted public acquisition and two local private-cloud terminals. It excludes live authorization, provider round trips for private pages, WhatsApp delivery and translation. A synthetic-only program with two fixed input digests cannot be used as a live entry point. The original 120.221-second interval included installation work. Measure an already-installed routine separately. Before rollout the hosted caller still needs to supply authenticated original-fence operations to the service without passing credentials or storing private inputs.

### Already-installed caller timing

A second isolated rehearsal kept the same installed service and caller. Dot was already attached to the verified private cloud. There was no source fetch, installation, attachment or Mac execution in the measured interval. All timings are observations of one coordination request.

| From the authenticated test notice | Elapsed seconds | Interval seconds |
| --- | ---: | ---: |
| First verification tool submitted | 27.483 | 27.483 |
| Verification returned | 37.046 | 9.563 |
| Retained cell entered | 61.033 | 23.987 |
| Fresh hosted fixture acquired | 64.923 | 3.890 |
| Temporary public staging and checks finished | 66.198 | 1.275 |
| Runner returned | 85.177 | 18.979 |
| Cleanup confirmed | 85.366 | 0.189 |

The cell took 24.333 seconds. Inside the runner, public proof took 5.598 seconds and mock short processing took 12.263 seconds. These two intervals include service readiness. Both exact anchors and closures passed again. Mock revocation withheld delivery. No live account calls occurred. The pre-cell interval accounted for 71.5% of the observed wait. The 23.987 seconds between operations has no narrower attribution. A future hosted adapter should bring pin verification and independent public acquisition into one retained cell while requiring both checks before launching either process. Measure separate time to first tool, attachment, admission and final delivery on a real wake.

### Scheduling trial with overlapping checks

Using the same retained synthetic installation on December 14, the 1.452 s local pin check overlapped 1.451 s of the 4.128 s public sample fetch. The measured staging step took 0.582 s, runner 20.643 s and cleanup 7.376 s. The whole successful cell took 32.730 s. Both anchors matched and mock delivery was refused on revocation.

The total from coordination notice to confirmed cleanup was 270.335 s, including 237.605 s before that successful cell. The desktop was initially selected, reattachment took 4.120 s and the first preparation attempt used an incorrect path for the retained dependency index. It stopped before staging or running the service. Only the corrected attempt launched the rehearsal. This differs from the already-attached warm trial and does not establish a speedup. The [connected caller](voice-progress.md#connected-owner-caller-candidate) uses explicit private paths and requires host verification before launching the service.

### One-page terminal acceptance · December 14

The [personal SELF test procedure](dot-short-self.md) uses a fixed sequence of ordinary hosted tool calls. The installed controller stays pinned. No executable V8 module registration is assumed. The first test harness dropped digits when comparing a synthetic phrase. Its combined assertion failed. The corrected harness checked closure, identity and phrase separately and normalized standalone 7 to seven for scoring only. It did not change transcription output.

| da1b8201 caller and 83529014 service | Ready | Public proof closed | Launch to verified cleanup | Entire hosted cell |
| --- | ---: | ---: | ---: | ---: |
| English, 11 s generated note | 1.713 s | 16.350 s | 25.112 s | 28.365 s |
| Automatic language, same English input | 1.717 s | 16.633 s | 30.447 s | 33.029 s |

Both passed with a fresh two-page public proof, six ordered events, 14 physical data writes, one simulated read, two simulated authorization checks and one simulated recognition receipt. The terminal exited cleanly. The auto trial also verified that withdrawing permission after closure prevented delivery. The separate abort at the read boundary returned no text or reports and left no process. These measurements exclude WhatsApp admission, time before cell submission, live RPC latency and final delivery. They do not establish Hebrew accuracy. Two additional local regressions cover multi-frame 38,000 and 196,608 byte pages. All five CI jobs passed at 55b6e957.

### r79 first owner attempt · December 14

The actual one-time attempt consumed its marker and returned a failure receipt with the final reaction and lease release. No private audio was read. A same-budget diagnostic reproduced a pre-ready sealed attestation refusal. Two independent hash checks found a changed Python executable behind the original venv symlink. The version label had stayed the same. The previous generic exit cannot identify the original failing predicate. See the [latency investigation and proposed comparison](voice-latency-review.md). No long-worker rollout is part of this fix.

### Isolated short launcher recovery · December 14

A separate install of the same Python version used a regular executable from the [Astral release](https://github.com/astral-sh/python-build-standalone/releases/expanded_assets/20261211), with the asset checked against published checksums and the [version registry](https://github.com/astral-sh/versions). The runtime inventory covers regular files and symlinks. The 25 pinned dependencies were installed offline from verified wheels. The pre-interpreter check at `5825ed21` and bounded startup diagnostics at `e89a6d03` preserve the existing model and service. The cause of the earlier binary change is unknown.

At approximately 132 seconds remaining on a simulated lease, two independent automatic-language launches reached ready at 6.715 and 1.712 seconds. Public proof arrived at 27.976 and 22.952 seconds from launch. Both verified two public pages, digest and phrase, closed the public child, stopped before private input and left no process. Neither measured WhatsApp latency or verified a live transcript.

### r80 owner trial

The one-use trial consumed its own marker. The retired selector had no effect on this admission. Startup and fresh public recognition succeeded. Dot retrieved the scoped private response. Text and structured metadata agreed, canonical Base64 and decoded length checks passed, then a grouped private page check failed. No individual predicate was retained. No private bytes reached recognition, and no private verify or recognized calls ran. Cleanup, the same-chat failure receipt, check reaction and lease release were confirmed. No replay or rearm.

The [server](../whatsapp_mcp/voice_service.py) emits recognition progress at zero immediately after preparation, before the caller validates the first page. The [display code](../whatsapp_mcp/voice_stages.py) renders this as the beginning of part one. This explains the apparent start on the phone. It cannot attest a running recognizer.

The [one-page client](../clients/dot_voice_short.mjs) accepts an omitted gap count or zero. The staged server returns the gap count and a [renewed expiry](../whatsapp_mcp/voice_window.py). The [framing mock](../tests/single_app/check_voice_short.mjs) omits the count and reuses a fixed expiry. These differences are coverage questions, not an identified cause. A reviewed comparison should include an explicit zero, a refreshed server expiry with an unchanged local deadline, omitted continuation keys, and separate negative cases for timing, completion, type, offset, size and hash. Retain only bounded outcome labels and stage timings. Never log incoming audio, identifying data or raw responses. See [timing and plan](voice-latency-review.md#short2-timing).

## Hosted whole-note rehearsal · December 14

Staged `451d5e29` on the approved private host with the independently verified recovery runtime. The private application uses a local pinned copy of the public fixture and independently fetches its two current hosted pages. Those steps overlapped. The first synthetic note was 13,978 bytes long and used automatic language detection. One page, two mock checks, one mock report and a clean exit returned the expected normalized phrase with the real offline model.

| Stage | Observed seconds |
| --- | ---: |
| Initial integrity check, outside launch | 2.307 |
| Installed public proof and closure from launch | 10.211 |
| Hosted two-page check from launch | 17.006 |
| Private approval write through recognized event | 10.557 |
| Decoder within that interval | 0.094 |
| Model load within that interval | 2.651 |
| Recognition within that interval | 3.949 |
| Launch to verified cleanup, success case | 28.378 |

Do not sum the overlapping public proofs or add the decoder and model times twice. A separate cancellation at the verification request produced no grants, text or reports and left no worker. Its total time was 11.089 seconds. No live WhatsApp connector operation was included. This cannot predict the time spent waking the responder, checking a real owner request, making authenticated calls or delivering the final reply.

The five checks in [CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49344645227) passed including packaged x86 and ARM preparation. The Linux-only terminal cases exercised an 11-second and a two-minute recording through the job ledger with simulated speech output, refused access, a wrong report and cancellation during worker execution. The separately measured real model used the shorter synthetic input only.

### Stock-format hosted trial

Before r81 activation, the approved generated 11-second speech was re-encoded at the stock 24 kb/s setting. Its 34,071 bytes needed two terminal fragments but only one connector page and one recognition. The known phrase matched, both mock authorizations and one report succeeded, and cleanup confirmed exit 0. Launch to cleanup took 22.237 seconds. Public recognition and fresh connector checks overlapped at 10.219 and 10.124 seconds respectively. First private grant through recognized took 10.561 seconds, including 94 ms for decoding, 2.320 seconds for loading the model and 4.578 seconds for recognition. This is one rehearsal with simulated private calls, not a measurement from WhatsApp request to receipt.
