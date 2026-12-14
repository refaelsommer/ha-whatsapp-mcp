# Short voice rollback review · December 14, 2026

The development snapshot is preserved at `codex/archive-transcription-pilots-20261214`, commit `3bb8901ae39adf68e707bab500f3e4df1ce366fd`. The comparison baseline on main is `0ee07393f72d3e729521234cf25ac67878620777`. This review changes no app or responder behavior.

| Historical source | Evidence | Rollback decision |
| --- | --- | --- |
| Before 238d66bd, including 0.0.130 | The approved media reader provided audio blocks and a bounded 65,536-byte base64 option. No verified native transcript or delivery follows from byte access. | No confirmed built-in interpreter |
| 78fbd2c9, 0.0.241, immediately before 7ab46d3e | voice_transcription.py calls whisper_client.recognize. The decoder rejects over 300 seconds. | Wrong provider and cannot handle 5:15 |
| 812798e9, 0.0.243 | voice_audio.prepare passes downloaded PCM through pcm_parts and encodes playable clips. The hosted synthetic response lost its audio block. | Already splits audio and lacks a hosted listening pass |
| 0.0.244 and 0.0.245 | Structured transfer and a separate private recognition model. The successful nearly six-minute trial used 20 parts and delivered a translation and an excerpt. | Different mechanism and output |

See [the deployment record](multi-account.md#december-13-2026--direct-dot-audio). The separate 315-second synthetic Whisper test is not evidence of the remembered owner recording. The earlier operating rules describe intended behavior and cannot identify which engine produced that reply.

## Isolated checks

Extracted both historical app trees by commit with git archive. For 0.0.241 generated 24 kb/s constant-rate Ogg/Opus sine waves and used its actual FFmpeg decoder, replacing only the recognition call with a PCM length observer. For 0.0.243 exercised its original PCM splitter on synthetic mono silence and checked complete sample coverage.

| Seconds | 11 | 60 | 120 | 299 | 300 | 301 | 315 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.0.241 seconds reaching recognition | 11 | 60 | 120 | 299 | 300 | rejected | rejected |
| 0.0.243 parts | 1 | 4 | 8 | 19 | 20 | 20 | 20 |

No private audio, live tools or external recognizer were used. A native short-path restoration requires evidence linking a historical responder revision or supported built-in audio capability to a successful transcript. Check the exact native and portable versions separately. Before proposing any cutover, verify one-piece synthetic speech near both sides of five minutes, same-source reply and release, cancellation, changed quote and revoked scope. Keep account and permission checks intact. Native recognition and end-to-end delivery remain unverified.
