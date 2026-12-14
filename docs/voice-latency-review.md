# WhatsApp voice latency review · 14 December 2026

**Current finding.** [Synthetic dispatch and worker measurements](voice-performance.md#short-note-startup-evidence) confirm that the private model can warm before audio arrives. The largest observed delay was before the private program could run. Prioritize a trusted first-action handler over further model or segmentation tuning for short notes.

**Updated after the design discussion.** The first three trials are closed. The separate [stock r82 pilot](multi-account.md#r82-short-note-cutover) was verified at cutover for one fresh note. [NOTE1 timing and next design questions](voice-performance.md#note1-owner-result--december-14) cover dispatch, host entry and model warmup. The owner selected the [whole-note approach](voice-whole-note.md) for short speech first. Keep one recording, one download, one authorized job and one model per private job. Use a complete note for short speech. For long speech, compare a single logical recording processed sequentially and in local batches against today's individually prepared parts. Keep transfer limits independent of how the recognizer splits speech. No change to the long route is part of the short trial.

## Baseline immediately before long recordings

The comparison window is December 9–13 before the December 13 21:17 Israel change in commit `7ab46d3e`. Its immediate parent `78fbd2c9` was 0.0.241. The separate December 6 fixture is too early for this comparison.

- The [contemporaneous guide](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/78fbd2c9/docs/dot-operating-guide.md) directed ordinary supported Hebrew and English requests to the account-qualified transcription endpoint. The [implementation](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/78fbd2c9/whatsapp_mcp/voice_transcription.py) decoded the original attachment once, allowed up to 300 seconds, and submitted the complete PCM to one HA recognition call. Repeated authorized requests could return cached text within four hours. The [documented limits](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/78fbd2c9/docs/message-fidelity.md) included a 2 MiB encoded worker response ceiling. The new paired reply-only path did not support this operation.
- A separate older direct-media option used scoped access and cloud-local recognition, with a 64 KiB inline base64 fallback. This cap cannot be translated into a fixed duration independent of codec and bitrate. A small earlier fixture does not establish how the owner's one- or two-minute messages were processed.
- The [hosted acceptance records](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/78fbd2c9/docs/hosted-permission-checks.md) separate a verified Grok result from Dot's configured behavior. The presence of a tool or an instruction is insufficient to attribute a specific successful Dot request to that recognizer.

The independent archive review found a December 8 responder rule specifying HA Whisper followed by AI cleanup. No available sanitized record linked a successful December 9–13 request to all three of duration, provider and reply time. Treat the owner's experience as the baseline to recover. The historical rule explains a simpler design but does not prove which engine served those notes.

**Alternative worth comparing first.** Keep the simple interface from that release. A short request should submit one original authorized recording to a private Dot recognizer, get one transcript and send one verified reply. Retain validity checks inside the service, avoid re-encoding compatible Opus, avoid a progress job for short audio if the owner prefers, and route longer work to a separate scheduling policy only when warranted. This is a proposal. Do not restore the old HA recognizer for Dot, reuse broad media permissions, or infer that a single authenticated call already exists on the current host.

## What the owner is waiting for

Start timing at the owner's **reply requesting transcription**. The gap between sending the audio and asking for its transcription is human time. End at a confirmed same-chat transcript reply. Measure time to first visible progress separately. A provider receipt establishes submission, not the instant a device displayed the message. Record the device display time separately if offered.

| Observed stage | Duration | What it explains |
|---|---:|---|
| r79 Slack receipt to start call | 17.831 s | Wake and dispatch, with no finer breakdown |
| Start call to HA acceptance | 12.565 s | Connector and admission combined |
| Acceptance to confirmed preparation | 77.046 s | Includes revision, scope and one-use journal work. Preflight itself took 10.612 s |
| Preparation to local launch | 82.5–98.7 s | Residual from the observed launch bracket. No precise split between host orchestration, validation and public fixture fetch |
| Slack receipt to local launch | 189.9–206.1 s | Cumulative. No private audio had been read |
| Earlier successful r75 test, acceptance to reply | 248.34 s | A different live attempt with one read and one part |
| Staged r79 automatic language trial | 33.029 s | Synthetic cell only. Public proof closed 16.633 s after launch. Authentication and reporting were simulated |

The r79 attempt ended with a failure notice. The receipt does not establish transcript delivery. A later isolated reproduction found a changed resolved Python executable despite the same version label. The original process emitted no diagnostic stage. This is strong evidence of a launch blocker but cannot retroactively identify its exact exit check. Timing and correctness are separate issues. See the [test evidence](voice-performance.md#one-page-terminal-acceptance--december-14).

## SHORT2 timing

One owner trial with an 11-second note. Values are rounded, relative to the first Slack receipt. Delivery from the phone to Slack is unmeasured. The last row is a failure receipt.

| Milestone | Elapsed | Since prior milestone |
|---|---:|---:|
| Dot called start | 54.2 s | 54.2 s |
| HA accepted | 61.5 s | 7.3 s |
| Preparation notice confirmed | 107.4 s | 45.9 s |
| Private host stage entered | 162.8 s | 55.4 s |
| Runtime ready | 169.6 s | 6.8 s |
| Public recognition proof complete | 185.8 s | 16.2 s |
| Private read | 191.6 s | 5.8 s |
| Failure reply receipt | 215.7 s | 24.1 s |

About 75% of the measured wait elapsed before the host stage began. This includes dispatch, admission, progress and orchestration. The split between necessary and avoidable time is unknown. The [private response failed validation](voice-performance.md#r80-owner-trial) before private recognition. No duration for transcribing this note can be inferred. The public proof took 23.0 seconds from host entry, including readiness.

**First design decision.** Compare the current general responder with a dedicated, already installed private voice service receiving one scoped job. Verify that the approved platform can actually bind it to the original authorized request without composing an executable controller on each wake. If the same wake and handoff remain, replacing the recognizer alone leaves the largest measured intervals intact. Separate the fixed cost of the one-use trial from normal processing. For a short note, show preparation until the private worker actually accepts it. A single final transcript can replace intermediate percentages. All are proposals for review.

## Four distinct kinds of splitting

1. **WhatsApp download.** [decoded_stream](../whatsapp_mcp/voice_transcription.py) retrieves one attachment and decodes it once on HA. [prepare](../whatsapp_mcp/voice_audio.py) then encodes separate Ogg/Opus files. All must be prepared before this implementation returns the tuple. Dot performs speech recognition privately. Grok has a different provider.
2. **Transport.** A connector page carries at most 196,608 bytes. The terminal accepts 32,000-character data fragments. [Base64](https://www.rfc-editor.org/rfc/rfc4648.html#section-4) turns three bytes into four characters. One full page needs at least nine such writes. Each is separate from speech recognition. At the configured 24 kb/s, 19:36 of speech is about 3.53 MB of payload before container overhead, requiring at least 18 pages even as a single stream. For 45 minutes it is about 8.10 MB and at least 42 pages. These are estimates, not measured original file sizes. One file does not imply one call.
3. **Recognition.** The current duration calculation already gives an 11-second note one part. Longer examples can reach 20 parts. A single private session loads one model shared by its lanes. A separate synthetic check has its own process. [OpenAI's Whisper implementation](https://github.com/openai/whisper#python-usage) accepts a whole file and uses 30-second windows internally. Removing application-level cuts does not remove those windows.
4. **Progress.** A 5-point edit interval need not force 20 audio slices. Measure trusted source bytes for download and verified successful audio duration for recognition, count gaps separately, and preserve actual order in the output. Signal translation independently when requested. Never count an in-flight segment, silence removal, a page transfer or an unconfirmed report as completed speech. This duration-based approach would require revising the existing part-count receipt contract.

## Evidence from transcription specialists

| Evidence | What it means for this system |
|---|---|
| [Hugging Face long-form guidance](https://huggingface.co/openai/whisper-large-v3#chunked-long-form) describes a sequential accuracy baseline and overlapping chunked processing for a single latency-sensitive long file. | Test both. Its large-v3 guidance is not a measured optimum for the smaller multilingual CPU model here. |
| [WhisperX, Bain et al.](https://arxiv.org/abs/2303.00747) uses speech detection and merging to enable batching and reports gains in its own evaluation. | Test speech-aware boundaries on long notes. Include quiet words, numbers and pauses. Avoid adding forced alignment when only a paragraph transcript is needed. |
| [Faster-Whisper CPU benchmark](https://github.com/SYSTRAN/faster-whisper#small-model-on-cpu) reports 102 s sequential and 51 s with batch size 8 on 13 minutes of audio using small INT8 and beam 5 on an i7-12700K, with RAM rising from 1,477 to 3,608 MB. | Batched inference can trade RAM for time. Eight batched inputs and eight independent worker threads are different experiments. Neither benchmark includes WhatsApp or this cloud. |
| [Pinned Faster-Whisper 1.2.1 source](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py) enables voice activity detection by default for batched inference. | Compare matched segmentation and decoding parameters first, then vary speech detection. Include the time to consume the entire returned iterator. |
| [CTranslate2 CPU guidance](https://opennmt.net/CTranslate2/performance.html) discusses INT8 and the combined thread count relative to physical cores. | Keep current precision for the baseline. Measure actual CPU quota and peak memory. A prior four-thread test was slower than two. Do not assume every visible CPU is available. |
| [Whisper-Streaming, Macháček et al.](https://arxiv.org/abs/2307.14743) evaluates low-latency incremental recognition of arriving speech. | Our input is already recorded. Optimize time to final text before introducing speculative partial transcripts or re-decoding. |
| [FFmpeg streamcopy](https://ffmpeg.org/ffmpeg.html#Streamcopy) allows compatible compressed packets to pass without re-encoding. | Test direct transfer of validated supported voice notes or remuxing where compatible. Preserve bounded sandboxed decode, type/stream checks, duration, integrity and authorization. An original high-bitrate source may cost more to transfer. |
| [whisper.cpp Apple hardware support](https://github.com/ggml-org/whisper.cpp) includes Metal and Core ML. | A fast Mac observation deserves a matched comparison. Hardware, model, language, initial load and delivery path are unknown for that observation. No Mac recognition is proposed. |
| [HebDB research](https://arxiv.org/abs/2407.07566) addresses spontaneous Hebrew speech. | A generated English phrase cannot establish Hebrew accuracy. Include independently reference-transcribed, permitted Hebrew speech and code-switching. Do not bring in outside audio without reviewing rights and scope. |

## Proposed decision sequence

1. **Owner trial completed without a transcript.** The timings above cover the observed portion. A future benchmark would need arrival, admission, notice, host attach, checks, public proof, first actual byte, final byte, decode, inference, each verification, report, render and receipt. Log duration, stage, counts and safe failure categories only. Use one monotonic clock per process and correlate boundaries with uncertainty. Do not sum overlapping stages. Keep one-use test overhead visible.
2. **Stop and review with the owner.** Decide what latency and accuracy are acceptable for short and long notes before further implementation. The preferred starting point is a single fixed call on the approved private cloud if the host supports it. Check for a trusted persistent installation and parallelize independent read-only prerequisites. Keep current fresh proof and all authorization checks unless their replacement is separately reviewed. Compare an installation check at deployment plus a lightweight per-request integrity check only as a proposed alternative. No reuse of an invocation token or an audio session.
3. **Compare transport independently.** Hold model and PCM fixed. Compare today's re-encoding and per-part release to one logical compressed stream over bounded pages. Count actual bytes, physical writes, authorization calls, waiting, overlap and cleanup. Check the smallest note first. One logical stream requires a reviewed way to verify and revoke access throughout transfer. It cannot be enabled by concatenating current containers or skipping per-part checks.
4. **Compare recognition independently.** Test the current worker, one whole-file sequential call, and one whole-file batched call at widths 2, 4, 6 and 8 as memory allows. Measure cold and warm starts separately, randomized repeated order and no competing workloads. Include short, dense 20-minute and actual 45-minute controls, sparse speech, Hebrew, English and mixed speech. Check beginning/end and boundary words, names, negations, numbers, omissions, repetitions, language detection, word error rates and translation fidelity. Preserve timestamped partial gaps and cancellation. A previous 45-minute timing test passed transport but missed an exact phrase marker, so duration support alone is insufficient.
5. **Choose by final delivery.** Compare median and tail time from request to receipt, first useful visible update, failure rate, CPU seconds, peak memory and quality. Publish individual observations for small samples rather than claiming reliable tail percentiles. Reject any design that loses scope, increases omissions, reports false completion or duplicates delivery. Keep the existing release recoverable until a new owner trial succeeds.

The fastest architecture for this host is still unmeasured. The evidence favors eliminating repeated setup and excessive transport calls first. The likely long-note candidate is one recording delivered once to a private session with local batching. An actual matched comparison must decide.
