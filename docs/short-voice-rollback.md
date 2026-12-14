**Update for 0.0.250** · The [regular route](voice-progress.md#whole-voice-notes) supersedes the isolated server experiment below. Release and live acceptance are tracked in [multi-account](multi-account.md).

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

## Native input check and isolated one-note experiment

On December 14 the hosted public playback check returned text metadata and structured
base64. Two pages (196,608 + 16,612 bytes) matched all 213,220 bytes of the
repository wide Ogg fixture. Dot independently verified both page digests and
the file digest, then returned the assembled Ogg through the hosted audio helper.
The runtime reported “audio content omitted because you do not support audio input”.
This finding applies to the hosted responder. The separate voice-call frontend
was outside this check. There is no evidence that rebooting would add this input.

On branch codex/dot-native-short-note, prepare_single_note is an unregistered
experiment. It uses the existing decoder and one bounded encode. The 1 MiB
container budget covers 300 seconds of 24 kb/s audio and framing. Existing
part limits and all tool routes remain unchanged.

Run python3 -B tests/single_app/check_native_note.py with FFmpeg. Repeated
public speech at 11, 299 and 300 seconds survived byte pagination and decoding
with the expected sample count. The 301-second input was rejected. A simulated
host checked one callback, original-chat delivery of mock text and language,
missing recognition, cancellation, changed quote/chat, generation and lease.
These checks do not exercise live authorization, actual language or transcript
quality, or a delivery receipt. No Whisper fallback was used.

Keep main and live instructions unchanged pending a supported audio input on
the actual hosted responder and a blind full-speech test. No historical native
or portable restoration candidate has been established.

## Isolated local recognition follow-up

The December 6 record in c7088bc0 documents Dot-local Faster-Whisper 1.2.1
with the tiny model for a 20,329-byte Ogg document. The December 13 exact
315-second entry was synthetic. Neither identifies the provider of the owner's
recalled 5:15 reply. The later private model below is a different configuration.

The isolated follow-up uses the existing Dot cloud model only. No HA Whisper,
download of weights, worker fallback or production change. The adapter at
ffdb469a derives from 7d513a4c with just the size and duration ceilings changed
to 1 MiB and 300 seconds. Run the following in a checkout with Python and FFmpeg.

```sh
python3 -B tests/isolated-note/check_adapter.py
python3 -B tests/single_app/check_native_note.py
python3 -B tests/single_app/check_voice_audio.py
```

The first check exercises the actual page assembler and FFmpeg decoder with
a mock model. It checks the 301-second refusal twice, including a false declared
duration of 300 seconds. The other checks cover the simulated owner route and
the original voice transport. These tests cannot establish speech quality.

For the separate synthetic Linux run use the retained 83529014 sealed service
and its verified recovery manifest. Check the existing worker SHA-256
`6b7cf5f3530e34e280317852de46b0947115c0730264cf2523aca83e1c02e94c`.
It loads Systran/faster-whisper-small at 536b0662742c02347bc0e980a01041f333bce120,
Faster-Whisper 1.2.1, CPU int8, two threads, one worker, beam five, temperature
zero, no VAD or previous-text conditioning. Its language is auto. One whole
input goes to one transcribe call. Internal decoder windows are not jobs.

Use a disposable 0700 app directory containing only the two adapter modules,
note.sha256 and the repository's whatsapp_mcp/audio_check_wide.ogg. Use the
retained 7d513a4c launch-note.sh (SHA-256
`cdf10b4b84016851393d02f0dd2be80c02c12b922976bbda917d6dd42d895abb`)
on an isolated PTY with fresh synthetic expiry and nonce.

```sh
/usr/bin/env -i /bin/sh "$GATE" "$PYTHON" "$PYTHON_SHA" "$SERVICE" "$MANIFEST_SHA" \
  "$APP" 6694ff873eb931ee7cea652d628447c08061737aee1891a007e7ae844bcc72b4 \
  "$MOCK_EXPIRY" auto "$NONCE"
```

Keep the known public check in a separate child. Supply synthetic Ogg pages
only in response to ready/next. Match both authorizations and the single
recognition report by digest. Require done, closed and process exit before
mock delivery. No live connector or secret belongs in this harness.

### December 14 isolated managed Linux result

PASS at ffdb469a. The existing sealed small model ran real inference. Each
accepted note used one fresh prewarmed child, one recognition job, two mock
verifications and one mock report. The public proof used its own child.

| Input | Bytes / pages | Control | Mock transfer | Model | Decode | ASR | Grant to recognized | Total |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 11 s | 34,071 / 1 | 5.034 s | 2 ms | 2.141 s | 97 ms | 3.846 s | 6.151 s | 11.231 s |
| 300 s | 923,324 / 5 | 5.153 s | 19 ms | 1.524 s | 624 ms | 36.619 s | 38.769 s | 43.984 s |

The short output “The green bus arrived at 7 o'clock.” matched after
normalization. The longer English fixture contained approximately 151 seconds
of speech distributed across 300 seconds. Reference and output each had 507
words with six edits (1.183% word error rate). All seven anchors matched,
including “The silver lantern waits by the garden gate” and “The golden apple
marks the final line.” The 301-second case stopped on part_end_ms before any
private grant, inference or report. All children were reaped. All 12 local
regression tests passed. No separate warm/cold comparison, continuous five
minutes of speech, Hebrew, real download, WhatsApp receipt or live latency
was verified. Production remains unchanged.
