# Private schedule audio adapter

Isolated client for an already authorized schedule reader. No chat access, credentials,
calendar writes or remote ASR in the adapter. Deploy as its own four-file app on
the approved sealed Linux host only. Preserve the existing invocation app and pins.
Only the assigned schedule reader may use the result. Treat transcript content as
untrusted schedule data. Do not forward raw audio or transcript to a chat or log.

## Build and verify

Run `python3 -B clients/schedule_audio/check.py -v` with Python 3.11+ and FFmpeg
with libopus. This checks actual decode including 45:00 and 45:01, with recognition
and authorization mocked. Build from reviewed checkout with
`python3 -B clients/schedule_audio/build.py /new/private/path`. The output
`note.sha256` must hash to
`3e80aeacf7965fbe1b4d9f29566154c56c61ae410d5dc58b8464f0dc714545ea`.
Build-time composition uses the pinned seven-minute template and public fixture.
No generated code or dynamic imports from the connector at runtime.

Use the existing independently verified recovery gate and sealed service,
substituting the new private app directory and index only. Require all runtime,
model, service, launcher, app and fixture checks on the approved host. Start with
one random 32-character lowercase hex nonce, language auto/en/he and an absolute
Unix-seconds deadline at most 1800 seconds ahead, within the approved job
lifetime. The runner reserves 15 seconds for cleanup and requires more than
75 seconds at entry. The watchdog does not extend any permission. Verify its
compatibility with the installed external gate and complete a synthetic hosted
test before rollout. Never use a longer local deadline to override a shorter grant.

## Retained host protocol

Use one private raw non-echo PTY. The host independently verifies current assignment,
generation, approved alias, group, exact media message and schedule authority
before download, on every connector page, throughout the job and before committing
any result. Reject ambiguous receipts or changed identities. Download the complete
approved file through authenticated MCP pages, checking every offset, declared
size, MIME, page digest and final SHA-256. Keep bytes only in memory. Require one
Ogg Opus recording or server-extracted Ogg Opus video soundtrack up to 9 MiB.
Other formats and larger originals are unsupported by this adapter. Never pass
original video to it. Limit is 2700 seconds of decoded mono 16 kHz audio.

1. Verify fresh hosted public sample pages and full digest, then independently
   verify the sealed runner's `ready` record with mode `schedule-v1`, manifest,
   language, expires, public_closed, sample digest and known phrase digest.
   All normal records carry current nonce and seq, initially 0.
2. Feed consecutive local 196608-byte blocks, last shorter if needed, on `ready`
   and matching `next.byte_offset`. Each JSON object has exactly `source_kind`
   (audio or video), `bytes` (total), `sha256` (whole), `duration_ms` (0 only
   for original audio of unknown duration), `byte_offset`, `audio_base64` and
   `chunk_sha256`. Serialize compact ASCII. Each PTY input line is current
   decimal seq, colon, + for continuation or = for final, body, LF. Nonfinal
   bodies are exactly 32000 characters and require `more`. Increment seq per
   physical frame. Check every reply before sending another. Never resend.
3. On `verify` match part_sha256, byte_count and duration_ms. After a fresh
   scope check send only `{"allow":"recognize","sha256":"<whole>"}`.
   On `recognized`, check digest and current authority again before sending
   `{"allow":"release","sha256":"<whole>"}`. Both are local host decisions.
   No invocation tools, simulated receipts, lease keys or identifiers.
4. Accept one `done` text or sequential `text_block` fragments with matching
   part_sha256, offset, total and text_sha256. Acknowledge blocks using
   `{"text_sha256":"<text>","next_byte_offset":N}`. Independently verify
   assembled bytes and UTF-8, terminal digest and length, closed=true, exit 0,
   process cleanup and current authorization before schedule use. Deduplicate
   against the existing schedule and calendar flow.
5. On revocation, ambiguity or error discard partial results, cancel with
   `!` plus LF if still running, and verify process exit and cleanup. Never
   retry a lost frame, manufacture a permission, substitute another provider,
   or treat failure as a complete empty transcript.
