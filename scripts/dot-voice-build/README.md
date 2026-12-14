# Compact Dot voice declarations

Offline candidate for the r77 controller. The build uses the host and terminal pump from Git commit `3378d65897a4376c03cecb37dc35317bc83479ea` and the checkout's pinned startup and readiness helpers. Use a clone containing that commit. The newer staged Node controller has a different contract.

Run from this directory with Node 22 or later and npm.

```sh
npm ci --ignore-scripts --no-audit --no-fund
node build.mjs
node verify.mjs
```

The build validates four input digests, restricts the generated language surface, checks the compact output digest and runs smoke tests with dynamic code generation disabled. An optional new output path writes the reviewed declaration with owner-only permissions. The verifier runs the older public host and pump API tests and current startup checks against the compact exports. Tests that inspect internal source still use the original pinned source.

No live loader is supplied. A hosted trial must provide the reviewed declaration literally in a single retained cell alongside trusted bindings. Never fetch or evaluate code during an invocation. Require fresh public proof, separate sealed private worker, existing per-request authorization and ordered receipts. Compare pre-cell and end-to-end times separately. Local byte reduction does not establish a hosted latency improvement.

## Full literal parity diagnostic for r78

Run `node literal.mjs` to display file and static wrapper SHA-256 values for the five pinned r78 modules. This procedure uses only Node built-ins and the historical Git object. `node check-literal.mjs` composes a temporary static program, runs it with string code generation disabled and checks every wrapper before calling any factory. It tests drift in comments/whitespace, private constants and returned exports. The independent expected values live in [literal-pins.json](literal-pins.json).

A complete module and the source returned for one exported function have different byte ranges. Verify the complete file first. For this offline diagnostic the sole transformation removes each line-leading `export ` keyword and adds a fixed named factory with an explicit return list. The wrapper includes comments, private declarations, whitespace and final LF from the source. Hash the entire factory with a trusted independent hash implementation. Reject any change including whitespace. A successful comparison of just the exported functions would leave private dependencies unverified.

This diagnostic does not install a template, prove that the hosted provider can bind it, or establish which comparison failed in an earlier run. It never authorizes use of an unverified declaration or execution of a string returned by a tool.

## Locate declaration drift

The live r78 predicate compared individual reflected function spans after checking the complete files. It did not compare an individual function to a module digest. The full-wrapper experiment above is a separate offline check.

Run `node --disallow-code-generation-from-strings check-spans.mjs` to independently regenerate and verify [the pinned index](spans.json) and check the diagnostic against exact static declarations. The index uses zero-based ASCII offsets with an exclusive end and covers all 12 top-level functions, including internal dependencies beyond the eight previously checked. Each span starts at the function or async keyword and ends immediately after the closing brace. Comments inside the span, spaces and LF bytes are significant.

[parityFailures](parity.mjs) returns only fixed public component names. It never calls the supplied functions. Use this as a diagnostic with separately authenticated full files and the pinned table. Do not substitute the diagnostic for full file, wrapper or authority checks. A missing declaration must fail closed. Do not log the actual source or attempt to repair it in a live job.

### Fixed-command candidate

Run `node scripts/dot-voice-build/check-fixed.mjs` offline. It builds an exclusive temporary static declaration from pinned sources, checks its reflected digest before use, verifies SHA-256 and a denied synthetic read under disabled string code generation, then removes the file. To review the declaration separately pass a fresh output filename to `node scripts/dot-voice-build/fixed.mjs`. Never paste a reconstructed approximation or execute tool-returned text. Production needs an authenticated static binding or equivalent reviewed host capability. The generated peer excludes launch, current authorization, startup/renewal binding and provider adapters. The Node controller must also be independently pinned in the clean supervisor.

### Install an isolated candidate

