# Recording progress on Dot

**0.0.246 opt-in controller.** This requires a new server schema and a matching Dot controller. [The legacy 0.0.245 flow](message-fidelity.md#transcribe-a-voice-note) measures complete parts released to Dot. That accounts for the initial silence during preflight, download and encoding. A 100% transfer can precede recognition. Grok continues to receive paged text from HA Whisper.

## One notice in the request language

See [service boundaries](voice-architecture.md) for the shared lifecycle and private recognition providers.

The owner’s verified new or edited message sets the language after removing the configured invocation name. A tie, missing text or reaction uses the chat language supplied to the accepted start. Keep this selection through every edit. A Hebrew request for an English transcript displays Hebrew progress. An English request for a Hebrew translation displays English progress.

| What the owner sees | Exact trigger and unit |
| --- | --- |
| 🤔 | HA accepted the invocation. Dot still needs its private runtime preflight and an authorized audio job. |
| Downloading audio… | First authorized staged job, before waiting on the worker. No percentage during upstream retrieval without a trustworthy total. |
| Downloading audio… 53% | Bytes written from the worker response divided by validated Content-Length. No upstream WhatsApp server percentage is available. A missing or invalid length stops the read safely. |
| Decoding audio… | Body complete. HA inspects the single audio stream and prepares PCM. |
| Splitting audio · part 2 of 15 · 13% | Two independently encoded parts. The denominator comes from decoded sample count, with up to 20 parts. Round down. |
| Starting transcription · part 1 of 15 · 0% | The prepared parts are available. No part has been reported recognized yet. |
| Transcribing · part 2 of 15 · 13% | Dot reports the second fully recognized part. Completion is by ordered part count, not elapsed time. |
| Translating… | Optional explicit handoff after all recognition reports, when translation starts. |
| Final response and ✅ | Use the original finish operation. Verify the final receipt, reaction result and lease release separately. No progress edit claims delivery. |

Keep the initial send and all edits bound to the same approved origin, quote and receipt. Byte updates cross 5-point buckets and may skip values. Do not send a second notice on a missing receipt, expired edit window or ambiguous edit. The final authorized reply can still report the outcome. Inspect only fixed `voice_notice` categories. Never log content, raw errors, identifiers or credentials.

## Controller contract

1. Verify the [direct audio prerequisites](message-fidelity.md#direct-listening-on-dot). Only proceed when the matching account-qualified `get_invocation_audio` advertises the staged fields. Maintain the accepted account, generation, event, chat, source ID, token and epoch on every call. HA rechecks visibility, Read or Write, worker identity and the active owner. Continue using the same approved source for every part.
2. Add `progress_action="read"` on every chunk request starting at zero-based part 0. Follow the returned offsets in order. Poll only an explicit processing result after the returned delay. Never mix staged and legacy reads. Check lease expiry before each operation. The sliding five-minute lease stays inside the absolute one-hour voice window. Never reclaim an expired invocation.
3. Use [the offline worker](../clients/dot_voice_worker.py) only inside the verified private Dot cloud with network egress disabled. Install the matching dependency-free `voice_pipeline.py` beside the Dot helper on its private host. Restore the authenticated setup manifest, dedicated four-file model directory, pinned weights, dependencies and FFmpeg first. Use an importable Python entry point guarded by `if __name__ == "__main__"`. Run the synthetic preflight first. Create one Session per invocation with the absolute model path, verified file hashes and optional spoken language. Pass the ordered in-memory structured chunks for one part to `submit(chunks, lease_expires=expiry, authorize=check)`. Use the latest verified expiry and recheck the exact original authorization through the callback. Keep the private process and returned handle alive across yields. See [waiting and recovery](#waiting-and-recovery). Never expose bytes in logs or shell arguments.
4. After successful integrity checks, decoding and completed local inference, report `progress_action="recognized"` with the same fence, zero-based `part` and `part_sha256`. Omit byte offsets and limits. Require `state="reported"` before advancing. HA verifies the exact fully released part and order, computes the percentage and sends no audio on a report. The recognition signal comes from Dot. A digest cannot independently prove speech recognition or accuracy.
5. After any permitted local recovery, if transfer, decoding or recognition stops conclusively with a known matching digest and valid lease, report `stopped` with that part, digest and the limited `failure_stage` value `transfer`, `decode` or `recognition`. No advance, replay, alternative account or external service. In the final authorized reply, label partial coverage using only completed parts and actual decoded duration. If the report outcome is uncertain, never replay it. For translation report `translating` once using the last part and digest, only after all parts succeeded.
6. End the original invocation once and reconcile any uncertainty using its receipt. Delete temporary state. No transcript or media belongs in setup backups.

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
