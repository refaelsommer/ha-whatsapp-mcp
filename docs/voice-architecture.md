# Voice service boundaries

## Optional whole recording

The [early preparation candidate](voice-whole-note.md#early-preparation) makes the host responsible for prompt dispatch, the responder lease, final delivery and reconciliation. The existing HA job registry owns preparation, cancellation and bounded retention. The sealed, per-invocation recognizer owns model loading and decoding. A private worker can load weights while waiting for an authorized handoff. It cannot invoke account tools or request additional media.

[Whole-note intake](voice-whole-note.md) keeps the same authorized owner route, worker job registry, part digest and report ledger. For an explicit staged whole read only, HA can return a single recording of up to 120 seconds. Compatible mono Opus is remuxed without source tags and compared sample for sample. If that check fails, HA encodes once from the validated PCM. Transport pages never select recognition boundaries. The private [entry](../clients/dot_voice_note.py) checks the envelope before passing the complete in-memory recording to [one recognizer](../clients/dot_voice_whole.py). Each worker is disposable, with no network, credentials, messages or account state. Host authentication and delivery stay outside it. The ordinary long-note policy is unchanged.

For Dot 0.0.248, [verify the private session and optional larger audio pages](voice-progress.md#private-session-speedup) before enabling them. Use one model per invocation and close it on exit.

## Existing implementation

The transcription service is a set of functions and one shared job registry. [Startup](../whatsapp_mcp/run.py) calls [`ServicesProvider.create`](../whatsapp_mcp/services_provider.py), which builds [`Workers`](../whatsapp_mcp/workers.py). Each Workers instance owns one [`voice_service.VoiceJobs`](../whatsapp_mcp/voice_service.py) shared by its account routes. There is no separate `TranscribeService` class in this implementation.

| Boundary | Responsibility |
| --- | --- |
| HA owner entry | [`paired_audio.execute`](../whatsapp_mcp/paired_audio.py) handles native and enrolled accounts. It binds the exact approved quote or audio reaction to the current owner, account generation, event, chat, source and lease. |
| HA orchestration | `voice_service.transcribe_authorized` rechecks worker identity, attachment visibility, standing media permission and invocation access. `VoiceJobs.read` serializes account work. [`named_chats`](../whatsapp_mcp/named_chats.py) uses a separate authorized archive path with its own cache. Invocation work stays outside that cache. |
| Grok recognition | [`voice_transcription.transcribe_stream`](../whatsapp_mcp/voice_transcription.py) decodes and splits audio. [`whisper_client.recognize`](../whatsapp_mcp/whisper_client.py) calls HA's Wyoming Whisper service. Grok receives text pages. |
| Dot transport | [`voice_audio.prepare` and `chunk`](../whatsapp_mcp/voice_audio.py) decode and encode independent Ogg/Opus parts on HA and release bounded chunks with hashes. Dot never calls HA speech recognition. |
| Dot recognition | The [private helper](../clients/dot_voice_worker.py) runs exclusively in Dot's verified offline environment. One `Session` per invocation verifies chunks, decodes each part and runs pinned Faster-Whisper. `submit` returns a `Pending` handle. Poll the same handle until a `Result`, allowed `Gap` or terminal `Failure`. The helper has no messaging authority. |

See [deployed behavior](message-fidelity.md#transcribe-a-voice-note) and the [staged progress protocol](voice-progress.md). In 0.0.246, `VoiceJobs.report` validates ordered Dot reports through `voice_stages.Recognition`. HA can verify the released digest and sequence. Dot attests to recognition. Only the original invocation finish and its receipt establish delivery.

## Bounded concurrency in 0.0.249

HA owns the release window and per-part digest ledger. Only a matching contiguous report moves the commit cursor. The [parallel session](../clients/dot_voice_parallel.py) runs on Dot and has no network or WhatsApp authority. It reuses the same `voice_pipeline.process_one` attempt, authorization and gap policy as the serial path. Its shared child belongs to one invocation. Close it and discard outstanding results on cancellation or uncertainty. Grok continues to use its own provider.

The [duplex controller](voice-progress.md#private-duplex-controller) must service authorization requests independently of `poll()`. The poll timeout limits waiting for computation. Once the next result is ready, release waits for fresh authorization within the slot deadline. Blocking the only callback handler in that poll could stall until expiry. Bind each callback to the exact part and digest and enforce a bounded RPC timeout. The [bridge test](../tests/single_app/check_voice_parallel_bridge.py) exercises this separation and shutdown during an outstanding authorization. See [the negotiated protocol](voice-progress.md#parallel-recognition-candidate).

## Shared lifecycle in 0.0.246

[`voice_pipeline.TranscriptionPipeline`](../whatsapp_mcp/voice_pipeline.py) defines the portable contract for HA's `voice_transcription._recognize` and Dot's `Session`. Each host creates its own pipeline. Only this dependency-free module travels with the Dot helper. Keep the helper, model and inference dependencies out of the HA image.

| Type | Meaning |
| --- | --- |
| `Part(index, total, start_ms, end_ms, digest)` | One ordered part with its source boundaries and content identity. |
| `Attempt(text, samples, language)` | Output from the host's own speech recognizer. Keep private text out of diagnostics. |
| `Pending` | In-flight work. A short wait ending does not authorize another submission. |
| `Result` or `Gap` | A successful part or a known missing interval. Keep later text in order and disclose gaps. |
| `Progress` | Coverage of recognized parts. A gap advances sequence without increasing the success count. |
| `MeasuredProgress` | Downloaded bytes, prepared parts or recognized parts with their own denominator. No delivery claim. |

Keep account credentials, storage, decoder processes, recognition backends and network calls in host adapters. Reuse the HA provider's job registry. Recheck authorization before every read, report and release. Keep the request language separate from the spoken language and translation target. Translation and the single final reply belong to the responder. Test both adapters against stale leases, late completion, incomplete coverage and receipt uncertainty before deployment.

## Staged combined archive check

For a Dot invocation with an explicit progress action, the initial source selection still resolves the current authorized quote or reaction. On each subsequent service check, the existing account-local reader uses one SQLite transaction for the original invocation and the selected attachment's visibility. The attachment ID is internal and comes only from that initial selection. The source verifier rechecks the event, author, chat and current quote or target. A changed selection, inactive owner or changed generation prevents use of the observation. Keep both standing permission checks around the operation. There is no result cache or reused grant.

The reader only returns an internal media kind alongside the existing verification. Missing, expired or deleted media is unavailable. The service still enforces the audio/document requirement. Other source checks and progress notice checks keep their own checks. Grok, ordinary archive requests and unstaged reads retain their existing paths. No public argument or response change.
