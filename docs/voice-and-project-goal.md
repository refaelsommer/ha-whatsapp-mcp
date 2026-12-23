# Message reads and active steering · 2026-12-23

- [x] Deployed [0.0.285 priority steering](multi-account.md#active-steering-priority-in-00285). Verified mixed queues, ordinary FIFO, late steering, revoked scope and the installed reader with synthetic data.

- [x] Check [interruptible delayed answers](invocation-triggers.md#interruptible-waits) with synthetic immediate, unchanged, additive and cancelled requests on the existing owner route.

- [x] 0.0.284 — Deployed [shared steering reaction handling](multi-account.md#steering-reaction-verification-for-00284) and verified the running files.

- [x] Add [optional receipts and poll results](history-search.md#read-receipts-and-poll-results) and test both synthetic accounts, anonymous polls, revoked scope and incomplete evidence.
- [x] Test [active steering](invocation-triggers.md#steer-an-active-request) including owner heartbeat, question, member review, cancellation and final-claim races.
- [x] Verified [packaging, deployment and client readbacks](multi-account.md#release-verification-for-00283). Grok discovered the new tools. Dot awaits hosted catalog refresh.

# Intentional stops · 2026-12-23 · 0.0.281

- [x] Return the [terminal cancellation result](invocation-triggers.md#stop-or-continue) for verified removals. Test owner, member, stale proof, queued reply and final-claim boundaries.
- [x] Verified deployment, responder rules and MCP backup readbacks in [0.0.283](multi-account.md#release-verification-for-00283).

# Recording regression checks · 2026-12-23 · 0.0.280

- [x] 174 tests across 14 offline suites passed. The new hosted catalog check verifies inline Opus under Write and denial under Read on two synthetic accounts. The staged transfer check verifies one simulated receipt, byte-identical sequential and parallel original downloads and cleanup. Real FFmpeg decoding and duration checks passed. No live WhatsApp delivery was exercised.
- [x] Grok reported two offline Hebrew recognition trials with its local model. One short fixture matched exactly. The other reproduced the poor pre-update transcript. No production invocation was tested.
- [ ] Paused Dot r111 still limits the seven-minute owner path to versions through .270 and its pinned runtime was absent during inspection. Restore and verify the approved runtime, test a synthetic note and verify release compatibility before enabling that path. Do not infer support from file transfer discovery.

# Direct file transfers across accounts

- [x] Confirm the duplicate recipient check with Grok and preserve direct account and chat permissions, explicit blocks, caption policy and receipt checks.
- [x] Exercise inline and staged PDFs, revocation, account isolation and synthetic 2 GB transfers in both directions.
- [x] Verified packaged workers, idle deployment and responder backups. See [hosted limitations and acceptance](multi-account.md#release-history).

# API error audit and prevention

- [x] Every new or changed API — Require [actionable, privacy-safe failures](agent-discovery.md#safe-error-contract-for-new-apis), unchanged permission checks and explicit reconciliation for uncertain writes. Block release until `tests/single_app/check_api_errors.py` and operation-specific negative tests pass in CI.

- [x] 0.0.266 — Verified [failure handling](agent-discovery.md#authenticated-tool-failures) in the catalog matrix and voice regression tests. Hosted checkpoint checks used synthetic keys. See [release coverage](multi-account.md) for scope and limitations.

# Active goal · Fast transcription and two-way Codex project answers

Both outcomes are required. Use multiple agents in parallel for independent work to reduce delivery time. This is a standing execution requirement for this goal. Keep one integration owner responsible for combining results, reviewing conflicts, checking the live queue and approving a single release path. Assign disjoint files and report measured evidence, blockers and remaining checks. No duplicate live calls or simultaneous production edits.

## Required order

1. Finish the transcription work first. This includes hosted acceptance, active controller and MCP backup parity, the long and 45-minute checks, cancellation, ordered results, synthetic progress and translation checks. The owner will test real WhatsApp delivery later. That manual test does not block the next step. Keep the cancelled recording untouched.
2. After the automated transcription checks and deployment verification pass, resolve the outstanding three-part project lookup recorded in the private companion. Until then, defer investigation, project contact, rule changes and lookup tests for that item. Keep the overall goal open. Verify the fix through the original authorized WhatsApp route with one correlated project answer, an accurate explanation for unavailable portions, a receipt and release. Preserve member and owner boundaries without hardcoded field or URL exceptions.

## Work assignments

| Lane | Responsibility | Verification |
| --- | --- | --- |
| Project relay | Audit the responder's authorization, journal and Codex connector contract | One correlated answer back to the original authorized SELF chat and confirmed release |
| Audio architecture | Benchmark a bounded window of independent parts with ordered delivery | Reordering, cancellation, missing parts and revocation tests |
| Private recognition | Compare worker counts on identical synthetic audio on the actual approved private host | Throughput, memory, output quality, order and tail latency |
| Independent testing | Test pacing, failure and authorization boundaries outside the implementation lane | No skipped checks, stale edits or sensitive logs |
| Integration | Combine findings, maintain docs, run CI and coordinate host changes | Verified release, responder and backup parity, no interruption to active jobs |

## Acceptance

- [x] Confirm [project routing](dot-operating-guide.md#project-questions-through-codex) with an internal correlated send and read on an approved Codex thread. Verify Dot's native instructions and MCP backup match.
- [x] Confirm a genuine primary owner SELF request reached the correct project. The first request finished with a localized fallback, receipt and lease release before the correlated answer was observed. A fallback does not prove relay success.
- [x] Verify a second genuine owner work-status request returned the actual correlated answer in Hebrew to the originating SELF chat on December 14. One native question, WhatsApp receipt, completion reaction and lease release confirmed.
- [x] Verify the updated collector with a public schema question on this approved project. One native dispatch returned a matching final after three reads (16.261 seconds). Fourteen synthetic checks covered timestamp units, an existing turn with a truncated prompt, stale or unrelated material, duplicates, ambiguity and timeout. The real SELF delivery above was a separate request before the collector change. Other project access still depends on the attached host and owner authorization.
- [x] Document the [audio baseline](voice-performance.md) including preflight and unexplained time outside HA.
- [x] Exercise an [offline ordering prototype](../tests/single_app/check_voice_window_prototype.py) with 1, 2, 3, 4, 6, 8 and 9 slots. This simulates ordering and cancellation only. It does not measure speech processing speed.
- [x] Verify the candidate pacing and optional numeric timings offline. Keep live deployment and private host parity as a separate gate.
- [x] Compare 1, 2, 3, 4, 6 and 8 workers on matched synthetic speech. Recheck 6 and 8 on longer clips. Eight was fastest within the supported window. See [measured costs](voice-performance.md#second-comparison-and-staged-controller).
- [x] Measure sustained speech and memory on the private host. Verify cancellation and invalid receipt cleanup with the revised host lock. See [long trials](voice-performance.md#long-synthetic-runs-on-the-private-host).
- [x] Verify synthetic ordered transfer for 1,176 and 2,700 seconds with real FFmpeg and simulated recognition reports. Run the full private bridge with stub speech on both synthetic durations. Six slots processed 18,816,000 samples over 20 pages and eight slots processed 43,200,000 samples over 60 pages. Both returned 20 ordered reports and 40 checks. Revocation while buffered passed separately. These checks measure transport and decode coverage only.
- [x] Verify 21 minutes of continuous synthetic speech and the sparse 45-minute boundary offline.
- [x] Verify 0.0.249 on HA and discovery of the window on all three hosted routes. The exact private helper passed the wide generated speech check and a separate 12-part test with a silent gap and simulated callbacks. Active decoding cancellation reaped the test child.
- [x] Exercise the duplex controller against the HA service offline with real generated Opus and simulated speech recognition. Hold the first progress receipt while the eighth part continues downloading. Reject a changed receipt without a duplicate report.
- [x] Recheck the serialized terminal protocol using anonymous pipes with 60 wide/partial pages at exactly 45 minutes, real FFmpeg and simulated recognition. All 20 reports were accepted in order. Separate raw terminal tests cover echo rejection, checksums, sequence and fragmentation.
- [x] Verify the translation handoff after ordered reports in the cross-language controller tests. Confirm full and partial counts, exact final part and digest, one translation stage and no handoff on revoked access or a bad receipt. Separate English and Hebrew notice fixtures check the request language and one edited notice. These tests do not assess translation quality.
- [x] Verify the installed private adapter, hosted controller and matching backup. Never replay a cancelled recording.
- [ ] Separate owner test when available. Time a fresh authorized run through actual WhatsApp delivery and lease release. Do not wait for this test before starting the deferred lookup.
- [x] Record [measured results](voice-performance.md#completed-hosted-trial-and-limits), deployment limits and unresolved issues. Track manual delivery separately and do not claim it from synthetic results.

## Project lookup follow-up

- [ ] Resolve the separate mixed project question. The hosted responder declined before contacting the target, including a narrower fixture check. No server permission denial or project flag was observed. A developer response obtained separately establishes a UI change and preview labels only. A local preview address does not establish a published link.
- [x] Check the standalone artifact boundary. A filename and digest on another host do not transfer a file. The responder reported support for an explicitly shared, verified private attachment or Library reference. That would answer from a snapshot only. No attachment was transferred.
- [ ] Verify the isolated coworker route independently. The separate candidate passed offline signed multi-question and member-policy checks. Group routing is disabled in production. Do not attach the primary owner's private project connector to the group.