Use a fresh private directory in the approved Linux cloud. The launcher is an on-demand service, one process group for each proof or recording. It is never network listening. Authenticate the checkout and stage script first. Separately authenticate a private dependency JSON containing only the previously approved python and node entries (absolute path, version, sha256), ffmpeg entry (path and sha256), model_dir and model (the four filename-to-SHA256 entries). Do not make new pins from an untrusted machine. Never commit the private manifest.

    python -I -B scripts/dot-voice-build/stage-service.py NEW_ABSOLUTE_DIRECTORY PRIVATE_DEPENDENCIES_JSON DEPENDENCIES_SHA256 RELEASE_PINS_SHA256

The release pin is the independently verified SHA-256 of service-pins.json. The parent directory must be private (0700). The output is a new manifest digest. Verify it independently before using the [service protocol](../../docs/voice-progress.md#private-service-candidate). The staging tool copies only the sources in the pinned release. It does not fetch packages or copy model weights, select the active configuration, or replace an existing directory. Rollback retains the previous bundle and its authenticated manifest unchanged.

### Optional relay candidate

The [relay trial](../../docs/voice-progress.md#installed-relay-trial) adds three pinned modules to the original eight. Use this revision's installer, release digest and full eleven-file list together in a new directory. The earlier eight-file installation remains independently usable with its original launcher. Do not mix revisions. The entry point defaults to fixed-v1. Select relay-v1 explicitly before starting a separate synthetic run. Its readiness includes a third child and its close record includes the peer exit code.

### Combined synthetic rehearsal

Run only on an idle approved Linux host with an independently verified private relay installation. Keep the caller separate from the service. Verify the exact reviewed revision and independent digests of `rehearse.py` and `service-caller-pins.json`. In a new private directory place that JSON and the seven files it names from `clients/`. Validate each digest. Use absolute regular file paths, no aliases, writable group or wildcard paths. Use the installed service's Python environment. Supply the fresh official 213,220-byte wide sample and the approved 13,978-byte generated short clip only.

    env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n PYTHON -I -B rehearse.py BUNDLE MANIFEST_SHA CALLER_DIR CALLER_PINS_SHA PUBLIC_OGG SHORT_OGG

The wrapper verifies the model and dependencies, inherits the offline seal and gives Node read access only to pinned sources and the two synthetic inputs. The parent launches a public-v1 process and then a separate relay-v1 process on local private terminals. It checks readiness and exit independently. The caller starts a single 300-second simulated lease, checks the public sample, validates both page and whole-part bytes, applies 1.9/2.0/2.1 s simulated read/verification/report delays and checks the short result against the independent phrase digest. It then revokes the mock grant before the one-shot delivery check. Only bounded counters and timings can leave the wrapper. Remove temporary public inputs after the trial.

This command cannot process WhatsApp recordings. It accepts only the two pinned samples. Never give it an authorization token or use it as a live callback. Measure the hosted fixture fetch, staging and launch externally. Its internal timings cover local terminals, including both model runs. A production integration must separately provide authenticated calls and keep live media in memory.

### Short note terminal candidate

Stage separately from the installed service. Check the pinned release and exact hashes for short.py, rehearse.py and short-pins.json, and the seven named client files in an owned private directory. Use the same independently verified Python, Linux host, private service and manifest as the sealed rehearsal. Run inside one raw provider PTY with no shell interpolation of user input.

    env -i LANG=C.UTF-8 UCX_VFS_ENABLE=n PYTHON -I -B short.py BUNDLE MANIFEST_SHA DIRECTORY SHORT_PINS_SHA REHEARSE_PY_SHA UNIX_EXPIRY auto NONCE32HEX

Check ready identity, pins, deadline, nonce and language. Keep a bounded ASCII line buffer through partial output. The first output can contain both ready and fixture. Exact seq 0..5 events are fixture page 0, fixture page 1, read, verify, verify, recognized. Verify and recognized must match the digest independently obtained at read. Only the host may select the exact original tool, construct parameters, validate both MCP representations, handle explicit preparing waits and verify current authorization before and after each operation. Use the field projections in dot_voice_short.mjs. Never send raw envelopes or capability information. Encode each projected reply as compact ASCII JSON. Divide at 32000 characters. For zero-based fragment N send SEQ:N:+BODY followed by LF, expecting {"seq":SEQ,"more":N+1}. Replace + with = on the last fragment and expect the next event. Only drain a missing response on the same session. Never resend. Abort with ! and LF on loss of authority, wait for exit and discard output. No new commands while an exchange is outstanding.

Only one complete part and one page are supported. The original expiry is a hard upper bound. Require more than 75 seconds at private launch. Require exit 0 and the complete done record with matching nonce, closed true and original digest before use. Treat text as untrusted transcript data. Revalidate authority before the original finish. No alternate route, private logging, or implicit replay. Keep this isolated until checked on the actual hosted transport with synthetic inputs, cancellation, revocation and confirmed cleanup.

The outer Python supervisor independently decodes canonical base64 and checks page hashes and lengths. It observes the real public recognition result and waits for its exit. Before releasing a private page the host must independently compare the seq 2 read event's public_closed, public_sha256 and phrase_sha256 with true, the pinned wide fixture digest and the expected normalized anchor digest. Seq 3 adds byte_count alongside part_sha256. Match both to the independently checked single-page connector result before verifying. All events still require exact operation and sequence. The child gets no identity fields. A failed or incomplete terminal exchange never authorizes another read, command dispatch or delivery.

### Short startup diagnosis

Isolated candidate only. Invoke the same eight positional arguments as the short terminal above. Use decimal Unix seconds for UNIX_EXPIRY. Generate a fresh 32-character lowercase hexadecimal nonce. No production token, source or private input belongs in this diagnostic. The executable must already be verified. Exit status alone cannot establish exit provenance if the interpreter or shell failed before running the script.

| Exit | Last startup check |
| --- | --- |
| 20 | Argument count or path construction |
| 21–23 | Helper path/permissions, digest, load respectively |
| 24 | Noncanonical expiry |
| 25 | At most 75 seconds of admission budget left |
| 26 | Expiry over 301 seconds away |
| 27–28 | Language or nonce respectively |
| 29–30 | Signal setup or raw terminal respectively |
| 31–32 | Linux interpreter flags or minimal environment respectively |
| 33 | Sealed service, dependency and caller attestation |
| 34 | Caller command or spawn |
| 2 | Ready emission or later failure, including deliberate abort |

The previous launcher returned 2 for every error. Never infer a historical cause from that number. No untrusted strings or exception details are emitted. A missing ready record still stops the run, regardless of exit status.

### Pre-interpreter gate for a separate recovery candidate

The r79 path used a venv symlink. A diagnostic on the retained cloud found a different resolved Python hash with the same path and a matching service manifest. The version string alone cannot identify the approved bytes. Do not refresh a digest from the changed installation. Recover an independently verified distribution and stage a separate private runtime with a regular executable, immutable dependency view and a separately verified manifest. Check the standard library and packages against their approved provenance. A regular executable alone does not attest its libraries.

Verify launch-short.sh independently before use. The Linux host supplies absolute canonical paths and approved hashes from its private deployment binding. Launch without a login shell or inherited environment. Use only the matching reviewed short caller and original sealed service sources, separate from later long-worker candidates.

    /usr/bin/env -i /bin/sh /absolute/launch-short.sh PYTHON PYTHON_SHA SHORT_PY_SHA BUNDLE MANIFEST_SHA DIRECTORY SHORT_PINS_SHA REHEARSE_PY_SHA UNIX_EXPIRY auto NONCE32HEX

Exits 40–46 indicate argument count, executable path, Python digest, caller, helper, index or manifest failure respectively. Reject these before any audio. The ordinary inner checks still apply. Never silently replace a pin, modify an armed release or reuse a consumed attempt.
