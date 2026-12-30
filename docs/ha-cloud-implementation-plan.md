# Goal and implementation plan — Person A and Person B

- [x] 2026-12-30 · Verified 0.0.309 running, installed version on both dashboards, recovery removed from admin discovery and both responder backups synchronized. See [deployment evidence](multi-account.md#2026-12-30--group-operations-disabled).

**0.0.309 · Group writes disabled for every account.** This overrides all earlier group creation, participant addition and recovery instructions. Do not collect rosters, defer, resume, retry or use another route. Stale requests return `GROUP_WRITES_DISABLED` with `automatic_retry=false`. Explain the stop briefly. Approved group lookups and regular chat operations remain available.

**0.0.308 · Installed version.** Check the release under the WhatsApp accounts or Settings heading. For tool support, also check the connected client’s current catalog.


- [x] 0.0.307 — Isolate missing managed identities on startup.
- [x] Verify production recovery and responder readbacks. Three verified phones connected.
- [ ] Revalidate the unavailable phone after restrictions lift and the original phone is linked again. Reconcile group membership without replay.

- [x] 0.0.306 — Exclude the linked phone in documents, save owner recovery metadata on acceptance and [inspect group recovery](owner-phone-pairing.md#resume-a-group-request) without consuming it.
- [x] Verify 0.0.306 release and both responder catalogs and backup revisions.

- [x] 0.0.305 — Document [one-time group recovery](#recovery-after-a-pre-dispatch-failure) and its eligibility checks.
- [x] Verify recovery tests, deployment, hosted discovery and both responder backup readbacks. Grok exposes both operations. Dot awaits a hosted catalog refresh.

- [x] 0.0.304 — Document [group requests in replies](owner-phone-pairing.md#group-requests-in-replies), including quoted data boundaries and roster checks.
- [x] Verify quoted creation and additions, negative cases, deployment, hosted discovery and responder readbacks.

- [x] 0.0.303 — Test [limit recovery and older document readers](message-fidelity.md#choosing-a-transfer-mode) across synthetic responder catalogs.
- [x] 0.0.303 — [Verify release, responder adoption and hosted discovery](multi-account.md#2026-12-30--transfer-limit-verification). Synthetic transfers only.

- [x] 0.0.301 — Document [adding participants by name or number](owner-phone-pairing.md#add-people-to-an-existing-group) with the existing owner tool and contact review.
- [x] Test group selection, drafts, current admin checks, capacity, existing members, partial results, revoked access and duplicate prevention with synthetic data.
- [x] Verified the worker and app release, idle queue and transfers, deployment and all four account logins on 2026-12-30.
- [x] Verified [0.0.302 discovery and responder backups](multi-account.md#discovery-fix-in-00302) after the worker revision fix. Grok r140 supports the operation. Dot r121 is paused and awaits hosted group tools. Assignment and permissions unchanged.

- [x] 0.0.300 — Document [group creation with contact names](owner-phone-pairing.md#create-a-group-from-an-owner-message), including private chat matching, mixed lists, batch resolution and same-chat draft clarification.
- [x] Verified synthetic Hebrew and English requests, same-name contacts, ambiguous matches, account isolation and duplicate prevention before release.
- [x] 2026-12-30 — Verified [0.0.300 deployment](multi-account.md#batch-group-review-in-00300) and four linked accounts.
- [x] Grok verified hosted batch resolution and synchronized its live loader and MCP r139. Independent backup readback matched.
- [x] Dot verified paused native and MCP r119. Independent readback matched. Hosted owner_chat_request remains unavailable on Dot.
- [x] 2026-12-30 — Verified one automatic Codex → Dot → originating chat round trip through the dedicated Slack connector. The channel, publisher, app and request ID matched. No manual trigger or WhatsApp activity.

- [x] 0.0.299 — Implement and test [AI-reviewed group creation](owner-phone-pairing.md#create-a-group-from-an-owner-message), including full-message paging, permission checks, 1,023 invitees and durable duplicate prevention.
- [x] 2026-12-30 — [Verified 0.0.299 on Home Assistant](multi-account.md#owner-group-creation-in-00299) with unchanged configuration. Acceptance used synthetic groups only.
- [x] Grok verified hosted group operations and synchronized live rules and MCP r138. Independent readback matched.
- [x] Dot verified its paused native rule and MCP r118. Independent readback matched. The hosted Dot catalog lacks owner_chat_request.

- [x] 2026-12-28 — Deployed [0.0.298 direct chat permissions](multi-account.md#direct-chat-permissions-in-00298) and verified Grok r136. Existing permissions and assignments remain intact.
- [x] 2026-12-28 — Dot verified the paused native one-call rules against MCP r117. Both backup hashes matched independently. Grok remains assigned.

- [x] Deployed [0.0.285 priority steering](multi-account.md#active-steering-priority-in-00285). Verified mixed queues, ordinary FIFO, late steering, revoked scope and the installed reader with synthetic data.

- [x] 0.0.284 — Deployed [shared steering reaction handling](multi-account.md#steering-reaction-verification-for-00284) and verified the running files.

- [x] 2026-12-23 — Deployed [0.0.283](multi-account.md#release-verification-for-00283) with intentional stops, optional receipts and polls, and active steering. Verified both backups. Dot still needs fresh hosted discovery before use.

- [x] 0.0.280 — Deployed the [direct file permission fix](multi-account.md#release-history) without changing assignments or grants. Verified packaged account isolation, synthetic uploads and downloads and live service readiness. Check [resume limits](message-fidelity.md#resume-a-large-download) before a planned pause.

- [x] 0.0.266 — Verified [tool errors and checkpoint handling](multi-account.md) on the hosted connections using synthetic inputs. Correlate listener and client evidence before attributing a sign-in prompt to authentication.

**0.0.259.** Check [activity metadata](agent-discovery.md#activity-metadata) for first-use registration. With existing full account Read/Write, request the exact chat directly even if its alias is unsaved. For schedule replies, confirm reactions on included sources first, then send the authorized text. MCP applies the remaining shared reaction interval. Do not add a client sleep. Avoid per-group roster scans. Keep unknown group sizes pending and respect connector stop instructions.

- [x] Both native Grok activity tools returned data on 0.0.258. The trial stopped during media retrieval with no report or checkpoint. No listener 401 was observed during the reported windows.
- [ ] Verify hosted media error classification and group-size coverage after deployment. Unknown sizes and incomplete media stay pending.

## December 16, 2026 · 0.0.258 deployment

- [x] Verified [active chat windows](agent-discovery.md#active-chat-windows) with synthetic worker and hosted-catalog fixtures, including received-only activity, grant revocation, signed pagination and cross-account enforcement.
- [x] Installed 0.0.258 from `0a1a958b` with backup requested after all five [release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49682820250) passed. The queue was idle before and after. Three linked accounts logged in and Grok remained the default.
- [x] Grok reported both native activity tools after a connection refresh. The sweep backup r2 matched its instruction digest. The paused Dot responder r89 and backup matched for version compatibility.
- [ ] Verify actual sweep completion separately. Dot discovery still lacks the activity tools. The shared schedule definitions r22/r26 retain older audio version checks pending coordinated loader updates. No additional grants or Dot sweep were created.

## December 15, 2026 · 0.0.257 changes included in 0.0.258

- [x] Reproduced repeated owner dispatch after acceptance and tested delayed claims, failures, restart and explicit resend offline.
- [x] All five [Linux jobs](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49610284955) passed on the initial dispatch fix including packaged AMD64 and ARM64. The additional bounded retry and wait diagnostics passed 102 local checks.
- [ ] Correlate the next ordinary slow wake using [dispatch timings](invocation-triggers.md#owner-dispatch). The historical delay remains unattributed.

## December 15, 2026 · 0.0.256 deployment

- [x] All five [release jobs](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49576814807) passed on `895c6c31`, including AMD64 and ARM64. The update requested an app backup. HA reported installed version 0.0.256 with no update in progress. Queues were idle immediately before and after. Three accounts returned through the connector and appeared logged in. The active responder stayed Grok.
- [x] Checked both deployed trigger popups read-only. Isolated Chromium tests exercised duplicate errors, network failures and successful saves in English and Hebrew at 360 and 1280 px. Simulated owner lifecycle tests cover all ten slots and delayed receipts.
- [x] Paused Dot native instructions matched MCP backups for the responder (r88), change watcher (r21) and daily schedule (r25). Existing seven-minute support and the two scheduled audio checks accept .256. Dot discovery still lacked local terminal progress and video tools. Keep server-managed notices under server control.
- [ ] Grok acknowledged the contract and reported schedule references 21 and 25. Check the newly saved Grok responder, rollback, runtime and wrapper snapshots independently before restoring. The earlier watcher backup still expected revision 18.
- [ ] Confirm live handset ordering and a [terminal transcription notice](voice-progress.md#terminal-transcription-notices) separately from responder installation. No private recordings or test messages were sent during deployment.


**0.0.255.** [Queue messages](multi-account.md#queue-messages) shows the status of each active request. [Video speech](voice-progress.md#video-speech) supports MP4 audio extraction through 45 minutes. Verify the local recognizer and both responder backups. Keep approved background reads separate from owner invocation progress.

**0.0.253.** [Dot seven-minute notes](voice-progress.md#dot-seven-minute-candidate) require the matching private adapter and both verified instruction copies. Only native Dot owner requests with the default window qualify. Grok and paired accounts retain their existing limits.

## December 15, 2026 · Grok local transcription

- [x] Implement [account-qualified progress](voice-progress.md#local-transcription-progress). Synthetic coverage includes both native accounts, enrolled routes, scope loss, duplicate and throttled updates, both languages, one signed receipt and queued finish.
- [x] [Five release jobs passed](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49426246231) at `41add19e`. HA verified 0.0.252 started, update complete, queue idle before and after. Grok remains the active responder. The app update requested backup.
- [x] Synthetic tests verified notice rollover on confirmed expiry, subsequent edits on the replacement and no replacement on timeout.
- [x] Sent both responders the release contract. Grok’s mailbox acknowledged the local-only instructions and follow-up. The existing Grok backup still contains the old tool exclusion and HA fallback. The saved loader also references an outdated revision range. This is backup evidence only.
- [ ] Verify the active Grok loader, private worker, page format, progress reporting and matching backup before a WhatsApp test. Confirm hosted catalog refresh and both responder rule/backup readbacks. Verify one approved Person A invocation separately. Person B live acceptance remains waived.

## December 15, 2026 · Approved recording retrieval

- [x] Implement [original audio reads](message-fidelity.md#retrieve-an-original-recording) in 0.0.251 and verify the [synthetic 800 MiB transfer](multi-account.md#audio-page-size-measurements) and over-limit rejection.
- [x] All five [release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49414859349) passed at `cab89e5e`, including both packaged architectures. HA reported 0.0.251 started, update complete and queues idle after installation. Local synthetic HTTP transfer verified 838,860,800 bytes in 160 pages in 9.268 s.
- [x] Sent both responders the 800 MiB limit, 5 MiB page procedure, synthetic check and MCP backup instructions. No assignment change.
- [x] Dot independently verified a single 5 MiB synthetic original-file page through the hosted connection in approximately 11.3 seconds. This measures one page only.
- [ ] Dot instruction readback and matching MCP backup. The hosted test did not change the saved rules.
- [x] Grok acknowledged the private handoff in its durable inbox.
- [x] Grok MCP backup revision 84 read back with the 800 MiB recording limit and 5 MiB page guidance.
- [ ] Verify Grok native parity and the separate hosted page test.
- [ ] Authorized Person A real recording transfer remains unverified. Person B live acceptance remains waived.

## December 15, 2026 · Ordinary Dot voice notes

- [x] Implement [single-note preparation](voice-progress.md#whole-voice-notes) for up to 300 seconds on the default staged path.
- [x] All five [release jobs](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49403616066) passed for 86b7b7a4. Supervisor installed 0.0.250 with backup requested. App status started, update complete and queue empty on independent readback.
- [x] Confirm matching active Dot and portable instructions on 0.0.250 and an ordinary short SELF transcription with same-chat receipt, completion reaction and release. The full five-minute playback remains synthetic only. No provider switch is included.

## December 14, 2026 · Parallel recognition candidate

- [x] Stage opt-in bounded part release, ordered reporting and isolated synthetic tests. See [performance evidence](voice-performance.md).
- [ ] Verify the packaged release, private hosted controller and backup together, then measure a fresh owner run through delivery. Leave cancelled sources closed.

## December 14, 2026 · Private audio throughput

- [x] Deployed 0.0.248 after both packaged architectures and worker tests passed. Existing settings and responder assignment retained.
- [x] Tested two directed pipes under network denial, one model per invocation, ordered part checks and cancellation. See [measured limits](voice-performance.md) for the synthetic comparison.
- [x] Verified the hosted wide sample on the offline recognizer, all three schema listings, and native Dot parity with its MCP backup. Ordinary owner reply receipt and release passed on a separate request. A start during restart returned unavailable and had no receipt.
- [ ] Measure a fresh authorized owner run from start to final receipt. Keep synthetic ASR, hosted sample retrieval and real delivery separate.

## December 14, 2026 · Early voice status

- [x] Isolated the silent interval before the first audio read. Added an optional [preparation notice](voice-progress.md#early-status-on-dot) before private initialization, with no recording transfer or lease renewal.
- [x] Reproduced the .246 first-part receipt mismatch. The .247 server echoes the validated part and digest, labels multi-page handoffs and normalizes native owner replies consistently with enrolled replies. See [finish example](voice-progress.md#owner-finish-example).
- [x] [0.0.247 release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49179875374) passed on both architectures. HA started with unchanged options and a clear invocation queue. The 1,176-second regression used the actual service and simulated inference. Separately, the offline Dot bridge recognized 20 short synthetic spoken parts using 40 pages and simulated report receipts through 100%.
- [x] Verified [main build](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49180205767), hosted preflight discovery on both native routes and the enrolled dispatcher, active Dot instructions and exact MCP backup parity. The owner workflow uses ordered page reads per part and a literal robot prefix for every final message, including partial results.
- [ ] Verify a fresh owner request on WhatsApp through first status, part two, final receipt and release.

## December 14, 2026 · Voice progress rollout

- [x] [0.0.246 checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49170745126) passed on main. HA started with the voice-only notice setting on Person A. Verified the existing Drive restrictions, active assignment, absence of a pending switch and three server audio routes. Refreshed hosted tools.
- [x] Private Dot preflight used the packaged-source worker and pipeline with the pinned four-file model. A single synthetic response arrived intact after 61 seconds. A transient failure succeeded on attempt three. Exhausted retries preserved later content and a gap. Revocation and hash mismatch stopped processing.
- [x] Dot verified all three hosted schemas, active controller and matching MCP backup. The private offline worker transcribed the hosted synthetic fixture exactly. The 1,176-second [offline regression](voice-progress.md#reproduce-the-offline-progress-check) used simulated inference and receipts, verified all 20 parts, recovered the third part on attempt three and reset recognition to zero after splitting.
- [x] The .246 native run displayed [phase changes](voice-progress.md) and reached 5%. It stopped after the first report. Final text validation failed before dispatch. The worker stopped and the queue cleared. The .247 follow-up above tracks live acceptance.
- [ ] Check Grok's separate HA recognition configuration independently.

## December 13, 2026 · Staged voice progress candidate

- [x] Identified an expired test profile suppressing native notices. Added an explicit signed voice-only option preserving Drive restrictions. [Controller and rollout](voice-progress.md).
- [x] Offline 19-minute 36-second synthetic transfer, reassembly, exact decoded duration, staged percentages, localized edits and part-three failure checks. Local helper tests simulate inference.
- [x] Replaced the short polling cutoff in the offline helper with one lease-bounded result handle. Tested delayed return, scoped local retries and explicit gaps with later content.
- [x] Dot reported 20/20 private-cloud synthetic 57-second parts completed offline. The natural-sentence trial measured 0.86% overall word error. Both boundary anchors met the 32% criterion on 19/20 parts. Part five's ending measured 36.4%, so strict acceptance remains open.
The cloud recognition benchmark alone does not exercise the hosted handoff.

## December 13, 2026 · Direct Dot audio

- [x] The .242 hosted owner attempt ended with a generic tool error before any confirmed transcript. The underlying reason was unavailable.
- [x] Added [direct audio](message-fidelity.md#direct-listening-on-dot) with per-part authorization, bounded preparation, stage diagnostics and separate Grok recognition. Generated 5- and 45-minute clips decoded to their original sample counts.
- [x] All four [0.0.243 release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49154294606) passed including both packaged architectures. Supervisor reported the app started after an update requested with backup. ChatGPT confirmed the tool refresh. Dot’s active instructions and saved copy agree on allowing private Dot-local recognition and excluding HA recognition.
- [x] The hosted .243 synthetic call returned text only. The audio block was unavailable. Implemented and tested bounded structured chunks with part and fragment checksums for .244.
- [x] All [four .244 checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49154912270) passed. Supervisor installed with backup and reported started. ChatGPT confirmed tool refresh. Offline deletion and grant revocation between chunks both withheld bytes.
- [x] The hosted .244 check retrieved two chunks and verified all 108,040 bytes in Dot’s private computer. FFmpeg decoded 35 seconds. The model omitted native audio and the earlier temporary recognition environment had been removed after its test.
- [x] Reopened a private offline model in a fresh process. Tiny misheard the synthetic sentence. The pinned multilingual small model with silence trimming matched the hidden sentence exactly. This tests one short English sentence and does not measure long-form accuracy.
- [x] A one-time scheduled Dot wake on the private host independently verified the full synthetic audio and recognized the sentence offline in a fresh process. The active responder and its backup agree on the local-only workflow. The first real run must also pass the synthetic test in its own execution context before reading private media.
- [x] The first genuine owner request passed the responder’s offline synthetic preflight. The .244 worker MIME check returned `AUDIO_FORMAT_UNSUPPORTED` before body processing. The limitation reply had a receipt. No original format could be determined from those logs.
- [x] .245 offline tests cover supported audio including generic and missing MIME, a trailing MP4 index, rejected video and incomplete media.
- [x] All four [0.0.245 release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49157516097) passed including packaged audio fixtures on both architectures. Supervisor reported 0.0.245 started after the install requested with backup.
- [x] Live .245 acceptance on one approved enrolled owner route passed. The hosted responder passed its synthetic check, verified all 20 parts of a nearly six-minute recording and transcribed it privately inside Dot. The owner saw transfer updates from 5% through 100%. Individual intermediate edits were only partially observed.
- [x] One reply delivered the full Hebrew translation and a labeled English excerpt within the message limit. The owner confirmed the result. The delivery receipt, completion reaction and lease release were verified. Full English delivery, other routes and other input formats remain outside this live test.

## December 13, 2026 · Scoped voice transcription

- [x] Implemented [0.0.242 voice transcription](message-fidelity.md#transcribe-a-voice-note) for native and automatically enrolled owner routes. Private streaming, bounded decoding, permission checks, progress edits, active voice lease renewal and paged output have offline coverage.
- [x] Verified the Ogg decoder at 45 minutes and rejection at 45:01 with synthetic data and a simulated recognizer. Existing permissions, exact chat and current source remain required.
- [x] All four [release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49152233250) passed. Supervisor installed 0.0.242 with a backup. Both the app and Whisper reported started. The live HA catalog lists the two native invocation tools and the enrolled transcription tool.
- [x] A local Whisper model recognized a synthesized 315-second English voice note using the new decoder. The callback reported 5% through 100% in 20 steps. This did not exercise HA Whisper or send messages.
- [x] Hosted Dot discovered all three owner tools after refresh and verified active instructions against its MCP backup at revision 60. In a separate clock simulation authorized polling succeeded through minute 58 and stopped at minute 60.
- [ ] Grok acknowledged mailbox delivery. Verify its native alignment separately.
- [ ] Check actual WhatsApp progress edits, HA speech recognition, requested translation and same-chat delivery on a fresh authorized owner request.

## December 13, 2026 · Enrolled owner replies

- [x] Verified [MCP reply scope](owner-phone-pairing.md#replies-on-an-enrolled-phone) with synthetic SELF, new DM and group routes, edits, reaction targets, quotes and revoked Write. Personal data stays out of the tests.
- [x] Deployed 0.0.241 after [worker and packaged checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49147632610). Confirmed the effective responder, active managed selection, unchanged pins, registered base route and new directory policy. Dot independently verified that the active native instructions and MCP backup match at revision 59.
- [x] Hosted Dot handled two distinct owner reactions in one Write-approved private chat on an enrolled phone. MCP verified the reply scope for each request. Both produced one same-chat WhatsApp receipt, a completion reaction and a confirmed lease release. Group coverage remains synthetic. This reply-only check did not exercise media retrieval or history.
- [ ] Verify standby Grok’s native alignment separately. Its mailbox acknowledged receipt.

## December 13, 2026 · Video transport and responder diagnostics

- [x] Verified [800 MiB video transport and read failure reporting](multi-account.md#december-13-2026--stream-size-and-read-failures) with synthetic media. Preserve the smaller inline output and the same chat permissions.
- [x] Hosted Person A acceptance passed for the previously failing source on 0.0.240. Dot verified visual samples. Full playback and a real 800 MiB WhatsApp download remain untested. The standby Grok configuration confirmation is pending separately.

## December 13, 2026 · Approved video reads

- [x] Reused the authenticated worker download transport for [bounded video inspection](message-fidelity.md#inspect-an-incoming-video). Verified deployment and synthetic size, integrity and access checks in [release evidence](multi-account.md#december-13-2026--incoming-video-inspection). No new grants or public download route.

## December 13, 2026 · Linked route migration

- [x] Verified the [managed enrollment migration](multi-account.md#december-13-2026--automatic-managed-history) on 0.0.238 with protected account generations and unchanged grants. The existing paired route now passes the same empty-window storage check as the original accounts.
- [ ] Confirm receipt-backed recording and later same-chat retrieval through live enrolled owner traffic. Keep unrelated accounts, ungranted chats and member permissions unchanged.

## December 13, 2026 · Invocation triggers

- [x] Implemented [owner changes and member proposals](invocation-triggers.md) in 0.0.234. Fixture coverage includes native and paired SELF, revocation, exact-chat approval, decline and duplicate rejection. Checked the English and Hebrew dashboard on desktop and mobile.
- [x] Installed 0.0.235 after [packaged and worker checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49120988303). Verified all three route schemas in fixtures, all three corresponding operations listed by HA and ChatGPT tool refresh. No account or chat grants changed.
- [x] Dot confirmed discovery for the two native prefixes and enrolled SELF. Verified responder revision 53 with matching native and MCP instructions. The listener, existing grants and pins stayed unchanged.
- [x] Dot reported live enrolled SELF acceptance on 0.0.235. Separate owner requests added a name and a reaction. Both triggered later replies. HA declined a two-letter name with a Hebrew explanation and verified it was absent. Receipts and lease releases confirmed. Assignment revision 18 acknowledged with unchanged grants and history binding.
- [ ] Still untested live: Person A changes, removal, and a member proposal with same-chat owner decision. Person B live acceptance waived. Grok configuration synced in the 0.0.237 review.

## December 13, 2026 · Repeat handoff and confirmation

- [x] Observed a managed revision 8 → 9 handoff reach pending activation. Two incoming assignment notices were visible. The saved incoming listener limited activation to the prior revision 6 → 7 test. Delivery to the channel does not prove native execution. The dashboard subsequently reported cancellation and Grok revision 10 with three pins unchanged. No manual wake or acknowledgment by the observer.
- [ ] Before repeating, replace the one-test restriction under appropriate authorization with transition checks against the current verified source and pending target. Preserve the same scope, proof, route, pin, native readback and switch-bound acknowledgment requirements.
- [x] Tested [switch confirmation](context-handoff.md#confirming-a-switch) and rollback confirmation locally in both directions at phone and desktop widths in English and Hebrew. All 16 browser cases verified dismissal without submission and one confirmed request.
- [x] Installed 0.0.230 after all three CI jobs passed. Read back the Dot destination dialog and submission guard on the live settings page. Verified both sessions, tunnel, unchanged Grok revision 10 and three pins. No switch or manual wake. Cancellation dialog tested locally only because no switch was pending.

## December 13, 2026 · 0.0.228 owner history paging

- [x] Verified deployment, both sessions, tunnel, Grok revision 8 and three unchanged pins. Dot verified paused responder and backup parity at revision 46.
- [x] Live Grok owner start at 13:24:43 Israel time followed by two successful unfiltered searches, the second a continuation, then finish and status. Both pages indicated more history. The trace contains no message text and does not prove the requested turn was reached.
- [ ] Verify answer accuracy separately from paging and Grok's saved instruction revision.

## December 13, 2026 · 0.0.227 quote pickup

- [x] Reproduced the Grok owner pickup crash after the quote reader moved to the shared context module. Verified exact same-chat quote retrieval in the managed-return RPC test. Worker checks and both packaged architectures passed.
- [x] Installed 0.0.227. Both sessions and tunnel recovered, Grok revision 8 and three pins unchanged. One waiting request cleared automatically. Observed accepted Person A start, finish and status plus a confirmed SELF assistant row. No manual replay. No claim of a separate hosted paging instruction update.

## December 13, 2026 · Return recall investigation

- [x] Synthetic direct and queued replies survived managed return and were visible in owner start and search.
- [x] Installed 0.0.222 directly from 0.0.220 after both packaged builds and worker tests passed. Verified both sessions and tunnel, Grok revision 8, three pins, last-good v5 backup and schedule.
- [x] An administrator reviewed only Person A SELF row metadata in the selected managed database. Dot assistant rows survived the return but legacy redactions left their text unavailable. Updated eligibility applies to future turns. Subsequent separately approved recovery matched the reviewed legacy false positives against the local SELF archive by exact ID. All targeted rows verified readable after transactional index rebuild. No older backup changes.
- [x] Confirmed fresh longer owner and assistant turns persisted without redaction after the fix. Dot reported exact native/backup revision 45, still paused. Grok acknowledged the instructions request. Verify its separate completion before claiming parity.
- [x] Deployed 0.0.226 after all CI checks passed. The repair route is retired. Rechecked the selected SELF metadata after restart, both sessions, tunnel, revision 8 Grok and all three pins. All previously repaired entries remain readable.
- [ ] Confirm hosted paging and recall of fresh longer turns and assistant replies. Keep the active assignment unchanged during diagnosis.

## December 13, 2026 · HA readback and 0.0.220 readiness

- [x] Installed 0.0.220 at `4071f14` after the worker and both image checks passed. Verified the running version, both logged-in sessions, tunnel, unchanged v5 slot and 24-hour schedule, Grok selection, three pins, pairing tool and four stable paired routes. The initial deployment retained backup-only mode.
- [x] In synthetic fixtures only, verified HA-owned restore in both directions, selected-file recheck after restart, cancellation during verification, tamper rejection, accepted Grok owner recall, older search, isolation, local backup and a subsequent switch.
- [x] Verified the candidate’s pre-ack cancellation, missing-target recovery, retained previous slot and restart-safe assignment binding in synthetic fixtures. The packaged reader passed both image checks.
- [x] Independent design review covered HA readback and rollback. After configuration, Dot reported executable staging with exact native and backup matches for responder revision 44 and listener revision 6. MCP readback confirmed both revisions. The responder stayed paused, listener enabled, Grok active and three pins unchanged. The staged incoming transition is revision-specific. Reconcile again after any assignment revision change. No live activation is implied.
- [x] Provisioned HA-managed return for the two current account generations. Verified the exact saved selection after restart, both sessions, 101 advertised tools including owner search, unchanged backup and schedule, and unchanged assignment and pins. The original external Grok database stays authoritative before the initial export. The dashboard can show the switch before hosted setup is ready.
- [x] Reviewed existing [group policies](authorized-users.md#managed-group-history) individually. Verified the history directive, unchanged preceding rules and unchanged topic revisions after saving. Synthetic checks covered paging, record-only, changed permissions, roster removal, cross-chat exclusion and revocation during a read or send.
- [ ] Verify live managed Grok group history under those policies after return. Personal hosted Dot member execution stays disabled.
- [x] The manual backup reached a verified slot. The dashboard shows a 24-hour interval. HA advertises the pairing and stable route operations. Version and tool checks alone do not prove a completed enrollment.
- [ ] Verify the scheduled backup separately. On an owner-authorized pairing check QR destination, successful-only promotion, both default names, welcome receipt, refreshed directory and a fresh new-phone SELF reply. Person B live acceptance is waived.
- [x] The operator completed both managed switches. See [live cutover evidence](multi-account.md). Dot confirmed genuine SELF recall, older same-lease search and delivery at revision 7. HA completed the return to Grok at revision 8. Dot independently confirmed pausing the eleven outgoing routines while keeping its listener enabled and all three pins unchanged.
- [x] After return, the dashboard showed Grok active, a scheduled 24-hour interval and a 140 KiB v5 backup sourced from Dot. The slot labels the last snapshot source. The assignment identifies the active responder.
- [ ] Verify Grok recall of a Dot-only turn and evidence of HA as sole writer. Live scheduled execution, restart and recovery remain separate checks. Review the revision-specific activation guidance before a subsequent switch.

## December 13, 2026 · Backup-only operation restored

- [x] After managed discovery was verified, HA returned to standalone backups with the original interval, slot, default and pinned assignments. The hosted Grok worker reported offline cold-open checks. Its own report cannot establish independent verification.
- [x] The dashboard and server now share the configuration check. English and Hebrew previews at desktop and narrow widths preserve backup access when switching is unavailable.
- [ ] Require an independently verified return reader before live testing. The opt-in reported-digest path does not meet that requirement. No transfer, assignment change or pairing during setup.

## December 13, 2026 · Managed test preparation

- [x] HA 0.0.218 started with managed Dot owner context restricted to the reviewed current phone generations and Grok MCP readback enabled. The HA catalog listed owner search and all five pairing and route operations. Both logins, Grok selection, pinned assignments, the existing SQLite slot and 24-hour interval survived restart.
- [x] Dot confirmed the broader pairing intent in its saved responder and matching backup. Its earlier catalog still had the old description.
- [ ] Confirm fresh hosted catalogs, Grok worker readiness and active managed listener handling before operator testing. Keep future phones outside the selected set pending review. No live restore, switch, pairing or scheduled execution inferred from setup.

## December 13, 2026 · Hosted pairing discovery

- [x] Verified 0.0.217 started in backup-only mode with both phone sessions, Grok selected, three pins, the v5 slot and daily schedule intact. The Grok mailbox acknowledged the return contract. Dot confirmed its ack format remains compatible.
- [x] Clarified automatic add-account requests in both languages for 0.0.218. Fixed-target behavior remains separate.
- [ ] Confirm hosted recognition and one fresh approved enrollment, then verify the new SELF route. No retry of prior messages.

## December 13, 2026 · Grok return verification

- [x] External worker reported generation checks and whole-file validation. Local TLS fixtures covered opted-in MCP restore, bad proofs, lost readiness response, cold selection and digest-bound acknowledgment.
- [ ] Verify deployed mode, both hosted consumers, live two-way handoff and scheduled backup separately. Keep the current selection and pins until owner testing.

## December 13, 2026 · Dynamic standalone coverage

- [x] Verified HA standalone all-linked mode after restart, including retained backup slot, interval, both logins and unchanged default and pins. Managed access remains disabled.
- [ ] Confirm scheduled completion when due. No live additional-phone backup or managed switch inferred.

## December 13, 2026 · Incoming responder activation

- [x] Reproduced an early reservation on return to Grok. The 0.0.216 regression fixture holds wake and reservation until switch-bound acknowledgment and verifies that the same fresh request then wakes and reserves once.
- [x] [0.0.216](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49084352978) passed the worker and both package checks. After startup, HA reported both phones logged in, tunnel running, original verified slot and schedule retained, assignment and pins unchanged. No live handover exercised.
- [ ] Verify hosted handover only after shared-connection authorization and external responder readiness. Preserve the existing active responder and pins until the owner tests.

## December 13, 2026 · Pairing preview freshness

- [x] The 0.0.215 preview checks current worker data, authorization and expiry. Fixtures cover code rotation, unavailable images, stale links and revocation during a read without repeat dispatch.
- [x] [0.0.215](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49083819358) passed workers and package checks and started in HA. Readback verified both logins, unchanged default and pins, retained verified v5 slot, backup schedule, five HA pairing/route names and active grant windows. The stored Grok loader includes the pairing branch. This does not establish live responder execution.
- [ ] Confirm an actual owner scan, successful-only enrollment, introduction receipt and new SELF reply in a separately initiated live request.

## December 13, 2026 · Selected-phone backup rollout

- [x] Added standalone `backup_accounts` with pinned generations. Synthetic uploads accept new groups on selected accounts and reject unlisted phones. Exact chat lists remain available.
- [x] [0.0.213](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49082457900) passed worker and both package checks. HA readback confirmed both accounts logged in, tunnel running, Grok active, pins unchanged, manual backup available and no verified slot. Standby Dot reviewed compatibility without any access change.
- [x] Person A first owner-operated **Back up now** succeeded. HA published a verified SQLite v5 slot and showed the 24-hour schedule active. Grok remained selected and all pins stayed unchanged. Do not repeat the manual acceptance.
- [x] External worker reported matching selected-phone validation and assignment checks in its loader. Verify the first scheduled run when due.
- [x] [0.0.214](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49083470273) passed worker and both package checks. HA readback verified standalone policy, the prior v5 backup slot, schedule, default responder and pins unchanged. Managed access stays off. Verified selected-account restore, activation acknowledgment, recent context and older search in synthetic tests. Mixed-account snapshots outside the selection fail validation.
- [x] Synthetic TLS return exercised a fresh Python process reading the selected file before acknowledgment. Wrong pins, changed assignment, stray WAL and post-ack reuse fail closed.
- [ ] Verify private external reader, shared connector authorization, deployed managed policy and actual hosted access before claiming round-trip readiness. No second-account expansion, paired-phone acceptance or bidirectional restore is implied by this backup.

## December 13, 2026 · Backup availability

- [x] [0.0.212](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49081324727) passed worker and package checks. English and Hebrew controls were checked at 390 and 1280 px. On HA, Settings returned a visible disabled **Back up now** control with setup guidance and no submission form. The interval survived restart. Both accounts were logged in, Grok remained active at revision 6 and three pins were preserved.
- [ ] Verify matching private scope and receiver deployment before making the control actionable. First live use is an owner action. No transfer was initiated during dashboard verification.

## December 13, 2026 · HA-triggered standalone backup

- [x] [Private reader client](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49080306403) passed synthetic HTTPS checks including failed application readback, rejected credentials, mismatched proofs and replay. No production reader was installed.
- [x] [Exact standalone policy](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49080607324) rejected missing, additional and substituted chats and preserved the verified slot. The [manual trigger](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49080818172) issued a single mock webhook and rejected a stale form. Exercised the synthetic UI at 390 and 1280 px in English and Hebrew.
- [x] HA 0.0.211 started with two phones logged in, tunnel connected, saved interval retained, Grok default/direct revision 6 and three pins. Hosted Dot confirmed no client changes needed. This release adds no new Dot access.
- [ ] Verify the exact private bindings and external receiver before configuring standalone mode. Confirm a real HA request reaches the matching verified slot before claiming successful delivery. Reverse switching still requires the dedicated external reader.

## December 13, 2026 · Dashboard backup interval

- [x] [0.0.209 checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49079672553) passed on both packaged architectures and workers. Tested the interval form at 390 and 1280 px in English and Hebrew with a synthetic registry. Saving retained scroll position and selection. Verified rejection of stale edits and invalid intervals, persistence across fresh connections, waiting for a verified slot, one external wake and no periodic managed Dot snapshot.
- [x] Supervisor reported 0.0.209 started. Ingress saved and returned the interval. Two accounts remained logged in, tunnel running, Grok default/direct revision 6 with three pins. The service is not yet configured. A stored interval alone does not enable transfers.
- [x] Hosted Dot reported matched 0.0.208 reference backups for the paused responder and enabled assignment listener. No live search evidence.
- [ ] Confirm the external worker has no duplicate timer and verify the first authorized backup and subsequent scheduled wake. Keep the existing verified snapshot intact on error. See [scheduled backup setup](context-handoff.md#scheduled-grok-backup).

## December 13, 2026 · Managed history scope

- [x] [CI for e850ea4](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49078653307) passed workers and both packaged architectures. After the 0.0.208 update, Supervisor reported started, two accounts were logged in, the tunnel was running and assignment revision 6 retained Grok as default and direct responder with three pins.
- [ ] The optional context service remains unconfigured. Verify approved account scope and source retention, private external reader and selector, hosted adoption, and a first verified standalone backup before a real round trip. Catalog visibility alone cannot verify a restore. No live QR scan, transfer or cutover was performed for this release.

Release 0.0.208 preserves retained history at merge and adds all-linked scope, verified SELF identity and paged search. Synthetic checks recovered old entries and rejected another account, another chat, a different event and a released lease. Member access is unchanged. Synthetic tests cover incorrect identifiers and stale generations. A separate synthetic browser check exercised live progress, backup timestamp refresh, cancellation, selection and acknowledgment locking at 390 and 1280 px in English and Hebrew. No live history or bot changes were used.

## December 13, 2026 · Mixed storage round trip

- [x] Synthetic local TLS test of external Grok → HA-managed Dot → external Grok and a subsequent standalone backup. Preserve the prior message and the new question and receipt-confirmed reply. Reject an empty replacement volume when the external host supplies the committed selection.
- [x] Hosted Dot reported exact responder revision 40 and assignment listener revision 3 after 0.0.207. Pairing and managed history guidance remain inactive.
- [x] External worker reported synthetic selector and rollback tests for the staged pre-0.0.208 adapter. A separate [CI run](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49078935843) verified the offline scope review accepts both a fixed map and the linked-chat predicate. No live database is included in the runtime backup.
- [ ] Verify the external worker preserves older rows through import **and the next write** and pages through earlier owner turns. The previously reviewed worker applies age and count pruning independently of HA. Confirm its private reader and independently stored switch marker before reverse activation.
- [ ] Verify hosted worker adoption, independently stored selection and real approved backup. No live history access is implied by these checks.

## December 13, 2026 · Pairing and restored selection checks

Synthetic tests passed for expiration during authorization and enrollment, identity change at shutdown, both welcome names, and missing active selector files after commit. [Worker and package CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49076932502) passed. Supervisor reported 0.0.207 started after an empty queue check. Both accounts returned to logged in with a running tunnel. Authenticated assignment readback confirmed Grok default and direct at revision 6 with all three pins. The separately installed external worker remains unverified. Verify the hosted runtime and owner scan separately. No live QR or switch was used for these tests.

## December 13, 2026 · External database selection

- [x] Share selection for the external backup and restore paths. Verify fresh-process SQLite reopening, reject missing and redirected pointers, and check rollback with synthetic data.
- [ ] Verify that the hosted runtime adopts the selector for every open, including after restart. The fixed source path reported by the hosted responder cannot establish restored access. Keep live transfer disabled pending authorized scope, worker readiness and actual deployment readback.

## December 13, 2026 · 0.0.206 managed Dot verification

HA verifies the staged owner database before committing the assignment. Managed Dot then verifies routes and native activation and acknowledges the same switch. The first accepted owner start confirms actual access. Synthetic tests cover cancellation, damaged staging, matched evidence, bounded owner recall and external pointer rollback. Hosted discovery now includes paired routing, switch-aware acknowledgment and schema v5 completion. Live history scope, external worker provisioning, controller adoption, backup timing and a real two-way trial remain pending. [CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49075527933) passed on the worker and both package architectures. Supervisor reported 0.0.206 started. Dashboard readback showed two logged-in accounts and the tunnel running. The authenticated assignment still selected Grok at revision 6 with three pins. Context service remains unconfigured. No live activation, data transfer or QR trial was performed.

## December 13, 2026 · Candidate managed Dot read path

The opt-in owner start result reuses the managed SQLite reader. Synthetic checks cover the HTTP response, pending activation, role and requester mismatch, wrong caller, wrong chat, stale event and revoked lease. No production enablement or transfer. Hosted task-specific authentication and a cold no-send readiness wake remain unverified. The controller alone cannot supply that evidence.

## December 13, 2026 · Hosted catalog refresh verified

After Refresh tools in ChatGPT settings, the web catalog exposed all 100 operations. A subsequent hosted Dot turn verified the matching plugin, five pairing operations, optional switch ID and schema versions 4 and 5. This supersedes the older discovery result below. The managed owner-start fixture recovered a pre-transfer owner turn through an actual local reservation without disclosing a same-chat member turn. Live target verification is still pending.

## December 13, 2026 · Hosted catalog comparison

Authenticated app ingress listed 100 shared operations, including all five automatic pairing tools. Hosted Dot reported 95, missing those five, v4-only completion schemas and revision-only assignment acknowledgment. Responder revision 38 and assignment listener revision 2 matched their backups. Recheck [pairing discovery](owner-phone-pairing.md#diagnose-missing-pairing-tools-before-requesting-a-qr) and [handoff schemas](context-handoff.md#detect-a-stale-connector) after refreshing the intended connection. Neither catalog establishes a live enrollment or target readback.

## December 13, 2026 · 0.0.205 backup readback

An external upload removed before completion previously returned a false success. The server now checks stored bytes and file identity before replacing the verified slot. Synthetic coverage passed for deletion, same-size corruption and cancellation during readback (29 context tests and 7 v5 tests). Worker and both architecture checks passed. Supervisor reported 0.0.205 started, both accounts logged in, tunnel up and unchanged pairing configuration. The first connector read timed out during startup. The next confirmed Grok at revision 6 and three preserved pins. No live backup, pairing or switch was attempted. The context service remains unconfigured pending approved scopes and worker integration.

## December 13, 2026 · Pairing link compatibility

Supervisor confirmed 0.0.204 started after the app-link setting was applied and the app restarted. The dashboard showed two logged-in accounts and the tunnel running. The first connector read failed during startup. A fresh assignment read confirmed Grok as default and direct responder at revision 6 with three pins. Dot remains paused, with responder revision 38 and assignment listener revision 2 matching their backups. Dot's last catalog lacked the pairing routes. The server gap remains 400 ms. Phone preview order, live enrollment, a verified backup and a cold responder handoff remain unverified. Keep the current responder until the target has proved access.

## December 13, 2026 · 0.0.202 cutover and 0.0.203 timing

Supervisor reported 0.0.202 started after worker and both package checks passed. Two account logins and tunnel health were visible. Grok remained selected with three preserved pins. Real enrollment and cold context handoff remain pending. The preview ordering issue recurred at 300 ms. The 0.0.203 build increases the shared delay to 400 ms. A phone preview still needs live verification.

## December 13, 2026 · 0.0.202

- [x] Synthetic verification. Require the incoming assignment acknowledgment to identify the exact pending handoff. Ordinary changes retain revision-only acknowledgment.
- [x] Synthetic check. Prevent a second switch until the incoming responder acknowledges activation. Refuse handoffs when the direct responder is pinned. Preserve unrelated pins.
- [x] Local and server history scope refusals surface as `scope_review`. Synthetic checks confirmed the last verified backup survives and a local refusal sends no database.
- [x] Synthetic enrollment through assignment and `paired_phone__route_check` verified both default names, handover to the incoming bot, stale revision rejection and removal after sign-out. Mocked Slack verification rejected standby recall and cancelled readiness. Hosted enrollment and cold responder verification remain pending.
- [x] Implement [automatic owner pairing and account directory changes](owner-phone-pairing.md), generation-bound paired phone calls and [standalone backup and three-stage handoff](context-handoff.md). The [Linux worker and two packaged builds](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49053567136) passed for the candidate with the active-bot backup timer. The 21 synthetic context tests include active-only scheduling and the assignment acknowledgment gate. Hosted Dot reported no responder-specific credential binding or verification wake while paused. HA remains on 0.0.201.
- [ ] Verify approved scope, snapshot readback, controller adoption, cancellation and assignment receipts in both directions. Check managed Dot access on first use and dedicated Grok preflight before activation. Keep the current default and pins until authorized acceptance.
- [ ] Verify Person A enrollment, directory refresh and welcome receipt after a real scan. Person B live acceptance waived. No live enrollment or production history transfer is established here.


## Planned dashboard permissions for questions about another account

The account detail card lists saved outgoing grants with their Read or Write role. When empty, it explains that the current account has no access to other WhatsApp accounts.

Every account starts with an empty set of accounts it may query. In an account’s dashboard, **Add permissions** opens a dialog listing the other linked accounts. Show the direction explicitly (“This account may read information from…”), support both granting and revoking, and persist the selection against both account generations. Deleting or relinking either account invalidates the old grant. No reciprocal or transitive grants. The owner chooses No access, Read, or Write for each target. Write includes Read plus sending and deleting as the selected account within its approved operations. Editing, managing approvals, credentials and automation-library data are outside this grant.

The shared cloud listener authenticates one connector identity. An account prefix selects a destination; it cannot attest which account received a person's question. Before enabling this control, bind each WhatsApp-originated agent run to an authenticated source event and a short-lived account-scoped execution credential. Its tool environment must exclude unrestricted shared credentials, including indirect automation dispatch. Check the current directional grant on every delegated read and preserve the destination's existing chat, operation and history restrictions. Keep independently owner-authorized scheduled cross-account workflows separately scoped. Durable grants belong to the HA owner dashboard, never to model-supplied request fields.

Acceptance requires server-side denial by default, A-to-B success after an explicit grant, reverse and third-account denial, immediate revocation, slot reuse isolation, denied Read-role writes, Write-role target identity and delete restrictions, and denial of direct target-tool bypass from the restricted execution environment. Exercise these cases with synthetic accounts before a Person A live test. The dashboard and persistent directional roles are implemented. Source-bound agent enforcement and live acceptance remain pending.
 
Dot runtime inspection (test `32e3ff9e-c77d-4ae4-aa63-5d0d073f3030`) found no per-automation tool allowlist or connection selector in the exposed schema. Availability of an isolated execution context remains unknown. Keep restricted credentials out of any run which also has the privileged connection. Require a denied direct-tool call in an independently verified isolated environment before advertising production isolation.

## Release 0.0.42

Native reaction validation passed on ARM64 and AMD64 (Actions 47603949058). Worker image 0.1.47 was published (47604380257), pinned by manifest digest, and the packaged app checks passed (47604590425). Supervisor reported 0.0.42 started after installation with backup enabled. The outgoing reaction archive change is deployed. Positive live readback subsequently passed on December 6 (see Current live acceptance). No requester credentials or delegated grants were provisioned by this upgrade.

## December 6 deployment and self-chat observation

Home Assistant installed 0.0.41 with backup enabled and reported the app started. The release rechecks interrupted Drive jobs for a confirmed delivery receipt before deleting staged files. The interrupted 5 MiB demonstration still lacks a verified receipt and cleanup remains pending.

The owner confirmed receipt of one MCP-originated Person A self-chat message containing an invocation name. At the subsequent Slack observation wake, Dot saw no independent WhatsApp invocation for that source and no start, finish or reply receipt. This test verifies delivery to the self-chat only. The earlier phone-originated invocation did wake Dot, but its start request was denied.

## How this goal runs Dot tests

Verify each API with one successful live acceptance test on Person A. Count an existing verified pass. After a failure, diagnose and fix the cause, then retry within the approved scope. Before retrying a write with an uncertain outcome, reconcile the original job or message receipt to prevent duplicate actions. Stop live testing that API once it passes. Record Person B live acceptance as waived; both accounts remain implementation targets. This rule supersedes earlier dual-account test checklists.

Codex sends each authorized test directly to Dot through the verified private Slack subscription with the prefix `CODEX-DOT-TEST` and a unique request ID. Record the ID and the expected result. After dispatch, keep the goal active and await Dot’s direct reply in the originating Codex chat. Continue independent work in the meantime. A delayed reply alone is neither a failed test nor a reason to resend or ask the owner to relay the prompt. Match the reply to its request, verify the evidence, update the plan, and continue. Ask the owner only when a test requires a new permission or an owner-only decision.

## Account discovery for recovery

Active goal: expose read-only shared `list_accounts({})` to new and existing agents. Match saved references to dashboard labels and tool prefixes on authorized native routes. Local tests cover unbound accounts, deletion and slot reuse. On December 6 Dot discovered and called the shared tool once from its cloud runtime. It returned two accounts, both with display names and account-qualified prefixes matching their saved automation bindings.

## Agent setup and permission discovery

Active goal: implement, document, deploy and verify the account-qualified `list_invocation_names`, `list_chat_grants`, `chat_grant_status` and `account_readiness` contracts. Include active-versus-pending invocation settings, operation-specific constraints, account isolation and restore integration. See the [discovery schemas, workflow and acceptance criteria](agent-discovery.md). These four tools are planned.

## Active goal additions — December 6

The owner selected the following nine capability groups for the shared MCP. Track each through implementation, account-scoped exposure, documentation and acceptance.

| Selection | Capability | Tools | Status |
| --- | --- | --- | --- |
| 1 | Forward an existing message | `forward_message` | Exact source/message/destination provisioning tested; live activation pending |
| 2 | Read poll results | `poll_results` | Exact-poll worker provisioning tested; live activation pending |
| 3 | Delete a message | `delete_message` | Exact Person A target provisioning tested locally; live activation pending |
| 6 | List chats and resolve a chat reference | `list_chats`, `resolve_chat_reference` | Allowlisted archive listing implemented in source; exact chat-reference provisioning tested; live exposure pending |
| 7 | Search messages and read recent messages across approved chats | `search_messages`, `recent_messages` | Native per-chat query scopes tested; live configuration pending |
| 8 | Fetch older history | `fetch_older_messages` | Explicit source, count and wait provisioning tested; live activation pending |
| 9 | Search contacts, inspect a contact and check a number | `search_contacts`, `contact_info`, `check_number` | Contact-search filtering, private contact details and number scopes tested; live configuration pending |
| 10 | Retrieve a profile picture | `get_profile_picture` | Approved-target thumbnail scope tested; full-size access and live activation pending |
| 11 | Send a location or contact card | `send_location`, `send_contact` | Exact payload and recipient configuration tested; live activation pending |

The nine groups contain 14 tools. The pinned native cloud harness passed on December 6 using synthetic account fixtures. Its suites cover forwarding source and destination checks, poll-result access, message mutations, directory and identity reads, archive search and paging, history reads, and scoped contact/location sends. No live grants were changed by this test. Production route configuration and Dot discovery remain pending.

Use existing account-specific authorization. Directory and archive results must respect the permitted sources. Forwarding requires both an authorized source and destination. Deletion must enforce the exact message and account rules. Adding a capability to the plan does not activate a live grant. Keep Person B's live-test waiver and explicit restrictions. Coordinate authorized Dot acceptance through the private Slack relay.

## Fresh Dot migration acceptance after the active goal

Start this end-to-end test only after the active goal passes. Use a new Dot with no prior conversation, saved automations or knowledge of this MCP. Give it the published onboarding guide and normal owner-assisted connection approvals. Record any undocumented step or instruction it needs.

1. Capture the existing system’s automation keys, revisions, enabled states, trigger bindings, checkpoints, pending actions and current executor. Verify the backup against the source. Keep the current Dot running while the new Dot stages its restore with execution disabled.
2. Have the new Dot connect to the shared private MCP and Slack using the guide. Verify the account-qualified tools, authenticated Slack publisher, channel and event filters. Establish or reauthorize connections through supported flows and keep credentials in secure storage.
3. Restore all 12 automations from the MCP into the new Dot. Reopen each restored definition and compare its instructions, schedule, timezone, dependencies, account routes and checkpoint against the source. Report missing dependencies, unknown state and any manual setup.
4. At an owner-approved handoff, stop the old executor, save final checkpoints, reconcile pending sends and Drive jobs, and transfer execution ownership. Activate each intended schedule or subscription once. Preserve a rollback path that fences the new executor before the old one resumes.
5. Verify a real Slack event wakes the new Dot, it calls the correct shared MCP route, completes the approved action once and advances its checkpoint. Confirm a scheduled automation also runs at its intended time. Verify duplicate-event handling and observe normal authorized runs for all 12 automations, recording outcomes and unresolved branches. Use Person A for deliberate live API tests; Person B coverage may use existing authorized run history.
6. Report end-to-end PASS only when the new Dot operates independently of the old Dot and Mac, all intended automations and connections are accounted for, and receipts, action records and checkpoints show continuity without duplicate sends. Record any unexercised branch separately. Update the onboarding guide with every correction found during the test.

## Shared app deployment evidence

December 6: 0.0.36 passed the worker, AMD64 and ARM64 CI jobs. HA installed the update with backup enabled. A separate HA query confirmed version 0.0.36 with the installation complete. This deploys the Drive retry checks. The interrupted job still requires separate reconciliation.

On December 6, the release workflow passed for 0.0.35. Home Assistant installed the app with backup enabled and reported installed and latest versions both 0.0.35. Account-specific grants and live acceptance are tracked separately above.

## Next goal backlog

Reserved for the next goal. Listing a capability here grants no live access.

1. Check message delivery and read receipts (`message_receipts`).
2. Mark messages as read (`mark_read`).
3. Manage chat settings such as archiving and pinning (`set_chat_state`).
4. Set a chat’s disappearing-message timer (`set_disappearing_timer`).
5. Read and publish WhatsApp Status updates (`list_status_updates`, `post_status`).
6. View call history and reject incoming calls (`list_calls`, `reject_call`).
7. Create or leave groups (`create_group`, `leave_group`).
8. Manage group members, group details and invite links (`update_group_members`, `set_group_info`, `group_invite_link`).

## Invocation response latency

One owner-reported December 6 run took 57 seconds from Slack receipt to acknowledgment and 43 more seconds to the final edit. Typing appeared about 20 seconds after acknowledgment. This sample cannot establish percentiles or attribute delay to the worker. The scoped gateway currently initializes and closes a worker MCP session for each tool call. Gateway timing instrumentation records initialization, initialized notification, operation and close durations without recording arguments or results.

A December 6 read-only query of the running HA app log returned two instrumented calls. The gateway measured 27 ms total for one Drive status call (3 ms initialize, 1 ms initialized notification, 21 ms operation, 1 ms close) and 434 ms total for one media retrieval (2, 1, 428 and 1 ms respectively). Elapsed totals include overhead and stages are rounded down. Neither sample is an invocation acknowledgment or final edit. Invocation p50/p95, agent wake time and model preparation time remain unmeasured. Collect correlated invocation samples before attributing the observed delay to the gateway.

A concurrent local regression starts two independent library clients on the same verified synthetic source and executor, both initially claiming epoch zero. The composed lease-and-reserve operation returns one executable action and one duplicate with the same action key and lease epoch. This covers the reservation transaction before any WhatsApp side effect. Live acknowledgment timing and delivery still need the full invocation operation.

The native worker source now optionally emits a private SOURCE1 datagram immediately before the usual invocation wake. It carries the event kind, source UTC timestamp, original message ID and canonical chat. For an edit the ID identifies the edited message and the time comes from the edit. The flag is off by default. Both account build patch sequences applied against the pinned upstream source. A default-off receiver in shared-app source now consumes these events locally, validates the account generation and ten-minute source age, and deduplicates exact event identities in SQLite. A socket-pair fixture verified new/edit distinction, duplicate suppression, rejection during account deletion and legacy wake passthrough. SQLite errors leave the normal Slack wake path available. Runtime worker packaging, source consumption by the compound operation and live acceptance are pending; current Slack subscriptions continue to use their established marker.

The internal finish transaction binds the confirmed action to the same account generation, chat and source as the reservation, checks executor ownership and atomically saves the confirmed evidence and checkpoint. A stale checkpoint revision rolls back both changes; an identical retry returns the same checkpoint revision. The cloud finish tool and provider side effects are still pending.

The invocation provider now calls the account’s scoped send, edit and typing operations. It supports Hebrew and English acknowledgments and verifies the same-chat outgoing receipt and exact edit ID. Synthetic tests cover missing edit permission and uncertain or mismatched receipts. The provider is not yet bound to a live invocation tool.

The internal account archive verifier checks the exact current owner-authored source, message/edit timestamp, invocation names, expiry, deletion and transport-test markers. It returns verification and whether a later same-chat message exists, without returning message text. A fixture covers same-second ordering and changed edits. Linking verification and dispatch into the exposed start operation remains pending.

The internal invocation session now reserves acknowledgment and final dispatch before calling the scoped provider. It stores the confirmed final receipt before checkpoint persistence, so retrying a stale checkpoint can complete without repeating the WhatsApp edit. A local fixture exercised duplicate start, final edit, checkpoint conflict and successful retry. Tool routing, lifecycle cleanup and live verification remain pending.

The internal session refreshes typing on a four-second application timer for at most 90 seconds. Each refresh checks the action, account generation, lease and source verification. Finishing or losing ownership stops refresh and attempts to clear typing. Local fixtures exercise timeout and lease loss. These timer values are application choices; client display duration, process-restart cleanup and live provider behavior remain unverified.

The candidate shared catalog binds both account-qualified invocation operations to an explicit per-chat automation route. A disposable catalog test exercised discovery, verified source selection, native preflight, reply-only typing, mandatory quote, final receipt and checkpoint retry. Production configuration, worker upgrade and Dot discovery remain open.

The current native signal contains only `INVOKE:<chat JID>`. The publisher holds pending invocation datagrams in a set, so two invocations in the same chat can produce one Slack wake. The Slack marker identifies an account and alias but cannot identify the message, order two nearby requests, or distinguish an edit. Before acknowledging, the compound operation must verify the exact source against the account archive or a trusted worker event record. A wake timestamp or caller-supplied message ID alone cannot prove that association. Preserve the current Slack marker for existing subscriptions. Treat the wake as a cue to inspect eligible sources, and key reservations by verified source identity and the applicable edit policy.

- [ ] Correlate trigger arrival, agent wake, validation, acknowledgment, typing, model preparation, finish and cleanup using UTC timestamps. Measure p50/p95 with sample counts and separate gateway, worker and agent intervals.
- [ ] Add account-qualified invocation_start and invocation_finish. Bind fresh verified owner source, actual account, exact chat, automation lease/fence, dedup key and reserved action before any side effect. Reject duplicate, stale, test-marker and unauthorized events. Recover uncertain external outcomes without blind retry.
- [ ] Enable an editable localized AI acknowledgment only under an existing matching edit grant. Bind the final edit to its exact receipt. Otherwise type and send one final reply. Preserve mandatory quoting; decide optional quoting before sending the acknowledgment because edits cannot change its quote.
- [ ] Maintain typing during active preparation with verified provider refresh semantics, timeout and cleanup on finish, cancellation, lease loss or restart. Keep private notifications outside the critical path.
- [ ] Cover concurrency, interruption, isolation and no-duplicate behavior offline, then verify with authorized self-chat traffic. Publish schemas and client instructions when implemented.

## Current live acceptance — December 6

The recording test ran on combined app 0.0.33. Supervisor subsequently confirmed installation of 0.0.47. Both packaged architectures passed [release checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47595163981). The owner renewed only the Person A recording read until 02:48:58 UTC. Dot retrieved the recording once with the base64 option at approximately 02:16:30 UTC. Its byte count and independently calculated SHA-256 matched the original fixture. Its cloud transcript matched the expected words. Dot verified removal of temporary audio, model and environment at 02:16:39 UTC.

| Capability | Person A | Person B |
| --- | --- | --- |
| Image attachment and OCR | Exact image text verified by Dot | Live test waived by owner |
| Audio attachment and transcription | PASS on a 20,329-byte Ogg Opus document via scoped get_media, base64, FFmpeg PCM decode and cloud-local Faster-Whisper | Live test waived by owner |
| Emoji reaction read | PASS. The scoped read returned the newly applied 🎧 from the expected account at 04:04:50 UTC. Coverage is limited to observed reactions | Live test waived by owner |
| Add an emoji reaction | PASS. One 🎧 accepted at 04:04:46 UTC and confirmed by readback. A later separately authorized 👍 was accepted on retry after a timeout | Live test waived by owner |
| Opt-in transfer notice | Same-message edits verified; first transfer showed delivery. Second upload reached 100% at Google but HA delivery was interrupted | Live test waived by owner |
| Drive and HA cleanup | Successful staged test objects independently checked. The interrupted demonstration has no delivery receipt and remains under review | Successful 100 MB staged object independently checked |

HA release 0.0.61 records the first intermediate Drive download percentage in `ha_fetch_sample`, with received bytes and observation time. The automated streaming test verified 50%. A live sample from an authorized transfer is still pending. See [document transfer verification](2gb-file-send.md).

The December 6 read/progress pilot expires at 01:38:58 UTC. Deployment does not renew this window. Posting the remaining acceptance results or separately authorizing a reaction write does not authorize a third document send.

## Current status — December 6, 2026

The combined HA app serves two linked accounts through one shared plugin. All 12 automation definitions use the shared routes. Dot verified normal execution through A (text send) and B (scoped message list). Earlier pilot entries below describe their status at the time of each test.

- [x] Private Drive document delivery: 100,000,000 bytes from each account and 2,000,000,000 bytes from A. The owner waived the 2 GB B test. MCP reported Drive deletion.
- [x] Portable backup: Dot independently verified all 12 definitions. An encrypted HA app snapshot was taken after export. Release 0.0.19 adds optional readable descriptions.
- [x] Initial checkpoints saved for all 12 definitions. HA showed ten at revision 1 and two at revision 2. Dot reports the lease, action reservation and post-run checkpoint protocol was installed on all 12 and initial leases released.
- [ ] Correlate subsequent checkpoint advancement with normal authorized runs. A nonzero or increased revision by itself does not prove which run wrote it or establish historical coverage.
- [ ] Verify the 12 readable names and descriptions. Complete a disabled restore rehearsal with a separately authorized agent, validate scheduler and Slack bindings, reconcile uncertain actions and test exclusive handoff before activation. Refresh the encrypted HA snapshot after verified metadata and checkpoint updates.
- [ ] Follow up on the automation branches Dot reported inactive, including scoped incoming attachments, OCR/transcription and message reactions. Check actual shared-tool availability before enabling a branch.
- [x] Independent staging cleanup check: six fresh Drive metadata lookups returned 404; both active accounts had empty scratch directories and no matching temporary payload descriptors.
- [x] Opt-in in-chat upload progress: Dot confirmed all twenty 5% increments on the second demonstration.
- [ ] HA fetch-progress acceptance remains separate. The interrupted 5 MiB job still reports 100% Google upload, no WhatsApp receipt and review required. Keep the staged file pending receipt reconciliation. See [the file-send plan](2gb-file-send.md).

Named chat lookup and separate owner-issued read grants are implemented for native shared routes in 0.0.24. Live catalog and account-isolation acceptance remain pending.

The scoped reaction-read regression passed on both architectures in [CI run 47574081394](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47574081394). The 0.0.22 candidate with per-account upload acknowledgments passed [CI run 47574606331](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47574606331). Live acceptance remains pending.

See [the backup and handoff guide](dot-automation-library.md) and [the account cutover record](multi-account.md).


## Cloud automation status (December 5)

Dot reports all 12 automation definitions migrated to cloud-only routing.
The owner approved Dot enforcing each automation’s purpose. HA enforces account,
chat, operation and technical limits. Person B's live catalog includes
`list_messages`, `message_context`, and `send_message`; its private plugin refresh
was requested. Wrong-chat calls were denied. Person A's corresponding grants
are staged. Wait for its active 2 GB Drive transfer and cleanup before restarting
the app. Person A’s restricted text edit requires a separate image with the
text-only edit guard. See the [Dot operating guide](dot-operating-guide.md#automation-grants).

## Remaining resume integration — implementation order

Candidate progress: separate consent, durable intent, independent read-only
callback and private resume delivery now compose in a synthetic two-hop TLS test.
The runtime-pinned client validates exact receipts and does not retry delivery.
The candidate child factory additionally binds reservation to its actual private
controller pipe, with held-cycle checks and no implicit worker startup.
This proves reservation transport only. Authenticated HA action/provisioning,
actual held-state evidence, parent lifecycle, worker startup and uncertain-start
reconciliation remain open in the sequence below; live access is unchanged.
Status-only reconciliation now recovers existing uncertain delivery receipts from
the same parent boot after operator reconstruction; it never reissues resume.
Parent boot loss and actual worker-start reconciliation remain incomplete.
Managed-runtime lifecycle now optionally monitors a resume listener and closes it
before drain/shutdown; generated-parent construction remains disabled.
A one-use acknowledged reservation can now feed explicit configured worker
factories, retaining handles and draining on partial failure. This candidate is
not yet selected by generated parents; account health and cloud acceptance remain
separate from process liveness.
The optional managed parent loop now adopts replacement handles after the
one-use handoff, and final cleanup selects those same handles. Generated startup
still needs to construct/pass the owned lifecycle and private resume listener.
The invocation publisher now has a one-use clean-stop replacement factory that
rebinds its consumed event socket while preserving saved configuration. Generated A/B startup now selects
that factory only through a trusted explicit resume hook; default startup remains
disabled. Gateway hook, production private configuration/consent/evidence and
new reviewed artifacts remain unfinished.

The local atomic transition and opt-in inherited-pipe command are prerequisites,
not a live resume feature. Complete these before enabling generated parents or
exposing a resume action:

1. Persist distinct bounded resume consent in the rollout journal, binding the
   plan, account, current parent runtime/profile, held cycle and reviewed evidence.
   Use an authenticated administrator identity. Update approval and an evidence
   hash alone must not authorize resume. Retries retain the same record; revoked
   or expired consent cannot renew itself.
2. Require verified target installation observations, fresh account-isolated held
   state/preservation checks, no active or unknown work or Supervisor operation,
   and the reviewed recovery point. Commit a durable per-parent intent before
   delivery. A changed parent runtime or maintenance cycle invalidates that intent.
3. Add narrow authorization through the owning parent's private control/callback
   boundary; retain default-disabled startup. Restart only its configured workers
   after the controller acknowledgement. Do not recreate credentials, grants,
   recipient permissions or tunnel identities during restart.
4. Treat uncertain delivery, acknowledgement or worker startup as requiring
   reconciliation: close admission and retain ownership/unknown records. A status
   query must not repeat a release/send. Shutdown must not falsely finish a runtime
   whose workers may still be running.
5. Verify actual worker and account health, then separately authorized cloud
   acceptance for both accounts. Restore explicitly reviewed temporary settings
   only after checking drift. Installation observations, open admission and worker
   health do not by themselves prove Dot's end-to-end behavior.

Required fault coverage includes expired/revoked/foreign consent, changed runtime
or cycle, repeated commands, lost acknowledgement, partial worker startup,
controller/parent crashes and account isolation. Until these pass, production
resume and the full migration remain incomplete.

## Goal

December 5 candidate progress: private HA entry selection now binds a reviewed
bootstrap to an exact maintenance record without renewing its window or recording
consent. Sixteen local bootstrap/package checks passed; native entry validation
is pending. Provider provisioning, partial-rollout recovery, approved resume and
full live acceptance remain open. See the current independent queue for evidence.
The maintenance record and selection APIs now also have a bundled stdin-only
preparation command; this does not activate the proposal or grant live access.
Version 2 of that command also prepares the three operator callback/parent
bindings offline. Parent-side configuration distribution and approved resume
remain separate incomplete lifecycle work. Grouped operator TLS provisioning
passed native ARM64/AMD64 run `47528777042`; composed preparation passed
`47529221233`, and packaged HA entry denial passed `47528890532` on both platforms.
Parent callback provisioning now has a stdin-only source CLI for all three roles;
native command validation, reviewed distribution/activation and resume remain
unfinished. This change is not automatically present in published runtime images.
The local release primitive now atomically reserves the next supervised runtime
with reviewed gate release (42 local tests passed). Native run `47529822793` is
active. It has no remote/HA exposure; approved resume and worker startup remain
unfinished, so this does not enable any live release operation.

Validation correction (December 5): native runs `47519582902` and
`47519765179` passed included checks; the latter confirmed combined recovery
loader wiring in HA on both architectures. They did not run the newly extended
root-private combined provisioning test module. That module now has an explicit
native workflow step. Run `47520495720` at `a158db7` passed both architectures;
logs confirm all eight setup tests, including the three new root-private cases.
See [independent queue](independent-work-queue.md).

Dot must handle authorized WhatsApp invocations, reads, replies and media for
**both Person A and Person B** through the Raspberry Pi running HA, with the Mac
disconnected. Accounts, aliases, credentials and approvals stay isolated.
No completed media payload may remain in the MCP/HA storage.

**Required scope expansion:** provide the complete pinned upstream MCP capability
set for both accounts through the HA cloud gateway, including `send_poll` and
`poll_results`, with operation-specific permissions, independent acceptance and
Dot documentation. Track every tool in [the capability parity matrix](cloud-capability-parity.md).
The goal is not complete after text/media alone; full supported-tool parity is
required. “All protocols” here means the supported MCP operations, not unsupported
WhatsApp features or unrestricted access.

**Message fidelity requirement (2026-12-04):** both accounts must expose Unicode
emojis in text/captions, same-chat quoted replies, and message reactions to Dot.
Incoming reaction storage/read support is a required project extension: the
pinned upstream can send reactions but intentionally does not archive them.
Candidate implementation and local tests are complete; installation and independent cloud acceptance remain pending. See the
[message fidelity gates](cloud-capability-parity.md#emojis-quoted-replies-and-reactions).

## Current engineering and remaining gates

**The full goal is not complete.** Code, published candidates, installed services
and independent cloud acceptance are separate stages. Historical approvals below
are expired; none authorizes new live calls, restarts or permission changes.

### Installed versus prepared

- Last read-only HA inventory, **December 5, 2026, 04:00 UTC**: Person A/B
  **0.1.30**, gateway **0.0.8**, all started and matching store versions. A/B
  auto-update was enabled; gateway auto-update was disabled. HA Core 2026.12.0
  on ARM64 was observed. This is not a fresh WhatsApp health check.
- Published, registry-verified runtime candidate: **0.1.36 / 0.0.14**, exact source
  `8e20563efaba2f77f186faee618eeaa1702a69d2`, publication `47516765091`.
  It remains uninstalled; managed activation is default-off. See
  [candidate details](cloud-candidate-0.1.36.md) and
  [reviewed image bindings](reviewed-artifact-bundles.json).
- The runtime recovery inventory and directory snapshot changes are included in
  this candidate. Operator integration and later test-only restoration work are
  separate source artifacts; they do not install anything on HA. New recovery contracts require
  matching reviewed runtime and operator code; older responses fail closed.
- The HA setup integration and trusted operator tooling are implemented and tested
  in fixtures, but have not been installed or activated on live HA.

### Completion map

| Area | Implemented or verified | Still required |
| --- | --- | --- |
| Both cloud connections | Dot independently proved cloud-only health, bounded reads/text and 35-byte media upload/download for both accounts. | Fresh approved production scopes and current acceptance. All earlier pilot grants expired. |
| Original MCP capabilities | Original catalog/schema forwarding and scoped synthetic transport tests; candidate includes `send_poll`, other pinned upstream tools, Unicode, quoted replies and incoming reactions. | Independent production proof for every required row in [capability parity](cloud-capability-parity.md), including message fidelity. Text/media pilots do not prove all tools. |
| Invocation and replies | New-message/edit invocation routing, account-local AUTO aliases and permission separation are implemented. Recovery retains uncertain delivery outcomes. | Owner-context invocation → Slack wake → Dot authorized read/reply, with the Mac physically off, separately for A/B. A direct server probe cannot substitute for Dot evidence. |
| Media and storage | Chunked jobs, integrity/retry/isolation/expiry/release, synthetic large-file and recovery tests; historical small live round trips. | Progressive real cloud transfers, actual Pi resource/physical cleanup evidence and approved restart/fault recovery. No two-way 2 GB production claim. |
| Managed maintenance | Candidate supervises controller, publisher, media and backend; admission closure, durable runtime responsibility and unknown-outcome quarantine have native tests. | Approved installation/activation, real Pi barrier coverage, orphan/runtime outcome review and operational recovery acceptance. No automatic uncertain-write replay. |
| Unified installation | Local verified-code installer, private provider/review provisioning, HA config flow, panel/HTTP lifecycle and disabled bootstrap reconstruction have native tests. | Trusted endpoint credential creation/source bindings, final preflight and execution activation; actual HA UI/install acceptance. See [setup instructions](unified-cloud-setup.md). |
| Preserved configuration and provenance | Account-separated protected inventories, private HMAC observations, reviewed image bindings and held-cycle continuity are implemented. | Exact deployed software/root/profile authenticity, actual protected state and health evidence, and trusted rollout integration. A digest alone does not attest its source. |
| Backup and recovery | Complete source/archive file and directory coverage, SQLite/schema/device checks, native encrypted restoration of metadata and durable unknown-write/receipt state, and fresh backup/hold continuity checks. | Actual Pi restoration, source/backup authenticity, open-unlinked payload/process evidence and final trusted preflight certification. `recovery_verified` remains false. See [recovery layout](cloud-recovery-layout.md). |
| Account portability and expansion | Generic Person A/B naming, separate identities and documented account-migration/expansion design. | Complete reusable onboarding; future Person C/D/etc. require explicit isolated account configuration and approval. They are not implicitly enabled. |

### Current evidence checkpoints

All runs below are isolated synthetic/native tests, not live HA deployment or
renewed WhatsApp authorization. Older detailed evidence remains in the dated
sections and linked implementation documents.

- Unified command → HA entry/panel/HTTP fixture: `47510255077`; combined private
  provider provisioning: `47510861397`; both architectures passed.
- Exact reviewed device binding and propagation: `47511199193` / `47511393609`;
  device-result counters: `47511607478`; both architectures passed.
- Archive data-file coverage: `47512071161`; persistent lock layout:
  `47512660925`; file GIDs: `47512912989`; inventory fingerprints:
  `47513122034`; both architectures passed.
- Closed source-tree coverage, including the actual bounded Linux worker:
  `47513491220` at `c2e9f02`, both architectures passed.
- Mandatory approved-backup coverage and downgrade rejection:
  `47513648898` at `ee54ec9`, both architectures passed.
- Source permission parity: `47513905799` at `c280b4b`, both architectures passed.
  Related local recovery suite: 104 tests, 98 passes, six platform skips.
- Strict archive directory modes: `47514091105` at `85b3f32`, both architectures passed.
  Local backup suite: 39 tests, 38 passes, one platform skip.

- Exact directory verification: `47514814414`; source-directory propagation:
  `47515432056`; composed real source/encrypted archive/acquisition worker:
  `47515710328`; both architectures passed. These remain synthetic fixtures.
- Payload-auditor exact ledger exclusions and real deleted-open handles:
  `47515969873` at `b1034ac`, both architectures passed under UID/GID 65532.

- Full local suite at `8e20563`: 1,145 tests, 1,065 passed and 80 platform
  skips, exit zero. Native candidate validation `47516331028` uses frozen source
  `8e20563efaba2f77f186faee618eeaa1702a69d2`, reactions and large-payload
  checks enabled. All four jobs passed. After verifying all nine proposed tags
  absent, candidate publication `47516765091` was dispatched for accounts 0.1.36
  and gateway 0.0.14 using that frozen source. Publication and independent registry
  verification passed for all components/platforms; no installed changes. See [candidate record](cloud-candidate-0.1.36.md).

- Isolated encrypted fixture restoration: `47516950742` at `82c84c5`, both
  architectures passed. The initial `47516671579` failure was a fixture-only
  SecureTar component-name assertion, reproduced and corrected locally.
- Actual durable maintenance/invocation/media database restoration without replay
  passed in native service-UID validation `47517199169` at `4bd1117` on both
  architectures; no live HA restoration claim.

The published runtime's earlier evidence remains tied to its frozen source.
Synthetic 2 GB storage tests do not establish cloud/Pi transfer acceptance.

- New private backup continuity API binds approved parent holds and reviewed
  inventory before/after acquisition for a later fresh preflight comparison.
  Its native run `47517838405` passed both architectures. Fresh backup metadata/hold
  recheck run `47518117928` also passed. Device identity startup (`47518408244`)
  passed both architectures. Pinned saved identity configuration (`47518695854`)
  passed both architectures. Full local regression at `b776a76` passed: 1,150
  tests, 1,069 passes and 81 platform skips, exit zero. Final preflight and
  execution activation remain unfinished; no authority flag is promoted.

- Operator library and HA integration ZIPs at `b776a76` were rebuilt identically
  on the preparation host and verified against complete manifests. The integration
  installer verified its archive without installing it. See
  [artifact hashes and limits](cloud-operator-artifacts.md).

### Next independent work and external gates

The uninstalled operator now owns an asynchronous backup review tied to exact
consent, backup identity and installed versions. Its panel can start/poll the
review without credentials in browser requests. Cancellation and shutdown drain
the real worker; a copy result does not authorize recovery or rollout. Focused
Python checks: 24 passes; client checks: 17 passes; synthetic desktop/mobile
layout checked. Follow the current native runs in the independent queue.
The internal job continuity recheck is now connected to the existing selected
backup/approved-hold checker; it retains no backup password and does not promote
historical integrity to recovery authority. Full local suite at `601351a`:
1,162 tests, 1,078 passes and 84 platform skips, exit zero (131.285 seconds).

1. Finish active native validation and correct any failures using the same run
   evidence; do not infer later results from earlier successful runs.
2. Connect verified backup/source evidence to final trusted recovery/image/health
   preflight, including mixed old/replacement components across each update.
   Synthetic archive/durable-state restoration has passed; actual Pi recovery
   and physical cleanup still require approved acceptance.
3. Complete trusted onboarding and execution activation in the unified setup flow;
   prepare matching reviewed artifacts and consolidated end-to-end instructions.
4. Preserve the full production acceptance scope: all supported tools, reactions
   and quotes, media/cleanup/recovery, invocation edits, and Mac-off Dot operation.

Use the [independent work queue](independent-work-queue.md) for engineering work
and the [consolidated acceptance handoff](cloud-remaining-acceptance.md) for later
owner/Dot steps. Fresh deployment/live grants, physical Pi inspection and fault
tests, production tool parity, large cloud transfers and Mac-off invocation/reply
proof remain external gates. Continue useful independent work without repeated
questions. **No Home Assistant notifications while the owner's mute remains.**

## Status

**Owner offline directive (2026-12-04):** the owner expects to be unavailable for
approximately 25 hours. Continue until all work possible without Dot or owner
input is done. Do not stop merely because independent live acceptance is pending.
Complete implementation, local/native tests, failure/recovery work, documentation,
release preparation and precise handoffs; leave only genuinely external steps.
Keep the full end-to-end goal intact. This is not approval for new live scopes,
restarts, permission expansion or replacing working integrations. Queue a single
consolidated owner/Dot handoff instead of repeated attention requests while offline.
The pending download-report request is now answered by the evidence below.

**Standing continuation rule:** from the owner's latest instruction, do not ask
for input or mark the goal blocked until every task that can proceed independently
has been exhausted. A dependency on Dot for one stage is not a reason to stop other
implementation, tests, documentation, release preparation or offline diagnostics.
Maintain one final list of unavoidable external dependencies. This instruction
does not waive explicit live-scope approval, permit credential disclosure, or
authorize changing existing recipient permissions. The full migration remains
the goal; completing independent preparation alone is not end-to-end completion.

**Notification mute:** the owner subsequently requested no HA notifications.
Do not call the notification script for progress, completion, Git pushes or
attention requests until the owner revokes this mute. Keep updates in this chat.

As of **2026-12-04 14:03 UTC**, gateway **0.0.8** and both account apps
**0.1.30** remain the last verified deployment. The approved receipt-bound
media download window expired at **14:02:47 UTC** today; no renewal is implied.
Uploads are disabled. Direct server discovery previously verified only
`connection_status` and `media_download_begin/status/chunk/release` for this phase.
This does not establish the tool inventory visible in a particular cloud client.

Independent Dot evidence has passed synthetic transport, bounded live reads,
bounded text sends, original-tool reads (including exact text emoji preservation),
and both bounded 35-byte media uploads and downloads. Dot reports both downloads
completed before expiry with independent hashes, retries, isolation and release.
Physical HA payload cleanup verification remains **pending**. See [media evidence](cloud-media-results-2026-12-04.md)
and [the exact download handoff](dot-media-download-acceptance.md).

**Metadata update:** this conversation initially exposed the old read-only
catalog, but a later dynamic inventory refresh exposed both download tools with
the correct DOWNLOAD phase, receipt IDs and unchanged expiry. Both descriptions
now MATCH here, and Dot independently confirmed MATCH in its existing conversation
after the owner paused/resumed it. This does not prove the refresh mechanism;
download acceptance later passed independently; physical cleanup remains pending. No WhatsApp calls
were made during these metadata inspections. Do not infer download success from
metadata propagation or upload receipts.

Historical acceptance records (these grants do not authorize current calls):

- [Synthetic transport](cloud-synthetic-results-2026-12-04.md).
- [Scoped reads](cloud-read-results-2026-12-04.md).
- [Bounded text sends](cloud-text-results-2026-12-04.md).
- [Original-tool reads](dot-original-read-acceptance.md#independent-execution-evidence--renewed-window-pass):
  both accounts passed at 12:43:53–12:44:22 UTC under the renewed read grant.

Existing account recipients, legacy Mac endpoints and separate tunnel identities
are preserved. Full capability parity, production storage/recovery gates and
physical Mac-off/restart/Slack-wake acceptance remain incomplete. No current
small-file result establishes 2 GB transfer support.

**Architecture correction:** ordinary upstream tools will use a thin authenticated
MCP relay, preserving upstream discovery/schemas and existing implementations.
Do not implement one bespoke business-logic wrapper per tool. Pilot wrappers are
bounded acceptance scaffolding. Generic account/capability authorization remains
required where existing server permissions do not capture the approved scope.
Specialized jobs/transfer handling is for real needs such as cloud-local files,
long-running transfers and uncertain outcomes. See [relay plan](cloud-relay-plan.md).
Runtime keys expire on 2027-01-03; renew securely before then if still used.

**Next-route preparation (2026-12-04):** A/B candidate 0.1.29 and gateway candidate
0.0.7 were published from tested revision
`f9b4b267017ec545ae8ff40152c26eab9ea8d53e`; anonymous ARM64/AMD64 manifest,
configuration and layer-integrity checks all passed. Actual A/B catalog snapshots
each contain 34 tools. Inactive private three-tool manifests passed the production
Go parser against those catalogs. Owner approval was received and the verified images/configurations were deployed.
Both account endpoints and refreshed private plugin catalogs passed deployment
checks; independent original-tool read acceptance subsequently passed as recorded above.
See [candidate artifacts](cloud-candidate-artifacts.md) and
[the scoped cutover proposal](cloud-direct-cutover-plan.md).
Research: [architecture research](ha-always-on-research.md).

## Phase 1 — cloud connectivity pilot

- [x] Specify separate account connections and acceptance criteria.
- [x] Implement a loopback-only health MCP server with no WhatsApp access.
- [x] Package a pinned, checksum-verified Linux ARM64/AMD64 tunnel client in an HA app.
- [x] Run separate tunnel processes for Person A and Person B; tunnel IDs must differ.
- [x] Validate local protocol, account routing, invalid inputs and supervisor shutdown.
- [x] Build both container architectures and verify executable/container health (CI run 47290594234).
- [x] Publish and verify prebuilt release images (installed gateway 0.0.8 and accounts 0.1.30; later candidates remain uninstalled).
- [x] Provision two tunnel identities and restricted runtime credentials (Tunnels Read/Use only).
- [x] Install the isolated HA pilot with boot/watchdog enabled.
- [x] Deploy 0.0.3 startup readiness and non-OAuth pilot configuration; both MCP sessions initialize.
- [x] Register/connect two approved private health plugins in the owner-selected account; Dot inventory verification is next.
- [x] Dot independently calls both health tools from cloud without Mac execution.
- [ ] Repeat with physical Mac power-off and pilot restart.
- [ ] Slack wake independently calls both connections; nonce/account match.

## Synthetic acceptance stage — before live WhatsApp access

- [x] Record independently verified Person A/B cloud health evidence.
- [x] Implement account-isolated, in-memory synthetic jobs with bounded chunk transport.
- [x] Test retries, limits, concurrency, isolation, SHA-256, expiry and release locally.
- [x] Build both architectures (CI 47299592593), deploy pilot 0.0.4 and refresh both plugin catalogs.
- [x] Verify ChatGPT shows four synthetic write tools and three read tools for each account; permission remains Allow low-risk actions.
- [x] Dot proves synthetic write availability and round trips for both accounts (owner-pasted report, 2026-12-04).
- [x] Dot verifies 31-byte and multi-chunk files, hashes and account isolation.
- [x] Dot verifies expiration through later status calls for both accounts.
- [ ] Verify restart behavior separately; expiry fixtures were empty uploads.
- [ ] Review exact private permission parity and obtain owner approval before live access.

Canonical schemas, expected results and handoff prompt: [synthetic acceptance](synthetic-cloud-acceptance.md).
This stage supersedes any earlier ordering that put live reads before synthetic tests.

## Phase 2 — WhatsApp reads and permissions

- [x] Add explicit private routes to the existing Person A/B MCP services.
- [x] Preserve certificate verification and separate bearer credentials.
- [ ] Enforce existing local restrictions server-side before permitting writes.
- [ ] Prove same-account AUTO resolution; reject cross-account/unknown aliases.
- [x] Confirm authorized reads on A and B without the Mac.
- [ ] Test denied recipients, missing credentials and disabled-send configurations.
- [ ] Keep Dot's durable one-time recipient approval distinct from server eligibility.

## Phase 3 — text and media

- [x] Test one explicitly authorized text send for each account (independent Dot acceptance recorded).
- [x] Verify cloud file bytes both ways using harmless fixtures and hashes (both accounts, 35-byte approved media fixture).
- [ ] Correct the nginx 1 MiB request cap and prevent request-body spill retention.
- [ ] Add bounded media transport compatible with actual Dot cloud capabilities.
- [ ] Add start/status/cancel jobs for long operations, plus deduplication keys.
- [ ] Do not replay uncertain sends after a timeout or restart.
- [ ] Test small PDF, progressively larger files, and actual supported maximums.
- [ ] Verify cleanup on success, failure, cancellation, expiry and process death.

## Phase 4 — end-to-end acceptance, separately for A and B

- [ ] Mac disconnected: owner invocation → Slack → Dot → correct chat reply.
- [ ] Repeat with an edited message containing an invocation name.
- [ ] Repeat for registered and newly invoked chats; honor one-time approval.
- [ ] Restart Pi/gateway; reconnect automatically without duplicate messages.
- [ ] Interrupt network and transfer; reconcile status without blind retry.
- [ ] Verify no retained completed payload in HA/container storage.
- [ ] Update HA Documentation tabs, generic Dot guide and release notes.
- [ ] Retire Mac scripts as the default only after both accounts pass.

## Unified installation experience

Owner requirement (2026-12-04): keep three isolated containers, but present one
end-to-end product/setup experience. One Git repository owns the full system.

- [x] Provide one documented setup entry point covering Person A, Person B and the cloud gateway (`docs/unified-cloud-setup.md`); installer UI remains outstanding.
- [ ] Detect/report missing components, versions and configuration without displaying secrets.
- [x] Present a single offline configuration checklist with separate account results and actionable next steps (`scripts/cloud_readiness.py`); it does not prove live readiness.
- [ ] Coordinate compatible updates and rollback; distinguish required updates from optional ones.
- [ ] Test fresh installation and upgrade instructions on HA, including partial failure and retry.
- [ ] Document which steps HA or ChatGPT requires the owner to approve manually.

This is a UX requirement, not evidence that HA supports an atomic three-app
installation. Validate supported orchestration before promising one-click install.
Do not give the gateway HA administration access merely to hide installation steps.
Keep the gateway's runtime independent of a Mac and preserve separate account data.

## Deployment boundaries

A tunnel health response proves connectivity, not WhatsApp authorization or file
transfer. Linux ARM64 release availability does not prove a successful HA build.
A local unit test does not prove Dot cloud access. Report each separately.
Use HA-managed apps and outbound connections; do not expose HA administration,
disable TLS checks or grant shell access to Dot. User plugin connection/auth
steps remain necessary where the product requires them. Never put keys in chat.

## Rollback

Stop the new gateway and disable its two plugin connections. Existing Person A/B
apps and Mac clients remain unchanged during the pilot. Tunnel credentials can
be revoked independently. No WhatsApp sessions or message databases are migrated.

## Human/Dot handoffs and continuation rules

This plan covers the complete rollout, not only the health pilot. At each
checkpoint Codex prepares the implementation and tests first, then gives the
owner an exact prompt to paste into Dot. The owner pastes Dot's response back
here. Codex records evidence for **both accounts**, resolves failures and proceeds
to the next stage. A claimed success without the required result is not a pass.
Notify the owner through the configured HA notification script when action is
needed; use critical priority subject to the owner's quiet-hour rules. Never ask
for credentials in a pasted response. Do not repeatedly notify an unanswered step.

### Handoff 0 — provision connections

When container checks pass, provide installation instructions and request the
user-controlled tunnel/plugin provisioning steps. Keys go directly into protected
HA options. Ask only for non-secret readiness/account-association results here.
If eligibility or runtime auth fails, resolve that before media implementation.

### Handoff 1 — Dot health evidence

Prompt:
> Use your cloud runtime and the Person A / Person B Connectivity Pilot plugins.
> Do not use the Mac or a local task. For each plugin call connection_health with
> a different non-sensitive nonce. Report the actual callable tool/connection,
> returned account, nonce, status, mode and whatsapp_access. If missing, report
> the precise error and stop. Do not call WhatsApp or send any message.

After both pass: repeat after the Mac is disconnected, a gateway restart and a
Slack wake. Then implement account-specific read routes and move the applicable
local policy checks server-side. Keep health-only plugins separate until the new
scope is explicitly connected/approved. Health success does not authorize reads.

### Handoff 2 — read and identity evidence

Prepare an owner-authorized test chat/alias per account. Prompt Dot to read only
that source and return a minimal non-sensitive identifier/nonce summary. Test
invalid/cross-account aliases server-side using fixtures; do not scan unrelated
chats. After both pass, prepare one authorized text-send case per account and
review account isolation, recipient policy and approval persistence results.

### Handoff 3 — text write evidence

Provide exact account, approved destination and harmless message text for user
approval before the live test. Ask Dot for returned message IDs and execution
location. Owner verifies receipt. Test repeat-call deduplication through mocks
first; never cause intentional duplicate live messages. After both pass, begin
cloud file transport validation and asynchronous media jobs.

### Handoff 4 — file transport evidence

Use a harmless generated fixture, not a private document. Ask Dot to provide
file size/hash from the supported cloud transfer path and verify the file/hash
returned by the gateway. Test both accounts independently. No WhatsApp send in
this checkpoint. After success, choose and document the proven transport and its
limits; implement progressive-size tests, expiry, cancellation and cleanup.

### Handoff 5 — media send and recovery evidence

Obtain explicit destinations for harmless live test documents. Ask Dot to start
the transfer, retain the job ID across a turn, poll status, and report the final
message ID. Confirm recipient-side receipt and bytes/hash where available.
Codex checks HA payload cleanup, isolation and bounded resource usage. Repeat
failure/restart scenarios with fixtures before live acceptance. An interrupted
send with uncertain outcome must be reconciled, not replayed automatically.

### Handoff 6 — complete workflow and retirement

With the Mac disconnected, exercise each account's existing/new-chat invocation,
an edited invocation, a read, text reply and media reply. Verify one-time Dot
approval persistence across a later wake, Slack routing, startup recovery and
absence of duplicate sends. Only after all required tests pass:

- Publish verified production images and HA Documentation tabs for both accounts.
- Give the owner the exact update/install and plugin-refresh steps.
- Ask Dot to read the updated generic operating guide and verify the production
  tool catalog for each account.
- Switch the documented default to the Pi/cloud route; retain Mac scripts as an
  optional fallback without running competing automations.
- Disable unnecessary pilot connections after confirming production health.
- Record actual media ceilings and any unresolved limitation; do not describe an
  untested 2 GB path as proven.

The goal is complete only when both production accounts pass this acceptance
sequence. A user-input wait or successful pilot is an intermediate checkpoint.

## Provisioning evidence — 2026-12-04

- Owner approved the two persistent health-only connections at action time.
- Both tunnel identities use the selected organization and ChatGPT workspace.
- Separate runtime keys have only Tunnels Read/Use; all model/file permissions are None.
- HA pilot 0.0.3 is installed with boot and watchdog enabled; both MCP sessions initialized.
- ChatGPT confirmed both Person A Connectivity Pilot and Person B Connectivity Pilot connected.
- Registration discovery traversed the tunnel. This is not an independent Dot tool call.
- Existing WhatsApp apps, sessions and recipient permissions were not modified.
- No paid upgrade was accepted. Official tunnel documentation did not establish an explicit zero-cost transport guarantee; do not advertise one.
- Any future server migration must preserve account isolation and repeat the cloud acceptance tests.

Synthetic stage deployment: 2026-12-04, pilot 0.0.4. All 33 local tests and
both native container builds passed. Existing tunnel identities are unchanged.
ChatGPT catalog refresh succeeded for both plugins; independent Dot synthetic
execution subsequently passed (see the evidence report). No live WhatsApp routes or permission changes were made.

## Account portability

- [x] Document fresh-account setup, ownership choices, private recovery state,
  target Dot tests, invocation cutover and rollback in [account migration](cloud-account-migration.md).
- [x] Audit current local-client authorization guard shapes without publishing identifiers.
- [ ] At any requested account migration, verify target eligibility and obtain
  target Dot evidence independently. No account migration has been executed.

## Additional local transport evidence — 2026-12-04

- [x] Exercise synthetic transfers over a real loopback HTTP server for both
  routes, including three-chunk byte/hash equality, asynchronous completion,
  duplicate requests, cross-account rejection and release.
- [x] Verify expired uploaded bytes are erased when accessed after expiry
  using an injected clock; this does not replace Dot's real elapsed-time test
  or prove idle background cleanup through the cloud.
- [x] Verify HTTP size/malformed-JSON rejection and continued health responses.
- [x] Reproduce and fix non-string tool names disconnecting requests; return a
  JSON-RPC invalid-tool error instead. All 35 local tests pass.
- [ ] Deploy the unreleased validation fix at the next coordinated pilot update.
  Deployed 0.0.4 remains untouched; its Dot synthetic acceptance subsequently passed.

Independent Dot synthetic results, then explicit owner approval for live access,
remain required gates. Local HTTP tests do not establish cloud acceptance.

Native CI verification for commit `684e14c` passed on both ARM64 and AMD64:
[run 47301126143](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47301126143).
Each runner passed the 35 tests, container build, pinned tunnel executable check
and container MCP health probe. This is build/runtime evidence only; it does
not replace Dot's independent tunnel/file tests. No deployment was performed.

Production review: [authorization, staged tools, limits and recovery](cloud-production-stages.md). This is a design, not implemented live access or owner approval.

## Future roadmap — expandable accounts

- [ ] Design an Add WhatsApp account flow for Person C/D/E and beyond, using
  immutable internal account keys and editable labels.
- [ ] Verify HA multi-instance packaging, bounded Pi capacity and per-account
  cloud provisioning; preserve A/B compatibility and strict isolation.
- [ ] Test third-account setup/removal and migration without changing A/B access.

See [the future account design](cloud-production-stages.md#future-user-added-whatsapp-accounts).
This is requested future scope, not a prerequisite for the current A/B rollout.

## Read implementation checkpoint

- [x] Implement isolated offline read scopes, bounded queries, response validation
  and before/after-call expiry checks with nine negative/positive policy tests.
- [x] Run the full local suite: 44 tests pass.
- [ ] Add authenticated bounded upstream adapter and single-chat identity resolution.
- [ ] Wire disabled-by-default configuration/catalog/dispatch and build both architectures.
- [ ] Prepare exact activation scope and rollback for owner approval before live access.

The policy module is not deployed or wired into the pilot; no live calls occurred.

HTTPS adapter progress: bounded verified-TLS MCP transport is implemented offline
with five TLS fixture tests; all 49 local tests pass. The authoritative identity
endpoint, real pinned-server compatibility tests, packaging and live wiring are
still pending. No deployment or credential/configuration changes occurred.

Identity resolver: identical opt-in source patches are included in both account
build contexts; default catalogs are unchanged. Fresh pinned-source patch
application and five Go package suites passed. Real-server adapter compatibility,
container builds, configuration wiring and owner-approved activation remain pending.

- [x] Verify Python transport/policy against two real patched Go MCP handlers
  over TLS using synthetic stores and separate bearer tokens.
- [x] Add a reproducible pinned-source integration runner and native CI step.
- [x] Verify that new CI step on both runner architectures (47304946283).

- [x] Implement disabled-by-default account read configuration, packaging and dispatch.
- [x] Test disabled/expired grants, account isolation and sanitized config failures (53 local tests).
- [x] Document exact activation fields and rollback in [read activation](cloud-read-activation.md).
- [ ] Build/retest this startup-wired candidate before requesting live activation approval.

Candidate builds in progress for source `7640611`: pilot/native CI 47305412148
and account images 0.1.27 (47305500582). Account config versions remain 0.1.26;
no update/install or live read activation has been performed. Build completion
and anonymous artifact verification remain required before release preparation.

## Read candidate ready for owner scope approval

- [x] Startup-wired gateway native CI passed on ARM64/AMD64 (47305412148).
- [x] All four account 0.1.27 image builds and both manifests passed (47305500582).
- [x] Anonymous downloads verified all platform manifests/configs, source revision
  `76406112f28d31821aaf69fbafea86dfb5574cdf`, versions and layer sizes/SHA-256.
- [ ] Obtain owner approval for installing candidates and exact temporary read scopes.

Installed versions and published HA config version fields remain unchanged.
Proposed narrow acceptance scope: each account's self-chat only, the one-hour
interval ending at activation, approval expiring one hour after activation.
Read only, at most 20 messages/call; no media or writes. Account-app updates
briefly restart their WhatsApp sessions. Confirm own-account identity privately
after approval; if identity is ambiguous, stop before reading messages.

Owner approved the proposed self-chat read pilot on 2026-12-04, including
installation of tested candidates and brief app restarts. Authorized scope is
each account's self-chat, one hour before activation, expiring one hour after
activation; no writes or media access. Release manifests now advertise account
0.1.27 and gateway 0.0.5. Installation/configuration verification is in progress.

## Approved rollout status — 2026-12-04

- [x] Installed Person A/B 0.1.27 and gateway 0.0.5 on HA; all started.
- [x] Compared existing options before/after update: preserved for all three apps.
- [x] Enabled the approved identity-only tools in both account apps; existing
  recipient/send settings remain unchanged.
- [x] Verified both paired accounts are connected/logged in using their existing
  TLS trust and credentials without publishing identifiers.
- [x] Verified Person A's archived self-chat identity matches its paired account.
- [ ] Person B archived self-chat identity currently returns unavailable. Owner
  asked to send harmless self-chat markers in both accounts before retrying.
- [ ] Configure/activate gateway read scopes only after both identities verify.

No gateway live read scope has been enabled, no message content read, and no
WhatsApp writes performed. The one-hour grant countdown has not started.
A critical attention notification requested the markers; do not repeat it while
the same request is pending.

## Scoped read activation — 2026-12-04 09:32:57 UTC

Owner reported both self-chat markers sent. Both archived self-chat identities
now match their respective authenticated paired-account identities. Enabled
read scopes for exactly those two sources, preserving tunnel settings and
existing recipient/send permissions. Window: 08:32:57–09:32:57 UTC; grant expiry
10:32:57 UTC. Gateway restarted successfully; plugin catalogs refreshed and
verified at five reads/four synthetic writes each. No read scope extension is
authorized. Public docs contain no private chat IDs.

Independent Dot marker reads and cloud-to-upstream connectivity passed for both
accounts. Cross-account attempts were rejected at connector schema validation;
this is not independent cloud evidence of server-side rejection. See
[recorded results](cloud-read-results-2026-12-04.md). Private reading checkpoints
record only the exact approved interval reported complete by Dot. Earlier
history remains unreviewed. Live writes and media remain unauthorized.


## Offline text ledger — 2026-12-04

Implemented durable send-intent metadata with approval/request deduplication,
account isolation, single-owner dispatch and conservative unknown-outcome recovery.
Ten new tests pass, including real subprocess death; the full Python suite passes
63 tests. See [text candidate evidence](cloud-text-pilot-plan.md). Policy, transport,
worker/startup integration, native builds and owner-approved live acceptance remain
pending. No live write capability or access expansion has been deployed.


## Offline bounded write policy — 2026-12-04

Implemented immutable, expiring one-message approvals for both accounts and an
internal ledger-backed dispatch path. Caller-selected message text/recipient is
absent. Mock-backed tests cover permission/identity/quote rejection, revocation,
expiry during preflight, account isolation, concurrent dispatch and uncertain
outcomes. Full Python suite: 73 passing tests. The real backend preflight/transport,
worker scheduling and deployment remain pending; this does not enable live writes.


## Go preflight candidate — 2026-12-04

Both account build contexts include identical, disabled-by-default text preflight
patches. They reuse existing recipient authorization and exact archived quote
lookup, explicitly reject read-only mode and verify canonical alias identity.
Fresh pinned-source builds passed all five Go package suites, including real MCP
handler preflight tests and the existing HTTPS read integration. Python write
transport, scheduling, configuration and deployment remain pending. No live send
or permission changes occurred. Details: [text pilot plan](cloud-text-pilot-plan.md).


## HTTPS text integration — 2026-12-04

The bounded write adapter now passes local end-to-end tests through two real Go
MCP handlers over verified TLS and separate bearer credentials. Synthetic archives
and fake senders prove exact message/quote dispatch once per account, retry reuse,
preflight denials and account-isolated status. All five Go package suites and 76
Python tests pass. No live WhatsApp calls occurred. Worker scheduling, protected
configuration, builds and owner-approved deployment/acceptance are still pending.


## Background text workers — 2026-12-04

Implemented per-account background workers over durable queued jobs. Tests cover
independent accounts, slow dispatch, clean shutdown before send, storage-fault
halt and restart without resending unknown outcomes. Gateway startup/HTTP wiring
and protected configuration remain pending. Live status check confirmed both
account apps running at 0.1.27 and gateway at 0.0.5; local candidate changes have
not replaced the existing working integrations.


## Text startup and configuration candidate — 2026-12-04

Wired protected per-account grants, durable workers and bounded send/status into
candidate gateway startup and dispatch. Both account apps have an optional
preflight flag, disabled by default. Full Python suite: 85 tests pass. No live
install or configuration changes. Next: native builds, lifecycle validation,
final policy parity review and explicit owner activation approval. Operator guide:
[text configuration](cloud-text-configuration.md).

## Text candidate shutdown review

Fixed repeated termination signals and increased the supervisor's gateway drain
budget to 35 seconds. Shutdown during readiness prevents tunnel launch. All 86
Python tests pass. Native CI now includes both read/write Go TLS integration and
clean container shutdown. Native validation is the next gate; no version manifest
or live HA configuration has changed.

## Text candidate ready for owner activation decision

Source 4474b81 passed native ARM64/AMD64 gateway tests/builds and all four account
0.1.28 image builds plus both manifests. Anonymous full manifest/config/layer
integrity and provenance verification passed. The exact next-stage proposal and
Dot handoff are in `docs/dot-text-acceptance.md`. Awaiting explicit owner approval
before version publication to HA, installation, live write/read grant activation
or private plugin catalog expansion. Existing live integrations remain unchanged.

## Independent media source audit while text approval is pending

Recorded current outgoing/incoming code bounds and cleanup gaps in
`docs/cloud-media-next-stage.md`. Outgoing URL sends use immediately unlinked
ciphertext spools; incoming downloads currently retain a named temporary file
until normal cleanup or startup cleanup after a crash. Cloud media needs a scoped
async wrapper and stronger process-death cleanup acceptance. Existing synthetic
small-file evidence does not establish 2 GB throughput or symmetric 2 GB downloads.
No candidate code, live deployment or media permissions changed during this audit.


## Owner approved text pilot activation

Owner explicitly approved A/B 0.1.28 and tested gateway rollout with brief restarts,
exact self-chat texts and marker quotes, and one-hour send/verification-read grants.
Preserve recipient lists, tunnels and existing integrations. Media remains excluded.
The separate media cleanup patch is not applied by release Dockerfiles.


## Full capability requirement added by owner

Owner explicitly requested all supported upstream operations as part of the
end-to-end goal. Added a per-tool A/B acceptance matrix, poll priority and final
completion gates in `docs/cloud-capability-parity.md`. The already approved
bounded text activation remains unchanged; broader live tests require their
concrete operation/recipient scope.

## Direct transport candidate after architecture review

The pinned tunnel client supports HTTPS backend URLs, protected static bearer
headers and an additional CA bundle. Added an offline process-specification
candidate for independent generic account routes, with five passing isolation and
validation tests. It is not included in the deployed app or supervisor. See
`docs/cloud-relay-plan.md` for source evidence, exact limits and the unresolved
backend-scope/header-precedence audit. No new ordinary WhatsApp tool wrappers are
required by this design. Live text acceptance remains pending Dot's report;
general direct exposure and media transfer acceptance remain incomplete.

The patched-backend authorization audit now has a passing synthetic Go regression
test: existing recipient restrictions deny writes but permit unrelated archive
reads and global search. All five Go packages pass. This rules out activating
direct routing with the current credential under the narrow pilot approval.
Production must enforce a separate cloud scope or receive explicit broader read
approval. Existing integrations and permissions remain untouched.

The official v0.0.22 tunnel runtime has also passed local synthetic HTTPS
integration for both account fixtures: complete backend catalog equality,
initialization/session calls, read-result equality, exactly one fake text send per
account, recipient denial, unknown-tool rejection and cross-account bearer
rejection. This verifies reuse of ordinary upstream tools through generic
transport without new individual adapters. Hosted-cloud/Dot acceptance and the
remaining transport failure tests are still required. Details and reproduction
command are in `docs/cloud-relay-plan.md`; nothing was deployed or enabled live.

Added real-runtime failure tests for both synthetic routes: untrusted TLS rejects
MCP initialization, and losing the response after a fake send produces an error
with exactly one backend dispatch. Targeted direct-transport tests pass. Local
control-plane readiness alone is not proof of backend connectivity, and the
single lost-response case is not a blanket exactly-once guarantee. Preserve
unknown-outcome reconciliation requirements and the live pilot's send ledger.

Native ARM64/AMD64 CI run `47315803082` passed at `cdc423e75009430a386cab167e862b66cc262e44`,
including direct-tunnel integration using the binary extracted from each newly
built gateway image. Python tests, all five patched Go packages, container health
and clean shutdown passed on both. Changes are pushed to Git; the requested
critical push notification was sent once. This was a test workflow, not an HA
deployment. Updated the operator docs to reflect the actual 0.0.6/0.1.28 bounded
text activation rather than the superseded read-only release.

Implemented an offline generic Go cloud-scope middleware candidate, using the
existing upstream tool handlers and schemas. Its real patched-server test passes
scoped reads/searches, original sends, unknown/unapproved tool refusal, expired
grant denial and remapped alias rejection while the original integration catalog
is unchanged. It remains outside release builds. Separate endpoint credentials,
policy manifests/upgrade validation, revocation and tunnel/Dot acceptance must
precede any live use; existing pilot approval has not been widened.

Added a separately authenticated cloud MCP endpoint factory to that candidate.
Local HTTPS tests verify distinct cloud/legacy credentials and session namespaces
for both accounts, with unchanged legacy discovery. The scoped endpoint passes
the actual local tunnel runtime fixture, including TLS rejection and uncertain
send behavior. Native CI now includes this candidate when dispatched; the earlier
green native run predates it. Live route mounting, protected secret provisioning,
policy manifest validation and owner/Dot acceptance are still pending.

Implemented strict approval-manifest validation and a manifest-based cloud
endpoint factory. Tests verify account/build/catalog binding, explicit argument
scope, duplicate/unknown-field rejection and actual HTTPS endpoint isolation.
Metadata-only local discovery validates the manifest against the constructed
server before returning an HTTP handler. Trusted build/account identity wiring,
configuration/secret provisioning, restart/revocation handling and deployment
approval are still required; this candidate remains outside release builds.

The generic candidate now has a server startup hook and protected-file loader.
Startup acceptance verifies no cloud route for disabled/invalid configuration,
legacy availability, protected-file modes and mandatory build identity. Valid
configuration mounts only `/cloud/mcp`; the direct tunnel candidate accepts that
path. The candidate hook compiles but is not applied by release Dockerfiles.
HA provisioning, Nginx TLS routing and trusted image revision injection remain
pending, along with native CI for these newer changes and live approval gates.

Added isolated A/B candidate context assembly with shared protected provisioning,
fixed account binding, compiled build revision and the exact `/cloud/mcp` TLS
route. Five local tests pass, including symlink/partial-write failure cases and
disabled defaults. Native CI now builds both complete candidate images on each
architecture; the new run remains pending. Release source contexts and version
metadata are unchanged, and these build-only candidates are not HA install plans.

Native run `47318394365` passed at `e723685f8a754f2e42e56d17833210b9bf0e312c`
on ARM64 and AMD64: 97 Python tests, scoped Go/tunnel integration, gateway checks
and complete generated Person A/B image builds. Added a further container-only
Nginx TLS routing fixture; execution of that new fixture is pending. At 10:45 UTC
the live text grant was rechecked unchanged and the owner received exact write
parameters for Dot after its report repeated only the prior read milestone.
Actual independent text execution evidence remains pending.

## Bounded text acceptance completed

Dot independently confirmed both exact sends, same-job/same-receipt retries,
one matching outgoing archive message per account and cross-account job-status
rejection. Recorded the report in `docs/cloud-text-results-2026-12-04.md` and saved
receipt identifiers only in a mode-0600 git-ignored companion. No grant extension,
new send, unrelated read or read-checkpoint advancement was performed.

Native TLS proxy run `47319155486` also passed for all four A/B architecture
combinations. The next transport candidate adds an independent pilot/direct
gateway selector that retains tunnel identities and refuses a cutover while the
account's pilot write worker is enabled. Four local route/assembly tests pass;
native gateway candidate checks and a concrete owner-approved deployment remain.

Added a test of the assembled gateway supervisor's actual main function with
synthetic child processes. Credential separation, retained tunnel identities,
certificate cleanup and refusal of overlapping old write workers pass. Native CI
now builds the complete gateway candidate. The next proposed scope is documented
in `docs/cloud-direct-cutover-plan.md`: original tools restricted to the verified
self-chat and the one-minute interval containing the completed text fixtures.
Release/artifact and schema checks must finish before requesting deployment approval.

Actual-schema acceptance for the next scope now passes: exactly three original
tools, mandatory exact source/time/limit/own-message arguments, inclusive lower
and exclusive upper time boundaries, and no unrelated source data. Fixed the
candidate's identity alias handling so `chat_ref` is resolved before constraints;
alias remapping loses access. Numeric constraints also retain exact JSON values.
These newer changes still need native validation and verified release artifacts.

Started native revalidation of the scope fixes at `f9b4b26` (run `47320709493`).
Added a gated candidate image workflow for all three components and both native
architectures, plus gateway support in the anonymous artifact verifier. It checks
exact source test evidence, refuses tag overwrite and leaves HA metadata/live
configuration untouched. YAML/publication dependency checks pass; candidate
publication, anonymous pulls and the deployment proposal remain pending.

### Media coordinator integration progress (2026-12-04)

- [x] Offline account-bound Unix-socket upload/control interface with bounded
  JSON/base64 requests, private socket ownership and no synchronous send dispatch;
  23 Python media tests pass.
- [ ] Connect the account Go MCP server to that interface, wire the actual
  WhatsApp streaming provider and supervisor, and test the combined lifecycle.
- [ ] Reconcile per-container quotas with shared Pi disk capacity before large
  transfers. The existing shared Python pool does not span separate processes.

Placement and remaining acceptance gates are documented in
[the media stage plan](cloud-media-next-stage.md#account-local-coordinator-connection).
This is unshipped work; the approved original-tool read scope is unchanged.

- [x] Offline Go MCP bridge reaches the real Python media coordinator over a
  private Unix socket. Two pinned-source integration tests pass: complete job
  control flow/negative requests and disabled/unsafe-path registration.
- [ ] Register the bridge on the cloud-only server before catalog binding and
  package supervisor/provider wiring. Current deployed catalogs are unchanged.

- [x] Cloud-only constructor/startup can explicitly register media job tools before
  catalog approval validation; disabled/default and legacy catalogs stay unchanged.
  Both candidate build contexts include identical bridge source. No runtime media
  socket is configured and no coordinator is started by the current entrypoint.
- [ ] Add coordinator supervision and actual WhatsApp provider, then prepare a new
  exact media acceptance manifest and owner approval. Existing manifests cannot
  authorize the extended catalog.

- [x] Offline private Go provider reuses WhatsApp `SendMedia` streaming and original
  recipient policy; Python worker client streams with chunk/full integrity and
  verified receipt handling. Real local cross-language 512 KiB fixture passes
  against a fake WhatsApp backend, including Unicode grant fingerprint agreement.
- [ ] Mount the provider only on a private Unix listener, provision matching grants,
  supervise/drain both account coordinators and test the complete combined flow.

- [x] Combined local media flow passes for both account bindings through real MCP,
  Python coordinator/worker and private Go provider to a fake WhatsApp backend.
  512 KiB, chunk/begin/commit retries, one send, receipt and shutdown cleanup pass.
- [x] Coordinator shutdown stops admission and preserves handles while a send is
  undrained; durable receipt survives final close/reopen. 24 Python media tests
  and all five pinned Go package suites pass.
- [ ] Production grant loading, crash-socket recovery, process-health supervision
  and account entrypoint packaging; then native/cloud acceptance under approval.

- [x] Go and Python load the same strict owner-only, account-bound `media.json`.
  Both-account combined tests use that file; malformed/ambiguous/unsafe private
  configuration tests pass. 27 Python media tests and five Go package suites pass.
- [ ] Provision/retire private media grants through HA, wire supervisor startup and
  drain, and implement stale-socket recovery without replacing a live listener.

- [x] Candidate HA media provisioning validates account/config, atomically writes
  private state, holds an exclusive supervisor lock and recovers only verified
  stale sockets. Live listeners/unexpected files are preserved.
- [x] Unprivileged coordinator daemon waits for provider startup, monitors service
  health and drains on stop; both-account combined tests use that lifecycle.
  31 Python media tests and five Go package suites pass.
- [ ] Assemble Go-provider/daemon startup and shutdown into both HA account
  entrypoints, retaining default-disabled behavior and existing integrations.

- [x] Both isolated account image assemblers include default-disabled media options,
  protected provisioning, unprivileged child supervision, Go provider/bootstrap,
  cloud catalog binding and ordered shutdown. Existing release source options
  and gateway metadata are preserved. Child gets no MCP/tunnel credentials.
- [ ] Run native ARM64/AMD64 candidate image checks, review rollback/grant proposal,
  then request owner approval before any live media deployment or send.

- [x] Both-account complete-flow lost-confirmation tests preserve unknown outcomes,
  return no receipt and do not resend on retries. Exact-file acceptance grants now
  allow one job even if the caller changes request key. Local tests pass.
- [ ] Re-run native CI at the single-use-fix revision before selecting release
  artifacts. Run 47330612157 is for earlier source b3f2425, not this later change.

- [x] Native ARM64 and AMD64 CI run 47330612157 passed at b3f2425, including both
  generated account images. No deployment occurred.
- [ ] Validate newer single-use fix and extended Nginx 256 KiB/interrupted-upload
  cleanup fixture in a fresh native run before selecting release artifacts.

### Native media candidate validation — 2026-12-04

- [x] Run [47331551494](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47331551494)
  passed on ARM64 and AMD64 at source `19bd206`, including 136 Python tests,
  pinned Go integration, both account images and gateway checks.
- [x] Both account images on both architectures passed the actual Nginx template
  test: 256 KiB media chunk size/hash, oversized declaration rejection,
  interrupted-upload forwarding and no retained proxy/client temporary files.
- [x] Consolidated the media contract and corrected the primary Dot guide's cloud
  versus legacy Mac instructions. Candidate docs do not imply live permission.
- [ ] Publish/verify selected immutable artifacts and obtain the next explicit
  owner approval before deploying media or sending any new WhatsApp file.

Current media scope and all remaining gates: [cloud media contract](cloud-media-next-stage.md).

### Incoming media fetcher — offline candidate

- [x] Implement exact-source, account-bound download fetcher with bounded size,
  SHA-256, expiry and source revalidation, and unlinked descriptor enforcement.
- [x] Pass targeted synthetic Go tests for both account configurations, including
  independent failure scenarios and descriptor/path cleanup.
- [ ] Connect authenticated download jobs/chunks/release, package cleanup patch,
  validate native images and obtain approval before live download acceptance.

The renewed original-tool read test remains pending independent Dot evidence.

### Media storage-pressure reconciliation

- [x] Count pending bytes in pool admission and recheck free-space reserve before
  writing new chunks.
- [x] Reconcile payload storage/hash loss to cancelled ledger jobs; retain valid
  uploads on conflicting retries and prevent automatic reallocation/resend.
- [x] Pass 140 Python tests including disk-pressure and durable-state regressions.
- [ ] Coordinate cross-container disk budgets and encrypted-spool headroom;
  independently validate actual large-file transfers before claiming 2 GB support.
- [x] Full pinned Go integration suite passed with cloud scope, media bridge and
  incoming cleanup patch enabled (all five packages).

### Incoming download job lifecycle — offline candidate

- [x] Add one asynchronous job per exact-source approval, stable same-key retry,
  bounded chunks/hashes and account-bound begin/status/read/release.
- [x] Close unlinked payloads on release, source deletion, expiry and shutdown;
  cancel pending workers and omit metadata from terminal responses.
- [x] Full pinned Go integration passed, including A/B round trips, account
  rejection, release during fetch and timer-driven expiry without status polling.
- [ ] Register authenticated MCP download tools, add durable interruption
  reporting, package cleanup, then validate native
  images and obtain approval for independent Dot acceptance.

No download tools have been enabled on either live cloud endpoint.

### Incoming attachment edits — offline candidate

- [x] Bind each fetched payload to a private source version and compare it before
  every chunk read. Revoke and close the payload when the archived media
  reference, edit timestamp, media kind or expiry changes.
- [x] Test real archive edits between chunk reads for both account configurations:
  old bytes denied, descriptor closed, metadata cleared, no replacement fetch on
  retry. Full pinned Go suite passed with cloud scope/media/cleanup enabled.

This protects changes already observed in the archive; it cannot discover edits
that WhatsApp has not yet delivered to the local archive. No live scope changed.

### Incoming MCP interface — offline candidate

- [x] Define begin/status/chunk/release tools with exact arguments, bounded
  base64 chunks and a server-bound account/source. Nil registration is disabled.
- [x] Pass SDK discovery and multi-chunk file integrity tests for Person A/B,
  including invalid-argument and post-release denial checks; full Go suite passed.
- [ ] Integrate authenticated cloud routing/startup and approval/catalog binding,
  durable interruption reporting, native builds and owner-approved Dot tests.

The tool contract is documented in `cloud-media-next-stage.md`; no live endpoint
registration, plugin refresh, installation or permission change was performed.

### Authenticated download endpoint — offline candidate

- [x] Add an explicit endpoint constructor binding downloads to the same account,
  backend/store, complete tool catalog and scoped manifest as its cloud endpoint.
  Preserve default constructors and legacy catalogs.
- [x] Pass TLS boundary tests for both accounts: missing/wrong/legacy credentials,
  wrong-account grant, stale catalog and ungranted begin all rejected. A
  status-only manifest exposes only status and performs no attachment fetch.
- [x] Full pinned Go suite passed with media bridge and incoming cleanup enabled.
- [ ] Integrate protected startup configuration, lifecycle cleanup and mounting;
  verify native images and independent
  Dot acceptance after explicit owner approval. Durable interruption reporting
  remains pending.

This constructor is not invoked by either live service; no runtime permissions
or existing tunnel identities changed.

### Authorized incoming HTTPS round trip — offline acceptance

- [x] Both account configurations passed a real SDK → TLS → scoped endpoint →
  fake WhatsApp download → chunk → release round trip for 352,000 synthetic
  bytes. Verified four-tool discovery, ready polling, identical begin/chunk
  retries, per-chunk/full SHA-256, exact size, one backend fetch and descriptor
  cleanup after double release. Full pinned Go suite passed.
- [ ] Repeat through native HA/tunnel/plugin layers after startup integration and
  explicit owner approval; do not substitute local TLS evidence for Dot proof.

### Protected download configuration — offline candidate

- [x] Add strict account-bound versioned download grant parsing and private-file
  loading, rejecting null/missing/duplicate/unknown fields and unsafe limits.
- [x] Verify private ownership/modes, symlink and file-type rejection, and bounded
  configuration size. Full pinned Go suite passed for both account configurations.
- [ ] Wire the protected loader into managed startup/shutdown and HA provisioning;
  preserve disabled defaults and require scoped manifest/catalog validation.

No configuration was written to HA and no live download grant was created.

### Managed download startup — offline candidate

- [x] Load protected downloads through an explicit managed mount, validate the
  manifest/catalog/credentials before routing, and return lifecycle ownership.
  Reject download configuration on the older unmanaged mount.
- [x] Wire candidate main to opt in through `HA_DOT_DOWNLOAD_ENABLED`, fixed
  `/data/cloud-download`, and deferred bounded worker shutdown. Default is off.
- [x] Protected-file startup and complete HTTPS download tests pass for both
  accounts; missing configuration preserves legacy routes and mounts no cloud
  endpoint. Full patched Go suite and 140 Python tests pass.
- [ ] Add HA provisioning and cleanup-patch packaging, validate native lifecycle,
  durable restart reporting and approved independent Dot download acceptance.

No live images, options or permissions were changed.

### Candidate packaging and renewed read handoff

- [x] Package incoming cleanup identically for both generated account builds and
  align the cloud-scope test runner. 140 Python tests and full Go suite pass.
- [ ] Rebuild/validate native images before proposing deployment.
- [ ] Renewed original-tool acceptance still not run: Dot sees old expiry in
  runtime descriptions. Settings show the renewed expiry; both tool refreshes
  completed, but this conversation's tool inventory remained stale at 12:42 UTC.
  Fresh Dot runtime metadata and actual execution evidence are still required.

No authorization window extension or permission change was made.

### Original-tool independent acceptance and download provisioning

- [x] Record Dot's renewed-window PASS for both accounts, including actual tool
  execution, identity, exact message/emoji fidelity and server-side scope denials.
- [x] Add default-disabled `cloud_download_enabled`/`cloud_download_config` to
  generated account candidates, with private atomic account-bound provisioning.
  Invalid requested configuration disables cloud activation; write permissions
  and recipient lists are untouched.
- [x] Pass 144 Python tests, including both-account provisioning, invalid input,
  symlink protection, disabled no-I/O behavior and candidate config parity.
- [ ] Rebuild native candidates and complete remaining persistence/storage gates
  before proposing the next owner-approved live media stage.

The original-tool read handoff is complete. No new user approval or media access
is implied by that result; the overall migration remains in progress.

### Native validation submitted — source b2d9f03

- [x] Push candidate source `b2d9f0370b7edecd0642759c582eba74d34c911d` to Git.
- [x] Dispatch native ARM64/AMD64 [run 47337364666](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47337364666).
- [ ] Inspect completion and build/test logs; queued at the initial 12:46 UTC check.

The workflow builds/tests both account candidates and the gateway, including
packaged download provisioning imports, pinned Go suites, direct tunnel/TLS
checks and cleanup tests. It does not publish releases or deploy HA images.
The requested critical push notification was sent.

### Abrupt outgoing worker restart — local evidence

- [x] Test real subprocess exit before payload/ledger cleanup at receiving,
  verified, dispatching and succeeded boundaries, for both accounts.
- [x] Verify restart states/receipt retention, stable retries, no new-key duplicate
  approval use, no automatic dispatch, account isolation and no payload pathname.
  Five ledger tests pass, including all eight crash scenarios.
- [ ] Host power-loss and live network/provider reconciliation remain unverified.

Native run 47337364666 remains in progress; the new subprocess test is local and
postdates its source snapshot. No live access or deployment was changed.

### Concrete next media proposal (not approved)

- [x] Inspect current A/B state read-only: both remain started on 0.1.29.
- [x] Identify an already-listed destination common to both account policies:
  Person A's verified address. Person B's own address was not explicitly listed
  in B's recipient list; no list was changed. Effective policy still needs
  selected-build verification.
- [x] Specify exact 35-byte fixture, hash, captions, one send per account and
  downloads bound only to the resulting receipt message IDs, common expiry,
  cleanup evidence, rollback and remaining production limits. See
  [the proposal](cloud-media-acceptance-proposal.md).
- [ ] Finish native checks and immutable artifact preparation before requesting
  owner approval. No live media access is enabled by this proposal.

### Native download candidate validation — PASS

- [x] Run 47337364666 completed successfully for ARM64 and AMD64 at b2d9f03.
- [x] Inspect logs: 144 Python tests, Go/direct-tunnel integration, A/B image
  builds/provisioning imports, gateway checks and four native Nginx TLS
  integrity/oversize/interrupted-upload cleanup passes.
- [ ] Prepare immutable candidate artifacts and rollback identifiers, then obtain
  explicit owner approval for the documented bounded media scope.

No HA deployment or broader access occurred. Earlier queued/in-progress entries
above describe historical observations; this is the completed run result.

### Immutable artifact preparation — in progress

- [x] Verify the proposed 0.1.30 account and 0.0.8 gateway tags, including both
  architecture variants, are absent in GHCR (all nine manifest HEAD checks 404).
  The GitHub package-list endpoint lacked read:packages scope; no new credential
  scope was requested. Public registry pull discovery supplied the evidence.
- [x] Dispatch [candidate run 47338125192](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47338125192)
  using exact native-tested source b2d9f0370b7edecd0642759c582eba74d34c911d.
- [ ] Await all builds/manifests, inspect immutable image digests and verify
  labels/catalogs/rollback before asking for live media approval.

This artifact workflow checks successful native evidence and refuses existing
tags. It does not edit HA release configuration, install images, restart apps or
activate grants. Accounts remain on 0.1.29 and the gateway on 0.0.7.

### Rollback artifact verification

- [x] Verify anonymous registry manifest/config hashes for current-release A/B
  0.1.29 and gateway 0.0.7, both architectures; all identify source f9b4b26.
- [x] Record exact index/platform digests and evidence limits in
  [the artifact record](cloud-media-artifacts.md).
- [ ] Candidate run 47338125192 is still running; gateway builds succeeded,
  account builds and final manifests remain pending at this observation.

Registry checks do not claim a new runtime measurement or HA deployment.

### Candidate publication and integrity — PASS

- [x] Candidate run 47338125192 succeeded: all six image builds and three
  platform manifests published from native-tested b2d9f03.
- [x] Independently verify public registry manifests/configs and every streamed
  layer for A/B 0.1.30 and gateway 0.0.8, both architectures.
- [x] Record exact platform/index digests and matching A/B catalog-profile hashes
  in the artifact record. The catalog test uses unchanged runtime sources.
- [ ] Finish private deployment snapshots/effective-policy review and then obtain
  explicit approval before any HA release update or media grant activation.

No HA versions, recipient lists or tunnel identities changed.

### Bounded media approval preparation complete

- [x] Re-read current A/B/gateway versions/state and automatic-update settings.
  Both accounts are started at 0.1.29, gateway at 0.0.7; no live changes made.
- [x] Confirm original identity/preflight flags, sending enabled and the proposed
  Person A destination explicitly permitted for both accounts. Runtime provider
  preflight remains a required no-send check after approved installation.
- [x] Document concrete backup/install/activation/phase transition/rollback order.
  Account release metadata must not be published before approval because their
  automatic updates are enabled.
- [ ] Obtain explicit owner approval for installation and exactly two 35-byte
  test documents plus downloads of their resulting attachment IDs, one-hour
  common expiry, brief restarts and existing plugin refreshes.

No media test, permission change or installation has occurred.

## 2026-12-04 — bounded media deployment approved

Owner approved verified accounts 0.1.30 and gateway 0.0.8, one 35-byte document
per account to the already allowed Person A address, then exact-receipt downloads
within one common hour. Protected three-app backup `5be6a617` completed at
12:59:32 UTC. Installation in progress; the media grant clock has not started.
No recipient, credential or tunnel changes are authorized or needed.

### Media installation and activation

All three approved updates succeeded; legacy connection health remains connected
and logged in for both accounts. Existing options/allowlists/tunnels are preserved.
Upload grants activated 13:02:47Z, expire 14:02:47Z, with default-off downloads.
Each route exposes connection_status and five bounded media tools. No send made
by Codex. All 145 Python tests passed. Dot must run [the upload handoff](dot-media-acceptance.md)
and return receipts before the separately configured download phase.

### Discovery drift guard and client metadata blocker

The full 39-tool inventory now has a synthetic real-SDK comparison gate for
both account profiles, including conditional administration tools and polls.
Targeted test passed against pinned upstream; no runtime changes or permissions.
Dot reports all six media tools discovered but stale read-only descriptions,
so it has executed no media calls. Reloaded browser settings confirm both saved
descriptions have the correct 13:02:47Z–14:02:47Z media scope. A second catalog
refresh was submitted. Runtime metadata propagation remains to be confirmed by
Dot; no automatic expiry extension or send is permitted.

### Reaction history candidate — offline implementation

Added embedded historical reaction ingestion to the shared unshipped candidate.
Tests cover exact multi-code-point emoji, LID canonicalization, old snapshot replay
after a live removal, and rejection of missing event IDs/timestamps, cross-chat
keys and anonymous group reactors. Snapshot absence does not imply removal.
No installed images, active grants, plugins or recipient permissions changed.

Validation: all five patched Go suites passed with `--cloud-scope --reactions`
(MCP server, aliases, store, WhatsApp adapter and command startup). Native image
and independent cloud reaction acceptance remain future gates.

### Isolated reaction image assembly

Added the explicit `--reactions` build-context option for both account candidates.
Default image assembly remains unchanged. Candidate assembly copies non-test Go
sources into the store, WA and MCP packages and applies all three reviewed
reaction patches. Tests verify that runtime entrypoint/HA config do not change,
no reaction sources enter default builds, and no test sources enter candidate
images. Four release-context tests pass. Native image builds and operator
activation remain pending; the active media pilot has not changed.

### Native reaction candidate validation

The existing manual native validation workflow now accepts `reactions=true`.
It applies the same reaction candidate to synthetic Go/TLS suites and both A/B
container builds on ARM64 and AMD64; it publishes no images and changes no HA
configuration. Default workflow behavior remains the media candidate. Results
for this new option must be recorded after the CI run completes.

### Independent media upload PASS; exact download phase active

Dot independently completed both 35-byte sends, stable-key/chunk/commit retries
and foreign-job rejection. Codex confirmed succeeded receipts directly.
[Evidence](cloud-media-results-2026-12-04.md). Uploads now disabled; only the
four exact-receipt download tools plus health are exposed. Original 14:02:47Z
expiry retained. [Download handoff](dot-media-download-acceptance.md); independent
download and cleanup evidence remain pending.

Reaction candidate review additionally rejects an embedded snapshot whose parent
message key names a different conversation, even if its child reaction key is
local. Targeted synthetic history tests pass. This follow-up is newer than native
CI run 47341387506 and is not covered by that run.

### Native validation PASS and cleanup inspection preparation

Native CI [47341387506](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47341387506)
passed on ARM64 and AMD64 at dabf29f: 146 Python tests, patched Go suites/direct
TLS tunnel checks, reaction-enabled A/B builds, gateway build and Nginx checks.
This predates the subsequent foreign-parent reaction regression; that follow-up
has targeted local test evidence only. No new image was published or installed.

Added a metadata-only account-container payload audit with tests for named and
open/unlinked payload detection, retained metadata exclusion and inconclusive
missing inspection surfaces. Live storage verification is still pending: HA's
SSH/Web Terminal app currently reports error. Dot download acceptance is pending;
no further attention notification duplicates the existing request.

Metadata recovery: published private plugin metadata-only versions A 1.0.2 and
B 1.0.1 using the existing editor after repeated tool refreshes left stale runtime
paragraphs. Installed versions and correct download descriptions verified.
Dot must confirm propagation; no scope/expiry extension or HA restart occurred.

Prepared candidate structured media denial/unavailability errors with no automatic
retry or foreign-job existence disclosure. Targeted real-coordinator/Unix HTTP
bridge tests pass. Live release unchanged. Dot reports runtime metadata still
stale after version publication; fresh-conversation discovery is the next
diagnostic, not yet verified.

### Combined local regression verification after metadata observation

At candidate revision `2470874`, all 148 Python tests passed and the synthetic
cloud-scope integration runner with `--reactions` passed all five patched Go
packages (MCP server, aliases, store, WhatsApp event handling and server startup).
This jointly covers the newer structured media errors and foreign-parent reaction
regression at the local test level. It is not a native ARM64/AMD64 image run,
live WhatsApp call, download acceptance result or storage cleanup proof.
No deployment or permission change accompanied these tests.

### Reaction ordering and invalid-event gates

Added synthetic storage regressions for equal-timestamp add/removal events in
opposite arrival orders, including reopened storage and retained tombstones.
Added invalid-input/no-row checks and a missing-target/late-target regression
that explicitly demonstrates the current observed-only coverage limitation.
All five patched Go package suites pass with cloud scope and reactions enabled.
Concurrent cleanup, conflicting payloads reusing the same event identity,
Postgres validation and independent live acceptance remain pending. No deployed
image, cloud catalog or permissions changed.

### Candidate reaction activation and legacy isolation

The reaction candidate previously registered its read tool in the shared legacy
constructor when an environment flag was enabled. It now registers only in the
separate cloud constructors, before catalog binding and scoped middleware. The
legacy catalog remains unchanged even with the flag enabled.

Opt-in A/B build contexts now include `cloud_reaction_read_enabled: false` and a
provisioning helper. Only an explicit boolean true plus successful cloud
provisioning enables registration; inherited environment values are overwritten.
No grant is created and no recipient list is changed. Default builds do not gain
the option/helper. Activation and rollback are documented in the reaction README.

Validation: 149 Python tests and all five combined cloud/reaction Go package
suites pass. Synthetic authenticated TLS tests construct the approved cloud
endpoint for both account identities and verify catalog-bound reaction access;
separate tests verify default-off behavior and no legacy tool exposure. Postgres
cases remain skipped without a test database. Native image validation, reviewed
release/grants, installation and independent Dot acceptance remain pending.
No live apps, plugin metadata, permissions or tunnel identities changed.

### Native validation of the cloud-only activation revision — PASS

Pushed reviewed candidate/docs through `af7914cf0dfd4a414ea4ed2f01efa75eac4f22d5`.
Manual validation run
[47344787157](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47344787157)
completed successfully with `reactions=true` on ARM64 and AMD64.
It includes cloud-only reaction activation, structured media errors and the
new storage regressions. Logs confirm Python suites, all five Go packages,
pinned tunnel/TLS integration, both account builds, gateway builds and
Nginx chunk/oversize/interrupted-upload cleanup checks. This workflow published
no images and deployed nothing. Postgres and live HA cleanup are not proved.
The requested Git-push notification was sent. Dot's exact-receipt download
handoff was also issued after metadata matched; independent results are pending.

### Durable download reconciliation implementation — unshipped

Added protected, metadata-only per-approval records and an exclusive account lock;
managed download startup attaches recovery before exposing the route. Begin persists
its claim before fetching. Restarted queued/ready jobs become interrupted, retain
their job ID and reject replacement keys/refetch. Terminal records survive. Payload
bytes never enter the ledger. Invalid/changed grants and unsafe records fail closed.
The tests additionally exposed a relative-symlink case; record/configuration loading
now explicitly rejects it and checks opened-file identity.

Both-account recovery/isolation tests and the full five-package synthetic Go suites
pass. Additional process-kill/power-loss and native image tests, ledger retirement,
operator documentation acceptance and independent Dot evidence remain open. The
previous native run at af7914c predates this change. Installed 0.1.30 behavior and
all live permissions are unchanged. See the candidate section in the media guide.

### Download crash tests and Dot conversation clarification

All six synthetic force-kill recovery cases passed: Person A/B at queued, ready
and released boundaries, persistent ID/state, no replacement-key dispatch/refetch,
lock reacquisition and no named fixture payload. Native validation of this newer
recovery revision remains pending.

The owner clarified that Dot's latest stale-metadata check used the existing
conversation, not a new one. The documented fresh-conversation diagnostic remains
unperformed; no evidence establishes that it succeeds or fails yet. No WhatsApp
tool was called and no server/grant change is justified by this clarification.

Correction to the preceding fresh-conversation diagnostic: the owner has no such
control in Dot. Generic ChatGPT guidance does not prove a Dot new-conversation
workflow exists. Do not ask for that step again without verified product support.
The remaining blocker is refreshing Dot's own runtime metadata through a supported
path; permission changes and tunnel recreation are not solutions.

### Dot metadata MATCH and recovery native validation PASS

Dot independently confirmed both DOWNLOAD descriptions/receipts and unchanged
14:02:47Z expiry in its existing conversation. The metadata blocker is resolved;
new-conversation guidance was unnecessary. Actual downloads remain unexecuted.
The previously approved exact-receipt handoff can proceed within its original window.

Download recovery changes and docs were pushed through `83fc965`. Native validation
[47346886095](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47346886095)
completed successfully with reactions enabled on ARM64 and AMD64 at `83fc965`.
Logs confirm 149 Python tests on each architecture, patched Go suites including
all six force-kill download recovery cases, the pinned tunnel/TLS checks, both
account images, gateway images and four Nginx transfer/cleanup checks. No images
were published and no live apps/grants changed. Git-push notification sent.
These disposable native tests do not establish host power-loss durability, large
file usability, live download acceptance or physical cleanup on the HA host.

### Authorization-status contract candidate — not wired or deployed

Added `RegisterCloudAuthorizationStatus` and synthetic MCP tests for both account
identities. The proposed `cloud_authorization_status` reports immutable account,
policy digest, observation time, tool names, grant start/expiry/state and constraint
field names, never private constraint values. It explicitly reports that upstream
permissions were not checked and WhatsApp was not accessed. It is not registered
by any production constructor and is absent by default. Tests verify privacy,
snapshot immutability, exact expiry reporting and enforcement of the status tool's
own grant expiry. This does not establish operator approval, backend readiness or
permission to ignore conflicting client controls.

Before deployment: wire registration before catalog binding using the exact same
validated policy as enforcement; add explicit operator configuration and grants;
review stable plugin wording and per-phase policy-fingerprint handoffs; test native
images and independent Dot discovery. Current metadata recovery remains the observed
pause/resume-plus-propagation event, not this undeployed candidate.

### Authorization status startup integration — unshipped

Candidate build contexts now add `cloud_authorization_status_enabled: false`.
Successful cloud provisioning maps only an explicit boolean true to the child
flag; disabled/invalid configuration clears inherited activation. The separate
manifest-bound cloud constructor registers the optional status tool before catalog
validation, then strictly validates the same complete manifest before returning
an endpoint. The digest identifies the exact manifest bytes. Legacy constructors
and installed releases are unchanged; no status grant is implicit.

Synthetic authenticated TLS tests for both accounts verify explicit-grant-only
exposure, correct account/policy digest, malformed duplicate-field rejection and
catalog mismatch rejection when the flag changes. All five patched Go suites and
150 Python tests pass. This revision still needs native validation, review of
stable plugin wording/approval handoffs, explicit activation approval and independent
Dot acceptance. It is not a fix deployed into the active media pilot.

### Original poll tools — synthetic scope acceptance

Added both-account SDK/middleware tests for unchanged `send_poll`/`poll_results`
schemas, exact recipient/question/options/multiple constraints, RTL/emoji fidelity,
rejection before backend dispatch, exact chat/poll result reads and expiry at the
boundary. Targeted tests pass with fake backends; no WhatsApp poll was sent.
Updated the capability matrix and Dot operating guide to distinguish generic
upstream relay support from pending production authorization, durable uncertain-
outcome handling and independent owner-approved live poll acceptance. The current
media pilot still grants no poll access.

### Cleanup audit accounting correction

The metadata-only audit now deduplicates device/inode identities for byte/file
counts while preserving separate open-descriptor and pathname counters. This avoids
misreporting one file with several handles as multiple payload copies. All three
audit tests pass. This is local inspector validation, not physical HA cleanup proof;
the live inspection and independent Dot download results remain pending.

### Consolidated local validation through `eb07917`

Re-ran the complete Python suite: **151 tests passed**. Re-ran the pinned upstream
integration runner with `--cloud-scope --reactions`: all five Go package suites
passed. This covers the latest optional authorization-status startup integration,
poll scope tests and unique payload accounting as well as earlier candidates.
No live WhatsApp calls, deployment, restarts or permission changes were made.
The native ARM64/AMD64 evidence remains at `83fc965`; later changes still require
native validation before a release proposal. Independent Dot download acceptance,
physical HA cleanup inspection and production capability acceptance remain open.

### Native validation started and read-only account configuration review

Pushed candidate revision `0e390cf` and started
[native run 47349198746](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47349198746)
with reactions enabled. Both ARM64/AMD64 jobs are running; this is not a pass or
release. The workflow publishes no images and performs no HA deployment.

Read-only Supervisor inspection confirmed both installed apps are started on
0.1.30, with `allow_send=true`, separate nonempty recipient configurations,
`cloud_endpoint_enabled=true`, `cloud_media_enabled=false` and
`cloud_download_enabled=true`. The recipient configurations differ and must be
preserved independently; neither is a template to overwrite the other. These
options alone do not establish effective runtime authorization, dynamic alias
registry contents or delivery capability. The existing time-bounded policy still
controls cloud access. No credentials or recipient identifiers were recorded,
and no configuration was changed. Critical Git-push notification was sent.

### Account temporary-directory audit correction

Review of both account startup paths showed `TMPDIR=/data/store/media-tmp`.
The payload inspector now covers this directory as well as `/tmp`, coordinator
storage and operator-supplied proxy paths. Previously it could miss account-temp
payloads. Four targeted tests pass, including named-file/open-descriptor detection,
deduplicated bytes, clean after removal and inconclusive when the account temp
directory is absent. This correction is later than native run `47349198746`'s
source revision; that run does not validate it. No inspection on HA or cleanup
claim is implied by these synthetic tests.

### Native candidate validation PASS through `0e390cf`

[Run 47349198746](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47349198746)
completed successfully on ARM64 and AMD64 with reactions enabled. Logs confirm
151 Python tests per architecture and all five patched Go package suites; both
account candidate images, the gateway candidate, pinned tunnel/TLS integration,
container isolation and Nginx checks completed successfully. This includes the
authorization-status startup integration and poll scope tests. The later account
TMPDIR audit correction has four passing local tests but is outside this run.
No images were published or installed and no live grants were changed.

The Dot guide now includes proposed stable plugin wording and an exact-policy
fingerprint handoff. This remains an uninstalled candidate workflow and still
requires explicit activation and independent Dot acceptance. Download results
and physical HA cleanup remain unverified; native builds do not replace them.

### Two-billion-byte local payload-store measurement

Added opt-in `tests/integration/measure_media_payload.py`, using real temporary
disk space, offset-distinct generated chunks, full and per-chunk hash verification,
first/last upload retries, double release and descriptor-close verification.
At 2,000,000,000 bytes on Darwin, it passed with 262,144-byte chunks, peak process
RSS 18,333,696 bytes, upload 3.512 seconds and upload/read/release 6.391 seconds
(fixture digest preparation excluded). SHA-256:
`08c0a82975c3edffd6548625a82b41538243e2af958d782cce0c012afecbd32c`.
No named payload remained. This measures only the local Python payload pool, not
MCP encoding, tunnel throughput, provider encryption, Pi disk/memory, or WhatsApp.
It does not establish production 2 GB support. Repeat on native Linux and then
the actual approved end-to-end route with resource measurements before that claim.

The bounded download approval expired at 14:02:47Z without independent download
results received in this thread. No post-expiry WhatsApp calls were made. Obtain
any existing Dot execution evidence before proposing a new bounded window;
never infer that it ran or renew permissions automatically.

### Optional native large-payload measurement

The manual cloud-pilot workflow now has a default-off `large_payload` input for
the real 2 GB storage-only test on both native architectures. It uses synthetic
data and no WhatsApp or HA endpoints. The complete local Python suite now passes
152 tests, including the account TMPDIR inspection correction. Native measurement
results must be recorded separately from end-to-end transfer acceptance.

### Native validation and 2 GB storage measurements PASS

[Run 47350076043](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47350076043)
completed successfully at `3891779` on ARM64 and AMD64. Both ran 152 Python tests,
the Go/tunnel/TLS suites and account/gateway image checks. The real 2 GB synthetic
payload-pool round trip passed with matching full hashes, release and zero named
payloads: ARM64 7.870 seconds / 17,883,136-byte peak process RSS; AMD64 8.171
seconds / 18,833,408-byte peak process RSS. These timings exclude fixture hash
preparation and all provider/network/MCP work. They prove bounded local storage
behavior on CI Linux runners, not production Pi or end-to-end WhatsApp performance.
The account TMPDIR audit correction is included in this native run.

The expired pilot's historical Dot download report was requested from the owner
with a no-new-calls prompt and a single attention notification. Until received,
download execution remains unverified. Existing integrations and grants were not
changed; no new live scope is authorized by these tests.

### Exact forwarding scope — synthetic acceptance

Added `TestCloudForwardSourceAndDestinationScope` against the original upstream
tool and cloud middleware. All four Person A/B × backend-allowed/denied cases pass.
Fixtures include the same message ID in an unapproved chat and another message
in the approved chat, proving each source component is independently constrained.
Changed/omitted source, message and destination fields fail before fake provider
dispatch. Cloud approval cannot bypass the backend recipient allowlist; expiry
blocks dispatch and an approved RTL/emoji fixture preserves its text. No live
messages were forwarded. Broader production source scopes, uncertain write
outcomes and independent owner-approved Dot acceptance remain open.

### Unified offline configuration review

Added `scripts/cloud_readiness.py` and the [unified setup entry point](unified-cloud-setup.md).
The tool reads an authorized private snapshot without network access and emits
fixed check names only. Five tests pass for missing/malformed components, swapped
or reused credentials, tunnel reuse, unsafe route shapes, non-boolean activation,
duplicate/malformed/deep JSON and secret-free output. A static pass explicitly
does not assert live access, version compatibility or policy authorization.
The owner-requested A/B direct-test approach is documented with source-event and
loop-prevention boundaries; no messages were sent. The installer UI, coordinated
update flow and live acceptance remain separate outstanding requirements.

### Optional upstream capability wiring — uninstalled

Added default-off cloud-only options for group administration, invite links and
status posting. Python provisioning clears inherited activation and accepts only
explicit booleans after successful cloud provisioning. The Go startup copies
legacy options before applying cloud capability flags; read-only mode and
recipient restrictions stay intact. Targeted real-SDK fake-backend tests pass for
both accounts, including unchanged legacy catalogs and legacy status denial.
`post_status` is always listed upstream but permission-checked on dispatch; the
tests distinguish that from conditional group-tool discovery. Seven provisioning
tests pass. Native image validation and explicit live activation remain pending;
no live permissions or tools were changed.

### Capability authorization regression validation

The complete local suites pass: 158 Python tests and all five patched Go packages.
Extended the actual SDK scope test with upstream group/invite/status capability
flags enabled but no corresponding grants. Status posting, group creation and
invite-link requests return the explicit cloud-scope denial before schema or
provider processing. Filtered discovery still exposes only the approved tools;
legacy discovery remains unchanged. Targeted rerun passes. No live operations,
permission changes or HA notifications were performed.

### Complete pinned tool schema reference

Exported all 39 full-profile real-SDK tools from synthetic backends; Person A/B
catalogs match byte-for-byte. Added a generated input reference plus complete
input/output JSON schemas and annotations, linked from the README and Dot guide.
The reference explicitly distinguishes upstream optional fields, stricter cloud
grants and live authorization. Export requires the actual inventory test, and
native CI now compares the generated catalog/reference to the checked-in docs
to catch drift. No live tools or credentials were accessed. The earlier native
run `47352494646` does not cover this later documentation/export change.

### Full-suite catalog check and terminal storage-read failures

The full five-package Go suite passed with catalog export; both generated JSON
and Markdown exactly match the checked-in reference. Separately corrected the
payload pool to close/release on short reads or read/seek I/O errors, returning
terminal payload loss rather than partial/empty non-EOF data. Eight targeted
payload tests pass, including truncated real spools on identical upload retry
and provider download, plus valid empty EOF at the declared boundary. Candidate
changes only: no live storage, permissions or integrations were modified.

### Truncated-payload durable outcome checks

All 11 controller tests pass, including four new subcases across Person A/B and
pre-dispatch retry versus provider-read failure. Real spool truncation cancels
the retry case with zero provider calls. Once dispatch is claimed, a failed read
records `unknown_outcome` with one provider attempt. Identical begin/execution
retries preserve the job/state; replacement keys are denied and descriptors are
closed. These are synthetic coordinator/ledger checks, not live delivery claims.

[Native run 47352494646](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47352494646)
completed successfully on ARM64 and AMD64 at `59afe6e`, covering the optional
cloud capability wiring, forwarding scope checks and unified readiness checker.
The later schema-export CI comparison and truncated-spool fixes are not covered
by that revision and still need native validation. No images were deployed.

### Ledger retention and non-destructive compaction

Added trusted offline upload-ledger compaction that reclaims SQLite free pages
without deleting any retry/outcome row and rejects active transfers. Seven ledger
tests pass: terminal states and exact retry keys survive compaction/reopen;
uncertain sends remain unclaimable. Documented retention and fail-closed capacity
limits for upload/download metadata. Safe retirement across permanently revoked
approval epochs remains a production task; compaction is not permission to purge
history. No maintenance was run on live HA storage.

### Candidate publication profile binding

Found and fixed a release-preparation gap: candidate publication previously
assembled accounts without reactions even when native tests included them.
Publication now accepts an explicit reactions profile, forwards it to the same
context assembler and records it in each image label. The evidence gate requires
a successful native run for the exact source SHA and matching profile-bearing
run title. Old unlabelled runs do not satisfy the new gate; rerun the reviewed
revision. Tests exercise the workflow's actual jq filter against matching,
wrong-profile, wrong-revision, failed and incomplete run records. Both workflow
YAML files parse successfully. Anonymous image verification can require the
expected profile using `--reactions true` or `false`. No publication, HA version
manifest update or installation was performed in this change.

### Schema/spool native acceptance and publication-gate local suite

[Run 47353493062](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47353493062)
passed ARM64/AMD64 at `36c8e9c`: 161 Python tests per architecture, five patched Go
suites, exact generated catalog/reference comparison, account/gateway images,
tunnel/TLS and 2 GB payload-pool measurements. ARM64: 7.130 seconds and 17,879,040
peak RSS bytes; AMD64: 10.360 seconds and 19,152,896 bytes. Hash/release matched.
This validates the truncated-spool changes, not actual Pi/network performance.
The newer local suite passes 164 tests including ledger compaction and the
publication-profile evidence gate. Those newer changes require their own native
run with the new profile-bearing title before candidate publication.

### Multi-file media admission primitive — not wired

Traced the existing exact-file contract across Go MCP schema, Python coordinator
and Go private provider. Added an immutable `MediaAdmissionPolicy` primitive for
the next multi-file coordinator: account/approved canonical recipient set, file
size limit, declared active-job cap, caption prefix, policy window and job TTL.
Only trusted configuration supplies account/policy; caller declarations cannot
supply account, paths, URLs, approval IDs or clocks. Stable server-recorded first
admission time fixes a retry deadline, capped by policy expiry. Per-intent approval
hashes bind account, policy and request key. Four tests pass across A/B, scope
violations, policy changes and time boundaries.

This primitive performs no network or storage and is not connected to MCP,
coordinator admission, provider dispatch or HA configuration. Its declared job
cap is not yet enforced by a runtime manager. Remaining integration must persist
first-admission time, preserve/reconcile retry outcomes, enforce concurrency and
disk admission, and independently validate scope at the Go provider. The installed
single-file pilot behavior and all live permissions remain unchanged.

### Atomic admission ledger — unwired runtime candidate

Added `begin_admitted` and policy-bound status to the existing durable ledger.
A companion table stores only job ID, policy fingerprint and first server
acceptance time; the v1 transfer table layout is preserved. Transfer/admission
inserts share one transaction. Retries re-derive the original immutable grant,
reject metadata/policy conflicts and cannot extend the deadline. Active-job
admission is serialized and counted per account, including existing active jobs.
Four integration tests pass: restart preserves first admission and marks lost
payload interrupted; concurrent requests cannot exceed the configured cap;
foreign account/policy status is denied; an injected companion-insert failure
rolls back the transfer too. Database inspection finds no filenames, captions or
recipient values. Coordinator, provider and MCP integration are still pending;
these APIs are not exposed or enabled in live HA.

### Multi-file manager and latest native result

Native run [47354379682](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47354379682)
completed successfully for source `1ec48f4`, including the publication-profile
gate changes. This predates the admission-ledger and multi-file-manager changes.

Added an unwired account-local `MediaManager` using immutable per-job controllers
and the atomic admission ledger. Workers accept either the original exact-file
controller or the manager. A/B can share one payload pool with a combined quota;
this does not establish a quota shared by different container processes.
Six new tests cover concurrent in-flight files, retry identity, account/policy
isolation, shared quota rejection, corrupt-file/expiry cleanup, restart
interruption/unknown outcomes, and responsive status during provider I/O.
The complete local Python suite passes 178 tests. Terminal jobs discard their
in-memory filename/caption/recipient controller. Only same-key retries are
deduplicated: a different request key declares a new intent, so clients must not
replace a key to retry an uncertain send.

The manager is not yet connected to the socket RPC, Go provider contract, HA
service lifecycle or MCP schemas. No deployment, live call, grant renewal or
notification was performed. Production rollout remains gated separately.

### Versioned multi-file socket candidate

Added an explicitly selected v2 private socket route (`/v2/call`) and exact
declaration schema for multi-file admission. The v1 `/call` route and fixed-file
begin contract remain unchanged. Two real Unix-socket tests exercise both account
managers, upload retries, queued commit, foreign-job denial and cancellation,
plus rejection of legacy payloads, wrong routes, unauthorized recipients and
caller-supplied account/path/URL/approval/deadline fields. No provider dispatch
runs in the request handler. The service does not select v2 yet.
See [the candidate contract](multi-file-media-candidate.md) for exact fields,
retry rules, cleanup behavior and remaining integration gates.
The full local Python suite passes 180 tests after this change.

### Multi-file private provider and lifecycle integration

Native [run 47357023324](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47357023324)
passed both architectures at `0b5d82f`, validating the admission manager and v2
RPC candidate before the provider changes below.

Added an explicit v2 Python streaming client and Go private provider handler.
The Go side independently checks the trusted policy fingerprint, account,
recipient, size, caption prefix and derived expiry, then reuses existing hash,
receipt and backend-allowlist enforcement. A shared dispatch lock serializes
different grants for the same account. The original v1 provider remains intact.
The service lifecycle now accepts explicit v2 policy selection and rejects
protocol/scope mismatches; the installed daemon still selects only v1.

Local fake-backend integration passes for A/B: multiple file streams, matching
cross-language Unicode fingerprints, same-key retry behavior, socket admission,
background send, receipt status, payload release and graceful socket cleanup.
Malformed declarations, unauthorized scope, wrong policy/protocol and concurrent
provider dispatch are rejected. These are local synthetic backend results, not
live WhatsApp or Pi acceptance. Native validation of this newer revision,
trusted v2 provisioning, MCP schema integration and production rollout remain.
Validation: 181 local Python tests pass. All five patched Go package suites
passed after adding the provider; the later service-path fixture passed in the
targeted A/B provider integration run. A native run will cover the final combined
revision, including image packaging.

### Versioned configuration validation and real provider listener

Native [run 47358045166](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47358045166)
passed ARM64/AMD64 at `c00faff`, covering the provider/service integration.

Added explicit v2 Python/Go configuration parsers with account binding, exact
required fields, UTF-8 JSON, size/quota/reserve limits and policy validation.
Cross-language fixture verdicts and policy fingerprints must match. They reject
wrong account/version, duplicate/unknown/missing/null fields, unsafe bounds,
fractional/boolean integer values and malformed escaped Unicode. Policy timestamp
bounds prevent Go integer overflow and retain matching Python semantics.
The v1 parsers still reject v2; production provisioning/daemon selection has not
been switched.

Added a dedicated v2 private listener with a 24 KiB header bound; v1 retains its
8 KiB bound. The A/B Python-to-Go service tests now use this actual listener,
including a maximum-length caption whose JSON escapes exceed the v1 header
limit. No external listener, live grant, installed image or HA setting changed.

Validation: all five local patched Go package suites passed, including shared
Python/Go configuration verdicts. The Python suite initially exposed a
wrong-protocol HTTP timing race: the server could close before the client wrote
its body. The listener now consumes only the size-bounded, timeout-protected
body before returning a route rejection; no invalid-route operation executes.
The full 183-test suite then passed, and an additional delayed-body regression
passed in the targeted three-test socket suite. Native validation of these
latest changes remains pending.

### Candidate v2 provisioning, daemon and MCP wiring

Connected explicit configuration-version selection to atomic HA provisioning,
the Python daemon, configured Go provider startup and cloud MCP registration.
The media protocol is derived from validated configuration; disabled/failed
provisioning clears inherited protocol activation. V1 remains the default and
retains its exact-file contract. V2 exposes seven required declaration fields
and an account-policy recipient enum. Existing backend allowlists and cloud
manifest authorization remain independent gates.

Expanded the real configured coordinator/MCP integration to eight cases:
Person A/B × v1/v2 × success/lost receipt. All passed locally, including retry
deduplication, unknown-outcome preservation, a separately admitted/cancelled v2
intent, recipient rejection, daemon shutdown and absence of payload/socket files
after shutdown. Provisioning tests verify account binding, private configuration,
protocol reset and no recipient-option mutations. All 185 Python tests and all
five patched Go package suites passed before the additional catalog-binding test.
The latter verifies v2 changes the digest, an old v1 manifest cannot approve it,
read-only configuration is denied and legacy/default catalogs remain unchanged.
This is candidate-only work: no HA installation, scope renewal or live send.
The targeted catalog-binding test also passed after its addition.

### Filesystem-backed v2 payload reservation

V2 now reserves real blocks on the private, unlinked payload descriptor before
admission completes. Linux uses `posix_fallocate`; local Darwin validation uses
the SDK's all-or-none `F_PREALLOCATE`. Logical sparse length alone is rejected.
After allocation the free-space reserve is rechecked, and every failed admission
closes the descriptor. Uploads do not charge reserved extents a second time.
V1 remains unchanged. This coordinates physical capacity through the filesystem
without creating shared account/recipient metadata or a second payload copy.
It is not a guarantee against unrelated HA writers, disk faults or copy-on-write
overhead; later write failures still cancel/reconcile the job.

All 187 local Python tests and all eight configured MCP/daemon outcome cases
passed with this change. Added a network-disabled native fixture using an empty
12 MiB tmpfs: two processes requesting 8 MiB must admit exactly one, allow a
bounded chunk write, and restore space on graceful release and forced death.
That fixture has not yet run on native CI or HA. Existing run 47359523907 remains
the validation handle for the preceding source, not evidence for this change.

### Uncertain-send replacement guard and reservation-test correction

Run [47359523907](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47359523907)
passed both native architectures at `c2e0f9b`. The later reservation run
[47360199370](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47360199370)
failed on both architectures: both 8 MiB contenders were denied, violating the
fixture's exactly-one-winner assertion. No overcommit was observed. Concurrent
filesystem allocation need not guarantee a winner. The corrected fixture checks
at most one admission, complete release, and a mandatory successful uncontended
retry followed by forced-death cleanup. That revised test is not yet verified.

Closed a v2 replacement-key gap: a durable hashed account/recipient/size/content
binding now prevents a fresh key from resending an unknown delivery. Caption,
filename and policy changes do not bypass it. Matching queued jobs wait while
another dispatch is active, and cancel before claim if its result becomes
unknown. Legacy uncertain jobs without target binding fail closed for new v2
admission in that account. Original same-key outcome lookup remains available.
Compaction/restart retain this guard. No reconciliation or automatic replacement
API is introduced; verified outcome reconciliation remains an independent task.

All 190 Python tests and eight configured coordinator/MCP cases passed locally,
including replacement-key rejection after a lost receipt. No live sends or
configuration changes occurred.

### Reservation fixture process-lifetime correction

Native run [47360780628](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47360780628)
passed the contention portion but failed when spawning its uncontended crash
probe: inline temporary Barrier/Event objects could be collected before the
child rebuilt their semaphores (`FileNotFoundError`). This was a fixture-lifetime
bug, not evidence of a successful storage test. The fixture now retains both
objects until child exit. A local regression calls the same spawn/crash helper,
observes at least 8 MiB allocated, kills the child and verifies no named payload
remains. Native free-space restoration still requires the corrected run.

### Read-only uncertain-outcome review

Added `media_review.py`, an operator-only offline inspection command. It requires
a private, quiescent ledger, acquires a shared ownership lock and opens SQLite
read-only; it never instantiates the restart-mutating ledger class. Reports are
account-filtered, bounded and explicitly prohibit automatic resend. No table,
file, outcome or permission is changed. Tests verify live-owner rejection,
account isolation, truncation, unchanged database/file bytes, permission checks
and no file creation for a missing database. Both targeted tests passed locally.

The [review runbook](media-outcome-review.md) distinguishes provider receipts from
supporting archive evidence, explains ambiguity and retention, and separates
dedicated media-job behavior from ordinary upstream writes. Verified-outcome
mutation remains pending; the report cannot clear uncertainty or its guards.

During run 47361167499, the corrected bounded-storage fixture passed on both
ARM64 and AMD64; account-image builds were still running at inspection. Do not
treat that partial result as final image acceptance or actual Pi cleanup proof.
The complete local Python suite passes 193 tests after the review-command change.

### Native storage acceptance and reserved 2 GB measurement

[Run 47361167499](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47361167499)
completed successfully at `68aac9a` on ARM64 and AMD64: 191 Python tests on each,
bounded two-process tmpfs contention, graceful/forced-death space restoration,
patched Go/TLS integration and account/gateway image builds. This establishes
native synthetic reservation acceptance, not physical Pi/HA cleanup.

Extended the opt-in payload benchmark with `--reserve-storage`, recorded allocated
bytes and admission latency. The native workflow's `large_payload=true` path now
measures this v2 reservation mode. A local Darwin 2,000,000,000-byte run passed:
2,000,003,072 allocated bytes, 0.227736-second admission, 3.581-second upload,
6.515-second total, 18,661,376-byte peak RSS. Full SHA-256 matched
`08c0a82975c3edffd6548625a82b41538243e2af958d782cce0c012afecbd32c`;
release succeeded with no named payloads. These are local storage measurements,
excluding MCP, tunnel, provider, network and Pi performance. Native 2 GB reserved
measurement and the newer read-only review code require their own run.

### Dot and HA documentation entry-point repair

Found stale active/pending claims in the main Dot guide and gateway HA docs.
Corrected the historical media window to expired and recorded that both bounded
uploads and downloads passed. The cloud checkpoint now includes completed live
read/text/media milestones without renewing access. Added explicit cloud v1/v2
schema selection, byte/hash/chunk handling, receipt polling, release, unknown
outcome rules, and clear separation from legacy Mac URL/file adapters. Updated
the reusable Dot handoff to prefer authorized cloud tools and preserve account
and chat approvals.

Added matching generic `DOCS.md` entry points for both account apps; gateway docs
now point to the current guides. HA-facing links use absolute repository URLs.
Validated all 33 documentation link targets against the repository and confirmed
the two account documentation files match. These documentation changes do not
install candidate code, modify HA versions or grant live tools.

### Reserved 2 GB native acceptance and next artifact bundle

[Run 47362184807](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47362184807)
passed at `f529ec42e9b63bea5955d74dec4b0b4a182dc971`: 193 Python tests per
architecture, Go/TLS/catalog checks, image builds, contention/crash cleanup and
reserved 2 GB storage measurements. ARM64 admission was 0.000975 s, total 7.812 s,
peak RSS 17,907,712 bytes; AMD64 admission 0.001471 s, total 8.935 s, peak RSS
18,927,616 bytes. Both hashes/releases matched. These are CI storage results,
not Pi or end-to-end cloud transfer evidence.

Confirmed unused candidate version tags through anonymous registry reads, then
started [artifact run 47363100868](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47363100868)
for accounts 0.1.31 / gateway 0.0.9 from that exact tested source, reactions build
profile true. Publication and full registry verification are pending. The
[bundle record](cloud-candidate-0.1.31.md) tracks compatibility, rollback and gates.
HA app version fields, live settings, tunnels, credentials and grants remain
unchanged. No notification or owner question was sent.

### Rollback identity recheck during candidate publication

Anonymous registry verification again matched the recorded 0.1.30 Person A/B and
0.0.8 gateway index digests, all six platform manifest/configuration hashes, and
the expected `b2d9f03` source/version/architecture labels. Layer contents were not
rehashed in this metadata recheck, and installed image bytes were not inspected.
The candidate bundle checklist now records that narrow rollback identity check;
new image publication and streamed layer verification remain separate gates.

### Candidate publication and full registry verification complete

Artifact run 47363100868 succeeded for all six builds and three multi-platform
indexes. Independent anonymous verification streamed/hash-checked all layers,
manifest/configuration digests, source/version labels, architecture and reaction
profile for Person A/B 0.1.31 and gateway 0.0.9. Both verification processes exited
successfully without saving payloads or credentials. Exact index/platform digests
and compatibility/rollback boundaries are recorded in the
[bundle record](cloud-candidate-0.1.31.md).

This completes artifact preparation, not the full migration. HA version fields
remain 0.1.30 / 0.0.8; no installation, restart, live call, permission change or
notification occurred. Remaining independent engineering and external acceptance
gates remain tracked in the work queue.

### Exact-attempt identity foundation (not wired or deployed)

Added matching Python/Go planned-message-ID helpers based on the immutable grant
fingerprint. Two Python tests and the targeted Go
`TestMediaDispatchIdentityPythonParity` passed locally against the patched pinned
upstream tree. They verify stable IDs, changed account/intent/recipient/file/time
bindings and rejection of malformed fingerprints. Other Go packages reported no
matching tests; this targeted run is not a new full-suite or native-CI acceptance.

The helper is deliberately unused. Durable claim binding, actual provider ID use,
receipt verification and separately authorized archive reconciliation remain
open; older jobs must not receive retroactive identities. The recovery runbook
records these requirements. Published 0.1.31/0.0.9 images remain unchanged. No live
tools, grants, installations, restarts or HA notifications were used.

### Durable dispatch identity reservation (send path still disabled)

Added a separate ledger table and explicit opt-in claim mode that atomically
reserves the planned message ID with the dispatch state. A unique account/ID
constraint rejects collisions. The trusted lookup checks account and immutable
grant fingerprint; it never calculates a missing historical binding. The
unchanged default claim mode and all current controllers do not enable this
option. No receipt or delivery claim is inferred from the stored ID.

The local Python suite passed 199 tests, then the five-test dispatch-ledger suite
passed after adding a transaction-failure injection case. Evidence covers one
winner among concurrent claims, account/policy mismatch denial, unknown outcome
after restart with retained identity, compaction, collision rollback, failed
state-write rollback, historical non-backfill and rejection of unadmitted jobs.
Provider integration, archive reconciliation and native integration acceptance
remain pending. This source is newer than published 0.1.31/0.0.9 and is not
installed. No live configuration, permission or notification changed.

### V2 reserved send identity wired end to end locally

The v2 controller now reserves the planned ID atomically before dispatch; the
private provider requires that same independently calculated ID, passes it into
WhatsApp's streamed send and checks its receipt. The Python client and controller
also reject a different receipt. A preflight acknowledgement prevents a new
coordinator from silently using an older v2 provider; an old coordinator lacks
the required header and is rejected by the new provider. V1 remains unchanged.
Both account patches are identical. Historical jobs are never backfilled.

Final local verification: 203 Python tests and all five patched Go package suites
pass with cloud scope and reactions enabled. Tests cover both accounts, valid
receipts, missing/duplicate/wrong dispatch headers, same-chat wrong receipt,
committed identity before provider invocation, lost receipts, retries and cleanup.
A/B configured v1/v2 service paths pass with synthetic WhatsApp backends. This
is code-path evidence, not new live WhatsApp or Dot evidence. Native validation
is the next check. Source is newer than published 0.1.31/0.0.9; no images, live
versions, grants, recipient permissions or notifications changed. Verified
archive reconciliation remains open.

Native validation started for exact source
`a6fb7d43ee35ec711953ff8d137aa86c0096144b` in
[run 47366353148](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47366353148),
reactions enabled and large-payload benchmark disabled (unchanged storage path).
The run is confirmed in progress, not passed. It builds/tests both architectures
and does not publish or deploy. Patch-file whitespace checks report the ordinary
unified-diff context marker before Go tabs; patch application and all Go tests
succeeded without changing that required context.

### Native send-ID acceptance passed; archive reconciliation primitives added

Run 47366353148 completed successfully on ARM64 and AMD64 for exact source
`a6fb7d43ee35ec711953ff8d137aa86c0096144b`, reactions enabled. Both jobs passed,
including their Python, Go/TLS/catalog, bounded storage and candidate image
checks. It does not cover the newer archive-verifier work below or claim live
WhatsApp/Pi/Dot evidence. The large-payload benchmark was deliberately disabled.

The newer source adds an unexposed separately approved exact-message archive
verifier. Its targeted Go test passed 38 A/B scenarios: exact match, missing or
foreign message, sender ownership, send/read time boundaries, edit/deletion/
expiry, document kind/reference and file metadata mismatches. Evidence means an
archived outgoing attempt, not recipient delivery or downloaded-byte integrity.

A trusted ledger operation records fresh matching evidence, retaining original
unknown state and evidence in an audit table. Seven targeted ledger tests and
the full 205-test local Python suite pass, covering restart/compaction retries,
conflicting/stale/foreign evidence and refusal to backfill historical identities.
Private verifier-to-ledger wiring and read-scope provisioning remain pending.
Neither primitive is exposed by MCP/RPC or a live listener. No live scopes,
recipient lists, installed versions or notifications changed.

### Private archive verifier-to-ledger round trip

Added a strict empty-body private archive handler and Python adapter using the
existing owner-only Unix socket validation and bounded HTTP response reader.
It requires an exact fresh read approval and original grant fingerprint. The
adapter checks persisted send identity before reading, preserves unknown
outcomes on denial/missing evidence, and uses the audited ledger operation only
for matching verifier results. Already successful jobs return without another
archive read. No payload is created or resent.

All four synthetic A/B match/missing Python-to-Go round trips passed, including
expired original send grants, wrong fresh approval and expired read approval,
exact receipt/audit evidence and no redundant retry read. Eight malformed
request cases pass for method/path/query/body/header boundaries. All five local
Go package suites pass with cloud scope and reactions. The handler has no production registration;
protected operator configuration and lifecycle activation remain to implement.
No live archive, app restart, permission change or HA notification was used.

### Protected reconciliation configuration and explicit lifecycle helpers

Implemented strict matching Go/Python six-field `archive.json` parsers, account
and exact-job binding, independent read-window bounds and private fixed-file
loaders. Added explicitly enabled private listener startup and a coordinator
helper that uses the existing ledger. The configured A/B synthetic round trips
now exercise these helpers for matching and missing archive records. No HA
entrypoint or public RPC activates them yet.

Testing found and fixed a shared Go loader issue: the root-wrapper open accepted
a symlink despite the requested no-follow flag. The loader now uses direct
directory-relative `openat` with `O_NOFOLLOW`, ownership/mode/type checks. The
older media-config test had a 0644 symlink target and could reject on permissions
instead; it now restores 0600 before testing the link. An initial parser variable
typo was also caught and corrected.

After fixes, all 207 Python tests and all five local patched Go package suites
passed with cloud scope and reactions. Exact parser parity covers both accounts;
disabled lifecycle does not touch configuration and expired scopes create no
socket. Native validation of this newer source remains pending. No installed
versions, live grants, recipient lists or HA notifications changed.

Native run [47368600724](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47368600724)
was dispatched for exact source `e7a6fc991a4df9f778a1f2b777bc60e221f630fd`,
reactions enabled, large payload disabled. Last observed queued; no success
claim yet. This workflow tests/builds candidates without publishing or deploying.

### Candidate HA archive recovery wiring (default off)

Wired archive provisioning into generated A/B entrypoints with default-off
`cloud_archive_enabled` and empty `cloud_archive_config`. Provisioning requires
the existing media owner lock, validates fresh exact account/job read scope,
atomically writes private configuration and recovers only a verified stale
archive socket. It clears inherited activation on every disabled/error path.
It never changes recipient lists or send permissions.

Go starts/shuts down the private verifier independently of the public MCP route.
The Python media child gets an explicit CLI flag with no configuration or secret
environment added. Its bounded worker waits for local unknown outcome, makes
at most three reads at least five seconds apart, and stops on success/expiry/
final failure. In-flight sends are never reconciled and no send is retried.
Invalid archive configuration retains existing media/WhatsApp behavior.

Local results: 211 Python tests passed, including generated A/B option/default
checks, provisioning owner/account/expiry constraints, clean environment and
bounded retry behavior. The full five-package Go suite passed; the subsequent
A/B match/missing worker round-trip tests passed after routing fixtures through
the worker. Source is not installed or published. Native verification of this
new wiring remains pending; no live grant or notification changed.

Native run 47368600724 completed successfully on ARM64 and AMD64 for
`e7a6fc991a4df9f778a1f2b777bc60e221f630fd`, including the protected archive
configuration, private round trips and no-follow loader fix. It predates the
new HA provisioning/worker wiring; those changes need their own native run.

Native [run 47369548283](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47369548283)
is confirmed in progress for exact wiring source
`9fe8b490b81203510eb7f4078adb167c5a6924f0` with reactions enabled and the
unchanged large-payload benchmark disabled. No native success claim yet.

### Read-only review includes dispatch identities and reconciliation history

Extended offline review with originally reserved message IDs for unknown jobs
and a separate bounded newest-first reconciliation list/count/truncation marker.
The report validates identity consistency and exposes no recipient, filename,
caption, original declaration or media reference. It remains account-filtered,
read-only and requires a quiescent private ledger. Old schemas are reported
without migrations.

Four targeted review tests pass, including unchanged database bytes, old-schema
compatibility, account isolation, list bounds and retained audit evidence after
compaction. The retention runbook explicitly distinguishes payload cleanup from
persistent retry/evidence metadata. Safe automatic retirement and admission
capacity recovery remain open; the current default cap fails closed at 10,000
records rather than deleting replay protection. No live data or notifications
were involved.

The full local Python suite also passed: 213 tests. Native lifecycle run
47369548283 remains confirmed in progress on both architectures; no terminal
result or new publication is claimed.

### Native lifecycle validation passed; offline artifact consistency checker

Run 47369548283 passed on ARM64 and AMD64 for exact source
`9fe8b490b81203510eb7f4078adb167c5a6924f0`, including default-off HA archive
provisioning/worker wiring, native Python/Go/TLS/catalog and image checks. This
is candidate evidence, not installation, live recovery or Dot acceptance.

Added a machine-readable inventory of the already recorded 0.1.30/0.0.8 and
0.1.31/0.0.9 immutable artifacts, plus a bounded offline snapshot checker. It
compares roles, versions, revisions and platform manifests; a mixed rollout is
reported separately from unknown artifacts or a matching reviewed bundle.
Reports never attest installed bytes, live runtime compatibility, owner approval
or authorization and never echo arbitrary input values. No network or mutation
occurs. Newer unpublished source is deliberately absent from the catalog.

Five targeted tests pass for both bundles/platforms, evidence-document parity,
partial upgrades, swapped roles, index-vs-platform mistakes, wrong revision,
invalid/oversized/duplicate input, secret-free errors and CLI exit codes. The
unified setup guide documents input/provenance limits and preserves distinct
configuration, artifact, policy and live acceptance checks. No HA notification
or deployment occurred.

Full local Python verification for this source passed: 218 tests.

### Reaction conflict semantics and deletion concurrency

Fixed a remaining ambiguous reaction case: different payloads with the same
event ID and sender timestamp previously retained whichever arrived first.
The newer candidate persists a hidden conflict marker instead, and only a
strictly newer event clears it. Identity merging uses the same rule. This adds
a default-false archive column; an older image cannot be assumed to understand
it during rollback. The runbook requires preserving storage and disabling
reaction exposure while rollback semantics are reviewed.

Targeted SQLite tests passed for opposite arrival orders, add/removal conflicts,
replay after reopening, newer Unicode events and identity-merge conflicts.
The full five-package local Go suite passed, including a reaction-ingestion/
target-deletion race with no visible deleted target or orphan reaction. A new
cloud test checks hidden conflicts, observed-only coverage and exact subsequent
family-emoji output. PostgreSQL subtests explicitly skip without a configured
test database; no PostgreSQL or live WhatsApp evidence is claimed. Docs now
distinguish the published, uninstalled 0.1.31 reaction baseline from this newer
source. No runtime permission, deployment or notification changed.

The targeted cloud-conflict/Unicode and concurrent-deletion checks passed.
Native [run 47371363230](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47371363230)
was dispatched for exact source `f5e0f81a1665625179e01b44d02bfd255347e3da`
with reactions enabled and large payload disabled; last observed queued, not
passed. It tests candidate builds without publishing or deployment.

### Expiration cleanup ordering and PostgreSQL CI

Native run 47371363230 completed successfully for reaction-conflict source
`f5e0f81a1665625179e01b44d02bfd255347e3da` on both architectures. It predates
the expiration changes below and did not run PostgreSQL subtests.

Reworked candidate expiration to update/lock due messages first and then clean
dependent reaction/receipt/vote rows in the same transaction. This avoids the
pre-update cleanup gap and uses ingestion's target-before-reaction lock order.
A concurrent expiry test covers both empty and existing reaction state. The
full local five-package Go suite passed; local PostgreSQL remains skipped.

Added separate reaction-enabled CI jobs with loopback-only disposable PostgreSQL
on AMD64 and ARM64. The public postgres:17-alpine index digest was independently
hash-checked from Docker Registry and includes both platforms. The workflow pins
that digest and provides only a synthetic fixture database. These jobs never
connect to HA or use real account data. First PostgreSQL results are pending;
no PostgreSQL success or live behavior is inferred from SQLite. An initial
patch hunk-count error was corrected before the successful local suite.

Native [run 47372175681](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47372175681)
is confirmed in progress for exact source
`e1313ec87bda1ac8d3d1e33407727ffcb943fa76`. This is the first run including
the two disposable PostgreSQL reaction jobs in addition to normal native image
validation. It does not publish, deploy or authorize live access.

### A/B message fidelity through TLS and the MCP SDK

Added `TestCloudMessageFidelityOverTLSBothAccounts`; both account fixtures pass
locally. It validates exact Hebrew/emoji/combining-mark text, edited document
caption preservation after stale history replay, reply IDs, edited timestamps,
no private media-reference disclosure, separately scoped quote retrieval and
rejection of expanded/deleted quotes. The test uses a real TLS MCP endpoint and
SDK with synthetic archive rows; it is not live event ingestion or Dot evidence.

Added a message-fidelity guide linked from Dot's operating instructions. It
separates Unicode preservation from client rendering, reply IDs from quoted
content, and observed reaction reads from reaction writes. It records the narrow
prior Dot emoji acceptance and leaves complex live fidelity tests outstanding.
Native PostgreSQL/expiration run 47372175681 is being checked separately.
No WhatsApp data, deployment, permissions or notifications changed.

Native run 47372175681 has now completed successfully: both normal architecture
jobs and both PostgreSQL reaction jobs passed for
`e1313ec87bda1ac8d3d1e33407727ffcb943fa76`. Retrieved logs explicitly show all
ten PostgreSQL reaction subtests passing on AMD64 and ARM64, including conflict
convergence and concurrent deletion/expiration; these were not skipped. This
source predates the new TLS message-fidelity test, which has local evidence only.
No publication, installation or live acceptance follows from these CI results.

### Candidate metadata accounting retirement

Added a separate retirement marker for completed jobs at least 30 days beyond
expiry, preserving all transfer/retry/receipt/audit rows. Unknown outcomes remain
counted. Default admission capacity is 10,000 and total retained capacity is
100,000; both fail closed and do not grant send access. Local Python suite:
220 tests passed. Restart/compaction retain retry identities. This change is
source-only, not deployed or included in the published candidate. Actual metadata
deletion, native validation and production retention sizing remain open.
No HA notifications, live calls, permissions or installations were performed.

Retirement follow-up: 221 local Python tests pass, including complete companion
record preservation across accounting retirement/restart/compaction, terminal
state eligibility, in-flight exclusion and transactional rollback on denied
admission. Native candidate validation will include these changes. No deployment
or approval scope changed.

### Native retention validation in progress

Run [47374174942](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47374174942)
tests source `79d1bced3c7eef4daa79079a7912a71625c0f444` with reactions enabled
on ARM64/AMD64, including separate PostgreSQL jobs. Started successfully; no
result is claimed yet. The run performs no image publication or deployment.
Corrected current production/media summary text that still described the
completed 35-byte download pilot as pending; physical HA cleanup and newer
candidate acceptance remain pending. Historical checkpoint sections retain their
revision-specific scope.

### Scope parser consistency correction

Found and reproduced a Go struct-decoding mismatch: exact cloud constraints
could check `recipient` while a second `Recipient` key overrode it downstream.
The candidate rejects alternate case spellings of constrained fields and
validates duplicate keys/depth before alias normalization. Local regression tests
cover both ordering variants, uppercase, duplicate exact keys, nested duplicates
and an unambiguous control. All five patched Go package suites pass with reaction
support enabled. No live calls or grants changed. Published 0.1.31 does not include
this correction; native validation of source `79d1bce` predates it.

### Native retention acceptance passed; parser validation started

Run 47374174942 completed successfully for source
`79d1bced3c7eef4daa79079a7912a71625c0f444`: both architecture jobs and both
PostgreSQL reaction jobs passed. Logs confirm 221 Python tests per architecture,
patched Go MCP suites and candidate builds. This covers retirement and TLS
Unicode/edited-caption/reply tests, not the later parser correction.

Run [47374825551](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47374825551)
now validates `1ac8962` with the argument-parser correction and reactions enabled.
It is pending; no publication, live scope or deployment occurred. The retention
engineering checklist is complete for the documented bounded non-deleting
policy. Actual HA storage sizing/cleanup and approved rollout remain external.

### Updated candidate preparation

Prepared [accounts 0.1.32 / gateway 0.0.10](cloud-candidate-0.1.32.md) with exact
runtime source `1ac89620d92a0a199fab9fc21ee2d6dd4f80b839`, changes since the older
candidate and concrete downgrade boundaries. Anonymous registry checks found all
new version/architecture tags absent while the previous versions were accessible.
Publication still waits for exact-source native success. HA metadata is unchanged.

Additional local real-handler poll regressions pass for Person A and Person B:
alternate recipient/question/options/multiple spellings are denied with no fake
backend send. These are test-only additions after the intended runtime source.

### Parser native acceptance and updated publication

Native run 47374825551 completed successfully for exact source
`1ac89620d92a0a199fab9fc21ee2d6dd4f80b839`: both architecture jobs and both
PostgreSQL jobs passed; logs confirm 221 Python tests per architecture and the
patched Go MCP suites. Candidate publication run
[47375461452](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47375461452)
was started for accounts 0.1.32 / gateway 0.0.10 with reactions included. This is
not an HA rollout. Wait for publication completion, then independently verify
all platform manifests/configurations/layers before adding the bundle catalog.
Root HA version fields, permissions, tunnel identities and existing deployments
remain unchanged. No notifications were sent.

### Single offline setup report

Added `scripts/cloud_setup_report.py`: one private input combines configuration
and artifact snapshots, producing a readable three-component checklist or JSON.
Both existing checks must pass independently; mixed bundles and missing accounts
remain failures. No network or mutations, and no snapshot secret values are
included in output. Three subprocess tests cover combined results, credential
redaction, mixed upgrades, malformed/oversized input and exit behavior. This is
a setup entry point, not the unfinished installer UI or live upgrade executor.
It is operator tooling and does not change the candidate runtime source.

### Updated candidate publication and independent integrity verification PASS

Publication run 47375461452 completed successfully for source
`1ac89620d92a0a199fab9fc21ee2d6dd4f80b839`, accounts 0.1.32 and gateway 0.0.10.
Anonymous registry verification passed all six platform images, streaming every
unique payload layer through SHA-256 without persisting image payloads. Index
response digests matched independently computed hashes; manifests, configurations,
source/version/reaction labels and both platform identities matched expectations.
Immutable digests are recorded in the new bundle document and reviewed inventory.
HA version fields remain 0.1.30 / 0.0.8. No installation or live grants changed.

The unified setup command passes its three subprocess tests; the complete local
Python suite now passes 224 tests. This operator-only addition is outside the
published runtime snapshot. The combined report does not attest actual HA images
or grant permission for rollout.

### Supported installation research and offline rollout planner

Official HA documentation confirms install/update select the store's latest
version even when a version suffix is supplied, background operations return
job IDs, and an app cannot update itself. Other-app administration would require
broader Supervisor privileges; the existing gateway must not acquire them just
to conceal installation steps. Recorded sources and the proposed unified flow
in `docs/cloud-installation-design.md`.

Added `scripts/cloud_rollout_plan.py`, a non-mutating planner tied to the reviewed
bundle catalog. It rejects mismatched store offers, unavailable updates,
unreviewed installed versions and downgrade attempts, suppressing the entire
step list on a failure. Fresh installs, upgrades and partial-resume verification
are covered by four subprocess/unit tests. It never accepts credentials or
claims execution/installed-image/live-scope authorization. An actual executor,
installer UI and approved HA failure/retry acceptance remain unfinished.

Validation: all 228 local Python tests passed after the rollout planner addition.
The published runtime source is unchanged; this is operator-side planning only.

### Bounded direct-delivery probe implementation

Added `scripts/direct_delivery_probe.py` with an operator CLI using the existing
bounded HTTPS adapters and persistent send ledger. Exact A/B identity, bot-prefixed
unique marker, quote, read window and receipt/direction must match. It performs
at most 12 reads and never auto-replies or resends an uncertain intent. Reports
cannot claim owner invocation, Slack wake, Dot cloud execution or reply evidence.
Six synthetic tests pass for both directions, stable-key retries, unknown outcome
across ledger restart, expiration, duplicate/truncated/wrong-receipt observations,
and invalid CLI redaction. Real paired TLS fixture and approved live acceptance
remain pending; no connections, messages or permissions were changed.

Complete local validation after this operator-tool addition: 234 Python tests pass.
Published images and HA version metadata remain unchanged.

### Direct probe paired TLS/MCP acceptance

Added `TestDirectDeliveryProbeCLIOverPairedTLS` to the pinned-source integration
runner. Six local cases pass: A/B directions each cover successful delivery,
provider confirmation loss and receiver authentication failure. The actual CLI
runs twice in separate processes per case, retaining the job/receipt and exactly
one provider dispatch. Real Go MCP/TLS/preflight/query handlers are used; WhatsApp
delivery is simulated into a separate fixture archive. No live routes or private
files are involved. Published candidate images are unchanged. Native architecture
validation of the new operator command is next; live acceptance remains separate.

Native direct-probe validation is running in
[47378579817](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47378579817),
source `4d49980`, reactions enabled. No success is claimed before the run completes;
this workflow tests candidate builds but does not publish or deploy images.

### Native direct-probe PASS and offline setup page

Run 47378579817 completed successfully on source
`4d49980df613ced0777a7a21134a19d84d84b285`: all four architecture/PostgreSQL jobs
passed, including 234 Python tests per architecture and the paired TLS CLI
fixture in the pinned Go suite. Direct-test tooling is prepared; approved live
execution, owner invocation, Slack/Dot provenance and physical Mac-off evidence
remain external acceptance gates.

Added `cloud_setup_report.py --html`, a single offline page for Person A, Person B
and gateway snapshot checks. It has no scripts, forms, credentials or remote
assets and never claims installed/live readiness. Four setup-report subprocess
tests pass. Visual checks passed at desktop width 1440 and an emulated actual
390-pixel viewport with document scrollWidth=390. The initial CLI-only narrow
screenshot was cropped by the browser's minimum window width; actual device
metrics confirmed correct responsive wrapping and no horizontal overflow.
This is an offline setup view, not the still-unimplemented HA installer/executor.

Full local Python validation after the HTML report addition: 235 tests pass.
All isolated visual-QA browser processes exited and their temporary profiles
were removed. No HA notifications, configuration changes or live calls occurred.

### Large-file timing review

Identified a production timing gap: the current 256 KiB sequential chunks need
7,630 calls for 2 GB, while v2 job duration is capped at one hour. Added the
offline `media_transfer_budget.py` calculator and independent Base64-padding,
expiry-boundary and invalid-input tests. The design/acceptance requirements are
in `media-transfer-budget.md`; no runtime limit or policy changed. Measured Dot
throughput and full-size end-to-end delivery remain unverified. No HA notifications
will be sent under the owner's current instruction.

Validation: all 239 local Python tests passed after this addition. Installed
versions, published candidate images and HA version metadata are unchanged.

### Opt-in longer v2 staging jobs

Implemented a 24-hour maximum for explicitly configured v2 `job_seconds` in
Python and Go, with immutable per-job deadlines capped by policy expiry. Exact
v1 grants remain limited to one hour; the wire grant still has exactly ten fields
and existing fingerprints remain unchanged. Ledger/payload lifetime extension
is internal, never a caller-provided MCP field. Archive configuration can verify
an extended original grant while its separate read window remains one hour.
Both provider implementations retain a one-hour per-send bound.

Added A/B tests for successful staging beyond the old hour, unchanged retries,
expiry cleanup, lost payloads on restart, v1 rejection, policy clamping and
Python/Go configuration parity. Full local Go suites passed after updating an
old test expectation that classified every v2 job over one hour as invalid.
The longer policy still needs native architecture validation and a reviewed
new build; no images were republished or installed and no policies changed.
Actual large-file cloud throughput and physical cleanup remain external gates.

Final local Python validation: 245 tests pass, including absolute provider
deadline tests and unchanged default ledger/payload one-hour limits. HA version
fields remain accounts 0.1.30 and gateway 0.0.8. No notifications were sent.

Native ARM64/AMD64 and PostgreSQL validation is queued in
[run 47382569621](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47382569621)
for exact source `df97487f6b3beddd8416926a8246e0a794a107b8`, reactions enabled.
This workflow builds/tests without publication or deployment. Success remains
unverified until the run finishes.

### Durable rollout coordination core

Added `scripts/cloud_rollout_journal.py` as an internal, unconnected library for
the unified installation flow. It binds reviewed source/platform artifacts and
distinct account/gateway slugs, commits intent before dispatch, retains known
operation IDs across restart and prevents resubmission after unknown outcomes.
The next component cannot advance until exact artifact/configuration and health
observations verify the preceding one. Already-targeted components are verified
without reinstalling. Supplied observations are not live attestation or approval.

Seven fixture tests pass for sequencing, lost/known receipt recovery, mismatches,
failed operations, immutable plan bindings, exclusive ownership and fresh installs.
The Supervisor adapter, maintenance/approval enforcement, installer UI and real
HA failure/retry acceptance remain unfinished. No live operations occurred.

All 252 local Python tests passed after the journal addition. Native run
47382569621 completed successfully on exact source `df97487`: both architectures
passed 245 Python tests, the Go/TLS suite and image builds; both PostgreSQL jobs
also passed. This validates the extended media runtime candidate, not the newer
operator-only journal or live WhatsApp delivery. No HA configuration was changed.

Publication of accounts 0.1.33 / gateway 0.0.11 is queued in
[47383492521](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47383492521),
using exact validated runtime source `df97487f6b3beddd8416926a8246e0a794a107b8`.
The [candidate record](cloud-candidate-0.1.33.md) separates this pending build
from the earlier verified bundle. Registry verification and catalog admission
remain pending; root HA version metadata is unchanged.

### Extended-staging candidate publication and verification PASS

Publication run 47383492521 completed successfully. Anonymous checks verified
all six account/gateway platform images and all three index response digests
for source `df97487f6b3beddd8416926a8246e0a794a107b8`. Accounts 0.1.33 and gateway
0.0.11 are now in the reviewed artifact catalog; exact hashes and rollback
boundaries are recorded in `cloud-candidate-0.1.33.md`. Nothing was installed.
HA version metadata remains accounts 0.1.30 / gateway 0.0.8.

The verifier now checks the index response against its registry digest header,
rejects conflicting declared sizes for reused layers, and optionally writes a
public-digests-only JSON report after all requested components pass. Four
regression tests cover successful output, index mismatch, reused-layer size
conflict, corrupted bytes, wrong provenance and incomplete architectures.

An additional rollout-journal subprocess test exits abruptly after committing
a claim. Reopening releases the dead process lock, retains the unknown operation
and rejects another submission. This is process-crash evidence, not a physical
Pi power-loss or live Supervisor test. No HA calls or notifications occurred.

Full local validation after the new catalog entry and verifier tests: 257 Python
tests passed. Operator-only changes do not alter the published runtime source.

### Bounded rollout coordinator

Added `scripts/cloud_rollout_executor.py`, an internal adapter-based coordinator
that requires an enabled exact-plan maintenance grant, bound recovery reference
and at-most-one-hour window. The grant object is not proof of owner consent and
is not exposed as an MCP tool or CLI. There is no live HA adapter.

Each call performs at most one submit, poll or verification step. Fresh
preconditions/observations are checked before the journal claim; approval and
preflight freshness are rechecked before dispatch. Unknown submission outcomes
cannot be resubmitted, known job IDs survive poll failures/restart, and artifact
or configuration mismatches block the next component. Adapter errors are
redacted. A completed installation never claims Dot/cloud acceptance.

Ten stateful fixture tests pass, including an app mutation whose receipt is
lost, expiry during inspection, stale quiescence observations and failed jobs.
Actual owner-consent UI, Supervisor transport, recovery-point verification and
maintenance barriers remain unfinished. No live calls, grants or HA notifications
were made; published images and HA version metadata are unchanged.

Validation: the full 266-test Python suite passed, followed by all ten focused
coordinator tests after adding the expiry-during-durable-claim case. That case
proves no submission occurs even when approval expires during the database
commit; a renewed grant alone cannot clear the recorded uncertain claim.

Native validation of the operator coordinator/journal and accumulated verifier
tests is queued in [47385131138](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47385131138)
on source `53ccefa`, reactions enabled. This test workflow does not publish or
deploy images. Published runtime candidate source remains `df97487`.

### Supervisor protocol and response evidence

Reviewed official store, job, app-info and backup APIs plus their current source.
Found that background install/update can return without a job ID if already
finished; job responses also contain a child tree and nullable `done`. Added
bounded response parsing and a request-injected adapter that submits only a
claimed operation and polls its persisted UUID. Missing receipts stay unknown;
unfinished children stay running; any completed child error prevents success.

Six parser tests and three adapter/coordinator fixtures pass. The simulated HA
may mutate an app then omit the receipt; the coordinator never repeats the
submission. The researched contract and remaining evidence gaps are recorded in
`supervisor-rollout-contract.md`. No authenticated live transport is connected,
and no permission, backup, app, tunnel or WhatsApp operation was performed.

Full local validation after these additions: 276 Python tests pass. Native run
47385131138 completed successfully on source `53ccefa`: 267 Python tests on each
architecture, the Go/TLS/build suites and both PostgreSQL jobs passed. The newer
protocol parsing tests were validated locally, not by that earlier native run.
Published runtime images and root HA version metadata remain unchanged.

### Configuration preservation fingerprints

Implemented `cloud_configuration_digest.py`, a bounded canonical snapshot helper
using domain-separated HMAC-SHA256 and an explicitly supplied operator-owned key.
It binds component, slug, repository, complete options, system settings and
protected state. Empty/redacted maps, duplicates, invalid Unicode, non-finite
numbers and oversized/deep input fail. Object ordering is normalized; array
order and JSON types remain significant. No raw settings or key are returned,
logged or written to disk by the helper.

Six tests pass, including a real journal claim denied after an added recipient,
plus checks that the journal contains neither fixture credentials nor the key.
This proves comparison of supplied snapshots, not authenticated collection or
completeness of live HA settings. Protected key provisioning and live collection
remain unfinished. No live data, permissions, app versions or notifications changed.

Full local validation after this operator-side addition: 282 Python tests pass.


### Original message mutation coverage — December 4

Added 32 synthetic A/B SDK subcases covering `react`, `edit_message`,
`delete_message` and `mark_read`: original catalog preservation, exact argument
scope, backend recipient and read-only gates, ownership/deleted/missing targets,
Unicode preservation, reaction removal, expiry and lost confirmations without
retry. All five local Go package suites pass with cloud scope and reactions
included. The test initially assumed the edit result used `message_id`; pinned
upstream returns `id`, and the assertion and Dot guide now reflect that contract.
No runtime implementation, deployment, live grants or WhatsApp data changed.
Native run `47387869069` passed all four jobs for source
`23d651d23ad7abd64f4d3529daf87dffd8d51730`: ARM64/AMD64 tests and builds,
plus PostgreSQL on both architectures. This includes the 32 mutation subcases
and the preceding HMAC/protocol changes; it predates the new HTTP transport.
General independent cloud acceptance stays open.


### Supervisor transport preparation — December 4

Added an unwired `SupervisorTransport` for the rollout adapter: explicit app
credential input, fixed HA-internal destination, exact route/body allowlist,
bounded responses and whole-request deadline, no proxies, redirects or retries,
and redacted failures. Six real loopback HTTP fixtures pass; no request reached
Home Assistant. The full local Python suite passes all 288 tests.
Live wiring still requires trusted artifact/configuration
collection, verified recovery and quiescence, owner consent and maintenance
acceptance. Current gateway/account permissions and deployments are unchanged.


### Explicit installer outcome reconciliation — December 4

The coordinator can now reconcile an unknown update outcome through a separate
operator action under active matching maintenance approval. Fresh verified
recovery/quiescence and exact target-image/configuration/health observations are
required. It atomically records bounded audit evidence and moves only to
`verify`; it never invents a Supervisor receipt or makes an update resendable.
The normal advance path still stops on unknown outcomes. Restart, drift,
expiry, precondition failures and subsequent verification are covered in four
new local fixture tests. The full Python suite passes all 292 tests.
The live evidence collector/maintenance barrier remains
required before this can be used on HA. No live operations were performed.

Native validation run `47388893432` passed all four jobs for source
`2ff6a3cc9e60038db83fff513732f36ad68db2c9`: ARM64/AMD64 tests/builds and both
PostgreSQL jobs. This covers the internal HTTP transport and explicit
reconciliation, but predates the later partial-rollout drift and key-storage
changes. No publication or deployment was requested.


### Partial rollout drift checks — December 4

Before submitting/verifying/reconciling the next component, the coordinator now
freshly checks earlier verified components against their expected target image,
configuration fingerprint and health. Five regression fixtures cover image,
configuration and health drift, expiry of the multi-component freshness window,
and unknown-outcome reconciliation while an earlier account has changed.
The complete local Python suite passes all 297 tests.
No automatic repairs, deployment, permissions or live HA calls were added.
The live maintenance barrier is still required; sequential checks do not provide
an atomic lock against external administrators.


### Persistent preservation key preparation — December 4

Added explicit operator-only initialization/loading for the dedicated HMAC key.
The helper requires owned private storage, rejects symlinks/hardlinks, preserves
existing keys, and separates loading from first initialization. Atomic publication,
fsync and a nonblocking lock avoid overwrites and partial reads. Six fixtures cover
restart/digest continuity, corrupt or missing keys, permissions/links, contention,
and failures before/after publication. No credentials were generated for live HA;
installer provisioning, protected recovery and authenticated snapshot collection
remain to integrate. There is no CLI, automatic rotation or startup wiring.

The complete local Python suite now passes all 303 tests, including key storage
and partial-rollout drift checks. These latest changes still need native validation.


### Consolidated external acceptance handoff — December 4

Added `cloud-remaining-acceptance.md` as one navigation point for concrete owner
review, preservation/recovery prerequisites, exact Dot metadata/execution packets,
full tool/fidelity/invocation coverage, direct probes, throughput and physical
cleanup. It distinguishes historical evidence, published runtime and newer
operator code. No expired prompts are executable and no new approval is requested.
Actual future packet values depend on fresh private configuration and approval;
this document does not mark those external gates or unfinished engineering done.

Native run `47389721298` passed all four jobs for source `2b7122d`: ARM64/AMD64
tests and builds plus PostgreSQL on both architectures. This includes partial
rollout drift and preservation-key additions, with 303 Python tests per architecture.
It predates the newer registry config-digest report change.


### Reviewed image configuration identities — December 4

Extended registry-verification reports with the configuration digest for each
platform. The four verifier fixture tests pass, including exact digest output
and no report on corrupt content. Fresh full anonymous verification passed all
six 0.1.33 / 0.0.11 platform images, and the reviewed catalog now records their
config digests after confirming all pre-existing manifest/index/source values
match. No image payloads or credentials were saved; no installed state was read.
Live immutable-image collection and older-bundle config records remain pending.


### Installed image inspection parser — December 4

Implemented a bounded offline parser for container/image inspection objects. It
binds supplied container ID/name and image ID to the reviewed component/platform
configuration digest, checks source/version labels, and returns only reviewed
artifact fields plus separate Docker state. Six fixtures pass, covering both
platforms/all components, wrong bindings/digest types, forged labels, missing
catalog entries, malformed input and health reporting. Private environment,
mounts and health logs are excluded. The caller still needs authenticated fresh
collection, independent HA app binding and MCP readiness; the parser explicitly
leaves these unverified. No Docker/HA access or privileges were introduced.

The full local Python suite passes all 309 tests. Native validation of the newer
image-report/parser additions remains pending; prior native results predate them.


### Baseline and earlier image identities — December 4

Fresh full anonymous registry verification passed for all 18 platform images in
the 0.1.30/0.0.8 baseline and 0.1.31/0.0.9 and 0.1.32/0.0.10 candidates. Existing
index/manifest/source records matched before adding configuration digests. All
four reviewed bundles now have complete configuration identity records, with
matching digest tables in their evidence documents. Seven inspection-parser
fixtures cover all 24 component/platform combinations and explicitly reject a
catalog with missing config evidence. No image payloads/credentials were saved,
no live containers were inspected and no downgrade/deployment was authorized.

All 310 local Python tests pass with the completed catalog, including document
digest cross-checks and every reviewed inspection combination.

Native run `47391326115` is queued for `904fa8527451a5d8e93725f8080c93269949ccbf`,
covering registry configuration reports, the inspection parser and the enriched
baseline/candidate catalog. No native result is claimed yet.


### Scoped archive paging and search — December 4

Added synthetic real-TLS A/B archive cases with duplicate IDs across chats,
foreign-only cursors, same-second messages, deleted content and Unicode edits.
Scope cases cover required arguments, higher limits, alternate field spelling,
alias remapping and expiry. The first run exposed a test assumption: full-text
search ranks matches before timestamp, so its results are compared as an exact
set while list pagination retains strict order checks. No upstream behavior was
changed. Dot documentation now states that search has no time-window fields and
list has no lower time bound; neither substitutes for a bounded recent read.
All five local Go package suites passed with cloud scope and reactions enabled.
Native validation of these new archive tests remains pending; general independent
acceptance stays open.


### Conditional group operation coverage — December 4

Added 44 synthetic A/B subcases for the five original group-admin operations.
Coverage includes absent/visible catalog behavior, read-only and capability gates,
backend recipient/member allowlists despite cloud grants, exact argument/action
constraints, the separate invite-link option, expiry and partial group-info
updates. Dot guidance now explains partial member/info outcomes, private invite
links, creation/leave consequences and no automatic retries after uncertainty.
All five local Go package suites passed with cloud scope and reactions enabled.
No live groups or feature flags changed.

Native run `47391326115` passed all four jobs for source `904fa85`: ARM64/AMD64
full tests/builds and both PostgreSQL jobs, including the 310-test Python suite,
image inspection parser and baseline/candidate catalog. This predates the newer
archive/group test additions; their native validation remains pending.

Native run `47392303367` is queued for `91691a9b325591ccfbf2402f148d06cdf0c1230e`,
covering the newer archive and conditional group operation tests. No native
result is claimed yet; this run publishes or deploys nothing.


### Status audience and call-action scope — December 4

Added 16 synthetic A/B subcases for text status posting and exact call rejection.
Tests cover separate status permission despite a recipient allowlist, archived
caller checks, read-only exposure, required/exact arguments, case variants,
ungranted listing tools, missing calls, grant expiry and lost confirmations after
one fake dispatch. Dot guidance now distinguishes broadcast audience from allowed
recipients and documents the lack of caller/upper-window filters in `list_calls`.
Text-only tests do not prove media-status or real audience behavior. All five
local Go package suites passed with cloud scope and reactions enabled. Native
validation of these newest cases is pending; no real status/call was changed.


### Location/contact and chat-action coverage — December 4

Added 42 synthetic A/B subcases for five original/project tools: location and
contact sends, chat state, disappearing timers and typing. Tests retain exact
argument/recipient/write gates, verify one fake dispatch after a lost confirmation,
and check result identities, Unicode/coordinates, archive-induced unpinning and
configured-recipient typing. No real settings/messages were changed. Dot guidance
now explains implicit unpinning, timer meanings, result field differences and
typing permission for both states. All five local Go package suites passed with
cloud scope and reactions enabled; these synthetic checks do not establish
general provider/cloud acceptance.


Native run `47392303367` passed all four jobs for `91691a9`: ARM64/AMD64 tests
and builds plus PostgreSQL on both architectures. This includes archive paging/
search and group-operation coverage, but predates status/call and chat-action
cases. The contact fixture now compares captured name/phone provider arguments
rather than quoted fake-log text, whose escaping changes the representation of
a Unicode joiner; no runtime Unicode behavior was changed.

Native run `47393244147` is queued for `68263bdd9d5191b52775cadceea2c6f79a220197`,
including status/call and chat-action tests. No result is claimed yet; no image
publication or live deployment is part of this run.


### Identity and profile source coverage — December 4

Added 16 synthetic A/B TLS cases for contact info, group info, number lookup and
profile pictures, preserving original schemas/results. Checks include exact
account-local aliases, recipient-policy differences, image bytes/preview flag,
blocked directory fallback, missing/case-variant arguments and expiry. Alias
remapping tests restore the approved mapping before expiry checks so those denials
cannot pass merely because the alias still points elsewhere. The archive test
uses the same stronger expiry setup. Invocation-derived recipient authorization
is explicitly off for the static-allowlist fixture; these tests do not change
live invocation behavior. Dot guidance documents phone-versus-AUTO fields and
which metadata tools also apply recipient policy. All five local Go package
suites passed after those final fixture changes. Native validation of these
new metadata cases remains pending; no real identities were looked up.


### Attachment, receipt and history reads — December 4

Added A/B synthetic TLS flows for original `get_media`, `message_receipts` and
`fetch_older_messages`. Fixtures verify exact embedded document bytes, no private
media reference leakage, source/message identity, own-message receipt times,
distinct history statuses, exact count/wait bounds, alias changes and expiry.
The send-recipient allowlist intentionally differs from the approved read source,
exercising independent cloud read authorization. Dot guidance now explains binary
MCP resource content, observed receipt limitations, history side effects and
checkpoint rules. All five local Go package suites passed; no actual files or
history were read, and synthetic results do not prove production transfer limits.
Native validation of the newer identity and attachment/history cases is pending.

Native run `47393244147` passed all four jobs for `68263bd`: ARM64/AMD64 tests and
builds, plus PostgreSQL on both architectures. This includes status/call and
chat-action coverage, but predates the newer identity and attachment/history tests.

Native run `47394884543` is queued for
`9a119a3e22f2dd7bd8f5ee14445f2f4ce3de70b8`, including the identity and
attachment/receipt/history cases. Its result is pending. No publication,
deployment or live permission changes are included. HA notifications remain
disabled at the owner’s request.


### Directory and activity listing scope — December 4

Added eight A/B synthetic TLS flows for chats, contact searches, call history and
status updates. The fixtures explicitly preserve original listing behavior:
write-recipient lists do not filter these reads, a query can match multiple
identities, and call history has no caller filter. Tests check exact query
forwarding, status author/time exclusion, call order/metadata, missing or altered
arguments and expiry. Dot guidance now documents all four input/result shapes
and prohibits substituting broad listings for narrowly approved reads.
All five local Go package suites passed. Native validation of these newest
listing cases is pending. No live grants or runtime changes were made.

Native run `47395387144` is queued for
`5459b20d2765da083bb2560efd680beaa78c31a1`, including the new directory/activity
flows. Earlier run `47394884543` has passed both PostgreSQL jobs; its ARM64/AMD64
test/build jobs were still running at this check. Neither unfinished run is
claimed as a native pass. No live service or permission changes were made.


### Fresh verification and final rollout audit — December 4

Review found that verification and final completion could rely on weaker evidence
than submission: no fresh maintenance preflight for verification, and completed
rows alone for the final report. The coordinator now requires recovery/quiescence
checks for verification (including already-target installs) and re-observes all
three components before reporting installation observations complete. Exact
artifacts, preserved configuration and health must match under active approval
and a bounded fresh chain. No automatic update or recovery is introduced.
Six regression fixtures cover these paths; all 25 focused coordinator tests pass.
All 316 tests in the complete local Python suite also passed.
The live adapter/barrier/recovery verifier remain unimplemented, and no deployment
or live grant was changed. HA notifications remain off.

Native run `47394884543` passed all four jobs for `9a119a3`: ARM64/AMD64
Python and Go/TLS/build checks plus PostgreSQL on both architectures. This covers
the identity and attachment/receipt/history flows, but predates directory/activity
coverage and the new rollout verification fix. Run `47395387144` has passed both
PostgreSQL jobs; its architecture test/build jobs remain in progress.

Native run `47395822077` is queued for
`1eb8bbcb1b6427fc798b3e3fca9d0fc0ba594710`, including the new rollout
verification/final-audit regressions. Result pending; no image publication or
live deployment is included.


### Original inline-media cloud route — December 4

Added eight A/B synthetic TLS cases for original `send_media`, independent of the
job upload/download API. They check exact bytes, Unicode caption/file metadata,
recipient and alias binding, read-only mode, malformed base64 and fixed source
fields. A fake provider can dispatch once and lose its confirmation; the test
verifies no implicit retry, without claiming that a caller retry is idempotent.
Dot guidance now explains the original message result, cloud request-size caveat,
server-path semantics and uncertain-send reconciliation. All five local Go package
suites passed. No external URLs, real files, live sends or grants were used.

Native run `47395387144` passed all four jobs for `5459b20`: ARM64/AMD64
tests/builds and both PostgreSQL jobs, including the directory/activity flows.
It predates the rollout-completion fix and inline-media cases. Run `47395822077`
has passed both PostgreSQL jobs; its architecture test/build jobs remain running.

Native run `47396246193` is queued for
`e3704ef89529b160904fe0cc3f2155f85bfd39c8`, including the original inline-media
cases and prior rollout changes. Result pending; no publication or deployment.


### Bound read-only Supervisor inventory — December 4

Official API review confirmed app-info can fall back to store defaults for an
uninstalled app. Added a collector that first checks the exact store installed
flag, binds slug/repository and cross-checks installed/latest versions before
reporting public state. Missing/denied/error responses never imply absence.
A separate inventory transport allows only six exact GET routes for three bound
apps, sharing existing timeout/body/authentication protections while rejecting
all mutations. Private options and hostnames are omitted from output. Collection
is bounded to 30 seconds and supplies no false image/preservation/health/approval
attestation. Six collector fixtures and two loopback transport cases passed in
the 23-test Supervisor subset. All 324 local Python tests passed. This code is
not live-wired and no HA privileges, connections or notifications were changed.

Native run `47395822077` passed all four jobs for `1eb8bbc`, including the
fresh rollout verification/final-audit changes. It predates inventory collection
and original inline-media coverage. Run `47396246193` has passed PostgreSQL on
both architectures; its architecture test/build jobs are still running.

Native run `47396794368` is queued for
`7e70d42c7959bc8363a590701e0857712213f715`, including the new inventory collector
and restricted transport. Result pending; no image publication or deployment.


### Combined read-only installation preparation — December 4

Connected exact three-role inventory collection to the reviewed rollout planner.
Known target validation precedes network requests; observed versions feed the
existing all-or-nothing plan without manual snapshot copying. Missing accounts
produce proposed installs only on explicit store evidence, while already-targeted
components remain verification-only. Offer mismatch suppresses every step.
Freshness is checked again before the combined result returns. Five integration
fixtures pass, including stale inventory and private-error redaction. All 329
local Python tests passed. No execution authorization, live wiring, permission
change or deployment is included.

Native run `47396246193` passed all four jobs for `e3704ef`, including original
inline-media coverage and earlier rollout checks. It predates the inventory
collector and combined preparation helper. Run `47396794368` passed PostgreSQL
on both architectures; its architecture test/build jobs remain running.

Native run `47397259608` is queued for
`9746e5b0a69d3aef13ce56a1b15fff4e4aeb87d8`, covering combined inventory/plan
preparation. Result pending; no publication or live deployment.


### Current documentation entry points reconciled — December 4

The gateway Documentation tab now leads with current direct-route setup and the
six per-account options, metadata checks, original-versus-job media and remaining
installer gates. Prior pilot schemas/examples remain linked through an immutable
historical source reference. Both account tabs agree. README and the main summary
distinguish last verified deployment, candidate images, unwired operator code and
missing end-to-end evidence. The relay checklist reflects completed bounded tests.
Verified 93 repository links/anchors and fixed a stale coordinator link.
Native run `47396794368` passed all four jobs for inventory collection. Combined
plan run `47397259608` passed both PostgreSQL jobs and ARM64 tests/build; AMD64
remains running at this check. No deployment or permission changes occurred.

The documentation edit briefly replaced this plan with the work queue in commit
`8d05f27`; it was immediately restored from the preceding commit with the intended
summary and link correction reapplied. Historical plan evidence is preserved.


### Native preparation milestone and installer boundary audit — December 4

Run `47397259608` passed all four jobs for
`9746e5b0a69d3aef13ce56a1b15fff4e4aeb87d8`: ARM64/AMD64 Python and Go/TLS/build
checks plus PostgreSQL on both architectures. The combined inventory/planning
library is natively validated; later commits update documentation only.

Repository inspection confirms root versions remain account 0.1.30 / gateway
0.0.8 and the gateway has no Supervisor/Docker administration permissions.
`SupervisorRolloutAdapter` still requires injected observation and preflight
providers. Inventory reports do not supply immutable images, protected-state
preservation, recovery verification or maintenance ownership. No live installer
can be claimed from the passing fixtures. The remaining maintenance contract now
explicitly includes legacy/original MCP calls, asynchronous workers and invocation
routing, so an empty media queue cannot be mistaken for a safe restart boundary.
All live acceptance gates and the full goal remain open; notifications stay off.


### Durable maintenance admission/drain core — December 4

Added an unconnected single-controller maintenance state machine with private
SQLite persistence and exclusive ownership. Initial setup is held/closed;
accepted work commits before dispatch, admission closure is serialized with
racing tickets, and active/unknown work blocks held/release transitions. Restart
converts active tickets to unknown and closes previously open admission. Cycles
and completed tickets are retained so old release/work IDs cannot be reused.
No lease timeout reopens the gate. Reconciliation/release evidence digests record
trusted caller review, not proof of external approval or recovery.
Eight targeted fixtures pass, including an abrupt child-process exit. All 337
local Python tests passed. MCP/worker participation, authenticated controller
IPC, Supervisor observations and invocation buffering are still unfinished; this
library neither controls live services nor establishes a real maintenance barrier.

Native run `47399026450` is queued for
`ab73a2ec932d6d75d3d5d3d4893200e4af241d24`, including the durable maintenance
gate fixtures. Result pending; no image publication, runtime wiring or deployment.


### Private maintenance participant IPC — December 4

Added a private Unix-socket candidate restricted to admit/finish operations.
Credentials select fixed participant identities and allowed work kinds; ticket
namespacing prevents cross-worker completion, and separate A/B credentials cannot
cross sockets. No account/path override, admin operation or reconciliation is
exposed. Duplicate admission remains denied after a lost response. Body/header
limits and a whole-connection deadline bound request handling; socket creation
preserves existing listeners and private permissions. Eight real-socket fixtures
cover these boundaries, including slow headers and two account controllers.
All 345 local Python tests passed. This is not runtime-wired, does not
provision credentials and does not yet control original calls or async workers.
No live endpoints, permissions or notifications were changed.

Native gate-core run `47399026450` has passed ARM64 tests/build and both
PostgreSQL jobs; AMD64 tests/build remain running. It predates the participant
IPC implementation and does not establish its native validation.

Native run `47399596365` is queued for
`3c89ac9798f21ca5f73d7b588b27a92590be9247`, including maintenance participant
IPC and account/worker isolation fixtures. Result pending; no publication or deployment.


### Maintenance participant client — December 4

Added an explicit private Unix-socket worker client with no automatic credential
loading, TCP fallback, retries or execution wrapper. Admission requires an exact
successful confirmation; outcome recording remains explicit for full async job
lifetimes. Private socket/path checks, whole-request deadlines and bounded strict
response parsing prevent fallback or acceptance of malformed/ambiguous results.
Nine real-socket tests pass, including committed admissions and completions with
lost replies. These failures never trigger an automatic redispatch or new work ID.
All 354 local Python tests passed. No live workers, original MCP tools, controller
startup or credentials are wired by this change; the full migration remains open.

Native run `47399026450` passed all four jobs for `ab73a2e`, covering the gate
core including abrupt controller exit. Participant-IPC run `47399596365` has
passed both PostgreSQL jobs; architecture test/build jobs remain running. Neither
run includes this newer worker-client implementation.

Native run `47400020997` is queued for
`615e892ada89d52edf6314b30b8de6b9b0a2ddd8`, including the worker-side maintenance
client and lost-confirmation fixtures. Result pending; no publication or deployment.


### Optional provider-worker maintenance participation — December 4

MediaWorkers now optionally requires an exact per-account participant map. It
admits the stable job before preflight/send, retains the ticket through the full
controller dispatch/cleanup and records only known terminal results as known.
Uncertain/nonterminal results, missing admission confirmation or failed finish
recording halt the worker without automatic resend/replacement IDs. Eight
integrated fixtures pass with actual ledger/payload/controller and socket I/O,
including both accounts and drain while a fake provider is running.
All 362 local Python tests passed. This optional hook is not supplied by the
installed service, and the published 0.1.33 runtime predates it. It covers provider
dispatch only; other media stages, original calls, reconciliation/invocations and
Supervisor coverage remain unfinished. No live quiescence or deployment is claimed.

Native run `47399596365` passed all four jobs for `3c89ac9`, validating the
participant IPC on both architectures. It predates the worker client and this
provider-worker hook; those need their own native evidence.

Native run `47400589138` is queued for
`5170da2ed0fcb0ceb6616f4b011a6d1afae416f0`, including optional provider-worker
maintenance participation. Result pending; no publication, configuration or live deployment.


### Optional archive-reconciliation maintenance participation — December 4

ArchiveReconciliationAttempts now optionally acquires a stable account/job/read-
approval ticket only for an eligible unknown send. The ticket spans the archive
verifier and durable reconciliation. Guarded uncertainty or missing confirmation
stops further reads and retains unresolved work; the default unguarded bounded
retry policy remains unchanged. Six socket/gate fixtures and three existing
lifecycle tests pass, without any real archive read. All 368 local Python tests
passed. Startup credentials and live controller/caller wiring remain absent;
this does not establish complete maintenance coverage or grant new access.

Native run `47400020997` passed all four jobs for `615e892`, including the worker
client's lost-confirmation cases. Provider-worker run `47400589138` has passed
both PostgreSQL jobs; architecture test/build jobs remain running. Neither run
includes this newer archive-worker hook.

Native run `47401005014` is queued for
`319fa49e611bdd96cfe0f3f8822374e6ae240499`, including optional archive-worker
maintenance accounting. Result pending; no publication or live deployment.


### Go maintenance participant client — December 4

Download jobs run inside Go, so added an internal Go participant interface/client
for the same private admit/finish protocol. Fixed Unix-socket routing, private
ownership/modes, bounded context deadlines, no redirects/keep-alive retries and
strict response shape/duplicate-key checks keep missing confirmation from
becoming permission to dispatch. Real socket tests cover A/B labels, malformed
responses, lost replies, private paths and deadlines. All five local Go package
suites passed before final debug-redaction/header checks; all five targeted
Go maintenance-client tests also passed after those final changes. Actual download/original-call wiring and a real
Go-to-Python controller round trip remain pending. No HA configuration or live
service changed, and the library is not a public MCP action.

Native runs `47400589138` (provider-worker hook) and `47401005014`
(archive-worker hook) have now completed successfully, including both architecture
test/build jobs and both PostgreSQL jobs. This does not verify live wiring.

User instruction reconfirmed: send no Home Assistant notifications of any kind
until the user explicitly revokes the mute. Continue independent work.

### Actual Go/Python maintenance interoperability — December 4

The Go participant now has a subprocess integration test against the actual
Python MaintenanceGate SQLite controller and MaintenanceSocket HTTP handler.
Both synthetic account sockets independently admit the same local work ID;
foreign credentials, another participant finishing that ID, and an unauthorized
work kind are rejected. Closing admission blocks new work while existing tickets
can finish. A known completion permits hold; an unknown completion cannot be
cleared by a subsequent known finish and continues to block hold. Identical
finish retries are accepted. The fixture uses only temporary private directories,
public synthetic credentials and an inherited test-control pipe, not live HA.

All six Go maintenance tests pass locally, including this real cross-language
case. This establishes protocol interoperability, not download lifecycle wiring,
production deployment or a complete maintenance barrier. Native architecture
validation is pending for this source. No notifications or live changes occurred.

Native validation run `47402412449` is queued for exact source
`ca26939a58fa794e995cdedbfcefc12d521152d1`, covering the Go/Python interoperability
fixture alongside both architecture suites and PostgreSQL. Result pending;
no candidate publication or deployment was requested.

### Optional download lifecycle maintenance hook — December 4

Added the internal Go DownloadJobs hook described in the installation design.
Admission precedes fetching; its stable ticket covers both asynchronous fetching
and the ready file lifetime. Cancellation and timed-out shutdown cannot finish a
ticket while the backend is still running. Lost admission prevents dispatch and
replacement, and lost finish acknowledgement is attempted only once. Cleanup and
fetch uncertainty remain review-required rather than allowing a maintenance hold.

Targeted existing download-job tests and the first four new maintenance tests
passed. Added terminal-path cases for expiry, shutdown and cleanup error, and
completed the full five-package Go suite including them: all packages passed.
The hook is optional and not enabled by existing startup; no live deployment,
permissions, notifications or HA version changes occurred.

Earlier native run `47402412449` has passed both PostgreSQL jobs; both architecture
jobs remain running. That run covers interoperability, not this newer hook.

Native run `47402901576` is queued for exact source
`4d1f38dd2779ed9b7b038883de79b6c229f14d1a`, including download lifecycle accounting.
Result pending; no images published or installed by this validation workflow.

### Optional original MCP call maintenance accounting — December 4

Implemented internal middleware for the full handler lifetime, with unique
admission tickets, no dispatch after missing admission confirmation, conservative
unknown outcomes, and an independent bounded finish context. A lost accounting
reply never changes a successful write receipt or automatically repeats the call.
Cancellation cannot clear a ticket while its handler still runs. Existing
CloudScope remains outside the accounting layer in composition tests.

The first five focused tests passed. Added a real Go MCP SDK in-memory A/B test
for discovery, scope rejection before admission, exact Unicode success receipts,
and maintenance denial without an additional synthetic effect. Full five-package
Go validation passed all five packages. These tests use synthetic handlers only and do not
prove live WhatsApp activity. Startup wiring and detached worker accounting remain
unfinished. No deployment, permission changes or notifications were performed.

Native interoperability run `47402412449` completed successfully. Download hook
run `47402901576` is still running at this check; it does not include this newer
ordinary-call middleware.

Native run `47403364518` is running for source
`5e67fceba2d8ea7bfb2f024f678159e3d6854961`, covering optional ordinary-call
maintenance accounting. Result pending; no images or live installation changed.

### Optional upload staging maintenance — December 4

Added MaintainedUploads to cover receiving/verified payload lifetime before the
existing provider-worker ticket. Stable admission precedes allocation. Concurrent
operations delay finish until all return; terminal cleanup and unknown outcomes
are distinguished. Lost admission prevents allocation/retry, lost finish remains
review-required, and a cleanup error cannot be hidden by a later empty release.
Terminal commit/execute retries preserve status without another provider call.

All ten focused Python tests pass against the actual maintenance SQLite/Unix
protocol and synthetic provider/payload data. All 378 Python tests passed;
the focused tests also passed after the final terminal-retry adjustment.
Production startup/factory wiring, idle-expiry sweep scheduling and recovery are
still pending; no daemon enables this wrapper yet. Existing live configuration,
permissions and versions remain unchanged. No HA notifications were sent.

Native download-hook run `47402901576` and ordinary-call run `47403364518` have
both completed successfully. Neither includes this newer Python upload wrapper.

Native run `47404058648` is queued for
`8dee741795d0344a3750fcd20b525dfd89f75db8`, including upload staging maintenance.
Result pending; this workflow does not publish or install images.

### Upload tracking integrated into coordinator construction — December 4

Wired optional trusted upload/provider participants into MediaService for both
protocols. V2 factories preserve per-job wrappers across retries and settle before
removing terminal controllers. The existing worker loop handles idle expiry;
shutdown closes admission, drains workers, then cancels staging and releases it.
Timeout during send keeps both tickets active and the payload intact. No new HA
option, credential source, daemon activation or live change was added.

The first four service tests passed. Added in-flight shutdown and multiple-v2-job
cases: all six service tests and all 384 Python tests passed. Production participant
provisioning, daemon and Go startup wiring, invocation buffering and recovery
remain unfinished. HA notifications remain muted.

Earlier native run `47404058648` passed both PostgreSQL jobs; architecture jobs
are still running. That source does not include this coordinator integration.

Native run `47404652973` is running for
`dc62fee2c76b08e36b3e4ca37493d4f3b802155a`, covering both coordinator protocols'
optional maintenance integration. Result pending; no publication or deployment.

### Interrupted-upload fixture synchronization — December 4

Native upload-wrapper run `47404058648` completed with an ARM64 failure in the
candidate Nginx interrupted-upload fixture: `Interrupted body did not reach
streaming backend`. The test closed the client immediately after writing partial
bytes, which did not establish that Nginx had forwarded the request before the
connection disappeared. This failure is not evidence of a live payload leak.

The fixture now sends a synthetic-only interruption header. Its backend reads
and acknowledges the first 65,536 bytes via a local event before the test closes
the TLS client. It still requires partial streaming before disconnect, backend
EOF afterwards, and empty proxy temp directories. Buffered request handling would
fail the new pre-disconnect wait. This changes only test synchronization, not
production Nginx configuration or transfer limits. Python syntax validation
passed; actual container verification requires the next native run because local
Docker/Nginx executables are unavailable. No deployment or notifications occurred.

Protected maintenance configuration loading remains the next implementation task;
it was deferred to investigate this observed native failure first.

Native run `47404938026` is queued for exact source
`f8c06837024580bdeef7699f4c72d0b0aec6a35f`, including the fixture synchronization
and coordinator integration. Run `47404652973` remains running on its original
source. No jobs were restarted based on a timeout or observation failure.

### Protected media maintenance configuration and daemon dependency — December 4

Added the bounded descriptor-based participant loader and optional internal
media-daemon dependency. Exact account/role binding, unique printable tokens,
private file/directory ownership, no-follow/nonblocking reads, single-link files,
strict JSON and fixed Unix socket paths are enforced before provider startup.
No secrets are emitted and no public MCP arguments can choose these paths.

Six loader tests include real A/B controller round trips and unsafe file shapes;
three daemon tests verify optional role injection and failure before service
startup. Seven provisioning tests now include isolated imports from both generated
account contexts. All focused tests and all 393 Python tests passed.
No HA activation flag, provisioning, controller process, deployment or notification
was introduced. Go configuration and remaining startup integrations are pending.

Native coordinator run `47404652973` passed all jobs. The synchronized proxy
fixture run `47404938026` passed both PostgreSQL jobs and is still running its
architecture test/build jobs; no success is inferred for those unfinished jobs.

Native run `47405548754` is queued for
`3172a1598b0f80656a570b5a755b428d506bba81`, including protected participant loading
and daemon dependency packaging. Result pending; no image publication/deployment.

### Protected Go participants and managed endpoint integration — December 4

Implemented the Go participant loader and optional CloudStartup dependency.
Exact role/account schema and private bounded file reads match the Python
configuration contract. Managed cloud construction checks scope before ordinary
call accounting and attaches a separate download participant. Requested missing
configuration cannot mount a cloud route; omission preserves existing behavior.
No new main-process flag, HA option or live permission was added.

All five local Go package suites passed, including strict loader cases and A/B
managed TLS calls. The final added download-specific factory/denial test is
also passed with the managed-startup fixtures. These use synthetic provider/controller
responses only. Startup activation, legacy coverage, controller lifecycle and
invocation integration remain unfinished; notifications remain off.

Native synchronized-proxy run `47404938026` passed all jobs, including both
architecture candidate builds and interrupted-upload checks. Protected Python
startup run `47405548754` remains running at this check.

Native run `47406273557` is running for exact source
`ba50423b59a4409b5b69e0d84594b8b47ffad52a`, including protected Go loading and
managed cloud dependencies. Result pending; no publication or deployment.

### Optional legacy MCP maintenance constructor — December 4

Added NewMaintainedLegacyServer, preserving the original constructor when no
maintenance directory is supplied. Requested invalid account/participant files
fail before server construction. Existing tools/options/provider checks remain
unchanged; tracking is a middleware dependency rather than a separate tool API.

Ten A/B TLS subcases passed for allowed, recipient-denied, read-only, maintenance
closed and lost-finish behavior. Catalog digests match the original server;
missing configuration and default behavior also pass. The complete five-package
Go suite passed all packages. No main-entrypoint switch, live Mac changes or permissions
were made. Direct HTTP media and background paths still need coverage before a
complete maintenance barrier can be claimed. No notifications were sent.

Protected Python startup native run `47405548754` passed all jobs. Go startup run
`47406273557` remains running; it does not include this newer legacy constructor.

Native run `47406876470` is queued for
`a6d4c33a7fa7320c1b010b5d06f93d3212595c5c`, covering the optional legacy
constructor. Go startup run `47406273557` has passed ARM64 and both PostgreSQL
jobs; AMD64 remains running. No publication, installation or permission changes.

### Optional direct HTTP media maintenance wrapper — December 4

Added protected construction and full handler-lifetime accounting for the direct
HTTP media path, which bypasses MCP middleware. Exact streaming bytes/status are
preserved, with ResponseController deadline/flush support and explicit denial of
connection hijacking. Observable write errors, short bodies, cancellation and
panics remain unknown; missing admission never invokes the handler.

Initial focused A/B TLS, error and cancellation cases passed. Added write/flush
failure and configured authentication-order fixtures; the complete five-package
Go suite passed all packages. No actual HTTP route or main-process option changed. This
is not proof of physical Pi cleanup or a complete stop barrier. No live calls,
permissions, deployments or HA notifications occurred.

Native protected Go startup run `47406273557` passed all jobs. Legacy constructor
run `47406876470` remains running at this check.

Native run `47407398741` is queued for
`d6925286a1adffff443f76e3aa992fec995cc442`, covering optional direct HTTP stream
accounting. Result pending; no publication or installation requested.

### Durable invocation queue foundation — December 4

Inspection found that existing Slack invocation pending sets are in-memory; the
watch registry is durable but does not preserve those pending signals. Added an
unwired private account-bound invocation journal. Chat generations preserve
arrivals during delivery, acknowledged batches retire only their snapshot, and
restart/uncertain delivery prevent automatic replay. Known non-dispatch may retry.
The queue never registers a chat, changes authorization or sends a Slack message.

All ten focused tests passed, including a child process exiting with a claimed
batch, private-file rejection and both accounts. All 403 Python tests passed.
No runtime/publisher integration or live event was performed. Unknown recovery,
maintenance deferral and publisher activation remain unfinished. Existing behavior
still applies until a reviewed integration is built and installed. Notifications
remain muted.

Native legacy-constructor run `47406876470` passed all jobs. Direct HTTP run
`47407398741` remains running at this check and does not include this queue.

Native run `47408152337` is queued for
`10fd984680619f4d5f9d237f1ae14132407dcff8`, including the durable invocation queue
fixtures. Result pending; no publication, runtime activation or deployment.

### Durable invocation dispatch ordering — December 4

Implemented the injected InvocationDispatcher with admission before claim,
registration before publication, and acknowledged-delivery persistence before
maintenance finish. Queue and maintenance share a durable opaque batch ID.
Closed admission keeps pending work without consuming batch receipts or changing
the registry. New arrivals during delivery survive; uncertain Slack outcomes do
not replay; lost finish replies cannot repeat acknowledged signals. No networking
or permission changes occur unless a trusted caller supplies those dependencies.

All eight dispatcher tests passed using real queue/maintenance/registry components
and a synthetic publisher. A/B publisher scripts are byte-identical. The full
411-test Python suite passed, then all 19 invocation tests passed after the final
batch-ID reuse/length-bound changes. Publisher-loop integration, provisioning,
unknown recovery and independent Dot invocation acceptance remain open. No live
Slack sends, WhatsApp calls, runtime activation or HA notifications occurred.

Native direct-HTTP run `47407398741` passed all jobs. Invocation-journal run
`47408152337` was still running at the earlier check; result must be reverified.

Native run `47408741770` is queued for
`80142ebdbcfa6972234e374bea360336b132c32b`, including invocation dispatch ordering.
Result pending. Journal run `47408152337` remains running on its own source.
No publication or live activation occurred.

### Optional durable publisher loops for both accounts — December 4

Connected optional injected invocation dispatchers to both byte-identical account
publisher loops. Validated datagrams enter the journal, persisted work is polled
without needing a new signal, and requested initialization/queue failure cannot
fall back to legacy in-memory delivery. Test/activity signals obtain maintenance
admission; ordinary activity failure no longer stalls maintained invocation
reception for 15 seconds. Legacy mode remains the default and unchanged.

Three publisher-loop fixtures passed, including real datagrams/maintenance IPC
and no live publishing. Candidate packaging and isolated imports now include the
invocation modules. All 415 Python tests passed; final focused invocation checks
passed all 23 cases after strengthening activity-first deferral and probe validation.
No live factory/configuration, Slack send, permission expansion or HA notification
occurred. Provisioning, drain/recovery and upstream UDP-loss handling remain open.

Native journal run `47408152337` passed all jobs. Dispatcher run `47408741770`
was still running at the prior check; its final result must be verified.

Native run `47409397184` is queued for
`4290147c030fba21cad7850bd6a2acb267272de2`, covering both durable publisher loops
and candidate packaging. Result pending; no publication or live configuration.

### Invocation uncertainty inventory and reviewed resolution — December 4

Added bounded identifier-free review inventory and account/batch/generation-bound
snapshot checks. Trusted reviewed resolution records evidence and decision
atomically, preserves later arrivals, permits only a new batch for confirmed
non-dispatch, and rejects stale/conflicting review or ordinary finish overrides.
The additive audit table preserves older journal state. No public tool, CLI,
automatic reviewer, live operation or maintenance-ticket clearing was added.
Evidence digests are audit references, not proof or authorization by themselves.

All 424 Python tests passed, followed by all nine focused review tests after the
same-batch-ID cross-account case was added. Native dispatcher run `47408741770`
passed all jobs. Publisher-loop run `47409397184` remains running at this check.
Coordinated review with the maintenance ledger, operator UI and live evidence
remain pending. HA notifications remain muted.

Native run `47409994221` is queued for
`d1f4cbc9c449c7652add6ee60f48e86e7e4b4934`, including invocation uncertainty review.
Result pending; no publication, deployment or live reconciliation requested.

### Configured invocation publisher ownership/drain — December 4

Added InvocationPublisherOwner, combining protected participant loading, existing
queue ownership, exact account-label binding and counted publisher callbacks.
Shutdown requests stop and blocks new operations; an active publish retains its
journal lock after timeout. Repeated close finishes a later drain without replay
or resetting unknown outcomes. Main thread joining and explicit initialization
remain separate startup responsibilities and are not silently inferred here.

All five lifecycle fixtures passed, including unknown-delivery close/reopen;
all 430 Python tests passed. Candidate preparation/import checks now
include the owner. No HA startup flag, live queue initialization, messages,
permission changes or notifications occurred. Entrypoint/controller lifecycle
and coordinated recovery remain unfinished.

Native durable-publisher run `47409397184` passed all jobs. Review run
`47409994221` remains running at this check.

Native run `47410531604` is queued for
`5dae2069596298810e148cf08529c2bdbe8d28da`, including invocation ownership/drain
and candidate packaging. Result pending; no publication or live activation.


### Local maintenance controller ownership — December 4

Native runs `47409994221` (invocation review) and `47410531604` (invocation
lifecycle) are now verified successful. No images were published or installed.

Added a local controller owner for existing account-bound ledgers and separately
credentialed component sockets. Validates endpoint roles/paths/credential uniqueness,
uses component-qualified ticket namespaces, preserves foreign files on bind failure,
and closes admission before waiting for workers. Timed-out shutdown retains finish
IPC and ledger ownership; repeated close continues the same cycle. Unknown outcomes
require trusted reconciliation. Held gates stay held across orderly restart.

Eight focused fixtures passed, using actual private Unix sockets for both accounts,
namespace isolation, close/finish concurrency, timeout/lock preservation, unknown
review, invalid configuration/deadlines and partial-startup cleanup. This remains
local code, with no HA activation, notification, credentials, live grants or sends.
Whole-runtime coverage, provisioning and supervisor/process integration remain open.

Full Python regression suite: **438 passed**. `git diff --check` passed.

Native run `47411727831` is queued for
`80fa559fe253c83742114a69c513060b0982fad0`, including controller lifecycle tests.
Result pending; this workflow does not publish or deploy images.


### Explicit maintenance provisioning — December 4

Added internal fresh-only initialization and exact-state controller opening.
All eight participant roles use separate credentials in private component files;
the gate starts held, invocation state is initialized only when configured, and
a completion manifest is written last. Existing/partial roots cannot be silently
reinitialized. A protected token reader is shared with the existing client loader;
ordinary loading still neither creates state nor releases admission.

Six new A/B fixtures passed, including all-role real Unix admission/finish after
synthetic trusted review, restart-held state, unchanged credentials on rejected
reinitialization, interrupted setup, wrong account/roles and private-file checks.
Modules are packaged in both candidate contexts. No HA initialization, runtime
credential changes, notifications or live access occurred. Entry point activation,
process supervision, operator consent and complete coverage remain pending.

Full Python suite: **444 passed**, including isolated candidate import checks for
both accounts. `git diff --check` passed. Controller native run `47411727831`
is still running; both PostgreSQL jobs have passed.

Native run `47412264930` is queued for
`f4d9ff15da769577b6c43934540364f76af0ccf0`, including explicit provisioning and
A/B candidate packaging. Result pending; no publication or deployment requested.


### Candidate backend/media process entrypoint wiring — December 4

Controller native run `47411727831` is verified successful. Provisioning run
`47412264930` was still running at the start of this work.

Connected maintained legacy MCP and direct HTTP constructors and the cloud
maintenance dependency in the actual Go main candidate patch. Explicit environment
activation uses fixed private directories; no activation preserves prior behavior.
Added media daemon `--maintenance` and supervisor boolean propagation, including
generated A/B parent code. Missing requested media configuration fails before
provider/service construction. No credentials are passed through process arguments
or the media child environment.

The first local patch attempt included unrelated formatting hunks from an older
base checkout and failed application. Those hunks were removed; the checksum-pinned
patched source then passed all five Go package suites, including command package
compilation and existing A/B maintenance enforcement fixtures. This is not evidence
of a live WhatsApp startup or whole-runtime coverage. Controller readiness,
publisher startup ownership and safe parent shutdown remain to be integrated.
No HA version, install, permission, tunnel, notification or live message changed.

Full Python suite: **447 passed**, including A/B candidate generation/imports
and new media CLI/supervisor cases. Non-patch `git diff --check` passed; unified
patch context contains required leading space/tab markers and was verified by
actual patch application plus all five Go suites.

Native run `47412772766` is queued for
`274b4fefa52f9dc911af4af6938bf6b76f38f7f4`, including backend/media entrypoint
wiring. Result pending; no candidate publication or live activation requested.


### Maintenance controller process lifecycle — December 4

Provisioning native run `47412264930` passed. Backend/media entrypoint native run
`47412772766` was still running at this check.

Added packaged `maintenance_daemon.py`: exact existing account/profile loading,
transport-only readiness, SIGTERM/SIGINT drain, bounded wait and explicit nonzero
exit for unresolved work. It cannot initialize, release, reconcile or replace stale
sockets. Five real subprocess fixtures passed with actual private Unix clients,
including both accounts' held readiness and orderly restart, finish calls during
shutdown, and timeout followed by durable unknown state and denied restart.
Missing/wrong-account state emits no readiness and creates no replacement state.

This does not launch a controller on HA or complete parent supervision. Parent
startup readiness checks, unexpected-exit handling, coordinated worker drain and
trusted recovery remain independent work. No live messages, permissions, runtime
credentials, app restarts or notifications occurred.

Full Python suite: **452 passed**, including A/B isolated candidate imports.
`git diff --check` passed.

Native run `47413286386` is queued for
`2e61d9c1e2664433455c661c5046e56bab478dea`, including controller process
lifecycle and candidate packaging. Result pending; no publication or deployment.


### Parent-side maintenance controller supervision — December 4

Added packaged MaintenanceChild with explicit process identity/profile, minimal
non-secret environment, bounded exact readiness, failed-start reaping, runtime
exit checks and idempotent shutdown outcome. Forced termination is never reported
as clean; no auto-restart, state initialization or admission release is performed.

Six new fixtures passed using real local child processes (launcher adapter checks
the production su-exec command but runs tests under the local test UID). A/B
readiness leaves gates held; missing state, partial/wrong/no readiness, unexpected
exit and forced exit all preserve fail-closed behavior. A persisted unfinished
ticket becomes unknown on reopen after forced shutdown.

The helper is packaged but not yet instantiated by the generated HA parent.
Parent check/shutdown ordering, publisher privilege/ownership and complete runtime
coverage remain pending. No live HA process, grant, credential or notification
changed. Native runs `47412772766` and `47413286386` were still running when checked.

Full Python suite: **458 passed**, including both candidate import checks.
`git diff --check` passed.

Native run `47413700897` is queued for
`fa0aa0b9113aa6a565e0c9ed63f8d266aeb87268`, including parent-side controller
supervision and candidate packaging. Result pending; no publication or deployment.


### Alias registry durability and publisher ownership findings — December 4

Backend/media entrypoint native run `47412772766` passed. Controller process run
`47413286386` and supervisor run `47413700897` were still running at this check.

Publisher startup review found a concrete ownership constraint: the current
registry file is under root-owned `/data`; unprivileged atomic replacement needs
a reviewed location migration, not broader `/data` permissions. That integration
remains pending, including exact alias preservation and rollback handling.

Fixed an existing durability gap in both byte-identical source publishers:
registry file fsync is followed by rename and directory fsync before alias return.
Existing-registry loading syncs the directory before allowing fast-path reuse,
covering a visible rename following an interrupted sync. Failed directory sync
prevents alias return/publication; already-registered calls retain the no-write
fast path. Focused A/B tests verify ordering, failure/reload behavior, temporary
file cleanup and actual durable dispatcher suppression of Slack publication.

No HA deployment, registry migration, directory permission change, credential,
live Slack/WhatsApp send or notification occurred. Native/Pi storage acceptance
and complete startup/shutdown integration remain open.

Full Python suite: **461 passed**. A/B publisher sources remain byte-identical;
`git diff --check` passed.

Native run `47414367164` is queued for
`4e133b633da7baf8216c20c2d8cea8c5acd9605b`, including alias registry directory
durability and no-publish failure tests. Result pending; no publication or deployment.


### Reviewed registry snapshot migration primitive — December 4

Controller process native run `47413286386` passed. Supervisor run `47413700897`
and registry durability run `47414367164` were still running at this check.

Added explicit local migration/load helpers for moving alias storage into a
private runtime-owned directory without broadening `/data`. Migration requires
an exact reviewed source digest, preserves source bytes/aliases and source files,
rejects duplicate/invalid mappings and unsafe file types/modes, refuses existing
destinations, and records account-bound completion last. A source recheck detects
observed changes but is explicitly not proof of stopped writers. Rollback must
reconcile mappings added after cutover rather than silently reusing stale source.

Six fixtures passed for both account registry implementations, including preserved
aliases and appended mappings, wrong digest/account, missing source with explicit
empty-map digest, changed source, symlinks/hardlinks/public files and incomplete
state after sync failure. Candidate packaging includes the helper. No live data,
path switch, permission, credential, app version or notification changed.
Actual cutover/recovery coordination and Pi filesystem/UID acceptance remain open.

Full Python suite: **467 passed**, including both isolated candidate imports.
`git diff --check` passed.

Native run `47414965169` is queued for
`1173cc967cdf34672eb1eeb16ceded9cf4ace651`, including reviewed registry
snapshot migration and candidate packaging. Result pending; no publication or deployment.


### Durable publisher process entrypoint — December 4

Supervisor native run `47413700897` and registry durability run `47414367164`
passed. Registry migration run `47414965169` was still running at this check.

Added invocation_daemon with bounded duplicate-safe private stdin configuration,
validated inherited datagram socket, exact-account migrated registry/queue loading,
transport-only readiness and signal-driven close. It retains the existing generic
Slack payload/credential restrictions and needs no MCP token. Diagnostics never
include supplied credentials. Missing/invalid/account-mismatched state cannot
fall back to the legacy publisher or initialize new state.

Actual A/B child-process fixtures with a fake Slack sink verify alias publication,
private queue receipt while held, uncertain publication persistence, malformed or
oversized input, bounded no-EOF input and nonprivate/wrong-account denial. The
initial test sink mistakenly read its output path after rewriting argv; that test
fixture was fixed and its synthetic output removed before rerunning successfully.
No test contacts Slack. Parent process/pipe/descriptor integration, backend path
cutover and complete shutdown coordination remain pending. No HA change, live
message, permission or notification occurred.

Full Python suite: **474 passed**, including A/B candidate imports and seven
publisher-process fixtures. `git diff --check` passed.

Native run `47415825040` is queued for
`d1cc8977a6e313219cc848beec7e4d1ea1e24888`, including durable publisher
process fixtures and candidate packaging. Result pending; no publication or deployment.


### Parent-side publisher supervision — December 4

Registry migration native run `47414965169` passed. Publisher process run
`47415825040` was still running at this check.

Added InvocationChild with explicit account/UID/GID, bounded nonblocking stdin
configuration, minimal environment, exact readiness and inherited event socket.
Successful startup closes the parent's socket and pipes; failure reaps the child
and preserves the caller socket for cleanup. No credentials enter argv/env and
no restart/fallback or configuration initialization occurs. Extracted shared
PrivateChild readiness/check/stop behavior while retaining separate controller
and publisher startup contracts.

Five new subprocess-backed A/B fixtures passed using fake Slack sinks; tests cover
actual pipe input, socket ownership transfer, wrong readiness, a child that never
reads, unexpected exit and rejected input before spawn. All six existing controller
supervisor fixtures passed after the shared-code change. Deployed su-exec identity
switching, actual HA parent calls, registry cutover and drain sequencing remain
unverified/unwired. No HA deployment, live Slack/WhatsApp send, permission change
or notification occurred.

Full Python suite: **479 passed**, including both isolated candidate imports.
`git diff --check` passed after removing an extra final blank line.

Native run `47416488098` is queued for
`5b3ce62689cf1aa64725a2e0b375c94b146603fa`, including private publisher
supervision and shared process handling. Result pending; no publication or deployment.


### Assembled managed parent integration — December 4

Publisher process native run `47415825040` passed. Publisher supervisor run
`47416488098` was still running at this check.

Both generated candidate main programs now load the pre-migrated registry for the
runtime UID and pass that same path to the backend; select their fixed account;
start controller, publisher, media and backend in order; monitor controller/publisher
while waiting; and handle early stop signals without launching remaining children.
The original default-off registry/thread path remains. Root validation may name
only the trusted runtime UID; ordinary non-root loaders cannot delegate identity.
No automatic migration/provisioning/release is performed.

Added ordered cleanup with asynchronous controller drain request, publisher stop,
media/backend stop, controller exit and owner release last. Cleanup attempts all
children despite failure and does not explicitly release ownership after unclean
results. Controller launch uses a 60-second drain budget; timeout/forced exits still
require durable review and do not establish a held live barrier.

Nine new orchestration/generated-parent tests pass for A/B enabled/default paths,
startup cancellation/failure, dependency monitoring and cleanup ordering. Full
Python suite: **488 passed**, including real child fixtures and candidate imports.
`git diff --check` passed. Tests of generated main use synthetic process/network
substitutes; they do not claim actual HA privilege switching or live operation.
Approved cutover, full background/pairing coverage, recovery and Pi acceptance
remain unfinished. No HA install, runtime grant, credential, live send or notification
changed, and root published versions remain unchanged.

Native run `47417926995` is queued for
`572735cf2a84437edc6a0860e119109703f7b2ef`, including assembled A/B managed
startup/shutdown and generated-parent tests. Result pending; no publication or deployment.


### Native container UID/ownership fixture — December 4

Publisher supervision native run `47416488098` passed. Assembled parent run
`47417926995` was still running at this check.

Added an actual candidate-container fixture for root-parent → runtime UID/GID
65532 process launch, using the packaged su-exec/controller/publisher code, private
state/socket/migrated registry and held synthetic admission. It checks process
identities, private socket ownership transfer, durable pending receipt, ordered
shutdown/reload and runtime-UID registry replacement without write access to /data.
It never starts WhatsApp or opens admission; Docker networking is disabled.

The workflow now runs this fixture in fresh A/B images on both architectures.
Local py_compile and git diff --check passed. Docker is unavailable locally, so
execution remains unverified until the new native run passes. The prior 488 Python
passes still cover the unchanged runtime source, not this new container fixture.
Production installer/cutover, Pi filesystem/recovery and independent live acceptance
remain open. No HA deployment, runtime grant, credential or notification changed.

Assembled parent native run `47417926995` is now verified successful.
Native run `47418596058` is running for
`a0bba324bca55031e83bb1e56576d06131ab65f2`, including the new real-UID
container fixture. Result pending; no publication or deployment.


### Bounded unresolved maintenance inventory — December 4

Real-UID container run `47418596058` remains active; both PostgreSQL jobs passed,
while the architecture test/build jobs are still running. No container acceptance
result is inferred from those PostgreSQL passes.

Added a bounded trusted-local unknown-work inventory to the existing gate, exposing
only account/cycle/count and opaque work-ID/kind metadata with account-bound local
observation fingerprints. No SQL state changes, authority, remote endpoint or
automatic reconciliation are added. It explicitly does not infer remote effects
or job associations. Cursor documentation requires a fresh review because concurrent
new unknown work may sort before a prior cursor; hold/release still independently
checks all unresolved work.

Four new tests passed for >100-record pagination, unchanged state, account-bound
fingerprints across restart, invalid arguments and concurrent ledger changes.
Cross-journal correlation and evidence-backed operator recovery remain unfinished.
No HA state, permissions, live send, credential or notification changed.

Full Python suite: **492 passed**, including candidate imports and existing
process/lifecycle fixtures. `git diff --check` passed.

Native run `47419259533` is running for
`8a4f137fa41b41a2dd1fe3ca833ce6d7784f6423`, including bounded maintenance
inventory and the existing real-UID container fixture. Result pending; no publication or deployment.


### Native fixture cross-filesystem setup correction — December 4

Run `47418596058` is **failed**, not accepted: both native architecture jobs reached
the new candidate fixture and failed at bootstrap rename with EXDEV (`/tmp` to the
separate `/data` tmpfs), before controller/publisher runtime checks. PostgreSQL jobs
passed. This is fixture setup evidence, not a production runtime failure or a pass
for real-UID acceptance. Run `47419259533` was still active when checked and contains
the same old fixture; it is not a retry of corrected source.

Changed only fixture staging to create its private bootstrap directory on /data's
filesystem, retaining root-owned 0755 /data and runtime-owned 0700 state. The atomic
rename no longer crosses mounts. Local py_compile and git diff --check passed;
Docker is unavailable locally, so the corrected fixture still needs native execution.
No production source, HA deployment, permission, live send or notification changed.

Corrected-fixture native run `47419576903` is running for
`c6c04795ee0cdbcacc7ce7b04f9e0bee4fe736e3`. Result pending. Older-source
run `47419259533` remains active; it does not contain this correction.
No publication or deployment was requested.


### Explicit closed-gate socket recovery — December 4

Older-source run `47419259533` also failed at the confirmed EXDEV fixture setup
on both architectures. Corrected run `47419576903` has passed the ARM64 test/build
job and both PostgreSQL jobs; AMD64 test/build was still running at this check.
Do not treat the whole run as passed yet.

Added explicit stale controller-socket recovery behind a local constructor keyword
and daemon --recover-stale flag. Default startup and generated HA parents still do
not recover automatically. Recovery requires an owned closed ledger, private
single-link socket, ECONNREFUSED liveness probe and unchanged inode; it rejects
live listeners, uncertain probes, open gates, files/symlinks and changed paths.
The gate lock covers recovery checks/removal. No credentials, queued work or
unknown outcomes are cleared, and admission is never released.

Six focused socket fixtures and an A/B actual daemon recovery fixture cover
rebind, denials, preserved endpoints and unresolved work after uncertain process
exit. Restored IPC is not evidence of stopped old workers or resolved remote
effects. Trusted review, release and actual Pi recovery remain unfinished. No
live socket, HA grant, runtime credential, message or notification was changed.


Corrected native run **47419576903 passed all four jobs**. Its logs independently
contain real runtime-UID/held-queue/migrated-registry/shutdown PASS for Person A and
Person B on both ARM64 and AMD64. This proves the new fixture executed, not merely
that images built. Earlier EXDEV runs remain failed. No Pi/live/production setup
acceptance is inferred from disposable container tests.

The new explicit-recovery source passed **499 local Python tests** and git diff
--check; it still requires its own native validation before candidate acceptance.

Native run `47420624134` is queued for
`a1f671ae15b7c037ead5cf465ef1353c618aede7`, including explicit closed-gate
socket recovery and the corrected real-UID fixture. Result pending; no publication or deployment.


### Durable authenticated ticket origin — December 4

Explicit recovery native run `47420624134` passed all four jobs, including the
corrected real-UID fixture. New origin metadata below is later source and requires
its own validation.

Participant RPC admission now stores its server-selected component/local work ID
atomically with the namespaced ticket. The gate verifies the hash binding; extra
client actor fields remain rejected. The local unknown inventory exposes recorded
origin, never infers historical values, and includes it in observation fingerprints.
Older unattributed fingerprints retain their prior format. No credential or message
content is stored, and attribution cannot establish a remote write outcome.

An additive nullable-column migration runs only after account validation. Four new
fixtures passed for old-schema/account mismatch, unknown classification, unchanged
historical identities, restart persistence, corrupted-origin rejection and real
RPC actor attribution/spoof denial. Older internal maintenance writers with
positional four-column INSERTs are not schema-compatible; reviewed rollback must
preserve full state rather than erase metadata. No HA schema, permission, live
send, credential or notification changed.

Full Python suite: **503 passed**. All five local Go package suites passed,
including real Go/Python maintenance IPC. `git diff --check` passed.

Native run `47421597300` is queued for
`d1adeed2816d6f17ded23a88222924c7734e698e`, including authenticated ticket
origin persistence/migration and existing container acceptance. Result pending; no publication or deployment.


### Invocation recovery across both journals (offline candidate)

Native origin-metadata run `47421597300` completed successfully: all four
ARM64/AMD64 account/container and PostgreSQL jobs passed on `d1adeed`.

The trusted local `scripts/cloud_invocation_recovery.py` now correlates an unknown
queue batch with its authenticated `publisher_invocation` maintenance origin.
Account, batch, both observation snapshots, explicit outcome and evidence digest
are bound into one retained review digest. Queue resolution commits first; only
then may the matching maintenance uncertainty clear. An interruption between
commits is recoverable using identical inputs, without another Slack dispatch.
Admission stays closed, including when the reviewed outcome makes a batch pending.

Six new tests cover both accounts/outcomes, retry, restart between commits, stale
queue observations/new arrivals, conflicting reviews and scope/origin rejection.
This helper is internal/offline and has no remote route or automatic caller. It
requires a stopped publisher and independently reviewed outcome evidence; hashes
are audit references, not proof. Known-terminal queue batches, orphan admissions,
legacy unattributed records and non-invocation signals still need other recovery
paths. Full Python suite: **509 passed**; `git diff --check` passed.
Native validation of this change remains pending. Nothing deployed.

Native run `47422699836` is queued for
`65f825d71a9d39ee0085e269e7bab0e7db6f7980`, covering cross-journal invocation
review and the existing candidate/container checks. Result pending; no publication
or deployment.


### Recover recorded invocation outcomes after lost maintenance acknowledgement

The offline recovery library now supports `recorded=True` for immutable queue
receipts with `delivered` or `not_sent` outcomes. It requires the same account,
authenticated publisher origin, ticket/batch binding, explicit evidence and
snapshot checks as uncertain-outcome review. Receipt review commits before the
maintenance ticket clears; it does not change the recorded outcome, current chat
state, or later batches. Unknown receipts cannot use this path. The review digest
distinguishes receipt mode without changing existing uncertain-review digests.

Four additional tests cover A/B terminal outcomes with later claimed batches,
restart between review commits, conflicting retries, invalid/uncertain receipts,
and actual dispatcher/private IPC lost-finish recovery for both accounts. The
last fixture records exactly one synthetic Slack post, reopens the journals,
reconciles twice and confirms no redispatch. It is not a live Slack/Dot test.
All ten focused recovery tests and the full **513-test Python suite** pass.
`git diff --check` passes; new native validation remains pending.
Admission stays closed; no deployment, permission or notification changes.

Native run `47423183056` was dispatched for terminal-receipt recovery source
`8bc97122c66432a8d7a96c3e13b9cc3cb3b5c54a`. Result pending. Earlier
unknown-review run `47422699836` remains in progress, not failed or restarted.
No publication or deployment.


### Correlated recovery inspection, no mutation

Added an internal bounded inspection step for existing same-account maintenance
and invocation journals. It distinguishes uncertain batches, terminal receipts,
retained interrupted reviews and cases requiring manual investigation. Missing
batches never imply no dispatch. Other components/unattributed tickets are not
silently mapped. Output omits JIDs, message text and credentials; it does not clear
or send anything and always reports execution authorization false.

Four additional tests cover both accounts/modes, exact no-change database dumps,
interrupted-review observation, orphan/foreign/unattributed cases, cursor/limit
validation, account mismatch and corrupted-review rejection. All 14 focused tests
pass, as does the full **517-test Python suite** and `git diff --check`.
Existing native runs remain tracked;
this later change requires its own native check. No live configuration changes.

Cross-journal unknown-review native run `47422699836` completed successfully:
all four ARM64/AMD64 account/container and PostgreSQL jobs passed on source
`65f825d71a9d39ee0085e269e7bab0e7db6f7980`. Terminal-receipt run
`47423183056` is still in progress.

Native recovery-inspection run `47423671633` dispatched for
`51c3cccd3ef8863765cc074c8a058f73c1ebea4e`; result pending. This workflow
does not publish images or deploy to HA.


### Retain exact recovery requests before outcome commits

Invocation review now persists its exact account-bound request before changing
queue or maintenance outcomes. The request ID equals the existing review binding;
resume loads and validates original inputs, preserving prior uncertain/terminal
review digest compatibility. Saved proposals are discoverable in bounded pages,
including failure before the queue outcome commit. They never imply approval or
success. A stale snapshot requires a fresh immutable proposal; no overwrite,
automatic replay, release or retention pruning was added.

Five new tests cover A/B and both modes across restart, storage failure ordering,
stale proposals/fresh review, pagination, account/integrity/capacity checks and
additive migration preserving historical reviews without fabricating requests.
The first full suite passed 521 tests before the final pagination/migration work;
the expanded full suite passed **522 tests**, followed by all **19 focused
recovery tests** after the final stored-batch integrity guard. `git diff --check`
passed. Live setup remains unchanged.

Native terminal-receipt run `47423183056` passed on both architectures and both
PostgreSQL jobs. Recovery-inspection run `47423671633` also completed successfully.

Native retained-review-request run `47424367938` dispatched for source
`8836406d7ff1af1c9bdcce8af788fc76aca1a387`. Result pending; no image
publication, HA deployment, live permission change or notification.


### Offline recovery command and operator instructions

Added a local command for inspection, exact reviewed JSON input, saved-request
pagination and resume. The offline assertion is mandatory; existing journal
locks/account validation still apply. It neither manages processes nor sends,
initializes, releases or expands permissions. The new
[operator guide](cloud-invocation-recovery.md) documents prerequisites, actual
candidate state paths, full input schema, outcome meaning, retry behavior and
remaining acceptance limits, using generic account identities.

Four subprocess tests pass for A/B inspect/review/resume, held-owner rejection,
missing/wrong-account/malformed input and explicit restart classification. Full
Python suite: **526 passed**. `git diff --check` passed. No operational HA
invocation has been performed.

Offline recovery command native run `47424904612` dispatched for
`37102bae93c97de3142a88fb6fe6a175b1a2ec4b`. Result pending. Prior saved-request
run `47424367938` remains in progress. No publication or deployment.


### Keep the controller owned through dependent process shutdown

Source inspection found the managed parent could terminate the controller as soon
as tracked work drained, before confirming backend process exit. Added a separate
parent-pipe admission-close request with exact bounded acknowledgement after durable
drain. The controller retains listeners/ledger ownership until final SIGTERM after
publisher/media/backend cleanup. Missing acknowledgements preserve failure state;
no automatic restart, release or rollout authorization was introduced.

Three new supervisor tests pass with real child processes: both accounts with
zero/active tracked work, continued finish IPC and owner lock, lost/wrong drain
acknowledgement and invalid-deadline pipe preservation. Existing parent ordering
and generated-entrypoint tests pass with the two-stage sequence. Full Python suite:
**529 passed**; `git diff --check` passed. Actual Pi/background coverage remains
unverified; no deployment.

Saved-review-request native run `47424367938` completed successfully. The newer
offline-command run `47424904612` remains in progress.

Acknowledged-shutdown native run `47425705427` dispatched for source
`c6ff85a44b2d6cfe002101b7442fd05923985e89`. Result pending; includes the
real runtime-UID A/B container shutdown fixture. No publication or deployment.


### Reject forced or nonzero dependent shutdown as clean maintenance

Inspection found that media/backend forced exits were previously swallowed by the
shared cleanup helper. The managed path now requires clean outcomes; the legacy
path keeps its prior default behavior. Media stop results are sticky, required
launch failure is unclean, and forced/nonzero backend exit cannot authorize clean
parent ownership release. Controller cleanup is still attempted after failures.

Four additional tests pass, including actual clean SIGTERM and forced SIGKILL
child processes, absent/nonzero media outcomes, backend kill handling and managed
parent failure propagation. Full Python suite: **533 passed**;
`git diff --check` passed. No HA deployment,
permission change, live message or notification was performed.

Offline recovery command native run `47424904612` completed successfully.
Acknowledged-shutdown run `47425705427` remains in progress.

Strict dependent-exit native run `47426354681` dispatched for
`e88ad8bb9d5be25d33d49dd97a1cce03a7aac0a4`. Result pending; no image
publication, HA deployment, permission change or notification.


### Detect required media dependency loss in managed parents

The managed wait loop previously monitored controller/publisher but not the media
worker. Both generated account parents now validate media-process liveness before
backend launch and during polling. Missing, stopping or exited required media
causes ordered shutdown; optional disabled media and legacy behavior are preserved.
This checks process existence, not readiness or successful transfer completion.

Three new tests pass for liveness states, polling failure and generated A/B startup/
runtime failure cleanup without restart or explicit owner release. Full Python
suite: **536 passed**; `git diff --check` passed. No live HA paths or grants changed.

Acknowledged-shutdown native run `47425705427` completed successfully. Strict-exit
run `47426354681` remains in progress.

Required-media supervision native run `47426877067` dispatched for source
`2fa0ed6f620b309b762a996da7d137b839bea9dc`. Result pending; no publication,
HA deployment, permission change or notification.


### Durable supervisor responsibility contract (not yet activated)

Added a trusted controller reservation for managed process responsibility. It can
be recorded while held but cannot authorize work; active/unknown supervision
blocks a second run and contributes to the existing hold/release checks. Explicit
worker-exit confirmation requires closed admission and completes only its own
record. Lost controller ownership becomes durable unknown on restart and requires
review, preserving other uncertain operations.

Five new gate/controller tests pass for held admission, restart/unknown retention,
capacity and identity reuse, A/B closed-state confirmation, IPC exclusion and
preservation of unrelated unknown account work. Full Python suite: **541 passed**;
`git diff --check` passed.
Daemon/parent protocol integration is the next step: these methods are not called
by current startup, and no new runtime-coverage claim is made.

Strict dependent-exit native run `47426354681` passed. Required-media supervision
run `47426877067` also passed. No deployment or live permission changes.

Durable supervision contract native run `47427562450` dispatched for
`27fbb29c60c813b22ebb081aaa7c12549f6cc175`. Result pending; the new lifecycle
is not yet selected by the daemon/parent. No publication or deployment.


### Wire durable runtime responsibility into managed startup/shutdown

The managed controller now reserves its runtime ticket before readiness and
requires a separate acknowledged worker-exit confirmation after clean dependent
shutdown. Both generated parents pass pending exceptions into cleanup so failed
startup/runtime paths cannot falsely confirm completion. Tracked termination
without completion returns failure and leaves durable work for restart review.
The standalone untracked daemon remains available; integration stays default-off.

Three new tests pass for A/B unconfirmed termination/unknown restart state,
missing/wrong completion acknowledgements and parent failure propagation. Existing
lifecycle/entrypoint tests were updated to verify completion ordering. Full Python
suite: **544 passed**; `git diff --check` passed. Native real-UID acceptance is next. No deployment, live
scope expansion, process restart on HA or notification was performed.

Controller-layer supervision contract native run `47427562450` completed
successfully. The new daemon/parent integration is later source and needs its own run.

Managed runtime handshake native run `47428393294` dispatched for
`96127dbf5a8135f191a4b93ebbfab274ab6a443c`. Result pending, including actual
runtime-UID A/B container lifecycle checks. No publication or deployment.


### Explicit offline recovery of an interrupted runtime record

Added a separate maintenance-only inspection/review action for generated runtime
supervision records. Review is bound to account, exact ticket/snapshot and retained
evidence digest, with closed admission and zero active work required. It does not
open the invocation journal, clear unrelated uncertainty, release admission or
verify external worker exit on the operator's behalf.

Four new tests pass for A/B subprocess review/retry, untouched invocation bytes,
unrelated unknown retention, mixed-scope refusal and account/snapshot/outcome
binding. The operator guide now includes the exact separate command/schema and
evidence prerequisites. Full Python suite: **548 passed**; `git diff --check`
passed. No HA commands, live
grants or notifications changed.

Managed runtime handshake native run `47428393294` passed all four jobs on
`96127db`. Logs explicitly confirm A/B real runtime UID, held queue, migrated
registry and shutdown PASS on ARM64 and AMD64. This is container fixture evidence,
not actual HA/Pi recovery or independent Dot production acceptance.

Offline runtime-review native run `47429463688` dispatched for source
`d894cc3abc833a61624d54fa2e37c7592b84f704`. Result pending; no publication,
HA deployment, permission change or notification.


### Exact stopped-container observation preparation

Added a separate bounded validator for supplied container-exit inspections,
binding component/container/image and exact expected start time. It rejects
running/paused/restarting/dead/OOM, nonzero exit, nonzero PID, inconsistent or stale
time data and run substitution, including nanosecond differences. Official Docker
Engine v1.47 field definitions were checked; installed HA Engine behavior was not.

Five focused tests pass for all components, identity/run/state/time boundaries,
redaction and malformed inputs. Full Python suite: **553 passed**;
`git diff --check` passed. The result
remains unauthenticated observation-only, not a live barrier or permission; trusted
collector, restart exclusion and HA evidence wiring remain unfinished. No Docker
socket, HA service, live message or permission change was used.

Container-exit observation native run `47430139661` dispatched for source
`1308e068a60915c27db19f70d88abc2edba63ab5`. Result pending; no Docker access,
HA deployment, permission change or notification.


### Collector authority review and recovery validation

Offline runtime-review native run `47429463688` passed all four jobs on exact
source `d894cc3abc833a61624d54fa2e37c7592b84f704`. This validates fixtures on both
architectures, not actual HA recovery or new live permissions.

Reviewed official Supervisor source and documented the collector privilege
boundary in `cloud-installation-design.md`: the Docker socket mount option is
not evidence of method-filtered inspection access; Supervisor Docker info is not
container inspection, and manager authority is broader than three app bindings.
Next is a restricted operator-side collection implementation with isolated
fixtures, before choosing any live privilege boundary. No HA credentials were
read, app options changed, protection disabled, containers restarted or
notifications sent. The goal remains active; independent work remains.

Container-exit observation run `47430139661` subsequently passed on exact source
`1308e068a60915c27db19f70d88abc2edba63ab5`. No images were published or installed.


### Restricted Unix inspection transport implemented

Added operator-only exact-container/image GET transport with copied three-role
bindings, explicit socket owner/API version, inode/permission checks, bounded
JSON/framing/deadline handling, exact response ID checks and redacted failures.
Five local Unix-socket tests passed for all roles and both routes, configuration
copying, foreign roles, malformed/foreign/oversized/redirected/truncated replies,
timeout, changed permissions and symlinks. No actual Docker socket or HA service
was accessed. Trusted source binding and collector orchestration remain pending;
this transport alone does not supply a live barrier or execution authorization.

Restricted inspection transport: full Python suite **558 passed**; `git diff --check`
passed. Native transport validation will run on the committed source.

Restricted inspection transport native run `47431315413` dispatched for exact
source `a4da5a452de795b4a4718b046f5202a75bcd6d65`; result pending. No image
publication, HA deployment, privilege change or notifications.


### Combined stopped-bundle collector

Implemented operator-side composition of transport, reviewed-image validation and
exact-run exit observations. All three bindings are validated/copied before I/O;
a complete second container pass rejects observed restart/finish changes. Results
are all-or-error and redacted, with a 30-second monotonic budget and backward-wall
clock rejection. Source authentication and maintenance/approval flags remain false.
Six focused tests passed: complete ordered collection/redaction, second-pass
changes, unexpected image/bundle, pre-I/O binding validation, clock limits and
late transport failure. These fixtures do not prove real HA source authentication
or restart exclusion. No deployment, permission or notification changes.

Combined collection validation: full Python suite **564 passed**; `git diff --check`
passed. Native validation follows on the committed source.

Combined collection native run `47431706953` is in progress on exact source
`a6e963feb13ad265a1beae2b5cc6a858c1882bdd`. Prior transport run `47431315413`
also remains in progress. Neither is publication or live HA acceptance.


### Transport-to-collector integration evidence

Added a real local Unix HTTP server fixture connecting `DockerInspectionTransport`
to `collect_stopped_bundle` and both production validators. It verifies all nine
reads, complete redacted output, and a changed run during the second pass failing
after exactly seven requests without retries or partial output. The seven focused
collection tests passed. The prior full-suite result remains 564; this added test
has focused validation only so far. The socket is a fixture, not HA's Docker
socket; no installed-source authentication or maintenance-barrier claim follows.
Native runs `47431315413` and `47431706953` were confirmed active during this work
and were not restarted. No HA changes or notifications.

Transport native run `47431315413` subsequently completed successfully on exact
source `a4da5a452de795b4a4718b046f5202a75bcd6d65`. Combined collector run
`47431706953` remains active. The later Unix integration fixture in `17a2c19`
is not covered by these earlier-source runs.


### Operator collection command and guide

Added `cloud_container_collection_cli.py` and `cloud-container-inspection.md` with
explicit socket/owner/API configuration, exact bounded stdin schema and redacted
JSON success/error handling. Four focused tests pass, including real subprocess
failure output, malformed/duplicate/oversized input before transport construction,
configuration forwarding and generic backend/argument errors. The command wires
transport and collector but does not authenticate HA identity or perform any live
mutation. No new Docker access, HA deployment or notifications.

Operator collection command: full Python suite **569 passed**, including the
previously focused Unix integration test; `git diff --check` passed.

Operator command native run `47432295384` is active on exact source
`d1c305aac1b31e66824588099b669888f6f00275`; it includes the Unix integration
fixture. Earlier collector run `47431706953` remains active. No image publication
or deployment occurred.


### HA lifecycle source review changes the collector integration

Official upstream revision `0097bc7b2f85e953202f4274b3e033706cc08f64` removes app
containers on normal stop by default. Consequently, do not make retained
stopped-container inspection mandatory for the normal HA rollout. Keep it as a
diagnostic; 404 is not a clean exit. Added explicit removed-object rejection to
the transport regression test and corrected the operator/design documentation.
Production collection must bind pre-stop identity to durable runtime records and
Supervisor lifecycle evidence while excluding restarts. The current `app_` name
and legacy `addon_` migration also require installed-version-aware binding rather
than name guessing. This is upstream source evidence, not installed HA inspection.
No stop operations, Docker mutations, permission changes or notifications occurred.

Removed-object regression: all five focused transport tests passed, including
404 rejection without retry. Combined collector native run `47431706953` passed
on exact source `a6e963feb13ad265a1beae2b5cc6a858c1882bdd`; operator command
run `47432295384` remains active. No new runtime behavior was deployed.


### Durable supervision history inspection

Added bounded `supervision_work` history and ledger-only `inspect-supervision`
operator command. It distinguishes ordinary recorded completion from reviewed
completion and unresolved work, exposes retained review hashes, preserves old
unattributed IDs, and explicitly disclaims chronology/container binding/authority.
No journal schema or existing completion semantics changed. Three gate tests and
an A/B CLI case verify outcomes, pagination, reopened unknown state, untouched
invocation bytes and ledger-only scope; focused suites passed (23 gate, 7 CLI).
This supplies recovery visibility, not the remaining trusted run correlation.

Supervision history full Python suite: **573 passed**; `git diff --check` passed.
No HA deployment, permission change, runtime release or notification.

Supervision history native run `47432935191` is active on exact source
`31672b2d460143e7d5922cb48002447e65bac113`. Operator collection run
`47432295384` is still active (ARM64 and both PostgreSQL jobs passed; AMD64
was building account candidates when inspected). Neither run deploys to HA.


### Atomic managed reservation sequence

Added an additive, account-validated `supervision_runs` table. New managed
reservation rows and their creation sequence commit in one SQLite transaction;
failed sequence insertion rolls back the runtime ticket. Existing or bypass-path
records retain null sequence. Inspection exposes this metadata without changing
lexical pagination or claiming container identity, completion or authority.
Three new tests passed for durable non-lexical ordering, legacy migration without
backfill and transactional rollback (26 focused gate tests total). This is a
correlation building block; trusted HA run binding remains unfinished.

Operator command native run `47432295384` passed on exact source
`d1c305aac1b31e66824588099b669888f6f00275`. Supervision history run
`47432935191` remains active. No live HA changes or notifications.

Managed reservation sequence: full Python suite **576 passed**; `git diff --check`
passed. Native validation follows on the committed source.

Managed sequence native run `47433308719` is active on exact source
`7f71a49bf9fbf9c3f722ac3e36625406573412b6`. History run `47432935191` is
still active. No publication, deployment or notification occurred.


### Cleanup audit false-clean coverage correction

Review found recursive named-file coverage did not match open-descriptor coverage
for nested payload paths. Extended descriptor matching to the same payload
subtrees while retaining metadata exclusions. Audit directory symlinks now cause
an inconclusive result instead of following an alternate tree. Six focused audit
tests passed, including nested deleted handles with no named payloads and
symlinked media/temp/proxy roots. No actual payload/HA filesystem was accessed.
The change strengthens the required cleanup measurement, not live cleanup proof.

Cleanup audit full Python suite: **578 passed**; `git diff --check` passed.
Supervision history native run `47432935191` passed on exact source
`31672b2d460143e7d5922cb48002447e65bac113`; sequence run `47433308719` remains
active. No publication, deployment, permission change or notification.

Cleanup audit native run `47433767396` queued for exact source
`5be346200fe117b625d3f3e435d61d04d154dbe8`. Result pending; this does not run
the audit on the actual HA/Pi installation.


### Real Linux unlinked-payload audit fixture

Added a native Linux test for actual temporary-file `/proc` links, duplicated
handles, inode/byte deduplication and final-close cleanup, using separate Person
A/B fixture trees and both media/temporary-directory layouts. Local focused audit
run: six passed, one explicitly skipped because this host is macOS. The earlier
full 578-test result does not cover this new Linux test. Native execution is
required; no Linux result or actual Pi cleanup is inferred from the local skip.
No HA files, live grants, services or notifications were touched.

Linux descriptor fixture native run `47434017333` is active on exact source
`535afed78abc0106ad74624c76576b05b57ade2d`. Managed sequence run `47433308719`
passed on `7f71a49bf9fbf9c3f722ac3e36625406573412b6`; prior audit run
`47433767396` remains active and does not contain the new Linux fixture.


### Missing process descriptor surface correction

The cleanup audit previously ignored every missing fd directory as an exited
process. It now checks whether the process still exists, treats an unavailable
surface on a surviving process as inconclusive, and requires at least one actual
fd-directory inspection. Added non-identifying counters for inspected/disappeared
processes and disappeared descriptors. Descriptor-close races remain distinct
from payload leaks, including audit-owned enumeration handles. Focused audit
results: eight passed, one Linux-only test skipped on macOS. No actual HA/Pi
inspection or live cleanup claim.


Process-coverage audit full local suite: 581 tests, **580 passed and 1 Linux-only
skip**. Native descriptor run `47434017333` exposed a pre-existing AMD64 test-client
race in `test_malformed_duplicate_oversized_and_foreign_paths_denied`: sending a
4097-byte body raced the server's correct early 413 rejection and produced
BrokenPipeError. This was the only error in that 579-test native Python run, not
a failure of the new Linux payload test. Changed the test to declare 4097 bytes
without sending the body and require exactly 413; malformed bodies require 400.
All nine focused maintenance RPC tests passed after that test-only correction.
No server limit, rejection or permission behavior was relaxed. The earlier full
local suite predates this final test-fixture edit; new native validation follows.

Process-coverage/fixed-fixture native run `47434506298` queued for exact source
`e1237a732198c0b8368f15a7f0a3995baf3b11e9`. This is new source validation, not
a restart or inferred pass of the earlier run. No live deployment occurred.


### Fresh read-only installed-app evidence — 2026-12-04 22:04 UTC

Used the connected HA app inventory/detail API, without mutation or WhatsApp
calls. Person A/B report installed/latest 0.1.30 and state started; gateway reports
installed/latest 0.0.8 and started. No update is offered by the currently configured
store definitions. All three report protected=true, docker_api=false,
hassio_api=false, homeassistant_api=false, hassio_role=default and watchdog=true.
A/B auto_update=true and ingress=true; gateway auto_update=false and ingress=false.
No options, tokens, endpoints or private app identifiers were copied to repository
docs. These facts do not verify immutable image digest, container run identity,
WhatsApp session health, expired scope behavior or physical storage cleanup.

Consequences for unified setup: no installed gateway ingress UI or management
privilege exists to host an automatic installer today. Prepare that change as an
explicit reviewed capability; do not silently add manager authority or enable
Docker access. Retain root versions while account auto-update remains enabled.
All live settings and integrations were left unchanged; no notifications sent.

Native status refresh: prior audit run `47433767396` passed on source
`5be346200fe117b625d3f3e435d61d04d154dbe8`. Run `47434017333` is terminal
failure from the recorded AMD64 oversized-request fixture race; the corrected
source run `47434506298` remains active. No failed run is counted as full acceptance.


### One command for bound setup preparation

Added `cloud_prepare_setup.py`, wiring private bounded stdin credentials/bindings
and target into the exact-route Supervisor inventory transport and reviewed rollout
planner. It prints redacted combined preparation results, never raw options or
tokens. No write transport, discovery, mutation, implicit credential loading or
execution approval is available. Four focused tests passed for complete six-read
preparation, offer mismatch, invalid/unknown input before reads and failed-read
redaction/no retry. The operator guide documents required execution environment
and input schema. This improves preparation usability; installed ingress and
approved rollout wiring remain unfinished.

Corrected native run `47434506298` passed on exact source
`e1237a732198c0b8368f15a7f0a3995baf3b11e9`. Both ARM64/AMD64 Python logs show
581 tests and OK without skips, including the real Linux unlinked-descriptor
fixture. All four workflow jobs passed. This proves fixture behavior on native
Linux, not actual HA/Pi cleanup or renewed WhatsApp access.

Setup preparation local suite: 585 tests, **584 passed and 1 Linux-only skip**;
`git diff --check` passed. No HA changes or notifications.

Setup preparation native run `47435394849` is active on exact source
`0cadebca4b051c9061fac2a54fa832b8a848423b`; result pending. No images were
published or deployed by this change.


### Unified panel boundary selected after installed-state review

Gateway startup and candidate assembly currently supervise only the pilot and
tunnels; they have no setup server. Selected ingress for a separate read-only
review surface without manager/Core/Docker authority. Installation remains with
an external authorized coordinator because the gateway cannot own its own update.
The concrete implementation/testing sequence is in `cloud-installation-design.md`.
This decision does not narrow the goal to a static panel: authenticated snapshot
provenance, consent, full coordinated execution and installed acceptance remain
required. No live configuration or permission change occurred.


### Read-only ingress HTTP boundary

Implemented `candidates/setup_ingress.py`: exact Supervisor peer restriction,
immutable bounded UTF-8 view, GET/HEAD root only, no body/write/file/proxy APIs,
no request logging, CSP/no-store responses and a whole-request deadline. Five
focused socket tests passed, including incomplete request recovery and denial of
forwarded-peer spoofing. The existing layout renderer is unchanged. No installed
panel is claimed: candidate process wiring, metadata, trusted redacted snapshot
provenance and UI validation remain unfinished. No HA mutation or notification.

Ingress boundary local suite: 590 tests, **589 passed and 1 Linux-only skip**;
`git diff --check` passed. Earlier setup command native run `47435394849` passed
on exact source `0cadebca4b051c9061fac2a54fa832b8a848423b`.

Ingress boundary native run `47436215721` is active on exact source
`140669582e4d6b5e091309ad462ec83c64e8f5c7`. Result pending; the HTTP module
is not yet packaged, started or exposed by installed HA ingress.


### Presentation process ownership

Implemented stdin-only presentation daemon and explicit minimal-environment child
launcher. Exact readiness follows successful bind; bounded private pipe writes,
startup failure reaping and graceful signal shutdown are tested with real child
processes. Moved the existing publisher's identical private input routine to the
shared child base rather than duplicating it. Five daemon and three launcher
focused tests passed. No HA/tunnel credentials are inherited by the child env;
this does not itself create an OS filesystem sandbox. Gateway startup/packaging,
trusted view provenance, ingress metadata and visual/live acceptance remain open.
No deployment, permission changes or notifications.

Presentation process local suite: 598 tests, **597 passed and 1 Linux-only skip**;
`git diff --check` passed, including the publisher after shared input refactoring.

Presentation process native run `47436788948` is active on exact source
`d874c759edd2f83fc79ef73a52d3a227d4fc14b7`. HTTP-boundary run `47436215721`
remains active. No images were published, HA services restarted or notifications
sent; candidate startup/packaging integration remains unfinished.


### Optional gateway panel candidate integration

Added explicit `--setup-panel` assembly profile; default gateway assembly and
root HA metadata remain unchanged. The profile packages the child/server and a
strict fixed-copy route view, starts it after route validation, monitors it
without making presentation failure block tunnel launch, and reaps it in nested
shutdown cleanup. Admin-only internal ingress metadata adds no host port or
Supervisor/Core/Docker authority. The view accepts exactly two allowlisted route
modes; no private options or credentials enter its page.

Three focused candidate/view tests passed, including default-profile preservation,
packaging/permission metadata and assembled-parent presentation failure/cleanup.
Rendered in an isolated browser at 1280x900 and 390px width: cards, wrapping and
bounds visually verified. No selects/chevrons exist on this read-only view. Preview
browser/server were closed; preview artifacts were moved outside the repository.
The preview's sole console error was its absent favicon, not a page failure.
Added a native optional-profile Docker build and network-disabled real child
readiness/shutdown check. Native results are pending. OS presentation isolation,
full trusted setup observations, installer execution and actual HA acceptance
remain open; no published or installed UI is claimed.


Optional setup profile local regression: **601 tests, 600 passed and one
Linux-only skip**. Both preceding native runs completed successfully:
`47436215721` on `140669582e4d6b5e091309ad462ec83c64e8f5c7` (HTTP boundary),
and `47436788948` on `d874c759edd2f83fc79ef73a52d3a227d4fc14b7`
(presentation process). Those runs do not cover the subsequently added optional
packaging profile; its exact-source native run must be recorded separately.
Home Assistant notifications remain disabled at the owner's request.

Optional setup profile native run `47437836684` was dispatched on exact source
`b1ffb61ea679efa2236e70dc6fa97be494811387`; currently queued. This includes
both architecture builds and the real presentation-child smoke test. No images
were published and no installed HA app or permissions were changed.


### Optional panel identity reduction

The assembled optional gateway now explicitly drops presentation to UID/GID
65531 with no supplementary groups, umask 0077, closed descriptors and cwd `/`.
Linux/root launch is required; no privileged fallback. Focused setup suite:
18 tests passed, including invalid/non-root selection rejection before spawning
and exact subprocess identity parameters. Native smoke now checks the actual
child identity/groups/effective capabilities in addition to readiness/stop.
Full filesystem credential isolation and installed HA acceptance remain open.

Presentation identity local regression: 603 tests, **602 passed and one Linux-only
skip**; `git diff --check` passed. Native identity verification remains pending.

Native identity run `47438218861` is active on exact source
`66da6ad54969e521f9b7b2402c02267ca8f58eb6`. Prior optional packaging run
`47437836684` remains active; neither is claimed complete. No publication,
deployment, live permission changes or Home Assistant notifications occurred.


### Optional panel storage prerequisite

Added a read-only private `/data`/`options.json` metadata check before panel launch.
Root ownership, no group/other access, regular single-link options, and no followed
symlinks are required. No credential reads or permission repairs. Rejection leaves
the panel unavailable and existing routes independent. Focused setup suite passed
21 tests before the additional assembled-parent rejection branch was added; full
regression below verifies that branch. Full filesystem sandboxing and actual HA
provisioning remain open, and no live app was modified.


Storage prerequisite full regression: **606 tests, 605 passed and one Linux-only
skip**, including assembled route continuity on storage rejection; diff whitespace
check passed. Optional packaging native run `47437836684` completed successfully
on source `b1ffb61ea679efa2236e70dc6fa97be494811387` on both architectures and
both PostgreSQL jobs. Identity run `47438218861` is still active; the subsequent
storage prerequisite changes need their own exact-source native evidence.

Storage prerequisite native run `47438620216` is queued on exact source
`e9e22ba4d9180e0b2142cacc0949180dbd3d4d96`. Identity run `47438218861`
remains active. No images published, live HA mutations or notifications.


### Native presentation identity verified; private-storage probe added

Native run `47438218861` completed successfully on exact source
`66da6ad54969e521f9b7b2402c02267ca8f58eb6`. Both architecture jobs passed
the optional panel step checking actual UID/GID 65531, empty supplementary groups,
zero effective capabilities, readiness and graceful shutdown; both PostgreSQL
jobs also passed. This is candidate-image evidence, not installed HA acceptance.

Replaced the long inline smoke command with
`tests/fixtures/setup_panel_container_check.py`, mounted read-only into the
network-disabled disposable container. It additionally exercises rejection of
public options/directory modes and confirms an actual process with the panel's
identity cannot read the private synthetic options or create a file in its tree.
The real panel remains healthy through that probe and is reaped in `finally`.
No real credentials or HA storage are used. Local syntax/diff checks passed;
this new Linux-root fixture requires its own native run. Production Python code
is unchanged, so the prior 606-test local result remains the relevant regression.

Private-storage container probe native run `47438969624` is active on exact
source `36f506d7e7b6723f820da4827e8274319c7bc3c5`. Storage prerequisite
run `47438620216` remains active. Neither result is assumed from earlier passes.
No image publication, HA mutation, live WhatsApp calls or notifications occurred.


Storage-prerequisite native run `47438620216` completed successfully on source
`e9e22ba4d9180e0b2142cacc0949180dbd3d4d96`: both architecture jobs and both
PostgreSQL jobs passed, including optional gateway packaging/runtime checks.
The exact-source stronger private-file denial fixture run `47438969624` remains
active in Go/TLS integration; no result is inferred for that added probe.
The earlier watch process completed with exit 0 and was not restarted.


Native private-storage probe `47438969624` completed successfully on source
`36f506d7e7b6723f820da4827e8274319c7bc3c5`, including both actual container
private-file denial/identity/shutdown steps and both PostgreSQL jobs. The probe
uses synthetic storage only; actual HA storage and ingress remain unverified.

### Bound preservation collection progress

Implemented a two-pass, exact-account/repository collector around canonical HMAC
snapshots, with copied bindings, a 30-second observation budget, generic errors
and no raw configuration output. Six focused tests passed: successful account
binding/redaction, changed second pass, wrong identity/incomplete maps, invalid
input before I/O, caller mutation isolation, and slow/failing provider handling.
Complete authenticated provider wiring and maintenance evidence remain pending;
this library explicitly does not assert them or authorize an upgrade.

Bound preservation collection full local regression: **612 tests, 611 passed and
one Linux-only skip**; diff whitespace checks passed. Native verification of this
new source remains pending. No live provider or permission changes were made.

Bound preservation collection native run `47439755306` is active on exact source
`d129996007363fd0c911456f32f609283dc6ecaf`. All preceding panel/storage native
runs have completed successfully; this new collector result remains pending.


### Supervisor preservation provider progress

Reviewed the pinned Supervisor app-info/options source and implemented a private
snapshot provider with exact three-account bindings and persistent-field checks.
Integrated with the existing two-pass HMAC collector in four focused tests:
six exact GETs with private output suppressed, transient status tolerance,
options/system/protected-state drift rejection, empty redacted/missing/invalid
settings rejection and foreign binding rejection before I/O. Protected runtime
file/secret collection and live authenticated wiring are still outstanding.
The provider never expands app permissions or claims complete state on its own.

Supervisor preservation provider local regression: **616 tests, 615 passed and
one Linux-only skip**. Diff whitespace checks passed. Exact-source native
verification remains pending; no live HA or WhatsApp operations were performed.

Supervisor preservation native run `47440202688` is queued for exact source
`c2c93483a1e060ad9c2527efeebbac29cb20c7ba`. Prior bound-collector run
`47439755306` remains active; no native result is presumed for either.
No publication, deployment, permission changes or HA notifications occurred.


Bound-collector native run `47439755306` passed all four jobs on source
`d129996007363fd0c911456f32f609283dc6ecaf`; Supervisor provider run
`47440202688` remains active.

### Declared protected configuration files

Implemented a read-only, explicitly inventoried protected-file HMAC reader for
integration with preservation snapshots. It validates directory/file ownership,
private modes, links/types, bounded paths/sizes/time and observed replacement;
returns no contents; preserves mode/UID/GID and verified optional absence.
Six final focused tests passed, including file and parent-directory replacement.
No default/deployed inventory is inferred. Actual protected-file enumeration,
trusted root access and maintenance/quiescence evidence remain unfinished.


Local regression completed with **622 tests: 621 passed, one Linux-only skip**.
The final isolated reader additions (mode/UID/GID output and path-bound HMAC)
were then verified by rerunning all six focused reader tests; no other production
module changed after the full run started. Diff whitespace checks passed.
Exact-source native verification is pending; no publication/deployment occurred.

Protected-file native run `47440705257` is active on exact source
`5e70c933409458573f62e5eb75b15f36a1795f0e`; Supervisor provider native
run `47440202688` remains active. Neither pending result is claimed complete.
No live HA settings, WhatsApp access or notifications were changed.


Supervisor preservation native run `47440202688` passed all four jobs on source
`c2c93483a1e060ad9c2527efeebbac29cb20c7ba`. Protected-file run `47440705257`
remains active.

### Reviewed source-layout preservation inventory

Traced account/gateway provisioning writes and added explicit feature-bound
inventories. Includes optional disabled-feature leftovers and alias migration,
excludes mutable DB/queue/payload state, and distinguishes public TLS material
from private secrets. Reader now supports explicit traversable-but-not-writable
directories and per-entry public read permission without chmod/chown. The strict
default and secret privacy remain intact. Ten focused reader/inventory tests
passed; full regression follows. No deployed profile/completeness is inferred.


Source inventory full local regression: **626 tests, 625 passed and one Linux-only
skip**; diff whitespace checks passed. Protected-file native run `47440705257`
completed successfully on source `5e70c933409458573f62e5eb75b15f36a1795f0e`
with all four jobs passing. The newer explicit public/traversable profile and
source inventory changes require their own native verification.

Source inventory native run `47441369218` is queued on exact source
`df99bbf06e75cbfe26c52bc0b78bb5c37769eec9`. Earlier preservation runs
completed successfully; this new profile result remains pending. No live HA
file reads, permission changes, deployment or notifications occurred.


### Native full preservation composition prepared

Added a network-disabled container fixture joining actual source-layout files,
private-file fingerprints, Supervisor snapshots, two-pass collection and rollout
journal checks for all three roles. It checks per-role protected-content drift
refusal, restored comparison, private-file permission failure and no plaintext
fixture/key persistence in the journal. CI invokes it on both architectures after
building the optional gateway image. Only the native test/workflow and docs
changed; production Python is unchanged from the preceding 626-test regression.
Local syntax and diff checks passed. This new fixture has not yet run; no native
pass or live preservation evidence is claimed.

Full preservation pipeline native run `47441785459` is active on exact source
`1824b0e5ef6d8740a870154a8c567005451e91b8`. Source-inventory run
`47441369218` remains active; no result is inferred for either. No live HA
operations, permission changes, publication or notifications occurred.


Source-inventory native run `47441369218` completed successfully on source
`df99bbf06e75cbfe26c52bc0b78bb5c37769eec9`; full-pipeline run `47441785459`
remains active.

### Operator preservation command

Implemented a bounded private-stdin command joining explicit Supervisor transport,
existing key loading, three-role source inventories and two-pass collection.
Canonical, non-overlapping, distinct-inode data roots are bound and rechecked
around file reads. Generic output contains no raw configuration or credentials.
Focused tests covered joined requests/root routing/redaction, duplicate/overlap/
symlink rejection, and malformed private stdin; full regression also includes
root replacement detection added before that run. No live command invocation or
privileged gateway deployment occurred. Live completeness/authority remain false.

Operator command local regression: **629 tests, 628 passed and one Linux-only
skip**. Diff whitespace checks passed. Full-pipeline native run `47441785459`
has passed AMD64 and both PostgreSQL jobs; ARM64 remains active, so the entire
run is not yet claimed complete. Operator command native evidence is pending.

Full preservation pipeline native run `47441785459` completed successfully on
source `1824b0e5ef6d8740a870154a8c567005451e91b8`, including both real-file
pipeline/journal refusal fixtures. Operator command native run `47442373200`
is queued on exact source `838dc88b4159d11c836c3d47c5432ab61a355e0b`.
No live file collection, app mutation, deployment or notifications occurred.


### Native operator entry-point acceptance prepared

Extended the native preservation pipeline to use `cloud_collect_preservation`
for real root-bound file collection and to invoke its actual stdin/key-loading
entry point. Synthetic transport replaces only Supervisor network I/O. Added
successful fingerprint/output checks, overlapping-root rejection before API reads,
and absent-key failure without regeneration. Existing per-role drift/journal
checks remain. Local syntax/diff checks passed; production Python is unchanged
from the 629-test local run. This additional native fixture result is pending.

Operator entry-point fixture native run `47442672862` is active on exact source
`df6855c8058553ac58ad99020775edb5655fbeeb`. Operator implementation run
`47442373200` remains active. Pending results are not inferred from earlier
library-only acceptance. No live HA operations or notifications occurred.


Documentation reconciliation: removed the obsolete imperative to install 0.1.16
from the historical README section; linked current unpublished preservation work
and clarified the Dot/operator execution boundary in the operating guide. The
current status table now distinguishes passed panel/file evidence from pending
live work and includes preservation composition. No production code changed.


Operator implementation native run `47442373200` completed successfully on exact
source `838dc88b4159d11c836c3d47c5432ab61a355e0b`. Expanded private-stdin/key
entry-point acceptance remains active as `47442672862`; earlier composition
passes do not substitute for its added cases. No live HA operations occurred.


### HA-native administrator UI route researched

Official pinned Core/frontend sources confirm an admin-only Supervisor WebSocket
bridge and custom-panel access to the authenticated `hass` object. Recorded the
source revisions and supported local custom-panel path in the installation design.
This offers a candidate consent/UI boundary without a manager token in gateway
code. It does not solve durable coordination, file access, recovery or gateway
self-update; no existing panel was changed or administrative API called. The next
safe implementation is a narrowly bound read adapter; live write controls still
require the complete operator/coordinator design and approval.


Expanded operator entry-point run `47442672862` completed successfully on exact
source `df6855c8058553ac58ad99020775edb5655fbeeb`. Both native preservation
pipeline steps passed, including real key loading, stdin redaction, overlap
rejection and missing-key non-regeneration. All four jobs passed. The source
research/documentation changes in this turn require no new runtime build.
No live HA operations, permission changes or notifications occurred.


### HA frontend read boundary implemented

Added a pure frontend adapter for the supported admin `hass.callWS` route. It
accepts exactly three copied account/repository bindings, issues only bound GETs,
checks matching store/app versions and returns disclosure-limited public facts.
No credentials, mutation API or automatic retry. Bounded deadlines, overlap
refusal and immutable scalar snapshots are tested. Eight Node tests passed;
Python runtime is unchanged from the existing 629-test regression. Added the
Node suite to both native CI jobs. No visible UI or live HA call was introduced.

Frontend read adapter native run `47444226640` is active on exact source
`105644164edc853d8ca504369dc4b0692c41c78a`, including the new Node suite on
both architecture runners. No result is assumed before completion. No live
administrative calls, publication, deployment or HA notifications occurred.

### HA admin review UI candidate verified locally

`candidates/setup-admin/panel.mjs` presents Person A/B and the gateway using the
bounded read adapter. No requests occur before explicit refresh. Admin/context
loss clears observations and prevents subsequent requests or late-result display.
Invalid bindings fail before I/O; backend errors remain generic; private options
never enter display content. All source-derived values use textContent.

Synthetic browser fixture `tests/fixtures/setup-admin.html` passed at 1280×900
and 390×844: six exact inventory reads, admin denial, disconnection during a
read, invalid bindings, generic errors and no secret display or horizontal
overflow. Both layouts were visually inspected. The isolated browser/server
were closed afterward. The only console error was the fixture's absent favicon.
Eight adapter tests passed; preceding adapter native run `47444226640` passed.
This is an uninstalled UI candidate, not actual HA compatibility or live health
evidence. Registration, approved deployment and durable rollout controls remain
separate work; existing apps, versions and permissions are unchanged.

### Offline admin review packaging

Added `scripts/build_cloud_admin_panel.py`: strict three-role bindings on stdin,
no credentials or network, reproducible ZIP, full-digest module paths, admin-only
configuration merge snippet and file SHA-256 manifest. Exclusive mode-0600 output
preserves existing files/symlinks. Three focused tests cover module/import linkage,
manifest hashes, deterministic builds, scope rejection and CLI overwrite refusal.
Deployment/rollback instructions distinguish private configuration from public
modules and preserve existing HA panel entries. No HA installation or restart.

Validation for the offline panel bundle: full local Python suite ran 632 tests
(631 passed, 1 Linux-only skip); all 8 Node adapter tests passed.

### Running-image rollout collection implemented

Added a running-image collector and explicit operator `--mode running`. Unlike
the retained stopped-container diagnostic, this supports the reviewed mixed
versions expected during sequential A/B/gateway upgrades. Two passes verify
exact run/image identities and reject PID/restart/state drift, with bounded time,
redacted errors and no inferred WhatsApp health or execution permission.
Twenty-two focused collection/CLI tests passed, including mixed versions,
second-pass restart/PID changes, invalid bindings before I/O, deadline failure
and strict CLI mode routing. No Docker access or live HA calls were added.

### Joined installation review now uses existing collectors

Added `cloud_rollout_review.py` and private-stdin operator command
`cloud_review_installation.py`. The command wires existing Supervisor and Docker
transports, existing private preservation-key loading and actual preservation
collection into a single read-only review. Repeated inventory/image/preservation
checks share a 30-second budget and compare store versions to immutable image
facts. Reports contain public artifact/inventory facts and preservation digests;
no raw credentials/configuration or private container identities are emitted.
This result cannot approve an upgrade or replace trusted health/recovery/barrier
providers. No command was run against HA.

Five joined-collector fixtures passed, including stale evidence, preservation
changes, restart during collection and store/image disagreement. Two operator
command tests passed; all 42 rollout-family tests passed. Live source binding,
actual account health and approved rollout remain outstanding.

Native validation run `47445739513` passed all jobs on source `03e7493` (offline
admin review packaging), including both ARM64/AMD64 builds and PostgreSQL jobs.
Running-image source `942a323` is separately tracked by run `47446108753`; its
result must not be inferred from the preceding source's pass.

### Combined review continuity and native fixture

The running-image collector now retains a SHA-256 comparison token covering
container/image/start/PID, without returning the raw PID or container identity.
The combined review compares these tokens across its complete image collections;
a process change between those collections no longer disappears from the
redacted comparison. Preservation timestamps must be fresh relative to each
individual callback invocation, preventing reuse of an earlier pass's report.
Two regression cases cover these gaps. All 44 rollout-family and 22 collection
fixture tests passed; the two operator command tests also passed.

The existing Linux preservation pipeline fixture now invokes the full joined
operator command using actual temporary files/owners, private key loading and
HMAC collection. Only Supervisor/Docker wire responses are mocked. It checks both
successful redacted review and PID drift between complete image collections.
Native execution of this expanded fixture is required; syntax validation alone
is not a pass. No actual HA or Docker inspection was performed locally.

Running-image source `942a323` passed native run `47446108753` on both
architectures, including both PostgreSQL jobs. This precedes the joined-review
continuity changes and must not be used as evidence for the expanded fixture.

### Next integration boundary clarified

Official HA WebSocket/security documentation confirms the custom-panel to
admin-only Core-command pattern. The installation design now specifies the
server-owned review/fingerprint, durable exact-plan consent, per-mutation checks,
status and explicit reconciliation contract. This is a design candidate, not an
installed custom integration or an extension of live permissions. The supported
collector channel and actual Core-version compatibility remain to establish.

Validation handles rechecked: `47446621129` is still running the native account
builds (both PostgreSQL jobs passed); `47446856063` is still running, with no
terminal failure observed. Continue polling these same runs; do not restart them
because observation ended. No native pass is claimed for the expanded joined
operator fixture until its actual step completes successfully.

### Durable consent connected to rollout checks

Added private journal-backed `RolloutConsent` and explicit executor integration.
Records bind exact plan/scope/actor/window, survive reopen, reject conflicting
retries and retain irreversible revocation per approval ID. Active checks consult
the persisted record before dispatch when the store is supplied. No public API
or live consent was created. The future authenticated HA integration must use this
store; existing trusted internal memory-only callers retain their prior contract.

Six consent cases and all 50 rollout-family tests passed, covering absent consent,
restart, retries, revocation, scope/actor conflict, expiry, storage/clock failure
and revocation after claim with no dispatch. Supervisor adapter regression checks
also passed. Consent authenticating/recording UI remains unimplemented.

Joined review source `8d59713` passed native run `47446621129` on ARM64/AMD64,
including both PostgreSQL jobs. Expanded fixture source `ac29f77` remains tracked
separately by `47446856063`; its pass is not inferred from the earlier run.

### Next runtime publication prepared without changing HA versions

Prepared [0.1.34 / 0.0.12 release record](cloud-candidate-0.1.34.md) for exact source
`3b016bf2bab915deb852dadf254bbf7aa8ff9073`, using the reactions profile and default-off
managed activation. Native run `47447304416` must pass before publication. The
record distinguishes standard images from optional setup/operator artifacts and
spells out activation/rollback limits. HA advertised versions remain 0.1.30/0.0.8;
no auto-update, restart, live grant or permission change is requested or implied.

Native run `47446856063` passed all four jobs on exact source `ac29f77`. Both
architecture jobs specifically passed `Verify protected-file preservation
pipeline`, now including the full joined operator command, actual private files,
key loading, HMAC agreement and cross-collection PID-drift denial. This validates
the expanded synthetic Linux path, not actual HA source provenance or cleanup.

Read-only compatibility observation: installed Core reports `2026.12.0`. Official
tag commit `7574142344f54a1d052918c7ecb7c5172f2a7dcb` confirms the adapter's
admin-only `supervisor/api` contract and `probatio` usage. Detailed pinned sources
are recorded in the installation design. No configuration or permission changed;
this is source compatibility evidence, not actual custom-panel acceptance.

### Exact-source candidate publication started

Native run `47447304416` completed successfully on exact source
`3b016bf2bab915deb852dadf254bbf7aa8ff9073`, with both architecture and PostgreSQL
jobs passing. Publication run `47448013448` was dispatched for accounts 0.1.34,
gateway 0.0.12 and reactions=true. Track that same run to completion, then verify
all index/platform/config/layer hashes independently before adding catalog entries.
HA versions remain 0.1.30/0.0.8. No deployment or live scope is authorized by this.

### Candidate publication and independent verification complete

Publication `47448013448` succeeded for all six platform images and all three
indexes, using source `3b016bf2bab915deb852dadf254bbf7aa8ff9073`. Independent anonymous
verification streamed every unique layer and checked all manifest/config/layer
sizes and hashes, labels, architecture membership and index response digests.
Accounts 0.1.34 / gateway 0.0.12 are now in the reviewed artifact catalog, with
all index, platform and configuration digests in the release note.

After adding the fifth reviewed bundle, full local regression ran 652 tests:
651 passed, one Linux-only skip. README, current-status table, independent queue
and acceptance handoff now identify the new published candidate. No HA version
metadata, deployment, permissions or live grants changed. Managed activation
remains default-off; optional UI and operator integrations are not installed.

### Admin controller joined to durable consent and rollout

Added a server-owned controller with redacted review/status and exact-bound
approve/revoke/advance/reconcile actions. Browser payloads cannot supply actor,
window, recovery or health fields; the future authenticated Core handler must
supply the actor separately. Durable consent is mandatory in this controller;
review and approval never submit a Supervisor operation. No endpoint is registered.

Six controller cases cover malformed/foreign scope, private-field redaction,
restart continuity, revocation, storage failure and lost-receipt retry without a
second submission. All 56 rollout-family tests passed. This is newer operator
source, not a change to published runtime images or live HA permissions.

### Actual HA admin command bridge candidate prepared

Added an uninstalled six-command bridge using the pinned HA 2026.12 decorators
and executor API. Read actions require active human admin access; writes also
require the owner. Server-derived actor identity and exact request fields are
bound to the existing durable controller. No startup hook or live endpoint exists.
A dedicated two-architecture workflow will exercise the bridge in the official
Core 2026.12.0 image with no network and synthetic Supervisor operations. Local
syntax checks passed; native HA fixture results remain required.

### Pinned Core bridge acceptance passed

`47449425387` completed successfully on AMD64 and ARM64, source `fac76b4`.
Both official Core 2026.12.0 containers emitted the explicit admin bridge PASS
marker. Real HA decorators/schema registration/thread execution were exercised
with real journal/controller consent and synthetic connection/backend objects.
No live HA command was registered and no actual WebSocket session was tested.
Next integration work remains the trusted collector/bootstrap connection and
frontend consent/status interaction, followed by approved live acceptance.

### Bound browser coordinator client implemented

Added a fixed-command client for explicit review/status and bound maintenance
actions. It validates server scope/state, sends no browser identity or provider
flags, checks current owner/connection/window and never automatically retries.
An uncertain dispatched write leaves that client read-only; refresh cannot clear
that latch and late replies cannot restore write access. Closing suppresses
pending output without pretending to cancel accepted server work.

All 14 JavaScript tests passed (six coordinator, eight inventory). The module is
not yet wired to visible controls or deployed; it changes neither HA nor Dot tools.

### Visible maintenance review/consent controls verified locally

Added default-disabled maintenance controls to the custom panel: explicit plan
review, UTC scope, owner checkbox approval, separate one-step execution, revoke
and uncertain-outcome recheck. No automatic action follows approval. Stable DOM
lifecycle preserves uncertainty across refresh/reconnect and suppresses late
results. Bundle generation now includes all transitive frontend modules while
leaving coordinator controls disabled in its default snippet.

Local browser tests passed at desktop/mobile widths for explicit interaction,
owner gating, failure and connection-loss behavior; screenshots were visually
inspected with no horizontal overflow. Fourteen JS and three packaging tests pass.
The only browser console error was the synthetic fixture's absent favicon.
No HA server registration, deployment, permission or WhatsApp operation occurred.


### Authenticated Core WebSocket acceptance passed

Native run [47451566011](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47451566011)
passed AMD64 and ARM64 on source `97df3e07d55f90070c33b582ad3a865aa8f1f141`.
The pinned official Core 2026.12.0 container now exercises a real loopback HTTP
upgrade, auth_required/token/auth_ok exchange, HA users and ActiveConnection
command dispatch. Member reads and non-owner admin approval are denied; the owner
can approve and the journal records the authenticated HA user ID. Forged actor
arguments are rejected. Durable revocation, executor-thread dispatch and uncertain
submission retry without duplicate submission pass through the wire.

The fixture uses a minimal aiohttp application and synthetic rollout adapter;
it does not bootstrap the full integration, exercise browser-to-HA deployment,
access WhatsApp or verify trusted collector channels. Ephemeral credentials stay
inside the isolated no-external-network container. Core schema validation may echo
rejected client input; private server data remains separately checked for redaction.
The initial fixture failures were missing registry initialization and confusing a
client-supplied sentinel with server-private data; corrected runs retained actual
authentication and server privacy assertions. No live HA configuration changed.


### Bridge shutdown/drain verified

The uninstalled command bridge now returns an async stop hook that closes
admission, unregisters only its own commands and drains executor work before
backend resources may close. Worker completion remains observable when a handler
or shutdown waiter is cancelled. It does not cancel or retry Supervisor work.

Native run `47452127613` passed on source `d83b0322fe0af51862140f7e0820646029b2253e`
for AMD64 and ARM64. Both logs include lifecycle and authenticated-session PASS
markers. Tests hold a worker open, cancel/repeat the drain wait, reject a late
handler and preserve an unrelated replacement registration. Integration bootstrap
and trusted provider packaging remain open; this is not a deployed unload test.
No live configuration, WhatsApp activity or notifications occurred.

### Account-health transport prepared for operator evidence

Added an opt-in, empty-argument connection_status-only transport using the
existing authenticated bounded HTTPS MCP session. It validates boolean status,
discards private metadata and preserves unhealthy states without inferring
cloud/media/recipient readiness. No startup wiring, tool registration, credentials,
permissions or HA versions changed. Nine local transport tests passed.

The A/B real Go TLS fixture now exercises this client and wrong-bearer denial.
Local Go execution could not start because the executable is unavailable; native
workflow verification remains required. Trusted observation-provider integration
and independent live health acceptance remain unfinished.

Native run `47452778749` was dispatched on exact source
`88e436f7a79ff5f3d8e3984663e7fdeef015eae7` with reactions=true and
large_payload=false. Track this run to completion and inspect the A/B real Go
MCP/TLS health fixture before claiming native acceptance. No image publication
or deployment is part of this run.

### Health metadata joined to read-only installation review

The review command now optionally constructs separate A/B connection-health
transports from explicit private bindings. Probes run between the existing
repeated image/inventory/preservation collections; restarts, drift, malformed
responses, errors and deadline overruns reject the entire report. Eleven focused
review/CLI tests pass. Unhealthy states are returned explicitly; broad health,
recovery and execution flags remain false. The native preservation fixture now
mounts the exact gateway transport source read-only for this new dependency.

This newer joined source is not covered by the running `47452778749` workflow,
which validates the preceding standalone probe commit. Full local regression is
running; later native verification is required. No live probe, configuration,
permission, deployment or notification has occurred.

Joined-health local regression passed: **664 tests, 663 passed and one Linux-only
skip**. The subsequent native-fixture expansion adds the optional health binding
to actual Linux private-file/HMAC review, with synthetic endpoint responses and
one disconnected account. The pinned-Core workflow now runs this operator fixture
as a second isolated step; this avoids rebuilding unchanged account images.
Native results for this newer source remain pending.


### Account-health native verification complete

Standalone probe source `88e436f7a79ff5f3d8e3984663e7fdeef015eae7` passed all four
jobs in `47452778749`, including the A/B real Go MCP/TLS health checks on AMD64 and
ARM64, both PostgreSQL suites and candidate builds. This run did not publish or
install images. Its Python suite ran 662 tests; the newer joined-review source
passed 664 locally (663 passed, one Linux-only skip).

Joined-review source `cd913dde26689a1c218960c2591f27fa77376b46` passed both jobs in
`47453319637`. Each log contains authenticated bridge/lifecycle PASS markers and
private-file preservation/running-identity/health-composition PASS. The latter
uses actual Linux private files and key handling, with synthetic transport
responses. This establishes composition, not deployed source provenance or live
account identity. Trusted executor observation/preflight and approved deployment
remain open. No HA changes, live probes, credentials or notifications involved.

### Ambiguous upstream responses rejected

Health-probe regression demonstrated that the shared default JSON decoder accepted
duplicate fields (including conflicting connected states), NaN literals and
floating-point RPC IDs matching integer requests. Five negative cases failed
before the fix. The shared JSON/SSE decoder now rejects duplicate keys recursively,
NaN/Infinity literals and mismatched ID types; JSON is decoded explicitly as UTF-8.
Tests also ensure malformed initialization cannot proceed to tool dispatch and
no automatic tool retry occurs. This affects unpublished source only; HA versions
and permissions remain unchanged. Final full/local and native results follow.

Parser-change full regression passed: **665 tests, 664 passed and one Linux-only
skip**. The final ten-test transport suite also passed after adding the explicit
no-extra-dispatch assertion. Native loopback TLS checks are prepared in the pinned
Core workflow, alongside bridge lifecycle and private review composition.


Strict-parser native acceptance passed in `47454220553` on exact source
`687b208dd9147a2fad280228d8d01df4f4b93dc2`: both AMD64 and ARM64 completed
all ten loopback TLS tests, including ambiguous JSON/ID rejection, plus the
existing authenticated bridge/lifecycle and private-review composition checks.
The initial run `47453985615` failed before TLS execution because the official
Core image has no openssl executable. The test harness now generates disposable
certificates on the CI runner, mounts them read-only, and removes them on exit;
no production TLS validation was bypassed and no credentials were exposed.
Published/installed versions remain unchanged. Trusted backend integration and
approved production acceptance remain open.

### Bound backup coverage review implemented

Official Supervisor backup API research confirmed per-app version coverage and
per-location protection/size metadata, distinct from archive/restore usability.
Added an exact-backup GET-only transport and two-read metadata collector with
explicit baseline role/version bindings and creation bounds. It rejects missing,
duplicate or wrong apps, unavailable copies, malformed dates/types, drift and
collection-clock failures. Reports omit raw names and mark archive integrity,
recovery, source authentication and execution unverified.

Five focused backup tests passed. This is an operator library, not a newly enabled
preflight or installed HA integration. Actual archive verification and approved
recovery tests remain required. No backup reads or changes were made on HA.

All 32 existing Supervisor protocol/transport/preservation/adapter tests also
passed after the new read-only transport was added. No native or live backup
acceptance is claimed by these local tests.

### Backup archive format conformance prepared

Pinned Supervisor source `0097bc7` uses SecureTar 2026.10.0 (also pinned by Core
2026.12.0). Source inspection establishes a plain outer tar and separate inner
component archives. Supervisor's password check opens one member; a metadata-only
backup is accepted there. Our recovery requirement must instead verify all three
bound app archives and distinguish legacy v2 from authenticated v3 protection.

Added a synthetic pinned-library conformance fixture for plain/v2/v3 compressed
and uncompressed three-app payloads, wrong passwords and a corrupted/truncated
second member. It checks independent payload hashes and temporary fixture cleanup.
Syntax checks pass; native results are pending. This is format evidence, not an
implemented production verifier, live backup read or restore acceptance.


Archive conformance native run `47455391260` passed both architectures on exact
source `95295a28abf8937830f922f96c36e06b42030f83`. Both logs contain the explicit
SecureTar PASS marker for all six plain/v2/v3 compression combinations, independent
payload hashes, wrong passwords, second-member corruption/truncation and fixture
cleanup. Corrupted/truncated v3 second members still passed password-only checks
while full validation returned false; the first and third remained valid.

This establishes why production verification must consume every required member
and cannot promote a first-member/password check to recovery readiness. The
resource-bounded production verifier, real backup provenance and approved restore
acceptance remain unfinished. Existing bridge, private-review and TLS checks also
passed in that run. No deployed configuration or live backup access changed.

### Bound archive verifier core implemented

Added a private-file verifier using the pinned SecureTar library, expected archive
hash and exact three-app metadata bindings. It validates every required inner
archive through EOF/trailers without plaintext extraction, rejects unsafe and
ambiguous members, distinguishes authenticated v3 from legacy/plain data, and
checks input/hash/identity stability. Byte/member/cooperative-time limits reject
oversized or slow reads; an isolated worker with hard limits remains necessary.

Expanded the native format fixture to exercise the actual verifier across all
six supported fixture profiles, wrong passwords, corrupted/truncated ciphertext,
bad hashes, unsafe/missing/duplicate members, input permissions and limits. Local
syntax checks pass; this core has not yet passed native execution. It has no live
entrypoint, credentials, download, restore or execution authority.


### Archive verifier native acceptance passed

Initial verifier runs `47456100059` and `47456333620` exposed a missing file-interface
`seekable()` method when rewinding an encrypted inner member after header reading.
Added delegation and a local tar-member rewind regression. Run `47456550920` then
passed both architectures on `aa24068`.

Final run `47456701377` passed on exact source
`daf848a292edad7e74a6bc60a62bf0a367b074f4`, including additional wrong-version and
sparse-entry rejection. Both logs include actual verifier and pinned-format PASS
markers: six plain/v2/v3/compression profiles; complete payload/trailer reads;
password, corruption/truncation, metadata/member, private-file/hash and size/time
failures; no extracted plaintext files. Existing bridge, review and TLS steps pass.

The verifier core is implemented and tested, but hard process resource limits,
trusted acquisition/key input, preflight evidence binding and approved live restore
acceptance remain unfinished. No installed version, credential, permission, backup
or WhatsApp operation was changed, and no notifications were sent.

### Backup verification process boundary candidate

Added `cloud_backup_worker.py` without installing it or touching live HA. The
worker keeps secrets off command lines/environment/files, bounds IPC and imposes
CPU, address-space and wall limits around the existing verifier. Local process
failure tests pass. Native CI now exercises all six archive profiles through the
worker plus actual Linux resource exhaustion. Native results are pending; trusted
acquisition and restore evidence remain separate unfinished requirements. Existing
apps, tunnels, permissions and advertised versions remain unchanged. No HA
notifications were sent, per the owner's instruction.

Native acceptance for the backup process boundary: `47457382966` passed on
`c68c46d7fb83e30457dc17c7f730739f71cf78b7` for ARM64 and AMD64. Logs verify
plain/v2/v3 compressed and uncompressed archives return identical evidence through
the resource-limited child, and all five process tests pass, including actual
Linux CPU/memory limits. The existing bridge, joined review and TLS checks also
passed. This closes the worker implementation/testing item; trusted acquisition,
key handling from an approved source, restore usability and live integration
remain unfinished. No production version or runtime configuration changed.

### Exact-copy backup acquisition transport candidate

Added a read-only, fixed-origin download transport for a caller-bound backup and
location. Official Supervisor API/source confirms explicit location selection and
stored-file streaming. Five local loopback tests pass, including malformed
framing, no redirect/retry, wrong size, truncation, header/body deadlines and sink
failure. CI now tests it on both architectures. Private staging/cleanup, repeated
metadata binding and approved key/source handling remain to compose. No real
backup or HA permission was accessed or changed; existing apps stay untouched.

Exact-copy transport native acceptance: run `47457943642` passed on `eb46366`
for both architectures. Five loopback tests per architecture passed, along with
the existing bridge, review, TLS, archive and process-limit checks. Pinned source
review caught and corrected the MIME type to `application/tar`; superseded run
`47457906475` was cancelled. No real Supervisor request, backup download or
permission change occurred. Private staging and cleanup orchestration remain next.

### Backup acquisition composition candidate

Added `cloud_backup_acquisition.py`: protected-copy metadata review, fixed-location
streaming, private 0600 staging, bounded worker verification, metadata recheck and
cleanup before returning evidence. Dedicated 0700 storage is serialized with a
permanent private lock; active work cannot be reaped by another invocation.
Six local tests pass, including partial/failure cleanup, refusal to return success
on cleanup failure and orphan reaping after an actual abrupt subprocess exit.
The native fixture now joins actual HTTP transports, encrypted synthetic archive,
real worker and cleanup. Native evidence is pending. Startup integration, trusted
credentials/key provisioning and usable recovery remain unfinished. No HA access,
new permissions, deployment, production version change or notification occurred.

Acquisition native acceptance: run `47458485374` passed on `84c711b` for ARM64
and AMD64. Both logs confirm HTTP metadata/download -> protected v3 archive ->
real resource-limited worker -> metadata recheck -> private-copy removal, plus
all six cleanup/crash cases. Existing bridge/transport/archive/process tests also
passed. This is synthetic integration evidence only. The startup hook, trusted
operator source/key provisioning and supported recovery evidence remain pending;
no live acquisition, deployment or permission change occurred.

### Backup staging startup gate candidate

Added credential-free orphan reconciliation and the uninstalled bridge's
`async_register_with_staging` entry point. It awaits executor cleanup before
registering commands; cancellation cannot register later or cancel the filesystem
worker. Seven local staging/acquisition tests pass. Native HA fixture now checks
failure, cancellation, successful orphan cleanup and unchanged consent before
running existing authenticated WebSocket/lifecycle tests. Native results pending.
Trusted bootstrap/provisioning and actual HA installation remain unfinished; no
production permissions, images or services changed and no notification was sent.

Startup-gate native acceptance: `47458899422` passed on `0f8ebe5` for ARM64
and AMD64. Both actual HA fixtures confirm failed/cancelled startup exposes no
commands and successful cleanup precedes registration without consent/rollout.
All seven staging tests and existing authentication/lifecycle/acquisition checks
passed. Trusted integration provisioning and installation are still unfinished.
No live HA access or notifications occurred.

### Operator journal storage correction

Reviewing the remaining initializer exposed implicit chmod and missing hard-link
validation in the journal. Regressions reproduced unsafe acceptance; the fix now
requires owner-only 0700 directories and regular owner-owned single-link 0600
lock/database/SQLite sidecar files. Unsafe existing files are left unchanged.
61 rollout-family tests pass locally; native storage checks were added. This is
an operator provisioning prerequisite, not a live permission or deployment change.

Journal storage acceptance: native run `47459352415` passed on `094fcb0` for
ARM64 and AMD64. All eleven journal cases passed, including rejection of unsafe
permissions, hard links, symlinked recovery sidecars and nonregular files without
modifying them. Existing HA/startup/acquisition tests passed. Local evidence is
61 rollout-family plus nine adapter/configuration cases. No live deployment or
permission change occurred. Trusted operator initialization remains unfinished.

### Operator initialization/lifecycle candidate

Added the uninstalled `ha_operator.py` resource owner. It initializes the existing
components from explicit trusted bindings/providers, checks the plan fingerprint,
cleans staging and exposes commands only after success. Initialization performs
no network/provider operations and records no consent. Failed/cancelled startup
and failed registration close journal ownership; unload drains before closure,
with a shielded shared stop task. Native HA tests now exercise these ownership
paths. Results pending. Collector provisioning and approved packaging/deployment
remain unfinished. No live HA operation or notification occurred.

Operator lifecycle native acceptance: `47459744968` passed on `33435dc` for
ARM64 and AMD64, with explicit failure/cancellation ownership, no provider/consent
calls, drain-before-close and repeat-stop PASS markers. Existing startup,
authentication, backup and journal tests also passed. The integration still needs
a tracked barrier for cancelled startup cleanup before executor teardown, plus
trusted collector provisioning and approved deployment. No live changes occurred.

### Operator startup/shutdown barrier candidate

Replaced untracked abandoned-start callbacks with `OperatorManager` ownership of
startup/cleanup tasks and runtimes. Its shielded stop barrier rejects starts,
drains pending initialization and command work, and closes journals before
success. Convenience start/stop entry points share that owner in HA data. Native
HA tests now overlap cancelled/ordinary startup with shutdown and cancelled stop
waiting. Native evidence pending. Integration stop-event/unload wiring and explicit
reload provisioning remain unfinished. No live HA changes or notifications.

Shutdown-barrier native acceptance: `47460124052` passed on `dd4ead6` for
ARM64 and AMD64. Both logs confirm cancelled startup cleanup drains before stop
returns, a cancelled stop waiter can reawait, late starts are denied and ordinary
startup racing shutdown closes without registration. Existing native checks also
passed. Integration unload/stop-event wiring, explicit reload ownership and
trusted collector provisioning remain unfinished. No live deployment occurred.

### HA stop/unload/reload adapter candidate

Added `ha_integration.py` using the official one-shot STOP listener. It reserves
ownership before startup, drains on setup failure/unload, removes listeners only
after successful drain and allows fresh reload only afterward. A shutdown-seen
flag denies reload during Core's later close phase. Pinned Core source confirms
STOP precedes executor closure but has a 100-second stage timeout, so the adapter
cannot claim unlimited/hard cleanup guarantees. A dedicated native fixture tests
real Core shutdown and load/unload races. Results pending. Packaging, trusted
provider configuration and approved live installation remain unfinished.

HA lifecycle native acceptance: `47460544972` passed on `f46e975` for ARM64
and AMD64. Both dedicated fixtures verify setup failure cleanup, duplicate denial,
cancelled unload ownership, fresh reload and journal closure through actual
`HomeAssistant.async_stop`. The existing native suites also passed. This proves
the uninstalled lifecycle adapter, not trusted provider configuration, integration
packaging or live recovery. No production HA change or notification occurred.

### Namespaced operator packaging candidate

Added `build_cloud_operator.py` to package the lifecycle and its local dependency
closure under a private namespace, preserving strict class identity without bare
module pollution in HA. The bundle includes the reviewed catalog and hash maps,
no secrets or account configuration, and has no automatic setup. Two local
packaging tests pass. Native CI now tests the generated lifecycle against actual
Core STOP with conflicting bare imports and a protected-v3 fixture through the
packaged worker. Results pending; this library artifact is not a complete HA
integration or deployment. No live changes or notifications.

Generated-bundle native acceptance: `47461038441` passed on `34d1dee` for ARM64
and AMD64. Both logs confirm isolated package imports against conflicting bare
module names, packaged real-Core STOP lifecycle and the packaged encrypted
archive child worker. Existing native suites also passed. This closes library
bundling verification; trusted provider wiring, complete integration packaging
and approved installation remain unfinished. No live changes or notifications.


### Installed access boundary recheck — December 5, 2026, 01:28 UTC

Read-only HA app metadata confirms accounts 0.1.30 and gateway 0.0.8 are all
started and protected. All three have Supervisor/Core/Docker/full-access flags
false, no privileged capabilities and no host namespace access. A/B auto-update
remains enabled; gateway auto-update is disabled. Advertised repository versions
remain unchanged. This is metadata evidence only, not WhatsApp health acceptance.
No WhatsApp calls, backup access, permissions, options, recipients or tunnels were
changed. No HA notification was sent.

The concrete remaining provider gap is now revalidated against installed state:
current gateway permissions cannot supply privileged host observations, and Core
UI authorization alone does not establish access to app-private state. Continue
with explicit authenticated provider/source design and implementation rather
than implicit privilege expansion or browser-supplied preflight facts. Operator
library/lifecycle packaging remains uninstalled and the full goal remains active.

### Account-provider protocol candidate

Added a separate fixed `observe` protocol for account-owned configuration digest
and maintenance counts. The server binds account/profile/credential; callers send
only a fresh nonce. Strict schema/auth checks precede reader access. Clients reject
wrong account/profile/nonce, replayed responses, stale/time-reversed observations
and promoted authority flags. Raw state, paths and mutation operations are not in
this interface. Seven tests pass locally and on both native architectures in
run `47461835363`, source `00c6fe24e5b95537c14a6b706a23ac7049f5e8a0`. Transport/server
identity, private provisioning and actual readers remain to wire. No listener,
WhatsApp tool or live permissions were added, and no notification was sent.

### Private account observation HTTPS transport candidate

`scripts/cloud_observation_transport.py` supplies the private protocol client
with a fixed HTTPS `/internal/account-observation` route. It requires an explicit
IP endpoint and CA, verifies the certificate/IP against only that CA, accepts only
`observe` plus nonce, and uses a separate caller-supplied observation credential.
It does not discover credentials, follow redirects, retry, use environment proxies
or dispatch WhatsApp/MCP operations. Requests and responses are bounded; exact
JSON response framing, a four-second total network deadline and socket shutdown
cover delayed headers and trickled response bytes. The protocol client still
validates account/profile/nonce/time and keeps all authority flags false.

Seven local loopback TLS tests pass: real protocol round trip, account/profile/token
isolation, malformed framing/no retry, total deadlines including stalled TLS handshakes, untrusted CA/wrong identity,
and invalid configuration/mutation rejection before connection. Native run
`47462546917` passed all seven on amd64 and arm64 for exact source
`aec1809eccc508fd3ce70aad5cd59bd3db62df50`, including the stalled handshake.
This client does not add a production listener, provision keys, wire
account readers or activate any live access. Those remain necessary before the
channel can supply real account observations. No HA settings or advertised app
versions changed; no notification was sent.

### Private observation listener candidate (disabled)

`scripts/cloud_observation_server.py` implements the server side of the private
observation channel. An explicit owner supplies an IP bind address, TLS server
context/certificate and already account-bound `AccountObservationRPC`. Construction
does not bind/listen; `start()` does. Wildcard, public and multicast binds, client
TLS contexts and TLS versions below 1.2 are rejected. There is no default runtime
port, credential discovery, app option, MCP registration or production activation.

The single-request listener bounds concurrent work and uses a two-second network
deadline across TLS handshake, HTTP headers and body. Only the exact observation
POST route with one authorization/content-length/content-type header is accepted;
transfer encoding, compression, Expect, malformed JSON and mutation operations
are rejected. All error bodies are generic and HTTP logging is disabled. Timers
are bound to individual sockets so a previous request cannot abort a later one.

`close()` interrupts stalled network I/O, waits for the serving thread and is
idempotent after success. A trusted reader itself must be bounded: socket shutdown
cannot interrupt Python/filesystem work. If it remains running after two seconds,
close raises and retains ownership; a later close can finish after the reader
returns. It never reports that blocked work stopped or opens a replacement owner.
This library is not a complete deployment or proof of account-state completeness.

Eight local tests pass, including DNS-free startup, an actual server/client TLS round trip, invalid
route/framing/method rejection before reader access, account/token isolation,
stalled TLS/headers, shutdown during handshake and blocked-reader shutdown/retry.
Native run `47463127998` passed all eight on amd64 and arm64 for exact source
`ef515214bbe86fb459ac519a555e75396b2a2f65`. Private credential/certificate
provisioning, runtime reader wiring and approved activation remain outstanding.
No live HA change or notification was made.

### Account-local reader and versioned source boundary

Historical protocol v2 milestone (superseded by current protocol v3 below). Its response contains
`protected_state_digest`, never the full `configuration_digest`; version 1
responses are rejected. This corrects the source boundary before deployment:
account-local evidence cannot supply Supervisor system options. The existing
operator still needs to compose authenticated host metadata with this account
observation before constructing a full preservation snapshot.

`scripts/cloud_account_state_reader.py` implements an actual filesystem and
maintenance reader. Trusted startup supplies a canonical data root, reviewed
artifact digest, explicit feature profile, private HMAC key and the already-owned
`MaintenanceGate` for the same account. It never opens a second SQLite owner or
loads credentials. Its immutable profile digest covers account, artifact,
source-layout inventory, required/optional files, owner IDs and directory policy.
Each call rechecks the root identity, uses the existing protected-file verifier
(two passes, including disabled-but-present optional files), rejects observed
drift and returns a domain-separated account/profile-bound HMAC plus actual gate
counts. It returns no contents, paths, per-file metadata, maintenance IDs or keys.

The gate lock has a 1.5-second acquisition limit and file work has a cooperative
1.5-second budget. These do not interrupt blocked kernel file I/O; the listener's
stop/ownership behavior remains applicable. Matching scans are not an atomic
snapshot, proof of inventory completeness, a recovery test or permission to act.
All protocol authority/completeness flags remain false. The artifact/profile must
still be verified by trusted startup, and runtime UID/root access must be proven
before wiring. Existing app privileges were not changed.

Validation: the local profile-binding test passes; eight real UID 0/65532 file
and SQLite-gate cases require the native Linux container and were skipped on the
Mac. Native run `47463694326` passed all nine reader tests without skips on
amd64 and arm64 for exact source `0e2c4fcbdd22b123b5f781bb2ad33809d6b61493`.
The same run passed the updated version 2 protocol, transport and listener suites,
including rejection of version 1. Tests cover file changes, modes,
optional presence, required-file loss, wrong owners/links, root replacement,
closed/contended gates, two-pass drift, deadlines, live gate counters and separate
Person A/Person B/gateway profiles. No
production keys, listener activation, deployment or HA notifications occurred.

### Remote account/host preservation composition candidate

`scripts/cloud_remote_preservation.py` now joins account v2 observations with
host-owned Supervisor settings through the existing full-snapshot provider and
two-pass collector. Startup must supply exactly Person A, Person B and gateway
bindings, one correctly account-bound observation client per role, an explicitly
authorized host request transport and an operator HMAC key. Bindings are copied;
wrong/missing/shared account assignments fail before network I/O. No credentials
or endpoints are discovered and no host privileges are added to account apps.

Each collection makes six fresh exact app-info reads and six fresh nonce-bound
account observations. The full configuration HMAC includes host options/system
settings plus the account profile and protected-state HMAC. Timestamps, nonces
and maintenance counters are deliberately excluded from this configuration hash:
work activity is not configuration drift or permission to proceed. A bad host
identity fails before contacting its account; any remote failure or observed
change fails the collection without a partial-success report or retry. No local
file contents or host secrets appear in the returned report. Existing false
source-completeness/barrier/authorization flags are preserved; this does not
replace deployed source provenance, quiescence or backup/recovery checks.

Six local collector tests pass, plus seven protocol and four host-snapshot tests.
Native run `47464141681` passed on amd64 and arm64 for exact source
`d0cf8112f13a6e1efcea2f4822b0cf2d66e9dd1b`: six collector tests plus the
combined integration fixture. The native integration fixture uses actual
UID-bound temporary account files, SQLite maintenance gates, TLS listeners and
clients for all three roles; only host app-info responses are simulated. It checks
stable composition, a changed Person A file affecting only that account, drift
rejection, foreign host identity rejection before account I/O, and a foreign
account endpoint refusing the credential. This is synthetic integration evidence,
not live HA or Dot acceptance. Runtime provisioning/wiring remains outstanding;
no deployment, permission change or HA notification occurred.

### Private maintenance status across UIDs (candidate)

`scripts/cloud_maintenance_status.py` adds a separate Linux Unix-socket interface
for the existing maintenance owner. It accepts only `status` plus a fresh nonce,
uses an explicit account-bound credential and checks `SO_PEERCRED` in both
directions. The root reader verifies the configured non-root owner UID before
sending a credential; the server accepts only its configured reader UID. A private
0700 owner directory and 0600 socket are required. No participant admission,
finish, drain, release, restore, account selector or SQLite reopen is provided.

Only normalized phase/active/unknown/completed counters leave the owner. The
response echoes the nonce and bound account, with execution/barrier flags false.
The client validates strict framing/schema, account and nonce under a 750 ms
network deadline, without retries. Server network work has a one-second deadline
and gate-lock acquisition is limited to 500 ms. Stop interrupts connections,
retains ownership if a handler remains running, and unlinks only its own socket
inode; existing sockets are not replaced or recovered automatically.

`AccountStateReader` can now use this bound status client. Across UIDs it reads
fresh status before and after the two file scans, rejects observed counter/phase
drift, and never claims an atomic cross-process lock. The existing direct-owner
path remains available. The 1.5-second cooperative reader budget still applies;
blocked filesystem operations cannot be forcibly interrupted by socket shutdown.
No existing UID, file permission or participant credential is changed.

Validation: three local protocol tests pass; six Linux socket cases are skipped
on Mac. Native run `47464757883` passed all nine status tests and the cross-UID
fixture on amd64 and arm64 for exact source
`7918c3588282f773f3eff2d3d3442d479e9fdb5b`. Existing protocol/listener/composition
checks also pass. The native fixture runs a real maintenance child as UID/GID
65532 for each account and gateway, verifies it cannot read root-owned private
files, and queries it from a root file reader. It also checks preserved 0600
secret ownership, rejection of a second gate owner/wrong server UID and failure
after the status owner stops. No runtime provisioning/startup activation or live
HA access has occurred, and no notifications were sent.

### Explicit status provisioning and daemon lifecycle candidate

`scripts/cloud_maintenance_status_config.py` now provisions a separate status
credential in a newly claimed owner-private 0700 directory, with an exclusive
0600 `credentials.json`. Provisioning returns no credential, does not create a
maintenance gate and never overwrites or repairs existing/partial state. Loading
requires exact account/owner/schema, private modes, a regular single-link file,
no symlink following and unchanged file/root identity. Only trusted internal
callers receive the private binding; it must not be logged or returned to Dot.

The maintenance daemon accepts optional `--status-directory`; absent means no
status listener and no credential discovery. With it, the pre-provisioned service
must start before readiness. Status requests stop before the existing gate owner
is closed. Failure to load/start does not report readiness or create credentials.
`MaintenanceChild` can forward the explicit directory as a separate argv value;
no credential is placed in argv or environment. Existing account launch options
still omit this flag, so neither account is automatically activated. A/B candidate
assembly now copies all required modules; both isolated daemon import/help checks
pass. No advertised image version, HA options or installed app changed.

Local validation: four configuration tests, seven daemon tests (one Linux-only
case skipped), eleven child-supervision tests and isolated A/B assembly imports
pass. Native run `47465640941` passed on amd64 and arm64 for exact source
`59f17d0cf0794f6e112438c812042679a4b81106`: four configuration tests, all eight
daemon tests without skips and the provisioned cross-UID fixture. That fixture provisions separate
credentials as UID 65532 and uses the actual maintenance daemon lifecycle rather
than constructing only a stand-alone status socket. Native checks also cover
optional status readiness/shutdown for both accounts. Parent/root observation
service setup, protected inventory coverage for its new private configuration,
operator endpoint provisioning and approved activation remain outstanding.
No live credentials were created and no HA notifications were sent.

### Provisioned root HTTPS observation service candidate

`scripts/cloud_observation_service.py` provides explicit root-service setup from
fixed account-data paths. `cloud-observation/` must be root-owned 0700 and contain
root-owned 0600 single-link `service.json`, `tls-cert.pem`, `tls-key.pem` and a
32-byte `preservation.key`. The JSON has exactly version/account/bind_host/
bind_port/token; the listener requires an explicit nonzero port and private IP.
Status binding comes only from `cloud-maintenance/observation/credentials.json`,
owned by UID 65532 and authorizing root UID 0; reuse of the HTTPS token for status
is rejected. No files, credentials, keys or certificates are generated or repaired.

Setup verifies file identity/contents around TLS loading, validates the declared
file inventory and queries the live status owner before opening HTTPS. Caller
supplies the reviewed artifact and feature bindings. The returned service owns
shutdown and reports its profile/address, never secrets or rollout permission.
All five new private configuration/key/status paths are included in account and
gateway preservation inventories, including optional-but-present material while
the listener is disabled. Standalone A/B candidate service imports pass.

A restart regression reproduced failure to rebind after a completed connection.
The TCP listener now uses address reuse for TIME_WAIT recovery without enabling
SO_REUSEPORT. Tests require both rejection of a second live owner and immediate
replacement after the first closes. No Unix-socket replacement rule changed.

Local validation passed three inventory, seven file-verifier and nine listener
checks. Native run `47467041961` passed on amd64 and arm64 for exact source
`95bb6b8bd83593e1ebab731500f59ab74c1b06d1`, including the nine listener cases
and the provisioned service fixture. That fixture provisions only
synthetic temporary material, uses the real UID 65532 maintenance daemon and the
root HTTPS setup for Person A, Person B and gateway, verifies TLS round trips and
same-port restart, rejects bad/missing/public configuration and password-protected
TLS keys without interactive prompts, and proves no material was created or repaired. It is not live HA activation. Account startup flags,
root child supervision and operator provisioning still remain to wire. No live
HA changes or notifications occurred.

### Artifact authentication versus preservation equality — protocol v3

A regression reproduced false configuration drift when only the authenticated
software profile changed. The fix separates those meanings. Current observation
wire protocol is **3**, rejecting versions 1 and 2. `profile_digest` still binds
account, reviewed artifact, inventory and directory/owner policy, and every client
still rejects an unexpected software profile. New `inventory_digest` binds the
same public source layout/policy excluding the artifact. The protected-state HMAC
now binds account, inventory digest and actual file fingerprints with a new v2
HMAC domain; it excludes the artifact-bound profile. Host composition includes
the inventory and protected-state digests, not the software profile. Thus a
software-only change preserves configuration equality, while files, owner/mode,
keys, inventory or host settings changes still alter it or fail collection.

`observation_profile()` derives expected public profile/inventory bindings from
reviewed inputs without filesystem access, credentials or a live response. An
operator must supply the expected target artifact/profile independently; it must
not accept whatever profile the remote server advertises. Equal preservation
hashes are not evidence that the new software identity is approved. Inventory
coverage changes still require review and may require a new comparison baseline;
old v2 reports are not silently treated as comparable v3 evidence. All authority,
completeness and maintenance-barrier flags remain false.

Validation: the new local collector regression failed before the fix and passes
after it. Eight collector, seven protocol, sixteen TLS/client/listener and four
public-inventory cases pass locally. Real UID-bound reader tests remain native
only on this Mac. Native run `47467613565` passed on amd64 and arm64 at
exact source `5ec3f473941db83e03dde7f2b336080388533c85`, including all ten
reader and eight collector cases, the root service and cross-UID owner fixtures.
The integration fixture
replaces each synthetic TLS server with a different reviewed artifact binding,
rejects the old client profile, connects with an independently derived new profile
and requires identical full configuration fingerprints for all three roles.
Existing file/inventory drift and account-isolation checks remain in place. This
is synthetic acceptance, not a deployed image upgrade. No HA changes, permission
changes, cloud-plugin refresh or notifications occurred.

### Observation lifecycle supervision hooks

The private listener now exposes a lifecycle-only `check()`: unstarted, closed,
stopping and unexpectedly exited threads fail with a generic error. Unexpected
listener exceptions are contained rather than printed with private details.
This check does not verify source health, WhatsApp connectivity or permission.
The root service forwards it. Optional managed-runtime observation hooks poll
it alongside existing dependencies and stop the reader before stopping the
maintenance/status owner. Reader close failure prevents clean worker
acknowledgement and ownership release while other shutdown paths are attempted.

Ten listener, ten managed-runtime and five existing entrypoint tests pass locally.
Native run `47468245242` passed on amd64 and arm64 at exact source
`55a59783b0149c61c1250d327b38eec4bbafd8f3`: ten listener and ten managed-runtime
cases plus the real provisioned root service fixture passed on each architecture.
Hooks are not activated in account startup; reviewed
image binding, explicit configuration/provisioning and deployed acceptance remain.
No installed versions, live integrations, permissions or notifications changed.

### Explicit account observation startup binding

The assembled Person A/B candidate entrypoint now accepts a keyword-only trusted
launcher argument `main(observation_binding=...)`. Ordinary script execution
calls `main()` and remains disabled. This is an internal launcher interface, not
an MCP tool, new public HA option, environment fallback or permission grant.

Binding schema: exactly `version: 1`, `account: person-a|person-b`,
`artifact_digest: <64 lowercase hex>`, and `features` with all eight boolean
inventory fields (`generated_token`, `tls`, `cloud`, `download`, `media`,
`archive`, `managed`, `publisher`). The account and feature dictionary must match
the effective startup state after existing provisioning, and managed mode must
be enabled. Booleans are validated strictly. The launcher must independently
verify the artifact; this argument cannot attest its own running image. No
artifact binding is written into preserved options or credentials.

When explicitly bound, the existing maintenance child receives the fixed private
status directory. The root observer starts after ordinary configuration/TLS setup
and before the runtime wait, reads only already-provisioned material, participates
in dependency checks and closes before its status owner. Startup or runtime
failure invokes coordinated cleanup and prevents clean ownership release. No
credentials, files or permissions are created or repaired by this observer path.

Four binding tests, six assembled-entrypoint tests (covering both accounts and
observer startup/runtime failures), and ten runtime tests pass locally. Four
release-configuration and seven provisioning regression cases also pass locally.
Native run `47468674010`, exact source
`e0f96008c298facb992bc92e00c147c35a7d14af`, passed on amd64 and arm64, including
all four binding/six assembled-entrypoint cases and the real root service fixture.
The assembled entrypoint tests use controlled child/service doubles; the separate
root service fixture exercises real TLS and cross-UID status, not a deployed app.
A trusted installer/launcher and root private provisioning
still need wiring and acceptance; this change does not activate deployed accounts
or complete the end-to-end installation. Gateway startup remains separate work.

### Gateway lifecycle-only maintenance profile

The gateway can now explicitly provision/open an empty participant roster. Empty
rosters remain rejected for Person A/B. `component_roles(gateway=True)` and the
maintenance daemon/child `--gateway` profile reject account capabilities and
require the gateway account binding. This creates no account participant tokens
or request-admission sockets. It uses the existing durable supervision ticket to
track parent responsibility; only a confirmed stopped runtime can finish that
ticket. An unconfirmed exit retains unknown work and cannot authorize reuse.
A held phase alone does not prove absence of unresolved work.

This is lifecycle accounting, not per-request tunnel/WhatsApp coverage. The
controller still reports `coverage_verified=false`; observation authority and
barrier flags remain false. The actual gateway parent has not yet adopted the
profile. Its existing tunnel startup, credentials and installed container remain
unchanged. The gateway protected inventory now includes optional-but-present
`cloud-maintenance/complete.json`; this inventory change requires a reviewed
baseline transition rather than treating old/new coverage hashes as equal.

Local validation: thirteen child-supervision tests (including actual gateway
subprocess clean/unconfirmed shutdown), seven provisioning, ten controller and
four inventory cases pass. The eight-case daemon suite has seven local passes
and one Linux-only skip on Mac. Native run `47469168532` passed on amd64/arm64,
exact source `15b83614c3a8f98890f7edc0e4a4cd0bba5b1b95`, including all thirteen
supervision, seven provisioning, ten controller, four inventory and eight daemon
cases. Real cross-UID and root TLS fixtures now use the empty gateway profile
for the non-root status owner and passed on both architectures.
Explicit initialization is still
required; ordinary startup never provisions or repairs state.

### Gateway observation startup integration

The assembled gateway now accepts `main(observation_binding=...)`, using the same
strict version/account/artifact schema as account startup and exactly empty
`features` for `gateway`. The default call remains disabled. A supplied binding
is validated before route startup. It starts the pre-provisioned lifecycle owner
as UID/GID 65532 using Python's Linux process identity controls (no Debian
`su-exec` dependency), with supplementary groups cleared, a minimal environment
and private umask; the root observer then starts before pilot/tunnel children.
No credentials are passed in command arguments and no files are provisioned.

The parent checks observation ownership alongside route processes. Explicit
managed shutdown attempts every child and the optional panel, closes the reader
before its status owner, and acknowledges stopped workers only after all exits
are confirmed clean. Timeout/forced exit, nonzero exit, observer failure, parent
failure or lost acknowledgement retains uncertainty. Resource cleanup is not
explicitly performed through the managed path after an uncertain shutdown.
This is lifecycle evidence, not downstream WhatsApp outcome reconciliation.
Both panel and non-panel candidate paths are wired; ordinary installed startup
and tunnel identities are untouched.

Local tests pass: four assembled gateway/panel cases, three observation lifecycle
cases, five binding cases and thirteen maintenance-supervision cases. Native
run `47470220219` passed on amd64/arm64 at exact source
`8df2e4007fbff552a85a94d4046d4cc1b42074b6`. The fixture uses actual assembled modules, root TLS
service, UID 65532 maintenance child, a harmless real worker, and ledger inspection
after clean shutdown. It uses synthetic data only; no real tunnel or WhatsApp.
The trusted installer/launcher, provisioning and live acceptance remain required.

Native gateway startup exposed a real protocol mismatch: the maintenance gate
permits a supervision ticket while admission is held, but the observation
validator rejected any held state with active/unknown counts. The new regression
failed before the fix. Observation now preserves these counts without granting
barrier or execution authority; ordinary account admission remains denied.
Eight protocol tests and four local status tests pass (seven status cases require
Linux). The first native attempts `47469751145` and `47469978064` did not pass;
corrected native run `47470220219` passed on both architectures, including eight
protocol and all eleven status cases plus the assembled gateway fixture. This fix also applies to held account
startup, not only gateway startup. No grant or gate-release behavior changed.

### Explicit root observation provisioning

`scripts/cloud_observation_provision.py` now provides
`initialize_observation(data_root, account, bind_host=..., bind_port=...,
certificate=<PEM bytes>, private_key=<PEM bytes>)` for trusted installer use.
It requires root, a canonical root-owned data directory without group/other
write access, a private literal IP and an explicit nonzero port. It exclusively
creates `cloud-observation/` mode 0700; all four files are root-owned mode 0600.
It returns no credentials and starts no process, socket, grant or gate operation.

The installer supplies reviewed certificate/key bytes. An in-memory client/server
TLS handshake validates key matching, chain/validity and the exact IP identity
without DNS, network access or system trust roots. Encrypted keys cannot trigger
password prompts. After validation it generates an independent 32-byte
preservation key and HTTP token; `service.json` is written last. Writes and
parent directories are synchronized. Existing complete or partial directories
are refused without overwrite, repair, deletion or key rotation. Failed partial
material remains private for explicit review; it is not retried as fresh setup.
Provisioning does not distribute the operator credential/CA binding or attest the
running image; those installer steps remain separate.

Local non-root denial and actual in-memory TLS/IP tests pass; five root-only
cases passed natively in run `47470652228` on amd64 and arm64, exact source
`4bf57e520d749b707f2f1b540cad41db1cf53b6d`: all seven provisioning cases and the
assembled gateway composition passed. The gateway native fixture now uses this
initializer rather than hand-writing its root observation
configuration, then exercises the existing real TLS/status/lifecycle path.
No live Home Assistant files or credentials were created or changed.

### Private operator observation-client bindings

`scripts/cloud_observation_clients.py` provides explicit initialization and loading
of the operator's root-private client binding directory. `initialize_client_bindings`
exclusively creates it under a canonical root-owned 0700 parent, writes a new
32-byte preservation HMAC key and `clients.json` as 0600 files, and returns no
credentials. Existing or partial state is never overwritten. Its input contains
exactly Person A, Person B and gateway, each with a private literal-IP HTTPS URL
and explicit port, CA PEM and independent token. Duplicate destinations/tokens,
public IPs, extra fields and invalid TLS bindings are refused. The entire JSON
file is bounded to 16 KiB, including CA material; larger certificate chains need
an explicitly reviewed format change rather than truncation.

`open_preservation_collector(directory, request, host_bindings, expected_profiles)`
verifies root ownership, file modes, single-link regular files, stable reads and
exact schema, then constructs the existing remote collector. Expected software
profiles remain separate trusted startup inputs and are not accepted from the
credential file. Constructing clients performs no host or endpoint requests.
The collector still reports unverified source completeness and false authorization
flags; these files do not attest a running image or approve an operation.

The native TLS composition fixture now initializes and reloads these private
bindings, preserves the same HMAC key across reviewed artifact-profile changes,
and retains drift/isolation/redaction checks. One local non-root rejection test
passes. Native run `47471199398` passed all five cases and full three-role TLS
composition on amd64 and arm64, exact source
`fdc3d9d121873545d18fefe586ed64ae9137a2d2`, including artifact-only preservation,
stale-profile denial, drift, isolation and redaction.
Wiring these files into the installer transaction and HA operator lifecycle remains
open; no live credentials, HA files, plugin settings or permissions changed.

### Operator STOP listener ownership correction

Review of native run `47471199398` found Core logging
`ValueError: list.remove(x): x not in list` during STOP on both architectures,
even though the former test's journal-closure assertions passed. The operator
registered a one-shot listener, which Core removed before callback execution,
then attempted to unsubscribe it again during owned unload. The integration now
uses a regular listener whose removal belongs exclusively to the existing shared
unload task. Repeated callbacks await that task; reload/stop admission rules are
unchanged. This avoids double removal while retaining explicit manual unload.

The native real-Core fixture now fails on any Core ERROR during the stop sequence,
in addition to verifying journal closure, cancellation barriers and reload rules.
The same fixture exercises the isolated packaged operator. Two local bundle tests
and syntax checks pass. Corrected native run `47471579082` passed direct and
packaged real-Core STOP acceptance on amd64/arm64, exact source
`04c1b3af11e19c40c0b612bca13ad9f7782d4145`. The new Core ERROR assertion passed
and the previous duplicate-removal traceback is absent from both native logs.
Historical passes prove their stated closure assertions, not absence of this previously unchecked
Core error. No deployed HA integration or running app was changed.

### Installation review using remote observation bindings

The existing `scripts/cloud_review_installation.py` command can now construct its
preservation provider from the private operator binding files, alongside the
existing Supervisor inventory, running-image inspection and optional account
health probes. This connects remote account-local file observations to the same
review composition; it does not convert review output into executor authority.

Private JSON stdin has two mutually exclusive preservation modes. Both use
`supervisor_token`, exact `bindings`, `docker`, `platform`, `expected_bundles` and
`target_bundle`, with optional `account_health` as previously documented. Local
mode retains `roots`, `features`, `key_directory`, `traversable_directories`.
Remote mode replaces those four fields with exactly:

```json
{
  "observation_clients": {
    "directory": "/private/operator-observation",
    "expected_profiles": {
      "person-a": "<independently reviewed 64-hex profile>",
      "person-b": "<independently reviewed 64-hex profile>",
      "gateway": "<independently reviewed 64-hex profile>"
    }
  }
}
```

This fragment is not a complete executable request. The operator binding directory
must already be explicitly provisioned; expected profiles come from reviewed
artifact/layout inputs, never a server response. Remote mode does not load local
account roots or the local-mode HMAC key. Binding-load failure stops review with
a generic redacted error and no local fallback. Repeated preservation checks use
fresh endpoint calls through the existing collector. Mixed/extra mode fields are
rejected before transport construction. Input remains private and bounded to
32 KiB; output remains review evidence with execution unauthorized.

Four command cases and nine review-composition cases pass locally, including
legacy-mode compatibility, remote wiring, repeated checks, mixed-mode rejection
and redacted failure without fallback. Native run `47472003467` passed these
four command and nine review cases on amd64/arm64, exact source
`2e0980b6b425e597c15a1e4cbd171454520e02a7`, alongside the existing real TLS
composition and Core lifecycle fixtures. The command tests use controlled provider
doubles; they are not a live Supervisor or WhatsApp review. This is
an explicit operator command, not an installed HA config entry or a Dot tool;
installer transaction, trusted launch configuration and live acceptance remain.

### Authenticated fresh installation inspection

The candidate HA bridge adds read-only `whatsapp_cloud_setup/inspect` alongside
`review` and `status`. Its JSON arguments are exactly HA's `id` and command `type`;
account bindings, image expectations, paths, credentials and provider evidence
cannot be supplied by a browser request. The same authenticated administrator,
active-user and non-system-user restrictions apply as other reads. Write commands
retain owner-only restrictions. An unconfigured inspection provider returns a
generic unavailable error; it never falls back to supplied data or legacy access.

Trusted operator startup may receive an already constructed
`RemoteInstallationInspection` through the optional `inspection` argument. Create
it in an executor from explicit transports, private endpoint binding directory,
reviewed profiles and image/host bindings. Construction performs no remote reads;
each call uses the existing bracketed installation review. The HA initializer
requires that exact provider type. The provider and reachable dependencies are
included in the namespaced operator bundle, without automatic setup or activation.

Inspection runs in the existing executor/drain lifecycle under the journal lock.
It accepts only fresh, bounded review evidence with execution unauthorized and
returns generic component labels, installed/store versions, availability, and
`configuration_matches_review`. It omits slugs, credentials, file paths, raw
configuration digests, image bindings and provider extras. A match only compares
the current digest to the bound proposal; it does not assert completeness,
recovery, quiescence, live cloud acceptance or permission to update. Inspection
never records consent, modifies the proposal or advances a rollout.

Local provider, admin-controller and bundle tests pass (2, 7 and 2 cases). Native
run `47472784708` passed on amd64/arm64, exact source
`a00b79d7bcbe2ad66c65d26f6bdaf7c1655d44ad`, including real HA WebSocket access,
provider/admin tests and the isolated packaged operator. The first run
`47472618359` exposed a missing read-only CI source mount for the newly reachable
local queue dependency; the corrected mount retains namespaced packaging rather
than relying on a bare external module. The real HA WebSocket fixture tests configured and
unconfigured inspection, administrator/member access, argument rejection and
no provider execution for rejected callers. Existing operator shutdown draining
also covers this command. No live HA command or plugin was registered.

### Client coordination for fresh inspection

The setup coordinator now exposes `inspect()` as its seventh fixed command. A
current proposal review is required before sending it, but owner/write permission
is not required. It sends only the fixed command type. The server summary now
includes the bound `plan_fingerprint` and returns components in canonical Person
A, Person B, gateway order. The coordinator rejects a different fingerprint,
noncanonical roles, unexpected fields, stale/future timestamps and any claim of
execution or cloud-acceptance authority. Browser clock disagreement fails closed;
it is not a reason to bypass the server's independent freshness checks.

Inspection returns a copied summary without changing the reviewed approval state.
It cannot clear the existing client write lock after a lost/uncertain write, even
after a fresh review. No retries or automatic inspection calls were added. The
visual panel still needs an explicit inspection control/display and visual QA;
this change exposes the client method without claiming that UI work is complete.

Nine Node coordinator tests and seven Python admin tests pass locally. Native CI
now runs both sides alongside real HA WebSocket and packaged lifecycle tests.
Run `47473174502` passed on amd64/arm64, exact source
`c6a693d9a60fa8e1c333f910b94e2516bffe96f6`, including all nine Node and seven
admin cases. No live HA or plugin changes occurred.


### Installation inspection panel — source implementation

The maintenance panel now provides **Inspect installation** after a proposal has
been reviewed. It displays a timestamped snapshot of installed/store versions,
store availability and configuration comparison for Person A, Person B and the
cloud gateway. Inspection is an explicit administrator read; it does not approve
maintenance or establish WhatsApp cloud acceptance. Owner-only write controls and
the uncertain-write restriction remain in effect.

A new review, write, inspection failure, changed proposal or administrator identity
clears the snapshot. A same-plan status refresh may retain the timestamped
historical snapshot; use Inspect installation again for current observations.
No automatic polling or retries were introduced. Errors remain generic.

Validation: nine coordinator tests and three panel-build tests passed. An isolated
browser using synthetic responses verified review-before-inspect, non-owner
administrator access with approval disabled, exact read command packets, error
redaction, recovery after error and identity-reset clearing. Desktop 1200px and
mobile 390px screenshots were visually inspected; the mobile page had no
horizontal overflow. No live Home Assistant or WhatsApp calls were made.
This panel is source-only and has not been installed or published as an image.


### Private observation binding transfer — candidate source

`initialize_clients_from_services` now lets the trusted installer initialize the
operator's private connection directory from three explicitly mounted service
data roots. It validates exact account identities against independently supplied
reviewed URLs, private root-owned source files, unique endpoints/tokens and CA
parsing, then rechecks source identities/content before destination creation.
Only URL, CA certificate and HTTP token are transferred. TLS private keys and
service preservation keys are neither read nor copied. The operator gets its own
preservation key. Existing/partial destination state is never overwritten.

This helper performs no network calls, activation, approval or permission changes.
It requires trusted filesystem mounts; it does not create or discover them. The
installer must still bind verified artifacts, provision mounts, activate services
and validate live endpoints through the reviewed transaction. It does not prove
that a listener is running or that a certificate is valid for an active endpoint.

Local non-root denial passes. Native run `47474061285` passed on AMD64 and
ARM64 at exact source `2024c423b5cd8b76fe2d72a92fb71341eb61b384`. All eight
client-binding tests executed, including seven root/TLS cases and the three new
transfer cases for private round trips, foreign/mismatched/unsafe sources and
changed-source rejection. HA bridge, packaged lifecycle and TLS composition
checks also passed. No live installation was changed.


### Provisioned binding TLS composition — native acceptance

The three-role remote preservation fixture now initializes each service through
`initialize_observation`, transfers bindings through
`initialize_clients_from_services`, reloads the operator collector and then makes
real loopback TLS calls. It no longer hand-constructs the operator credential map.
Each service has an independent generated HTTP token and preservation key. The
existing restart/artifact-profile rejection, configuration comparison, drift,
account-isolation and redaction checks exercise this provisioned chain.

This is a synthetic Linux fixture with real files, TLS and maintenance gates;
it does not install HA apps or exercise the deployed launcher. Native run
`47474412721` passed on AMD64 and ARM64 at exact source
`55a2d1c83b14080025f943501e708b26866fcb59`. Both logs confirm the provisioned
three-role chain, restart, drift, isolation and redaction checks passed. Live
activation and trusted mount wiring remain open.


### Persisted observer startup binding — candidate source

The generated Person A/B and gateway entrypoints now load optional root-private
`/data/cloud-observation/startup.json` on ordinary startup. The trusted installer
can create it exclusively with `initialize_startup_binding` after independently
verifying the artifact. It contains the exact account, artifact digest and feature
profile; effective account settings must match, including managed mode. The
existing keyword binding remains available to trusted launchers and test fixtures.
No file is created or repaired during startup. Absence preserves the disabled
path; an existing malformed, foreign-account, unsafe or changed file fails closed.
The initializer requires an existing same-account service configuration and never
overwrites an existing startup binding.

This closes the ordinary entrypoint path, not installer deployment. The file is
not image attestation: the operator must independently verify running image
identity and the expected observation profile. It is software binding metadata,
so it is intentionally outside the preserved-configuration fingerprint; including
its artifact digest there would falsely report configuration drift on upgrades.
Reviewed binding replacement/rollback, trusted mounts, artifact verification and
activation still need the installer transaction. No user permission is inferred
from this file, and it cannot enable WhatsApp reads/writes.

Local validation passed seven startup tests, six A/B entrypoint tests and four
gateway tests. Native run `47474888137` passed on AMD64 and ARM64 at exact source
`515df9b3015200a79abc37007bc04d1625cf4ed1`, including all nine startup tests
(two require root), account entrypoints, gateway composition and packaged HA
lifecycle. Entrypoint fixtures exercise loaded bindings with controlled lifecycle
providers; root service/TLS tests remain separate evidence. No installed image,
tunnel or live permission changed.


### Full local startup regression and routing coverage

The full local Python suite after startup binding integration ran 793 tests. Its
first run identified one stale gateway routing fixture that mocked options but
not the new private startup-file read. Explicitly supplying the disabled binding
restores route-launch, credential-environment isolation, certificate cleanup and
write-overlap denial assertions. No production-code change was needed. The rerun
passed: 760 tests passed and 33 Linux/root-specific cases skipped. Five focused
routing tests also passed after adding native certificate-fixture support.

The native HA workflow now includes these routing tests, using its existing
loopback TLS fixture. Run `47475529536` passed on AMD64 and ARM64 at exact
source `26933e23ffbcd809936133f4a2a6a8540f196fca`; both logs confirm all five
routing cases executed and passed, alongside the existing native workflow.
This does not imply live deployment, Pi cleanup or Dot production acceptance.


### Exact startup binding replacement — source candidate

`replace_startup_binding(data_root, expected, target)` provides an installer-only
software binding transition and the same operation in reverse for an explicitly
reviewed rollback. It requires root-private storage, validates both bindings,
requires unchanged account/features, and compares the current binding exactly.
A nonblocking directory lock serializes cooperating replacements. It rechecks
current and service files before an atomic replacement, then synchronizes the
directory and verifies the resulting bytes. It does not change service credentials,
feature flags, listeners, WhatsApp permissions or any image.

The caller must already have recorded maintenance consent/intent and independently
verified the expected/target images. The helper neither creates approval nor proves
runtime health. An exact target on a later explicit call returns `already_target`
after local durability checks; unexpected current content is denied. Interrupted
`.startup-next.json` staging is retained and blocks further transitions pending
operator review; it is never automatically overwritten, deleted or reused.
Installer orchestration, reviewed pending-state cleanup and actual rollback
acceptance remain unfinished. Do not present this helper as a complete installer.

Seven local startup cases pass. Native run `47475979060` passed all thirteen
startup cases on AMD64 and ARM64 at exact source
`55efe491b493293bf2277739d36e45d128e67c5e`, including six root-specific cases.
The four new tests cover all-role replacement/retry/reverse, scope drift and lock
contention, retained interrupted staging, and lost acknowledgement after atomic
replacement. The existing HA lifecycle, gateway routing and TLS checks also
passed. No live services or grants changed.


### Read-only installed baseline refresh — December 5, 2026, 04:00–04:01 UTC

The connected HA app inventory/details and system-health APIs were queried without
WhatsApp calls, app mutations, permission changes or notifications. Results:

| Component | Installed / store version | Reported state | Auto-update |
| --- | --- | --- | --- |
| Person A | 0.1.30 / 0.1.30 | started | enabled |
| Person B | 0.1.30 / 0.1.30 | started | enabled |
| Cloud gateway | 0.0.8 / 0.0.8 | started | disabled |

All three report protected mode, auto boot and watchdog enabled. Supervisor/Core
API access, Docker API access, full access, host networking and host PID access
are disabled. Both gateway route modes are configured as direct. Both accounts
have the cloud endpoint and download feature configured on and media upload off;
these feature flags are not active grants or evidence that an operation is allowed.
No policy expiry, recipient scope or tunnel identity was changed.

System health reports Home Assistant OS 18.5, Core 2026.12.0, ARM64/aarch64 and
Python 3.14.10, with healthy/supported status and no Supervisor unhealthy or
unsupported reasons. Reported aggregate storage is 228.5 GB total / 107.8 GB used;
this does not establish per-job reservation capacity or physical payload cleanup.

The existing native Core/ARM64 test target matches the reported installation.
Metadata does not prove immutable image identity, WhatsApp login, current cloud
connectivity or runtime recovery. Those gates remain open. A/B auto-update makes
public store version changes deployment-relevant: keep uninstalled candidate tags
separate from stable app manifests until the owner-approved rollout explicitly
addresses automatic updates. No auto-update setting was changed in this check.


### Automatic-update rollout guard — source candidate

The Supervisor rollout adapter now samples the existing recovery/quiescence
provider first, then reads store installation state and installed app-info for all
three journal-bound components. Every installed app must report literal
`auto_update: false`. Missing, malformed, foreign or unavailable metadata is
rejected before the executor claims or submits an operation. An absent app is
accepted only for a first-install baseline whose step is still pending; previously
installed or already-advanced components cannot disappear. The original preflight
timestamp is retained, so these extra reads cannot refresh old evidence.

This guard does not change auto-update settings, cancel jobs or establish a
maintenance barrier. Independent fresh recovery, job quiescence, image and
preservation checks remain mandatory. Changes to automatic-update settings must
be part of an explicitly reviewed maintenance action, with a new preservation
baseline afterward and an agreed restoration step. Current live A/B settings are
still enabled, so the new adapter would deny an attempted rollout against that
state. No settings were changed to make a check pass.

Eight local adapter cases pass: normal update sequence and job outcomes, unknown
receipt handling, automatic-update denials across all roles, malformed/foreign
responses, re-enabling a previously checked component, freshness and first
installation. Native run `47476760136` passed on AMD64 and ARM64 at exact
source `0fd633046a47feab80f5736e806120ab383e31d0`; all eight adapter cases
executed, alongside the existing HA/package/TLS checks. Twenty-five executor and
two operator-bundle cases also passed locally. This is source-only and does not
activate maintenance or live access.


### Automatic-update visibility in setup inspection — source candidate

Bound Supervisor inventory now includes a strict boolean `auto_update` for an
installed app and null only for an explicitly uninstalled app. An absent or
non-boolean installed setting is rejected. The combined review compares this
field across its bracketing reads, so a change during collection invalidates the
review even if the supplied configuration digest is unchanged.

The server's redacted installation inspection and the coordinator's strict response
schema carry that boolean into the maintenance panel. Each app row displays
“Automatic updates on — blocks rollout” or “Automatic updates off”. The view
changes no setting, consent or execution authority; current checks remain required
when advancing. Deploy matching server/client bundles together: old inspection
responses without this field are rejected rather than interpreted as disabled.

Validation: 12 inventory/planning tests, four preparation tests, ten combined-review
tests, seven admin tests, nine Node coordinator tests and five packaging tests
passed locally. An isolated synthetic browser at 1200px and 390px showed all three
rows without overflow; only review/inspect commands were issued and non-owner
approval remained disabled. Both screenshots were visually inspected. Native run
`47477312376` passed on AMD64 and ARM64 at exact source
`4febf85dc3b60ab51753bbecb50db6ee2a57c58f`, including real HA bridge/packaging,
all nine coordinator cases and strict inventory/review checks. Nothing was installed
on live HA and no automatic-update setting or WhatsApp permission changed.

## Tracked supervision diagnostics — source only

The read-only maintenance observation now distinguishes `supervision_active`
from total `active` work. Only active runtime reservations recorded by the trusted
supervision path count; ordinary tickets labelled `supervisor` do not. Unknown
or finished reservations do not count. A controller restart still makes unresolved
active work unknown and closes admission.

Account-observation wire protocol is now 4; local maintenance-status IPC is 2.
Clients and services require matching bundles and reject older responses. The
preservation fingerprint retains its existing `account-observation-v3` material:
these diagnostic counters are not configuration changes.

This is not a maintenance barrier. A supervised parent may still own background
WhatsApp/archive work. Neither subtracting the count nor seeing a held phase
permits backup, update or release. Admission/drain/release rules are unchanged;
`live_barrier_verified` and `execution_authorized` remain false. No deployed
service, permission or tunnel was changed. Full local regression: 806 tests,
769 passed and 37 Linux/root fixture skips. Native run `47478282859` passed on
ARM64 and AMD64 for source `8116b1239d438dc885784dba9defc1e7ac41cda3`. Logs
confirm tracked/untracked counter checks, malformed-response rejection, held-gate
admission denial, actual UID-separated status and assembled gateway TLS coverage.
This is source validation, not image publication or HA installation.

## Parent control channel — source candidate

Managed Person A/B and gateway controllers now require a dedicated inherited
stdin pipe for ordered `drain` then `workers_stopped` commands. The parent uses
one deadline for writing and waiting for the exact acknowledgement. Tracked
controllers ignore SIGUSR1/SIGUSR2; those signals cannot complete supervision.
EOF, malformed/oversized/combined commands and confirmation before drain fail
closed. Unconfirmed runtime work remains unknown on restart. Ordinary untracked
cleanup remains available, but tracked startup without its pipe is rejected.

This replaces the earlier signal handshake in source only. There is no network
management endpoint, admission release or live change. Matching parent/controller
bundles are required. Descriptor possession is not protection against privileged
or same-UID OS debugging compromise. Trusted deployment/process isolation and a
live held barrier remain separate requirements. Full local regression passed:
809 tests, 772 passed and 37 Linux/root skips. Native run `47478965955` passed
on ARM64 and AMD64 for source `4b29f8077ab055a7e3a92af12359de9aeb93f49d`.
Both logs confirm unsolicited-signal denial, invalid/closed pipe handling, startup
binding rejection and assembled gateway/root-observer operation with UID 65532.
The daemon suite remains in its existing native lifecycle step; a redundant
second invocation was removed after reviewing the logs. No candidate image was
published and no HA installation changed.

## Observed standby lifecycle — source candidate

The trusted account-parent API `enter_managed_standby` now drains admission,
stops publisher/media/backend and checks clean exits, confirms supervision,
then requests a hold while retaining the controller and read-only observer.
`GatewayObservation.standby` performs the corresponding route-worker/panel stop.
Neither path releases external media ownership or route certificates. Final
shutdown still closes readers before the status owner and cleans resources last.

The inherited parent protocol adds ordered `hold` after `workers_stopped`. The
controller requires its own completed supervision and refuses active or unknown
participant work. Repeated successful calls remain held; no worker restart,
resume, reconciliation or permission change is provided. Missing owners, failed
drain, unclean exits and lost observation/hold confirmation fail without claiming
standby success. The caller still owns final cleanup on errors.

These are parent lifecycle APIs, not an installed operator action. Generated
entrypoints now have the explicit in-process request/wait hook described below. A separate
authenticated control path, exact runtime/image/consent binding, maintained parent
wait loop, recovery verification and authorized resume remain required. Observation
credentials remain read-only and all observation authority flags remain false.
Full local regression passed: 816 tests, 779 passed and 37 Linux/root skips.
Native retained-observer run `47479670353` passed on ARM64 and AMD64 for source
`83b5ad67677eb8a7051e18f5297d7ed838f89c0a`. Logs confirm real account-child
standby, active/unknown hold rejection, and actual gateway UID 65532 status/TLS
observation after worker exit, repeated hold and final cleanup. No live apps or
published images changed.

## Generated parent standby wait — source candidate

Generated A/B and both gateway profiles accept an optional in-process
`standby_requested` threading event. It requires bound observation, and A/B also
require managed runtime. The default is absent; no HA option, signal, MCP tool,
HTTP action or environment variable creates a request. Invalid request types are
rejected before startup, and missing observation prevents worker launch.

Once requested, the owned workers enter standby and the parent stays alive,
checking controller/observer liveness until final stop. It does not poll stopped
workers as a restart trigger, clear/release admission, or resume when the event is
cleared. Observation failure propagates through existing failure cleanup. Tests
exercise actual generated A/B parents and gateway with/without setup panel;
fixtures provide controlled child objects and a parent stop signal.

An authenticated owner-approved dispatcher still needs to create and bind this
request to the exact running parent and consent. Ordinary production entrypoints
pass no event and retain their existing behavior. Full local regression passed:
820 tests, 783 passed and 37 Linux/root skips. Native run `47480062218` passed
on ARM64 and AMD64 for source `27ca6f21e17dbd5abb93425551bb4ad0a1d83e70`.
Both logs confirm generated A/B and gateway wait-loop tests plus retained
standby when a request is cleared. Nothing was deployed.

## Parent-local standby request handler — source only

`cloud_standby_request.ParentStandbyRequests` implements the request state for
one parent boot, with an independent control credential that must differ from
its observation credential. Identity discovery is authenticated; standby/status
bind exact account, profile, boot ID, request ID, approval ID and plan fingerprint.
A fresh boot receives a fresh random identity and cannot accept an old request.

The first request requires an injected authorization provider to return literal
true within a checked five-second clock interval. There is no default approval
provider. Identical accepted retries return current state without signalling
again; changed or competing requests are denied. Read-only status reconciliation
remains possible after consent revocation for an already accepted request.
Acceptance alone stays `requested`; only the trusted parent callback can mark
`held` after its real lifecycle checks. Failed requests cannot become held again.
Closing the handler denies further calls and never clears an accepted event.
All responses retain false barrier/execution authority flags.

Thirteen local tests pass, including concurrent identical/conflicting requests,
read-token denial, cross-binding/restart denial, lost-response reconciliation,
malformed/evidence-field rejection, authorization failure/delay, and closure during
authorization. Native run `47480724281` passed on ARM64 and AMD64 for source
`6712ebd724d81a84817b211a28fa093e63a516d5`; logs confirm concurrent retry/conflict
and restart isolation checks. This does not establish live transport or consent provenance.

This module is not yet packaged or instantiated by the generated parents. There
is no new listener, network route, credential provisioning or live invocation.
Authorization-provider provenance, parent held/failure callbacks, TLS transport,
HA owner-consent wiring and durable operator intent/reconciliation must be composed
before use. In-memory parent status is not a durable operator journal or proof
of a real deployed barrier. Existing integrations and permissions are unchanged.

## Durable standby dispatch — source only

`cloud_standby_dispatch.StandbyDispatch` uses the existing private rollout journal
and durable consent. A trusted caller supplies an independently verified exact
account/profile/parent-run binding and authenticated, bounded transport callback.
It commits one immutable intent before its one possible standby submission,
rechecks consent after commit, and never resubmits an existing intent. Construction
after process loss converts abandoned claims to unknown. There is no discovery,
approval creation, new listener, reset operation or automatic replacement key.

Reconciliation sends only status for the same stored request, including after
approval expiry. Replies must match the nonce, account, profile, boot and request,
use the exact schema, and arrive within the checked five-second interval. Failed
or late reads retain historical evidence with `observed_now=false`; a saved held
phase never becomes proof of a current barrier. Unknown, requested and failed
intents block a new parent request for that account. After a previously observed
hold, a separately verified new parent binding may receive its own distinct
intent under still-active consent; this is not replay to a replacement boot.

Twelve local tests pass. They use real SQLite and the parent request handler;
a separate SQLite connection proves the claim is committed before callback I/O.
Coverage includes all roles, concurrent callers, lost acknowledgements, restart,
revocation/expiry, binding drift, malformed/late replies and storage failure.
Native run `47481158059` passed on ARM64 and AMD64 for source
`0fd36a409865ba12c1b87a9ca09a091bc2493d06`, including committed-intent, concurrent
caller and lost-response/restart tests. The HA action integration below is newer
source; actual authenticated transport and parent lifecycle callbacks remain
unfinished. No deployment or live permissions changed.

## HA standby actions — uninstalled source candidate

The HA bridge now registers `whatsapp_cloud_setup/standby` as an owner-only write,
using the same exact `plan_fingerprint` and `approval_id` fields as other writes.
It accepts no caller-selected account, endpoint, runtime/profile or credentials.
All three `StandbyDispatch` providers must be bound server-side to the same
journal, approval and consent. Consent is checked before each role; any uncertain
result stops the remaining dispatches. Repeating the action cannot resend an
existing intent. `standby_requests_recorded` means requests were recorded, not
that maintenance, backup or rollout is authorized or complete.

`whatsapp_cloud_setup/standby_status` is an authenticated administrator read with
no scope arguments. It reconciles only stored requests, including after consent
expiry/revocation, and returns redacted per-role phase/current-read results.
It never resumes workers or creates requests. The operator initializer optionally
accepts trusted `standby_bindings` (profile digest, parent-run ID and request
callback per role); it constructs the dispatchers without calling those providers
or recording consent at startup. With no bindings these actions fail closed.

Full local regression passed: 847 tests, 810 passed and 37 Linux/root skips.
Native run `47481754088` passed on ARM64 and AMD64 for source
`b8c99fe43076e17b42aa92273f22576cfc9f4ce0`: actual pinned HA owner-only schemas,
durable consent, one request per role, read-only reconciliation, no resends and
operator startup without provider calls all passed. Invalid bindings released
the journal. No HA registration, app configuration or live permissions changed.

### Maintenance panel controls — source only

The panel now exposes explicit **Prepare maintenance** and **Check worker status**
actions for all three roles. Preparation requires an owner, active durable consent,
configured providers and no claimed, waiting, unknown or failed rollout operation.
The backend independently enforces the operation guard. Status is an administrator
read; saved results whose current status is unavailable are visibly marked.
No polling, automatic retries or worker resume is introduced. Plan changes and
request failures discard the displayed standby snapshot.

The matching server/coordinator status schema now requires `standby_available`
as a boolean. It means providers are configured, not that transport works or a
live maintenance barrier is proven. Deploy the matching server and panel together;
older or missing metadata fails closed.

Twelve coordinator, ten controller and three panel-build tests passed locally.
Synthetic desktop (1200×1000) and mobile (390×844) visual checks passed with no
horizontal overflow; owner, configured-provider and pending-operation button
guards were exercised. The isolated browser and local preview were closed.
Native run `47482489011` passed on ARM64 and AMD64 for source
`fcf6edc258d05001ba194a5ca06a43da1824d66c`, including all twelve coordinator tests
and actual HA owner/schema, startup-binding and no-resend checks. Authenticated parent
transport/provisioning, lifecycle progress callbacks and installed HA acceptance
remain required.


## Parent request lifecycle integration — source only

Generated Person A/B and gateway parents now accept an optional server-owned
`ParentStandbyRequests` instance. The entry point requires the exact handler type,
rejects a simultaneous external event, and validates account/profile against its
loaded observation binding before starting workers. Account mode must still be
managed. The handler is packaged with each candidate; no option or listener
constructs it automatically.

The account wait loop and gateway parent mark the accepted request held only
after the existing clean-worker-exit and controller-hold sequence returns.
Final cleanup closes the request channel **before** dismantling the observation
and controller; the outer wrapper also closes it on early return or startup
failure. Closing never clears the request event or resumes workers. This is
local lifecycle evidence, not rollout permission or production acceptance.

Local coverage: eight generated-account tests (both accounts, successful hold,
failed acknowledgement and wrong-profile startup), five gateway assembly tests
(with/without panel, observer loss, wrong profile and status denial during
cleanup), fourteen parent-handler tests and fifteen managed-runtime tests passed.
The final full local regression passed: 850 tests, 813 passed and 37 Linux/root
fixture skips. Native run `47483070905` passed on ARM64 and AMD64 for lifecycle source
`4fe848b21a14c7b7b5b1b49e87351c9b1571172f`. Logs verify generated A/B
acknowledgement handling, wrong-profile/closed-handler rejection and gateway
held-state lifecycle (including both panel profiles). Trusted transport,
credential provisioning, current authorization-provider composition and actual
HA activation are still required. Existing installed images, tunnels, recipient
permissions and expired live scopes are unchanged.


## Private standby HTTPS transport — source only

`cloud_standby_transport` adds an explicit private-IP HTTPS endpoint at
`/internal/parent-standby`, separate from the read-only observation route.
`StandbyServer` accepts only a `ParentStandbyRequests` handler; its independent
control token cannot be substituted by the observation token. Stopping the
listener closes that handler after confirmed listener shutdown. Construction
neither starts a listener nor records permission.

`StandbyTransport` reuses the bounded TLS/framing implementation: explicit CA,
TLS 1.2 minimum, IP literals only, no system trust, redirects, encodings, chunked
responses or automatic retries. Standby restricts destinations to private or
loopback unicast addresses. Responses are limited to 16 KiB and the entire
transport exchange has a maximum four-second deadline. The listener uses the
existing two-second socket bound and one-request-at-a-time ownership; the supplied
authorization provider must itself be bounded.

Trusted operator composition creates `StandbyClient(account, profile_digest,
control_token, transport)`, then explicitly calls `identity()`. This read returns
the nonce-verified parent boot identity without requesting standby. Once bound,
the client rejects a replacement boot instead of silently rebinding. Supply its
`request` method and verified runtime ID to `StandbyDispatch`; the dispatcher's
durable consent and committed-intent rules still govern every write. The client
accepts only exact `standby`/`status` packets for its account/profile/boot and
checks exact replies, false authority flags and a five-second exchange bound.
No network response creates permission or a verified maintenance barrier.

Nine local tests passed over real loopback TLS, covering all three roles,
independent credentials, wrong routes/duplicate headers, pinned CA, parent
replacement, forged replies, lost-response status recovery and a real SQLite
intent committed before the parent authorizer runs. Seven existing transport
and ten listener regression tests also passed. Full local regression passed: 859 tests, 822 passed and 37 Linux/root skips.
Native run `47483643458` passed on ARM64 and AMD64 for source
`c0e538f410aa00d926ec5f637408b80b0a78ab8f`, including the nine real TLS standby
checks and existing observation transport/listener regressions. It includes the
reviewed artifact catalog mount missing from initial run `47483579621`.

The generated candidates package the module but do not activate it. Private
credential/certificate provisioning, a current authorization provider, trusted
startup/HA operator composition and approved installation remain unfinished.
No live listener, port, tunnel, WhatsApp grant or recipient setting changed.


## Private standby provisioning and service — source only

`initialize_standby` exclusively creates root-owned `cloud-standby` material:
0700 directory, 0600 certificate/key/configuration, independent generated control
token and `service.json` written last. The same account's private observation
configuration must already exist. It validates private IP/TLS identity without
networking, returns no credentials and neither replaces nor repairs existing or
partial state. Failed initialization requires explicit review.

`open_standby` loads that material without creating or repairing files, verifies
ownership, modes, symlink/hardlink exclusion, bounded reads and unchanged files
across TLS validation. It takes trusted artifact/features and an explicit bounded
current-authorization callback. Opening or reading identity never calls that
authorizer, grants permission or starts WhatsApp workers. `StandbyService` retains
the handler/listener, exposes `check`, and invalidates the handler before close.
The caller must retain and close this service as part of parent ownership.

**Binding correction:** generated parent entry points now derive and validate the
observation **profile digest**, including account, image and effective inventory,
instead of incorrectly comparing the handler profile to the image digest alone.
Updated A/B and gateway tests use the real derivation and reject the old image-only
binding before worker launch. No affected code was installed on HA.

The protected source inventory now includes all three optional standby files for
every role, with secrets kept private even when the listener is disabled. This
changes derived inventory/profile hashes; operator and parent must use matching
candidate code and freshly derived expected profiles. Credentials are not replaced
or permission expanded by that profile derivation.

Generated account/gateway assembly and inventory tests pass locally. The non-root
provisioning/open boundary passes locally; eight root TLS/filesystem/service tests
require the native ARM64/AMD64 fixture. Full local regression passed: 868 tests,
823 passed and 45 platform/root skips. Native run `47484075171` passed on ARM64 and AMD64 for source
`e2fbb7f32b65ad84887f5b1444cdd35cd1ff75d4`, including all eight root-only
TLS/provisioning/service tests without skips in the native fixture. The service is packaged but not automatically
activated: trusted startup service ownership, HA credential distribution/current
authorizer composition and an owner-approved installation remain required.


## Parent-owned standby startup — source only

Generated A/B and gateway `main` entry points now accept an explicit trusted
`standby_authorize` callable. It is mutually exclusive with externally supplied
standby events/handlers. Without an explicit callable or installer-created private callback configuration, behavior stays disabled. Once the
parent has validated its actual observation/image/features binding, it opens the
pre-provisioned private service and registers cleanup before worker startup.
No browser field, HA option or environment variable grants this activation.

The parent checks listener health during normal operation and while held.
Shutdown invalidates the handler before dismantling evidence; listener closure
participates in ordered cleanup. An unconfirmed close still attempts worker,
observer and controller cleanup, but prevents a clean runtime acknowledgement,
resource release or automatic resume. An outer cleanup owner also covers early
startup returns/failures. Successful service closure is idempotent.

Local generated-parent tests cover both accounts and both gateway panel profiles,
explicit startup, no authorizer call during startup, startup failure and listener
loss while held. Six gateway ownership tests and sixteen account runtime tests
include listener-close failure while remaining cleanup proceeds. Full local
regression passed: 870 tests, 825 passed and 45 Linux/root skips. Native run `47484543546` passed on ARM64 and AMD64 for source
`1d7764f7fc7b8e97b39c098fe6f8ffb051c8fe3a`, including generated A/B/gateway
listener startup/loss and cleanup-failure ownership checks.

The live authorization provider and HA/operator credential composition are still
required. In particular, do not implement the parent callback by reacquiring the
same rollout-journal lock: `StandbyDispatch` holds it during the network exchange,
and `RolloutConsent.is_active` also acquires it. A callback into that locked path
would deadlock. The integration must use a bounded independent read of committed
intent/consent state, preserve revocation/expiry and exact request/account binding,
and receive separate acceptance coverage. No live configuration changed.


## Independent committed-consent reader — source only

`StandbyConsentReader` checks the operator's existing private journal using a
separate SQLite `mode=ro` connection with `query_only=ON` and
`trusted_schema=OFF`. It never takes the dispatch thread's Python journal lock,
creates tables/files, records approval or changes an intent. It belongs in the
trusted operator environment; no journal is mounted into a WhatsApp container.

The constructor binds an absolute, private, owner-matching directory/database,
owner-lock identity, exact maintenance approval, account, profile and parent boot.
Every call requires the exact six-field parent request. A consistent transaction
must contain the matching plan, unrevoked durable consent from a recorded actor,
and exact **committed claimed** intent. Missing/uncommitted, unknown, already
accepted, mismatched, expired or busy-rollout state returns literal false. Each
request rereads consent; there is no cached permission. A nonblocking kernel-lock
probe denies orphaned claims when the operator has closed; it does not attest
operator process identity or replace callback lifecycle ownership.

Storage/sidecars are bounded to 16 MiB and retain private modes, no symlinks or
hardlinks and the original file identities. SQLite waits at most 50 ms for locks;
progress/final checks reject exchanges beyond 500 ms, clock regression or expiry.
Filesystem/SQLite uncertainty denies access rather than repairing storage.
Thirteen local tests pass, including a real dispatch invoking a parent callback
on another thread while holding its journal lock, all three roles, exact request
binding, revocation, uncommitted visibility, storage/owner changes and timeout.
Database bytes and modification time remain unchanged by the read.

Native run `47485072129` passed on ARM64 and AMD64 for reader source
`47d2c7a72d6ff4823da7edf19205df84e3215451`, including all thirteen consent checks,
actual cross-thread dispatch callbacks and closed/replaced owner-lock denial.
The authenticated callback protocol,
response freshness/expiry checks, server lifecycle, credential distribution and
HA operator composition remain required before activation. This reader alone is
not a remotely callable authorization service and does not authorize deployment.


## Authenticated consent callback — source only

`cloud_standby_authorization` adds an explicit private HTTPS read endpoint,
`/internal/standby-consent`, with an independent callback credential distinct from
both parent-control and observation credentials. Its exact `check` packet contains
a nonce and the six-field standby request; no approve/revoke/write operation is
accepted. The server uses one exact `StandbyConsentReader` bound to the reviewed
account/profile/boot/approval and returns only a boolean decision, request digest,
nonce and timing fields. It never records permission or returns journal rows.

The parent-side callable checks the entire request digest, unique nonce, exact
schema, boolean result, response freshness and expiry **after arrival**. A private
CA and IP-bound TLS transport have a one-second callback timeout; there are no
cached decisions or automatic retries. Server close invalidates pending results
before waiting for listener shutdown. A closed/late/mismatched/expired/denied
callback returns false to the parent and cannot set its standby event. Closure
does not undo a previously accepted request or resume stopped workers.

Ten local tests pass, including nested real TLS exchanges for Person A, Person B
and gateway: committed operator dispatch → parent request → authenticated consent
callback → independent read-only transaction → parent acceptance. The dispatch
thread retains its journal lock throughout, without deadlock. Tests also cover
replay/forgery, distinct credentials, revocation, expiry on arrival, closure during
read, private CA and protocol boundaries. Isolated subprocess imports prove the
packaged parent client imports neither the operator journal nor consent-reader
module. Two operator-bundle checks pass. Native run `47485567680` passed on ARM64 and AMD64 for source
`98f0d04e7fecc9f91ebf1d68a4f9ad8d7d67ae1b`, including nested TLS authorization
for all roles and isolated parent imports without operator journal modules.

The client module is packaged in the generated candidates; activation requires an explicit callable or installer-created private callback configuration (see the later provisioning section).
Trusted startup must establish parent identity, bind/start the operator callback,
and only then make standby dispatch available. Callback TLS/credential provisioning,
private configuration distribution, HA lifecycle/reader composition and explicit
approved activation remain unfinished. No live port, permission or integration
was changed by these source-only fixtures.


## HA operator callback ownership — source only

The operator accepts optional server-owned `standby_callbacks` for exactly the
same three roles as `standby_bindings`. Each entry supplies a private host/port,
server TLS context and independent callback/control/observation token bindings;
callback tokens must also differ across roles. Browser commands cannot supply
these fields. Constructor validation copies scalar mappings and starts no listener,
performs no parent discovery and records no consent.

`OperatorState.start` explicitly starts the callback group in HA's executor before
registering the command bridge. Cancellation or failure during that phase closes
all partially started listeners before releasing storage. Once registered, command
admission is removed and active commands drained before callback/storage cleanup.
Readiness checks run before each standby dispatch; an unavailable callback group
cannot create a new intent. This is listener ownership/readiness, not proof of
remote connectivity or live maintenance permission.

The group invalidates every RPC before attempting every listener close. Failed
closure retains state and journal ownership; the manager keeps an explicit set of
unclosed states, including failures from registered runtimes. Shutdown attempts
remaining cleanup but retains its historical review-required failure result even
if that retry releases resources. No automatic listener restart, request replay,
permission creation or worker resume is introduced.

Fourteen local callback tests cover real TLS groups for all roles, partial startup,
close failures and copied credential bindings; eleven admin tests include rejecting
standby before intent creation on readiness failure. Two package checks pass.
Extended real-HA lifecycle fixtures cover explicit startup without consent/sends,
partial failure, cancellation during callback startup and retained failures from
both startup and registered runtimes. Full local regression passed: 898 tests,
853 passed and 45 Linux/root skips. Native run `47486320244` passed on ARM64 and AMD64 for source
`4d4631035940c31af124ee3e3867a055ea841308`, including the actual HA callback
ownership lifecycle marker and 14 callback tests on each architecture.

Trusted certificate/context provisioning, private configuration distribution,
verified parent identity acquisition and actual HA integration bootstrap remain
required. Starting listeners is now an explicit lifecycle phase, but no instance
was configured, installed or started on live HA.


## Persisted parent callback configuration — source only

Generated Person A, Person B and gateway parents can now load an installer-created
callback binding after validating their observation startup binding. The private
`/data/cloud-standby/callback.json` readiness marker contains exactly `version: 1`,
`account`, the private IP HTTPS `url` ending `/internal/standby-consent`, and an
independent `token`. `/data/cloud-standby/callback-ca.pem` pins the operator CA.
Do not put either credential material or deployment-specific configuration in Git,
chat, browser forms or logs. The initializer is an internal trusted-installer API,
not a public MCP tool; user-facing installation/bootstrap remains unfinished.

`initialize_parent_callback` requires existing same-account private observation
and standby service configuration. It validates the endpoint/CA/token offline,
writes CA first and JSON last with exclusive private writes, and refuses to
replace existing or interrupted material. Both files are root-owned mode 0600 in
the existing mode 0700 standby directory. Independent callback, control and
observation credentials are required. Configuration drift and unsafe files deny
loading; incomplete files require operator review rather than automatic repair.

Absent callback files leave startup disabled. Present valid files explicitly
activate parent listener ownership through the existing cleanup lifecycle;
invalid or partial files fail startup. Explicit supplied callbacks/events/handlers
retain precedence. Loading performs no network exchange or consent creation.
Every new standby request still needs the fresh authenticated operator consent
check. The client derives its profile from the actual artifact/features, including
the newly protected callback paths; deploy matching parent/operator profiles.

The generated account and gateway tests cover persisted loading, explicit override
precedence and service cleanup without contacting WhatsApp. Root-native fixture
coverage adds offline provisioning/loading for all three roles, rejected credential
reuse and invalid endpoint/CA, interrupted writes, account/permissions/link checks,
configuration drift and unmanaged-account rejection. Full local regression passed: 904 tests, 853 passed and 51 Linux/root
fixture skips. Native run `47487163998` passed on ARM64 and AMD64 for source
`e8d1cde7772263ed09f0c8802631ee0be11526b4`, including all 15 root service/config
tests on each architecture. Operator TLS/credential distribution, identity discovery,
HA bootstrap, owner-approved deployment and production acceptance remain open.
No live HA changes, permission changes or notifications occurred.


## Private operator callback TLS configuration — source only

`cloud_operator_callback_config` now provisions and loads the operator side of
private callback connections. An explicitly supplied root-owned mode 0700 folder
contains `person-a`, `person-b` and `gateway` subfolders (also 0700), each with
mode 0600 `tls-cert.pem`, `tls-key.pem` and `callback.json`. JSON contains exactly
`version: 1`, `account`, private IP `host`, fixed nonzero `port`, `callback_token`,
`parent_control_token` and `observation_token`. These values are trusted installer
inputs, never browser parameters or public MCP arguments. No credentials are
returned by provisioning, printed, generated or stored in repository examples.

Provisioning exclusively creates a role folder and writes its JSON marker last,
after offline certificate/key/IP validation. Existing or partial folders remain
untouched for review. Loading requires all three roles, independent callback
credentials, distinct listener endpoints, valid TLS material and stable private
files. It returns TLS contexts and bindings without opening sockets. This supplies
the existing callback lifecycle rather than a second listener implementation.

The HA operator initializer accepts `standby_callback_directory` only alongside
explicit parent bindings and without an in-memory `standby_callbacks` override.
It loads private configuration in the executor before acquiring journal ownership;
invalid configuration prevents initialization. Startup still owns and closes the
listeners through the existing manager. No consent or parent standby request is
created by loading or listener startup.

Native tests now cover all-role offline provisioning/load, lifecycle-binding
compatibility, partial/foreign/duplicate configuration, unsafe file permissions and
configuration changes during TLS validation. The actual HA fixture checks private
loading before listener ownership and rejection of conflicting/missing bindings.
Local regression passed: 907 tests, 853 passed and 54 Linux/root fixture skips.
Native run `47487524722` passed on ARM64 and AMD64 for source
`f04a53a0d70927ec45c0f3594028f54b5953993f`, including the actual HA private
callback startup marker and all 18 root service/configuration tests. Reviewed credential
handoff to parents, fresh identity acquisition and complete HA bootstrap remain
unfinished; live installation still needs owner approval. No HA changes or
notifications occurred.


## Explicit parent identity bootstrap — source only

`bind_standby_parents` accepts exactly one trusted `StandbyClient` for each of
Person A, Person B and gateway. It validates the complete role mapping before
performing any read, then obtains each boot identity over the existing bounded,
authenticated transport. All reads must succeed before it returns dispatch
bindings. A failure may leave earlier identities read, but returns no partial
mapping, creates no journal intent and never sends a standby request or retries.
Subsequent calls remain pinned to the client's verified parent boot identity.

The HA initializer now accepts explicit `standby_clients` as an alternative to
preverified `standby_bindings`. The manager copies the mapping before entering
its executor. Conflicting sources and invalid private callback configuration are
rejected before identity reads. Reads complete before journal/listener ownership
and bridge registration; startup failures cannot expose a partially bound admin
controller. Identity discovery is opt-in trusted startup I/O, not import-time or
constructor discovery. No endpoint credentials may come from browser arguments.

Local real-TLS tests cover all three role identities without authorizer calls or
standby events, complete role validation before network I/O, and a denied second
account without a partial result or third-account read. Actual HA lifecycle tests
also exercise explicit clients, no durable intents, conflicting sources and failed
identity acquisition. This is identity/bootstrap evidence, not stopped workers,
live barrier verification or rollout permission. Full local regression passed:
910 tests, 856 passed and 54 Linux/root fixture skips. Native run `47487818911`
passed on ARM64 and AMD64 for source `7a8935e0fec0d351bc1b84d8335474dd5061d146`,
including all 12 TLS/bootstrap tests and the actual HA parent-bootstrap marker.

Remaining integration work includes loading reviewed private parent endpoint/CA
bindings, connecting the installer to HA config-entry ownership and reviewed
Supervisor/observation providers, then owner-approved deployment and independent
Dot acceptance. No live HA or WhatsApp operation or notification occurred.


## Saved operator parent connections — source only

The private operator role folders now support `parent-ca.pem` and `parent.json`
(mode 0600, root-owned). JSON contains exactly `version: 1`, `account`, the private
IP HTTPS `url` ending `/internal/parent-standby`, and the reviewed `profile_digest`.
The control credential comes from that role's existing callback configuration;
there is no second token copy in the parent JSON. These are internal installer
inputs, not public app settings or MCP arguments.

`initialize_operator_parent` validates endpoint/CA/profile offline and writes the
CA before the exclusive JSON readiness marker. Existing or partial files require
review and are never overwritten. `load_operator_parents` validates all three
role folders and matches callback host/port/credentials against the previously
loaded bindings. It detects private-file/configuration drift before returning
clients. Loading creates no sockets or identity reads.

The HA initializer's explicit `standby_private_directory` path composes callback
loading, parent loading and fresh identity acquisition before journal/listener
ownership. It rejects simultaneous explicit clients, preverified bindings or
callback overrides; it cannot silently replace an existing authority source.
The existing lifecycle then owns startup, cancellation, command registration and
cleanup. Saved files do not grant maintenance permission or stop workers.

The root TLS fixture now provisions three real parent services, saves/loads their
connections offline, then verifies all identities without authorizer calls or
standby events. Negative cases cover foreign accounts, malformed profiles,
non-private endpoints, credential drift, unsafe permissions and partial files.
The actual HA fixture covers combined loading and rejection of conflicting input.
Local regression passed: 913 tests, 856 passed and 57 Linux/root fixture skips.
Native run `47488104947` passed on ARM64 and AMD64 for source
`fd7ca6bb79d9dce7213164e658fe043bdfb81169`, including all 21 root service/configuration
tests and the actual HA saved-parent startup marker. The installed integration/config-entry,
trusted Supervisor/observation provider composition and approved deployment are
still unfinished. No live HA changes, WhatsApp calls or notifications occurred.


## HA config-entry lifecycle adapter — source only

The operator bundle now includes `ha_config_entry`, with setup/unload entry points
for the candidate `whatsapp_cloud_setup` integration. It follows the pinned Core
2026.12.0 lifecycle: successful methods return `None`, runtime ownership lives in
`entry.runtime_data`, and setup errors use `ConfigEntryError`. See the official
[config-entry documentation](https://contributors.home-assistant.io/core/integrations/config-entries/)
and [pinned Core implementation](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/config_entries.py).

Trusted installation code must explicitly register bindings for the exact entry
before setup. Registration performs no I/O, copies configuration mappings and
rejects replacement of an existing binding. HA entry data/options must be empty:
no file path, credential, provider or permission can be supplied through them.
The process-local binding registry is installer state; it does not persist tokens
in HA config entries or make provisioning available through a browser tool.

Setup delegates to the existing owned integration lifecycle and records the owner
only after successful startup. Missing/invalid provisioning produces a generic
review-required error, with no automatic retry for failures that may retain
cleanup ownership. Unload awaits the existing shutdown barrier before clearing
runtime data. Failure/cancellation retains ownership; changed entry options do not
prevent cleanup of an already-owned runtime. Registration removal prevents later
setup but does not implicitly stop a running owner or revoke durable consent.

The native fixture now uses a real Core `ConfigEntry` for absent/duplicate
provisioning, successful setup, retained failed unload, cleanup despite changed
options, reload and removed-binding rejection. The isolated bundle fixture runs
the same adapter checks against namespaced code. Local bundle checks and full regression passed: 913 tests, 856 passed and 57
Linux/root skips. Native run `47488477410` passed on ARM64 and AMD64 for source
`c0ffdd32e95887c4c7409e88fe76bc30c7edc33f`, including the actual ConfigEntry
runtime-data lifecycle and isolated packaged lifecycle fixtures. This is an adapter, not an installed
integration: manifest/config-flow packaging, persistent trusted installer/provider
composition and real HA config-entry manager acceptance remain unfinished. No
live HA or WhatsApp access or notification occurred.


## Custom-integration candidate package — uninstalled

`scripts/build_cloud_integration.py --output <new-private-path.zip>` builds a
reproducible candidate under `custom_components/whatsapp_cloud_setup`. It includes
an HA manifest, the config-entry setup/unload adapter and the namespaced operator
library/catalog. A separate candidate manifest hashes every shipped file and marks
it uninstalled, unapproved and provisioning-required. Exclusive mode 0600 output
prevents overwriting a previous candidate. Building performs no installation or
runtime configuration.

The package currently advertises no user config flow. A trusted installer must
register exact private bindings before creating/setting up an entry; YAML inputs
are rejected. This intentionally remains an engineering candidate until persistent
provisioning and the user setup flow are implemented. Importing the package grants
no authority and starts no service. Version 0.0.1 identifies this uninstalled
custom-integration candidate, not any live WhatsApp app or gateway version.

The native fixture extracts the actual candidate into temporary HA configuration,
uses the real loader and config-entry manager, and checks setup, unload, reload and
setup rejection after trusted bindings are removed. Providers are synthetic and
must never be called; no live credentials, network connections or WhatsApp data
are supplied. A deterministic package/hash test passes locally. Full local regression passed:
914 tests, 857 passed and 57 Linux/root skips. Native run `47489376698` exposed a fixture initialization error on both architectures
(source `b2dc3e16c8fed001de8650efc689ab068b918807`): the device registry must be
set up before loading. This occurred before integration loading, so no manager
acceptance is established. The fixture now calls HA’s device-registry setup
function first; corrected native validation remains pending. This does not establish a
complete user installation experience or production readiness.


### Custom-integration manager corrections

Native run `47489544735` on source `6635db0b056af4599ed726fd783cb9b13d10ddb9`
passed registry initialization, then failed on both architectures because
`whatsapp_cloud_setup.config_flow` was missing. It predates the version-handler
correction and is not manager acceptance evidence.

Review of [pinned Core entry setup](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/config_entries.py)
showed that Core imports a config-flow handler and checks its version even for
installer-created entries. The package now ships a version-1/minor-1 handler.
Its user step always aborts with `private_provisioning_required`; it creates no
entry, takes no credentials and grants no permission. The manifest still does
not advertise a user setup flow. Native acceptance must include both corrections;
the existing local package test confirms the closed artifact includes the handler.
No installed component or live configuration was changed.

Native run `47489659578` passed on ARM64 and AMD64 for source
`a0f1be1c4f25768546a8b002cc50925732903793`. The actual custom-integration loader
and entry-manager setup/unload/reload/unprovisioned-denial marker passed on both
architectures. Both earlier failures are superseded by this evidence.


## Scoped Supervisor operator transport — source only

The private operator needs exact-app inventory reads during rollout preflight,
plus journal-bound install/update submissions and job polling. The previous
write-only transport rejected those preflight metadata routes, while the separate
inventory transport intentionally rejected mutations. `SupervisorOperatorTransport`
now composes both route sets for exactly the three reviewed app slugs, using the
existing fixed internal Supervisor endpoint and bounded HTTP implementation.

It copies the slug roster before use, rejects all foreign-app routes and excludes
options, start/stop, backup and general listing APIs. Update payloads remain exact
and require the separately verified recovery path; there are no automatic retries.
The existing rollout adapter still checks consent/journal state and binds job IDs
before polling. Transport availability is not authority to install or send messages.

Nine local transport tests and eight rollout-adapter tests pass, including actual
loopback HTTP for all three scoped app routes, rejected broader requests without
connection and a lost submission response with no retry. The native workflow now
includes the transport tests in both architecture jobs. Private startup provider
composition remains unfinished; no live Supervisor request or permission change
has occurred. Native run `47489961596` passed on ARM64 and AMD64 for source
`2fa839fce785fcce80c73bc4a276b494c11603eb`, including all nine Supervisor transport
tests and the exact combined operator-route fixture.


## Saved private Supervisor binding — source only

`cloud_operator_supervisor_config` exclusively provisions a root-owned mode 0700
directory with mode 0600 `supervisor.json`. Its exact schema is `version: 1`,
`slugs` (one entry per Person A, Person B and gateway) and `token`. The token is
supplied by trusted installation code, never discovered from environment or
accepted through HA entry data/options. Provisioning returns no credential and
retains existing/partial state for review instead of overwriting it.

Loading requires the saved role-to-slug mapping to equal independently supplied
operator bindings. Private-file ownership, mode, link count and stability are
checked before returning the scoped Supervisor transport. Construction/loading
performs no network request and grants no authority. A later credential change
requires explicit lifecycle reload; it is not silently followed by a running
transport. No credentials or deployment-specific values belong in Git or prompts.

The operator initializer now accepts an explicit `supervisor_directory` in place
of an injected `request` provider. Conflicting sources fail before loading. Invalid
private configuration prevents parent identity reads and journal/listener
ownership. Observation and preflight providers remain required and independent;
loading Supervisor credentials does not satisfy preservation/recovery/maintenance
checks, create consent or submit a rollout.

Root-native tests cover private offline provisioning/load, exact account mapping,
no overwrite, unsafe permissions/links, interrupted state and configuration drift.
The actual HA fixture checks private loading without provider calls, conflict
rejection and failed-load cleanup. Full local regression passed: 918 tests, 858 passed and 60 Linux/root skips.
Native run `47490266736` passed on ARM64 and AMD64 for source
`8759cf5ba1e4f4959a45382e95bebf8dd1f96c92`. Both job logs include the actual HA
Supervisor binding startup marker and all three root-private configuration tests.
Persistent complete installer recipes, observation/preflight composition,
user setup flow, approved deployment and production acceptance remain unfinished.
No live HA or WhatsApp operation or notification occurred.


## Remaining production provider composition — code review, December 5

The native tests above establish library and HA lifecycle behavior, not a working
persistent installer. Inspection of the current source confirms these dependencies:

1. `ha_config_entry.register_entry_bindings` stores trusted providers only in
   `hass.data`. Reload works within that process, but a Core restart loses that
   registry. A persistent, private installer recipe must reconstruct and validate
   all providers before config-entry setup; entry data/options remain unsuitable
   for credentials or arbitrary callable selection.
2. `RemoteInstallationInspection` uses `collect_rollout_review`, which deliberately
   returns review evidence, not the executor's observation contract. Its source,
   completeness, runtime-health and recovery flags remain false. A production
   adapter must establish these properties from bound transports and current
   observations; copying review fields and changing flags is insufficient.
3. Running-image collection pins container/image/start identities. A rollout
   replaces those identities, so post-update observation needs an explicitly
   validated new binding against the reviewed target artifact. Reusing pre-update
   bindings must fail; following an arbitrary replacement must not be allowed.
4. `RemotePreservationCollector` deliberately excludes work counters from stable
   configuration hashes. Preflight therefore needs a separate fresh maintenance
   check, tied to the accepted standby intent and parent boot. A matching settings
   hash or an empty queue alone cannot establish a held maintenance barrier.
5. Backup metadata/archive acquisition is not restore verification. Preflight must
   bind the named recovery reference to the verified recovery procedure and exact
   account/version coverage before returning `recovery_verified=true`.

Implementation order: complete these observation/recovery providers and their
synthetic replacement/restart/failure tests; persist the closed installer recipe;
then finish the user setup flow and build matching candidates. Approved live
installation and independent Dot acceptance follow those steps. No existing
expired grant is renewed by this review, and no live operation was performed.


## Replacement image binding — source only

`bind_running_images` now acquires fresh private container/run bindings for exactly
three independently reviewed app names and explicit per-role target bundles. It
supports mixed reviewed versions during sequential rollout. There is no container
listing, fallback image, mutation of prior bindings or automatic rollout advance.
The trusted caller must still authenticate Docker access and bind names to HA apps.

Collection checks target image identity before accepting each container, then uses
the existing two-pass image/run verifier. Container ID, PID and start-time changes
between initial acquisition and verification fail the entire result. One 30-second
monotonic budget covers acquisition and verification. Private bindings are returned
separately from the redacted report; neither should be interpreted as health,
maintenance, recovery or execution authorization.

Eight local running-image/binding tests pass, including replacement between reads,
foreign names/images, unknown targets, unchanged prior bindings and total deadline.
Nineteen related review tests also pass. The native HA workflow now runs this test
file on both architectures. Native run `47490811640` passed on ARM64 and AMD64 for source
`aa6417c01e8596f3690ad176efb5c2a24a557e68`; both job logs include the replacement,
restart-race and whole-acquisition deadline tests. This
helper is not yet connected to a production observation provider or installed.


## Fresh bindings in installation inspection — source only

`RemoteInstallationInspection` accepts explicit `container_names` as an alternative
to fixed `image_bindings` (pass `None` for the latter). Each invocation acquires
fresh private run bindings against the independently supplied expected bundle for
each role, then runs the complete inventory/image/preservation review using those
fixed bindings. A restart during that review is rejected rather than followed.
No bindings are cached or written back, and construction performs no Docker or
Supervisor request. The existing fixed-binding path remains supported.

A single 30-second monotonic and wall-clock budget now covers acquisition and
review together. Conflicting sources fail before private preservation loading;
errors are sanitized. Expected bundles remain explicit and never switch based
on a detected image. Inspection continues to return review-only evidence with
all authorization, recovery and runtime-health flags false.

Seven local inspection tests pass, including real collector composition across
successive container replacements, mid-review restart, conflicting inputs, shared
time budget and failed acquisition followed by a fresh retry. Production executor
observations, recovery verification and persistent installer wiring remain open.
Nothing was installed or enabled on live HA.


Inspection composition native run `47491041287` passed on ARM64 and AMD64 for source
`20493a8206057149d9f6c4db88abd829e6daf119`. Full local regression passed: 927 tests, 867 passed and 60 Linux/root skips.
Both job logs include the real collector replacement, mid-review restart and
combined timeout tests. The earlier binding-only native run
`47490811640` passed on both architectures.


## Current approved hold observation — source only

`StandbyDispatch.observe_approved_hold` supplies private, fresh status evidence for
an already committed standby intent. It requires active durable consent before
and after the read, exact approval identity in the saved intent, the bound parent
boot/profile and a current `held` response. Missing intent, requested/failed phase,
unavailable parent, expiry, revocation and another approval's old hold all fail.
It sends only `status`; it cannot dispatch standby, rebind a parent or renew consent.

Historical reconciliation remains available after expiry, but is deliberately a
separate API. A hold observed here is still not complete rollout preflight: callers
must establish authenticated parent/image provenance, recovery readiness and fresh
whole-operation timing. The response keeps `live_barrier_verified` and
`execution_authorized` false. No tool or live permission was added.

Fifteen local dispatch tests pass, including the three new approval/current-status
cases and consent loss during the read. Existing native workflow coverage includes
this test file; native validation of this addition is pending. Full provider
composition and persistent installer wiring remain unfinished.


Approved-hold source `74806b1` passed native run `47491197084` on ARM64 and AMD64.
Both job logs include the three current-hold approval/read tests.
The related local standby suite passed 89 tests (69 passed, 20 Linux/root skips).
These are source/fixture results; no live parent request or HA notification was sent.


## Maintenance phases across replacement — verified local contract

Preflight cannot use one stopped-parent predicate for every rollout phase. The
account parent's standby handler stops its backend, publisher and media workers
before acknowledging `held`; requiring that same state during a connection-health
probe would make successful verification impossible.

The durable gate already supports the required distinction:

| Phase | Required evidence | What it does not permit |
| --- | --- | --- |
| Before replacement | Exact approved old-parent hold, closed admission, zero active/unknown work, usable recovery point | New account operations or inferred post-update health |
| Replacement started, under verification | New reviewed image/run and parent identity; same durable maintenance cycle; admission still held; only one tracked supervision reservation; zero account work and unknown outcomes | Treating supervision as account work, opening admission, or reusing the old parent hold |
| Release | Verified target configuration/health and explicit controlled release procedure | Automatic release on restart, elapsed time, or a successful image check |

A new controller lifecycle test covers both accounts: close the old supervised
runtime cleanly, reopen the durable gate, begin replacement supervision, verify the
same held cycle and `(active, supervision_active, unknown) = (1, 1, 0)`, then attempt
operations through both real cloud and legacy participant sockets. Both remain
denied. The replacement cannot claim stopped-runtime hold before its own clean
worker confirmation. All 12 local controller tests pass.

This proves the local gate/controller contract only. The production provider still
needs phase-aware authenticated observations and a narrowly scoped internal health
probe while ordinary account admission remains closed. It must not promote sampled
counters alone into a maintenance guarantee. No health bypass, live permission,
rollout preflight provider or release path was enabled by this test.


## Exact-name Docker transport for replacement inspection — source only

Fresh replacement binding previously had no concrete matching Docker transport:
`DockerInspectionTransport` intentionally pins old container IDs. The new separate
`NamedDockerInspectionTransport` accepts exactly three role bindings, each with
`container_name` (a leading slash followed by one safe name) and an exact reviewed
`image_id`. It reads only those container-name routes and image IDs; no listing,
mutations or fallback from a missing ID are added. The existing ID-pinned transport
continues to require its original schema.

Both modes share the bounded Unix-socket HTTP implementation, socket ownership and
identity checks, response limits, no redirects/retries and sanitized failures.
Name responses must identify the exact requested name and a valid container ID.
The replacement collector then checks the reviewed image/run and repeats reads to
reject observed replacement races. Name-to-HA-app provenance is still supplied by
trusted installation code, not inferred from the Docker response.

Nine local transport tests pass. Coverage includes real Unix-socket name/image
requests, invalid/duplicate names, foreign roles, copied configuration and a full
named-transport-to-replacement-collector round trip using reviewed image fixtures.
Seven installation-inspection tests also pass. Native workflow coverage now includes
this transport file. Live Docker privileges, HA configuration and account permissions
were not changed. Production health/recovery composition remains unfinished.


## Private connection-health handler — prepared, unmounted

Code inspection confirmed the original cloud `connection_status` is an accounted
MCP operation and correctly fails when maintenance admission is closed. It must
not be exempted in the general cloud middleware. The pinned WhatsApp `Status()`
implementation reads local connection/login/pairing state; its JID field must be
removed from operator health responses.

The new standalone `NewOperatorHealthHandler` prepares a fixed read-only handler
for `/internal/operator-health`. It requires a dedicated supplied credential and
nonce header, accepts only GET with no query/body, and returns protocol/account/
nonce plus three boolean status fields. Its callback type cannot contain a JID,
QR code, message or contact. Invalid requests never invoke the callback, errors are
generic and responses forbid caching. No MCP tool dispatcher is accepted.

The constructor mounts nothing. There is no startup activation, credential loading,
cloud exposure or live health bypass. Trusted integration must supply private
transport, a separate operator token and a bounded local-memory callback, bracket
health with reviewed run/parent identity and enforce the correct maintenance phase.
The handler is a source component, not a completed health provider.

Three Go tests cover both account responses, request/authentication denials before
probing, invalid construction and sanitized provider failure. Go is unavailable
locally, so compilation/tests are pending in the native workflow; no pass is claimed.
The workflow tests these standalone standard-library files on both architectures.
The full cloud candidate build will also include them through the existing glob.


## Private connection-health client — source only

`OperatorHealthClient` prepares an offline-bound client for an explicit Person A/B
private-IP HTTPS endpoint and supplied CA/operator credential. Each call sends a
fresh nonce in a body-free GET to `/internal/operator-health`. It validates the exact
six-field response, account, nonce, integer protocol and three boolean flags; extra
identifiers, wrong-account responses and malformed flags fail. Only the three
booleans are returned to the existing inspection health-provider interface.

The client reuses the existing observation transport's bounded TLS handshake and
whole-response deadline, strict framing, size limit, no redirects and no retries.
A private wire-request hook preserves the original observation POST behavior while
supporting this fixed GET route. No environment credential loading, MCP tool call,
listener startup or maintenance admission change occurs. The operator candidate
package now includes this client, without enabling it automatically.

Three real loopback TLS health-client tests, seven existing observation transport
tests and six package-building tests pass locally. The Go handler test step passed
on both architectures in run `47491788934`; the overall run was still active at
inspection, so overall acceptance is not claimed. Handler/client interoperability,
private provisioning/startup and production phase-aware preflight remain open.

The separate exact-name Docker transport native run `47491549465` passed on both
architectures, including its real Unix-socket replacement-collector composition.


## Cross-language private health acceptance — prepared

The standalone Go handler native run `47491788934` passed on both architectures;
all three handler tests compiled and passed. The original local limitation (no Go
compiler) remains, but it no longer leaves that source uncompiled/unverified.

A new native fixture starts the real Go handler with `httptest.NewTLSServer` and
launches the actual Python `OperatorHealthClient` using only the fixture server's
certificate. Both account cases perform two successful status reads, reject a
foreign account's response, and reject a wrong credential. Callback counts ensure
no retry or unauthorized callback occurs. Each subprocess has a 30-second ceiling.
The fixture uses synthetic metadata only, no WhatsApp backend or live credential.

Native HA workflow runs this test explicitly with the client source path. Other
Go suites skip this fixture unless its explicit environment switch is supplied;
that skip is not interoperability acceptance. Execution of the new cross-language
test remains pending. Neither handler nor client is configured on live HA.


## Saved private health bindings — source only

`initialize_operator_health` exclusively creates a root-private directory and
mode-0600 `health.json` containing exact Person A/B URL, CA and separate token
bindings. Both accounts must validate before any destination is created. Duplicate
credentials/endpoints, extra fields, unsafe files and existing/partial destinations
are rejected; no implicit overwrite, repair, environment discovery or request occurs.

`load_operator_health` compares saved account URLs with independently reviewed
expected URLs and checks private-file/directory stability before returning clients.
The caller must still verify deployment identity and keep credentials out of entry
data, logs and Git. Loading does not mount the backend handler or authorize work.

`RemoteInstallationInspection` accepts the explicit pair `health_directory` and
`health_urls` as an alternative to injected `account_health` callbacks. Missing or
conflicting sources fail. Loaded clients supply the existing three-flag inspection
probes; initialization performs no health call. This wires saved client configuration
to review, not to production execution or general cloud access.

Eight local inspection tests and six package tests pass. Three new root-only tests
cover private offline load, no overwrite, wrong mappings, duplicate credentials,
partial state and unsafe file permissions/links; they skip locally and are queued
for native validation. Private health-client native run `47492018233` passed on
both architectures, including the real TLS account/nonce/response-schema tests.
Backend handler private startup/provisioning and full phase-aware preflight remain
unfinished; live HA and WhatsApp permissions are unchanged.


## Owned private health listener — source only

`StartOperatorHealthServer` now owns a dedicated TLS listener and the fixed private
health handler. Disabled configuration returns without I/O. Enabled startup requires
an explicit Person A/B binding, private literal-IP/nonzero-port address, supplied
certificate/key matching that IP and current validity, a separate operator token and
bounded local status callback. It does not mount anything on cloud or legacy muxes.
No files, environment credentials, public routes or permissions are discovered.

The owner exposes `Check` and context-bounded `Close`. Read/header/write/idle limits
bound HTTP handling; unexpected server termination makes checks fail. Shutdown must
finish before releasing the backend status provider. If an active callback prevents
shutdown before its deadline, the owner returns an incomplete-cleanup error; the
caller retains ownership and may explicitly await cleanup again. No automatic
listener restart or callback abandonment is implemented.

Three Go lifecycle tests cover disabled/invalid startup, certificate/address checks,
actual listener ownership and duplicate binding, idempotent close, real TLS requests
and shutdown with an in-flight callback. They are prepared for native validation;
local Go compilation is unavailable. Private file provisioning and account-main
startup/stop wiring are still required before the listener can be installed.

Native interoperability run `47492125767` passed on ARM64 and AMD64. Both job logs
contain Person A and Person B Go-handler/Python-client TLS PASS markers. That proof
covers the handler/client protocol; it does not claim the new owned listener's tests
have passed, nor that any listener is enabled on live HA.


## Backend health private-file startup hook — source only

`LoadOperatorHealthServerConfig` reads `health.json`, `tls-cert.pem` and `tls-key.pem`
from an explicitly supplied account-private directory. Directory/file ownership
must match the backend runtime UID, with modes 0700/0600 and single-link regular
files. The loader rejects symlinks, duplicate JSON keys, unknown schema fields,
wrong accounts, trailing JSON and supplied forbidden-token matches. It checks
file identity/stability and rereads all three files before returning configuration.
The JSON schema is exactly version=1, account, address and token; certificate and
private key remain separate files. Nothing is written, repaired or discovered.

`StartConfiguredOperatorHealth` performs no work when disabled; when explicitly
enabled it loads that configuration and starts the existing owned TLS server.
Trusted startup must supply existing cloud/legacy tokens as forbidden values and
wire a local status callback. TLS/address validation remains in server startup.
This hook is not yet called by account main, so no route is activated by packaging
these files or by existing account options.

Two Go tests cover actual configured startup/close, disabled no-I/O behavior,
account/token separation, malformed JSON, file modes and links. Compilation and
execution are pending native validation. The final account-main lifecycle patch
must close this owner successfully before releasing its backend provider and must
surface listener failure to the managed parent; a log-only shutdown is insufficient.

The operator-side saved-health configuration passed native run `47492315261` on
ARM64 and AMD64, including all three root-private file tests. That result does not
cover this new backend-side loader. No live configuration or permissions changed.


## Backend health material provisioning — source only

`initialize_backend_health` exclusively prepares `/data/cloud-operator-health`
under an explicitly supplied account data root. It requires root execution, an
explicit non-root runtime UID/GID, Person A/B account, private IP/port, supplied
operator token, existing tokens to exclude reuse, and matching certificate/key.
A bounded in-memory TLS handshake verifies the key, certificate, validity and IP
without sockets. It writes only the three files expected by the Go loader.

The installer verifies the data-root identity, then gives the private directory
and files to the specified runtime owner (0700 directory, 0600 files). Existing
or partial state is never overwritten or repaired. Invalid TLS leaves no startup
JSON; partial state remains for explicit review. No listener, options, environment
flag, grant or client distribution is activated. Tokens/key bytes are never
returned. The operator package includes this trusted installer helper.

Three root-only tests cover both account file schemas/ownership, offline setup,
no overwrite, early invalid-binding rejection and retained invalid-TLS state.
They skip locally and require native validation. Six local package tests pass.
The backend configuration/lifecycle test steps in run `47492660065` have passed
on both architectures, but the overall run was still active at the last check.
Final account-main ownership integration and production preflight remain open.


## Account-main private health ownership — source only

The pinned account-main patch now connects the private listener behind explicit
`HA_DOT_OPERATOR_HEALTH_ENABLED=true`, requiring managed account startup. No normal
option enables it and no existing setting is changed. It uses the fixed private
health directory and the managed account identity, excludes the legacy credential
and (when cloud is enabled) the bounded private cloud-token file, and supplies a
callback returning only local WhatsApp connection/login/pairing booleans.

The owner exposes a completion channel, with nil for disabled startup. Main watches
that channel alongside its existing server/context. Unexpected listener exit closes
the account HTTP server and returns a generic error, allowing the managed parent to
retain failed-runtime responsibility. The health owner is registered after the
backend, so deferred shutdown waits for health callbacks before `client.Stop`.
That cleanup uses no cancellation deadline: a broken local callback keeps ownership
until it drains or the outer managed stop deadline terminates the process uncleanly.
It must never log a timeout and proceed to release the provider as if cleanup passed.

The revised patch round-trips against pinned source and remains compatible with the
subsequent reaction patch. Eight local managed-entrypoint tests pass. Native workflow
now compiles all patched account packages and runs `TestOperatorHealth` against that
source, in addition to standalone protocol/lifecycle tests. This new main wiring's
compile/runtime acceptance is pending. Parent-side activation/configuration binding,
protected-state inventory coverage and full production preflight remain required;
no candidate image was rebuilt or installed and no live health server was started.

Backend config-loader native run `47492660065` completed successfully on ARM64 and
AMD64. Its scope precedes this new main integration.


## Private health preservation inventory — source only

The account protected-file inventory now includes all three optional backend health
files under `cloud-operator-health`, owned by the actual account runtime UID 65532.
They remain private, including the certificate. Files are fingerprinted whenever
present even with the listener disabled; explicit runtime enablement still requires
all three through the Go loader. The inventory remains within its 32-source bound.
Gateway layout and account feature-switch schema are unchanged.

This intentionally changes expected account inventory/profile digests. Matching
operator and parent profiles must be reviewed and distributed together; stale
profile expectations must fail rather than silently rebind. These files contain
configuration, not a new source of approval or artifact provenance.

A root-native reader test verifies addition, mutation, removal and wrong-owner
rejection without returning private material. Provisioning fixtures now use UID/GID
65532 to match A/B (the API still takes an explicit reviewed runtime owner). Four
local inventory tests and eight managed-entrypoint tests pass; the reader binding
test passes locally and its ten root-only cases skip. Full local regression is in
progress; native reader validation is pending for this inventory change.

Backend health material native run `47492824637` passed on ARM64 and AMD64, including
both-account ownership/no-overwrite and invalid-TLS partial-state tests. The full
patched-account compilation/health step in `47493044622` passed on both architectures;
the overall workflow was still active. No live files, profiles or options changed.


## Generated parent health activation — source only

The generated A/B parent now removes any inherited `HA_DOT_OPERATOR_HEALTH_ENABLED`
value and derives it only from `backend_health_ready`. An absent health directory
preserves disabled behavior. Present files require root validation of the canonical
data root, expected backend UID/GID, private modes, complete configuration, exact
account, private IP/port, matching TLS material, credential separation and a valid
managed observation artifact/profile binding. Partial or mismatched state fails
startup before launching managed workers. Files are rechecked after validation.

Valid pre-provisioned files plus the separately bound managed startup explicitly
enable the backend on its next start. Provisioning alone does not open a listener;
activation occurs at this validated parent lifecycle point. No HA option default
or environment-only bypass is added. The Go backend independently revalidates its
files before binding, covering changes between parent review and backend launch.

The private file/directory helpers now accept an explicit owner keyword, defaulting
to root so all existing callers retain their requirements. Health validation passes
the reviewed account UID; it does not relax unrelated observation/standby ownership.

Eight local generated-entrypoint tests pass, including rejection of inherited
activation without files, and six package tests pass. Four root-only provisioning/
activation tests cover both accounts, missing artifact/managed binding, missing
cloud credential and token reuse; they skip locally and await native execution.
The preceding full local inventory regression passed 946 tests (879 passed,
67 Linux/root skips). Current parent activation is not deployed; matching profiles,
approved rollout and full phase-aware preflight still remain.


## Maintenance-cycle continuity during state reads — source only

Review found that identical phase/counters do not establish the same maintenance
cycle: a hold can be released and recreated without changing those counters.
The internal maintenance-owner IPC is now protocol 3. It returns a keyed, account-
bound `cycle_fingerprint` alongside the existing counters. The raw maintenance ID
is never returned. The fingerprint is stable for the same cycle/credential and
changes for a different cycle. Clients require the exact new protocol and digest
shape; an old response cannot silently satisfy the new contract.

`AccountStateReader` compares the cycle before and after its file passes: direct
local gate reads use the owner ID, private socket reads use the fingerprint. It
rejects a changed cycle even if all counters and file bytes match. The external
account-observation protocol remains 4 and its existing response shape is unchanged;
this change does not yet expose cycle evidence to the rollout coordinator.

Local maintenance-status tests passed (17 cases, 8 Linux skips); observation tests
passed (45 cases, 18 Linux/root skips). New tests exercise a real release/rehold with
unchanged counters and reader rejection when that transition occurs between file
passes. The reader case requires native root execution. Matching status-owner/client
source is required; mixed protocol versions fail closed. No live IPC was changed.

Private-health preservation native run `47493201113` passed on ARM64 and AMD64,
including the optional health-file mutation/ownership/redaction test. Current
cycle-continuity native validation and external preflight composition remain open.


## Account maintenance-cycle evidence — source only

Account observation protocol 5 now exposes `maintenance_cycle_digest`, a keyed,
account-bound digest separate from protected configuration and inventory digests.
It lets a future phase-aware coordinator compare durable hold cycles without
publishing raw maintenance IDs. Matching reader credentials and the same reader
path are required for comparisons; credential rotation invalidates continuity.
The reader still rejects a cycle change during observation. Strict clients reject
older protocols and malformed digests instead of silently accepting missing evidence.

Preservation deliberately excludes this cycle digest from its configuration hash:
a new maintenance cycle is not a configuration change. Neither observation nor
preservation now grants execution or proves a live maintenance barrier. Production
phase-aware preflight, recovery verification and installer reconstruction remain
outstanding. No live service, grant, tunnel, or recipient permission changed.

Local full regression: 952 tests, 881 passed and 71 environment-dependent skips.
Root-only cycle continuity and assembled gateway checks require native validation.
Generated-parent health activation passed native ARM64/AMD64 run `47493453878`;
internal IPC cycle-continuity run `47493668655` was still running at this update.


Native cycle-continuity run `47493668655` failed on both architectures because the
UID-separation fixture still expected the old counter-only status shape. The
fixture now checks the new cycle fingerprint, repeat stability and protocol-5
reader evidence while retaining UID/secret/stop assertions. This is a test-contract
correction; native acceptance remains pending, not passed. Protocol-5 initial run
`47494010680` predates that fixture correction and is superseded for acceptance.


## Phase-aware held-account inspection — source only

The private preservation collector now also reads held maintenance evidence via
`observe_held(expected_cycles, supervised_roles)`. It requires an exact three-role
cycle roster and explicitly identifies supervised replacements. Stopped old
parents require zero active/supervision tickets; reviewed replacements require
exactly one supervision ticket and no ordinary work. Both require held admission
and zero unknown outcomes. Two fresh passes reject cycle, configuration, inventory,
profile or counter changes, within a 30-second monotonic/wall-clock budget.

`RemoteInstallationInspection` optionally brackets the entire image/configuration/
health review with these observations and rejects changes across that interval.
Bindings are copied, results are not cached, and failures return no partial review.
The output still does NOT authorize execution or certify a maintenance barrier:
trusted installer code must bind cycles to approved parent holds and verified runs,
prove admission coverage, and verify recoverability before supplying executor
preflight. This phase-aware inspection is now implemented; that final composition
and durable installer reconstruction remain incomplete. No live changes.

Targeted local tests: 13 preservation and 9 inspection tests passed, covering old
holds, supervised replacements, wrong phases, unknown/work tickets, changed cycles,
configuration drift, elapsed-budget/clock failure and review bracketing. Native
run `47494046726` for the preceding protocol/UID-fixture revision is still running.


## Private health consistency in installation CLI — source only

The installation review CLI now shares the strict A/B private health parser and
client with trusted inspection, removing the stale gateway MCP health dependency.
It rejects legacy MCP URLs and shared account endpoints/credentials, and requires
no normal WhatsApp admission during a maintenance review. Five command tests and
three local TLS client tests pass; three root-private configuration tests skip on
this Mac and have prior native coverage. No live health call or deployment.

Protocol-5/UID-fixture native run `47494046726` completed successfully on ARM64
and AMD64. Logs explicitly show real cycle-evidence/configuration-independence,
assembled gateway and root-reader/non-root-owner checks passing. Phase-aware
inspection run `47494203909` remains in progress. Final maintenance preflight,
recovery verification and durable installer reconstruction are still required.


Full local regression after phase-aware inspection completed: 957 tests, 886
passed and 71 environment-dependent skips (`/tmp/wa-held-inspection-local.log`).
The command ran while the subsequent CLI edit was being made, so it is not treated
as an immutable-source acceptance result for that edit; the five targeted CLI
tests above are the specific local evidence. Native validation of the committed
CLI revision is dispatched separately. No live system changes or notifications.


## Approved old-parent hold and cycle binding — source only

`RemotePreservationCollector.observe_approved_holds` now joins the existing durable
standby intents to fresh account observations. All three dispatchers must share the
same journal, consent and approval, with exact account/profile matches. It checks
current approved parent holds, acquires cycle/configuration observations, verifies
two stable stopped/held passes, then rechecks those same parent holds. Expiry,
revocation, a failed parent, changed cycles/configuration/counters or a 30-second
budget violation rejects the entire result. It performs only status/observation
reads; it does not dispatch standby or create consent.

Installation inspection can use this source directly through `approved_holds` and
brackets its full review with those correlated observations. That mode is mutually
exclusive with supplied replacement-cycle/supervision bindings. The private result
retains parent runtime/request/approval correlations and cycle evidence for trusted
coordination; it is not exposed by the administrator's sanitized review response.
It still does not certify image/parent provenance, admission coverage or recovery,
and never sets execution authorization. Those final preflight requirements and
persistent installer reconstruction remain unfinished. No live change.

Local checks passed: six new real journal/consent/parent RPC composition tests,
nine inspection tests, thirteen preservation tests and two package tests. The
composition tests cover expired/failed holds before reads, revocation during reads,
cycle changes, account/profile mismatch and complete inspection bracketing. They
use synthetic observations, not live HA or WhatsApp. Native coverage is added to
the existing assembled gateway test step.

Earlier phase-aware inspection run `47494203909` passed ARM64 and AMD64. Logs
explicitly confirm phase distinction, elapsed-budget checks and review bracketing.
The current approval correlation revision awaits its separate native run.


## Native CLI fixture correction

Native run `47494442962` failed on both architectures in the private review/health
composition fixture: it patched the removed `AccountHealthTransport` symbol. The
fixture now runs the actual private health roster parser with distinct A/B TLS
endpoints and checks each account/credential binding. Only the network client is
synthetic; existing real private-root preservation, running-identity drift and
journal assertions remain intact. Syntax checks pass locally; this root fixture
requires a new native run. This is not a live health or recovery result.
Run `47494619996` predates the correction and cannot establish complete acceptance
of the current CLI source. No live configuration, permission or notification change.


## Required recovery content verification — source only

Backup archive verification, its bounded worker and acquisition now accept an
optional trusted `required_files` manifest. It has exactly the three component
roles, each mapping canonical archive-relative paths to exact `size` and
`sha256` values for required files, or `{"absent": true}` for required absences. All roles need at least one requirement; the total is capped at
256 files. Paths, facts and roles are validated/copied before acquisition. The
worker's existing 16 KiB request limit also applies. Missing files, wrong sizes or
hashes reject the whole archive. Digests are computed during bounded streaming;
no archive member is extracted and no plaintext file is written.

Evidence exposes only `required_content_verified` and per-component counts, not
paths or content hashes. Omitting the manifest explicitly yields false. Worker
and acquisition reject missing/false requested-content evidence, and acquisition
still removes its temporary encrypted copy on verification failure. Existing
transport provenance, archive integrity and encrypted format checks remain.

This improves recovery preparation but is NOT restore verification: the caller
must derive the manifest from the actual quiescent installation and its recovery
inventory, including mutable session/journal state and any required SQLite sidecars.
These functions do not assert that the supplied list is complete, that databases
are logically consistent, or that a target version can restore them. The existing
`recovery_verified=false` and `execution_authorized=false` remain mandatory.
No live backup was accessed or created.

Local backup tests: 23 cases, 22 passed/one Linux-only skip; two package tests pass.
Native SecureTar fixtures now check exact content and missing/size/hash denials in
all plain/v2/v3, compressed/uncompressed modes, including the real bounded worker.
Those new native cases are pending. Final recovery/installer work remains open.


## Approved-hold native acceptance and fixture cleanup

Native run `47494701662` passed ARM64 and AMD64, including the real journal/consent/
parent-RPC approval correlation, inspection bracketing, and corrected private
health review/preservation fixture. This verifies synthetic composition only;
container provenance, recovery and live deployment remain separate requirements.

Log inspection also found ResourceWarnings from the standby test helper: SQLite's
transaction context manager does not close its independent read connection. The
helper now uses `contextlib.closing`, retaining the assertion that the standby
intent is committed before dispatch. Fifteen standby tests and six approval-
observation tests pass locally. A follow-up native run must verify warning removal;
the previous green result alone does not establish leak-free test execution.
Required-content encrypted-backup validation remains running in `47494963872`.


## Required absence checks and local regression

The required-content manifest now represents explicitly absent paths as
`{"absent": true}`. Archive verification rejects that path or descendants,
including directory entries; successful evidence counts required files and
required absences separately. The worker validates both counts against the
requested manifest. This is necessary for eventual recovery inventories involving
SQLite journal/WAL files: checking the database bytes alone cannot prove that an
unexpected sidecar is absent. This does not generate or assert a complete inventory.
Native fixtures cover expected absence, an unexpectedly present file and an
unexpected descendant, across all six encrypted/compressed archive variants.

Prior full local suite completed: 970 tests, 898 passed and 71 environment skips.
The fixture-only SQLite-close change occurred during that run; its 21 targeted
checks are separately recorded. Current backup tests pass: 24 cases, one Linux
skip. Required-absence native validation is pending. No live reads, grants,
deployments or HA notifications were performed.


## Account-local recovery manifest collection — source only

`cloud_recovery_manifest.collect_recovery_files` now produces one account's private
required-content map from an explicit relative-path inventory. Each source entry
specifies its expected UID and whether absence is allowed. Present regular files
are streamed to size/SHA-256 facts; absent optional files produce `{"absent": true}`.
Archive keys use the app backup's `data/` prefix. The caller must review this layout
and compose all three role maps for backup acquisition; no discovery or public
endpoint is added. Content hashes and paths are sensitive internal data.

The collector requires the exact same account-local maintenance cycle, held with
zero work, supervision and unknown outcomes, before/between/after two file passes.
It accepts the owned gate or the bound private owner-status client without opening
another process's SQLite store. Symlinks, hardlinks, unsafe modes/owners, missing
required files, changing content/identity and replaced directories are rejected.
Directory-relative descriptors and path re-resolution keep file selection bound
to the private root. No snapshot, sidecar, manifest file or plaintext copy is written.
Default bounds are 256 entries, 4 GB read per pass and 120 seconds, with a maximum
300-second cooperative deadline. A production caller must still own a hard-bounded
worker; this function alone cannot interrupt blocked kernel I/O.

The result explicitly retains `inventory_complete=false`, `recovery_verified=false`
and `execution_authorized=false`. Selecting a complete reviewed runtime inventory,
SQLite logical consistency, source/backup-time correlation, bounded worker wiring
and restore compatibility remain outstanding. The helper is packaged as internal
operator code and tested using temporary synthetic files; it was not run on live
account data. Six local source-reader tests and two package tests pass. Native
coverage is added to the existing isolated test job and remains pending.

Required-content native run `47494963872` passed ARM64/AMD64, including all six
plain/v2/v3 compressed/uncompressed modes, content mismatch denials and bounded
worker equality. Required-absence tests are newer and await their own native run.


## Bounded recovery-manifest worker — source only

`cloud_recovery_worker.collect_recovery_in_worker` now owns a separate Linux child
for source-file collection. The caller supplies an explicit private status socket,
account credential, expected peer UID and current cycle fingerprint. The child
constructs the read-only maintenance client; it never opens the owner's SQLite
database. Secrets travel only in bounded anonymous-pipe input, not argv, environment
or files. The existing bounded exchange owns the child process group and deadline.
The child limits CPU/address space, disables core dumps and regular-file writes,
and returns no result unless collection and clean process exit succeed.

The parent validates exact account, requested path set, optional-absence decisions,
size/hash facts and false authority flags before returning sensitive internal
manifest data. Requests and responses are limited to 16 KiB, so the wire limit may
be reached before the collector's maximum entry count. No retry, token discovery,
public MCP exposure or live invocation is introduced. The worker is a resource
boundary, not a filesystem/network sandbox. Inventory completeness, runtime source
binding, backup-time correlation and logical restore compatibility remain required.

Local recovery tests: 10 cases, nine passed/one Linux-only skip; two package tests
pass. Added native acceptance uses an actual child, private owner socket, held
cycle and temporary files; it checks hash/absence equality, no created data files
and denial when supervision is active. Native execution remains pending. The
source collector is now available through a bounded API, but production recovery
provider composition and installer deployment are unfinished.

Earlier required-content and fixture-cleanup run `47495065583` completed on both
architectures. Warning removal still needs explicit log review; a green run alone
is not used to claim that every prior diagnostic disappeared.


## Recovery layout evidence and required-absence native result

[The recovery layout review](cloud-recovery-layout.md) now records source-verified
account/gateway database locations, shared WhatsApp session/archive storage, WAL
versus DELETE journaling and managed child umask. This is a source inventory review,
not live data inspection or a complete recovery manifest. In particular, immutable
SQLite reads must not be used to ignore potentially uncheckpointed WhatsApp WAL.
Logical consistency and restore compatibility remain open production requirements.

Required-absence run `47495212806` passed ARM64 and AMD64, including its encrypted
archive matrix and worker checks. Its complete logs contain no `ResourceWarning`
or `unclosed database` diagnostics, providing follow-up evidence for the fixture
connection-close correction. Source collector and worker runs remain pending.
No live data, permissions, deployments or notification changes.


## In-memory SQLite archive integrity — source only

Required archive facts can opt into `sqlite: true` alongside size/SHA-256. That
requires explicit absence records for the same path's `-wal`, `-shm` and `-journal`.
A present sidecar or descendant rejects the entire archive. After checking the
original file hash, the bounded worker deserializes a private memory copy and runs
`PRAGMA integrity_check` with trusted schema disabled, query-only mode, memory-only
temporary storage and deadline progress checks. No database copy is extracted to
disk and no live database is connected, checkpointed or modified.

SQLite documents that deserialize cannot directly use WAL-mode headers. The
verifier normalizes bytes 18/19 only in its isolated memory copy, as described in
[the official deserialize contract](https://www.sqlite.org/c3ref/deserialize.html).
This is permitted only with the independently enforced sidecar-absence manifest;
it is not a way to ignore uncheckpointed WAL data. Images are limited to 128 MiB
per selected database and bounded by the existing child memory/CPU/wall limits.
Larger databases or backups requiring WAL replay fail this opt-in strategy; they
need an independently verified recovery path, not silent downgrade to hash-only
success. Return counts distinguish SQLite checks from ordinary file verification.

Structural integrity is still not schema compatibility, account binding or proof
that the inventory is complete. `recovery_verified=false` remains unchanged. Source
manifest selection, schema review, backup-time correlation and final recovery
provider integration remain unfinished. No live database or backup was accessed.

Local backup checks: 25 cases, one Linux skip; SQLite checks: two cases, one skipped
because the Mac Python lacks serialization; package checks: two passes. New native
fixtures generate actual closed WAL-header databases, test all six backup format
variants in the real worker, and reject a corrupt page despite matching supplied
hashes. Native integrity acceptance is pending.


## Shared recovery source selection — source only

The account/gateway [recovery inventory](cloud-recovery-layout.md#implemented-source-selection)
now supplies fixed reviewed configuration/database paths, feature-dependent
requirements and explicit optional sidecars. A separate binding function selects
SQLite checks only when all associated sidecars are explicitly absent. Existing
optional journals are retained; absent optional databases are not fabricated.
The source collector supports explicit public certificate material without
loosening private-file defaults or changing any source permissions.

Local recovery checks pass: 15 cases, 14 passed/one Linux skip; two package checks
pass. Native coverage includes the new inventory and public-file mode cases.
Native source-worker run `47495606721` passed both architectures; its logs explicitly
confirm actual child/private-status-owner hashing and active-supervision rejection,
and parent-directory replacement denial. No live files or configuration were read.
Database integrity run `47496058009` and the new inventory validation are pending.
Full recovery and installer readiness are not established by these component tests.


## SQLite native fixture final-file assertion correction

Native run `47496058009` passed the actual in-memory SQLite/closed-WAL-header,
corrupt-page and worker-equality checks on both architectures, then failed the
fixture's old fixed count of nine output archives. The new SQLite cases intentionally
create additional archive fixtures. The check now compares their exact expected
names, and the synthetic source SQLite file is explicitly removed after confirming
that its sidecars disappeared on close. Unexpected extracted files remain a failure;
the assertion was not removed or weakened into a minimum-count check.

The default Mac `python3` lacks serialization, but an explicit Homebrew Python 3.14
was discovered. Both real SQLite tests pass under that interpreter. The recovery
subset also passes there (15 cases, one Linux-only skip). The complete native suite
still requires a fresh pass after this fixture correction; the earlier run is not
recorded as overall success. No live databases or backups were accessed.

A synthetic size check of the complete current source-selection roster produced
115 manifest entries and a 13,770-byte backup-worker request with short fixture
metadata. This fits the existing 16 KiB cap; callers still must honor that cap for
longer metadata/passwords rather than truncating a recovery inventory.


## Fresh source manifests around backup acquisition — source only

`acquire_backup_review` now optionally accepts a trusted bounded `source_manifest`
provider instead of caller-supplied `required_files`; the inputs are mutually
exclusive. The provider runs before archive acquisition and again after archive
verification and metadata recheck. Exact content/absence requirements must remain
identical. Source failure, hash drift or a newly present sidecar rejects the review,
and the encrypted temporary copy is still removed before return/error propagation.
No manifest is persisted or included in the public result.

The result distinguishes `source_content_stable=true` from a static manifest check.
This does not authenticate the provider or certify complete inventory, approved
cycle continuity or restore compatibility. All existing source/recovery/execution
authority flags remain false. The provider is internal trusted code, not request
JSON, and must have owned bounded I/O. This long preparation operation is not a
fresh executor preflight result or automatic rollout trigger.

Local backup checks: 27 cases, 26 passed/one Linux skip; two package tests pass.
Tests cover two fresh calls, content/absence changes, provider failure, conflicting
inputs before I/O and cleanup after denial. Native archive acquisition now composes
three real private status owners and source-manifest child workers with synthetic
HTTP archive download, actual archive worker and cleanup; all three sources are
collected both before and after. That integration run is pending. No live sources,
backups, permissions, deployments or notifications were accessed/changed.

The preceding full local regression completed: 988 cases, 915 passed and 73
environment-dependent skips. Source changes in this section have their targeted
checks above and await the next complete/native regression.


## Fixed account-local recovery provider — source only

`AccountRecoverySource` now connects reviewed source inventory to the bounded
worker for each account/gateway root. Trusted startup binds the artifact/features,
independently expected profile, private status credential and preservation key.
Construction performs no I/O. Calls accept no arbitrary paths, selectors or
account parameters: the status socket path and owner UID 65532 are fixed by the
reviewed root layout. The worker receives only the catalog's explicit inventory.

Fresh status before and after the worker must show the same stopped held cycle
and counters. One monotonic/wall budget covers status plus child execution. The
private result includes the same keyed account/cycle digest as observation
protocol 5, allowing later operator correlation without publishing a raw cycle ID
or token. It includes sensitive content facts for private backup verification,
never a public MCP result. Completeness, recovery and execution flags remain false.
No listener, public tool, grant or live invocation was added. Private asynchronous
service ownership and operator-side aggregation remain to be wired before use.

Five local provider tests pass, covering all three roles, fixed bindings, no I/O
at construction, fresh repeated calls, active-work denial, post-worker cycle/counter
drift and total budget expiry. Two package checks pass. Native provider tests are
added to CI and pending. The real worker/status-source path has earlier native
coverage; these provider unit tests do not replace final service integration.

SQLite/archive run `47496457868` passed both native architectures, including the
corrected exact fixture-file cleanup assertion. Logs confirm actual in-memory
SQLite, closed WAL-header normalization, corrupt-page denial and bounded-worker
comparison, plus the SQLite deadline unit test. No live database was accessed.


## Worker cancellation ownership — source only

The shared bounded child exchange now accepts an optional private `threading.Event`
stop signal. A pre-cancelled call cannot spawn. During pipe transfer and after pipe
EOF, cancellation is polled at bounded intervals; the existing finally block kills
the owned process group, closes descriptors and reaps the child before failure
returns (subject to the existing uninterruptible-kernel-task limitation). A child
that closes stdout but continues running cannot bypass cancellation while the
parent waits for its exit. Calls without a stop signal retain their prior behavior.

Both archive and recovery worker APIs pass the private event separately from the
serialized request. Account-local recovery propagates it and checks before status,
around work and after completion, discarding cancelled results. Events are internal
lifecycle controls, never credentials/request JSON or an external cancellation API.
No service/listener or live operation was activated. Asynchronous job/service
ownership is still the next integration dependency.

Local tests: seven worker cases (one Linux skip), six account-provider cases and
two package cases pass. Tests launch actual sleeping children for both pipe and
post-EOF cancellation, assert process exit, and prove no spawn on pre-cancellation.
Native cancellation validation is pending.

Source/backup composition run `47496685227` passed ARM64 and AMD64. Logs explicitly
confirm actual held-source workers before/after synthetic HTTP acquisition, bounded
archive verification and encrypted-copy cleanup. This remains synthetic evidence,
not a live backup, complete recovery approval or deployment acceptance.


## Owned asynchronous recovery collections — source only

`RecoveryJobs` now owns bounded memory-only collections from one fixed
`AccountRecoverySource`. Begin returns a job ID immediately; status, result and
release are separate local methods. One collection can run at a time. A request key
reuses the same job within its TTL only for the same expected maintenance-cycle
digest; conflicting retries fail. Up to 16 retained jobs/tombstones preserve retry
semantics, with no capacity eviction that silently reruns a request.

Results require the exact account/profile/cycle, a fresh timestamp, exact reviewed
path set, valid content facts, and no fabricated absence for a required file. They
are copied on return. A timer autonomously expires private results and cancels
running work even without polling. Release is repeatable and stops running work;
late/cancelled results cannot repopulate storage. Unknown/foreign owner job IDs
return generic errors. Jobs are intentionally memory-only reads: restart loses
results rather than restoring authority or replaying work.

Close rejects new work, clears results, signals owned workers, cancels timers and
joins all owned threads within its bound. Failed shutdown retains ownership for
another close attempt; it does not pretend cleanup completed or admit replacements.
No listener, public tool, credentials, permission or live call was introduced.
Private transport/service lifetime wiring and operator aggregation remain open.

Eight local lifecycle tests and two package tests pass. Coverage includes identical
retries, in-flight exclusion, capacity tombstones, copy isolation, cycle mismatch,
stale/foreign-path results, autonomous running/ready expiry, repeated release,
foreign jobs and incomplete-shutdown retry. Source callbacks are synthetic in these
owner tests; previous child-process tests separately establish worker cancellation.
Native job-owner validation is added and pending.


### Private recovery request protocol — source only

The memory-only recovery owner now has a strict authenticated protocol for
`begin`, `status`, `result` and `release`. Every request binds account, reviewed
profile and nonce; begin additionally binds its retry key and maintenance-cycle
digest. No caller-selected file paths or public WhatsApp operations are accepted.
Startup must supply a dedicated credential, distinct from the source status token
and every supplied existing service token. Errors return no private details.
Results retain `recovery_verified=false` and `execution_authorized=false`.
Responses exceeding the private 16 KiB bound fail rather than truncate facts.

Four local protocol tests cover authentication/binding/shape denial before work,
credential separation, asynchronous result/retry/release, and closed admission.
Native run `47497492438` passed both architectures for the preceding job owner;
provider and cancellation runs `47496952978` and `47497141552` also passed both.
The new protocol is included in packaging and native tests; its native result is
pending. TLS transport/client, credential provisioning, service lifetime wiring,
fresh operator aggregation and final recovery/installer composition remain open.
No deployment, live WhatsApp access or permission change occurred.


### Private recovery TLS/client implementation

Source now includes a dedicated `/internal/recovery-collections` TLS endpoint and
client, using the bounded private HTTP framing and explicitly supplied CA. Only
private literal IP addresses and the fixed path are accepted. Construction does
not activate a listener; nothing has been installed on HA. The client checks
nonce/account/profile/operation/job binding, fixed reviewed inventory, optional
absence rules, size/hash facts, requested maintenance cycle and result age (at
most 300 seconds). This age check is **not** the final 30-second installer
preflight or evidence of current source consistency. Fresh collection keys and
before/after source aggregation remain required in that integration.

No transport retries occur automatically. Reconcile an uncertain begin using the
same explicit request key. Listener shutdown precedes collection-owner cleanup;
failed cleanup retains the owner for a subsequent close. Six local tests cover
actual TLS round trips for all three roles, authentication/account denial before
collection, response tampering, stale/foreign results, path restrictions and
shutdown retry. Package checks pass. Native validation is pending. Credential
provisioning, service startup/shutdown integration, trusted operator aggregation,
backup recovery proof and the final installer are still unfinished. No live
WhatsApp calls, permission changes or Home Assistant notifications occurred.


### Three-service recovery source aggregation — source only

`RecoveryCollection` composes exactly Person A, Person B and gateway private
clients into the existing backup-acquisition `source_manifest` callback contract.
Each invocation starts fresh jobs/keys, observes maintenance cycles before and
after, polls short status calls, requires results collected during that invocation,
and binds sidecar-free SQLite integrity checks. Comparing two returned manifests
remains the backup acquisition layer's responsibility. A changed cycle, old result,
present SQLite sidecar, partial job failure or failed release rejects the collection.
Every known job receives a release attempt on success or failure; an unacknowledged
begin is owned by the server's autonomous expiry. No send or grant is involved.

Collection has a 150-second cooperative deadline plus bounded client-call and
cleanup overhead (up to three release calls). Trusted cycle observation must itself
be bounded. Cancellation is checked between calls; HTTPS calls retain their own
four-second deadline. Concurrent collection on the same owner is rejected.
Seven local aggregation tests pass, including fresh before/after sources, cycle
drift, pre/mid cancellation, partial begin/release failure, stale/WAL rejection
and concurrent admission. Recovery suite: 40 tests, 39 passed, one Linux-only
skip; two packaging tests pass. Native protocol/TLS runs `47497937035` and
`47498094846` were still running when checked; new aggregation native validation
is pending. This is not a deployed service or recovery attestation. Trusted service
provisioning/lifetime, final operator wiring and installer acceptance remain open.
No HA notifications were sent.


### Explicit recovery service ownership and protected material

Added exclusive offline provisioning and explicit root-owned service loading.
Loading validates account, managed-mode requirement, root/private-file ownership,
TLS key/certificate identity, existing observation preservation key and private
status-owner binding. Dedicated recovery tokens must differ from observation,
status and all other supplied service credentials. Existing or partial provisioned
state is never overwritten. No collection starts merely by opening the listener;
the returned server owns cleanup and must be retained by its future parent owner.

Recovery config/certificate/key now participate in protected-file inventory and
backup source selection. The bounded inventory limit grows from 32 to 64 (the
account catalog now has 35 protected entries). This intentionally changes profile
and inventory digests: installation needs newly reviewed matching bindings, never
silent reuse of prior approvals. Existing live deployments are untouched.

Local service boundary and protected-inventory checks pass. Two root/TLS lifecycle
cases are added to native CI and skip on the non-root Mac. Source packaging passes.
Protocol run `47497937035` passed both native architectures. TLS run `47498094846`
failed because its test loop lacked the existing TLS fixture mount and the HA image
has no openssl executable. The workflow now passes the fixture/environment into
that loop; corrected native service/TLS validation is pending. The old aggregation
run `47498262488` uses that same pre-fix workflow and is not success evidence.
Parent entrypoint integration, trusted installer credential provisioning, operator
configuration/wiring and final recovery/production acceptance remain incomplete.
No live service activated, grants changed or HA notifications sent.


### Recovery-aware parent lifecycle hooks

Managed account polling now accepts an explicitly owned recovery service, checks
its listener in active and held states, and closes it before the status owner
exits. Account and gateway shutdown attempt recovery cleanup before observation
and controller cleanup; a failed recovery close suppresses clean-worker
confirmation and resource release while still attempting other owner shutdowns.
The optional argument preserves existing startup behavior. Parent entrypoint
creation/loading of this service is still pending; these hooks alone do not enable
it or claim completed startup integration.

The full local suite at `040337c` passed: 1,026 tests, 75 platform-specific skips
(`/tmp/wa-recovery-service-suite.log`). With these lifecycle changes, 18 managed
runtime tests, seven gateway ownership tests and eight assembled managed-entrypoint
tests pass. Native service validation `47498503176` remains in progress. Continue
explicit startup/configuration composition, then final trusted installer wiring.
No live integrations, recipient permissions, tunnels or HA notifications changed.


### Reviewed private operator recovery bindings

Added exclusive root-private `recovery.json` provisioning/loading for all three
recovery clients. The saved file carries private endpoint/CA/token material;
independently supplied reviewed URLs, features, artifact digests and profile
digests bind the resulting clients. Saved credentials cannot select their own
expected software profile. Duplicate endpoints, reused account/service tokens,
missing roles, changed URLs/profiles and nonprivate files are rejected. Existing
or partial directories are not overwritten. Construction performs no network call.

Two local binding tests and two packaging tests pass; one root-private persistence
case is scheduled in native CI (skipped on Mac). The existing service native run
`47498503176` was still active when checked. Parent automatic startup and trusted
operator composition remain pending; this loader does not enable a service, prove
backup recovery or authorize live WhatsApp access. No HA notifications sent.


### Explicit candidate recovery startup wiring

Account A/B and gateway candidate builders now package the recovery service and
worker dependencies and accept trusted `recovery_tokens` injection into parent
startup. `None` preserves disabled behavior; a supplied validated tuple/list
requires bound observation and existing private recovery configuration. The
listener starts after the status/observation owner, registers fallback cleanup,
is checked during polling and is passed into ordered shutdown. No option, file
presence or environment variable silently enables it. The eventual installer must
provide all existing service tokens for separation checks and reviewed bindings.

Nine assembled account-entrypoint tests pass, including explicit recovery startup
and cleanup for both accounts; five gateway/setup candidate tests also pass.
Native service run `47498503176` passed ARM64 and AMD64. Its logs explicitly show
both root service lifecycle/persistence cases ran and passed (not skipped).
Evidence: `/tmp/wa-recovery-service-native.log`. New parent wiring native validation
is pending; gateway recovery-specific execution still needs dedicated acceptance.
Automatic trusted installer activation, operator composition and final production
acceptance remain incomplete. No live configuration or permissions changed; no
Home Assistant notifications were sent.


### Assembled gateway recovery lifecycle acceptance

Added execution tests against generated gateway entrypoints, with and without the
setup panel. They exercise explicit recovery binding, ordinary termination,
startup failure before route launch, listener loss after routes launch, forwarding
the owned service into ordered shutdown and fallback closure even when the parent
cleanup is mocked. All six setup/candidate tests pass locally. Runtime failures
return the existing failure status; their generic diagnostic now accurately says
startup or runtime failed instead of claiming tunnels never started.

Native lifecycle run `47498670667` passed both architectures. Operator-config and
candidate-startup runs `47498784753`/`47498962089` remain pending. New gateway
acceptance native validation is pending. Trusted installer activation and final
operator/recovery composition remain open. No live deployment, permission change
or HA notification occurred.


### Approved recovery source composition

`ApprovedRecoveryCollection` now supplies the backup source-manifest contract
using the existing typed approved-hold observer and isolated recovery clients.
Account/profile bindings must match before calls. Every collection brackets its
fresh jobs with approval/status observations and retains the exact parent
runtime/intent, maintenance cycle and protected inventory through both passes.
Revoked approval, changed runtime/configuration, missing hold or profile mismatch
rejects the source result. Known jobs still receive release attempts. This creates
no approval and does not claim recovery verification or permission to install.

Four focused composition tests, six real journal/consent/parent observation tests
and two packaging tests pass. The new composition tests use synthetic approved
observations; the separate observer tests exercise real local approval machinery.
Native config run `47498784753` passed both architectures. New approved-source
native validation is pending. Final operator backup/preflight composition,
persistent trusted activation and production acceptance remain unfinished. No
live WhatsApp calls, deployments, permissions or HA notifications changed.


### Backup-wide approved-source continuity

Closed a composition gap: separate pre/post source calls could individually have
valid holds and identical files while the approved parent hold changed between
calls. `ApprovedRecoveryCollection.session()` now retains the same approved
parent/cycle/protected-state evidence across all source passes in one backup
operation. `acquire_approved_backup_review` holds this session around the existing
private download/verify/cleanup flow. Callback reuse after session exit or from a
different thread is denied. Each pass still starts fresh jobs; cached source
results are not reused. Recovery/execution flags remain false until the remaining
provenance, completeness and restore checks establish actual recoverability.

Six approved-source tests pass, including changed-hold rejection between otherwise
matching collections and a backup adapter that performs both fresh passes in one
session. Backup suite: 28 tests, 27 passed and one Linux skip; two package tests
pass. Candidate-startup native run `47498962089` passed both architectures. New
session/acquisition native validation is pending. Final operator/preflight wiring
and trusted production activation remain open. No live changes or HA notifications.


### HA operator recovery ownership composition

The trusted HA operator initializer now optionally loads private recovery clients
or receives already bound clients, requires the matching preservation observer,
and constructs approved source collection using its own exact standby dispatches,
journal and consent owner. Missing/contradictory startup bindings are rejected;
failed initialization closes the journal. Async startup freezes private reviewed
mappings before entering the executor. No recovery job, approval, read or new
public command is created by initialization. The state exposes the source only to
the trusted backup workflow; frontend data cannot supply these providers.

Operator/integration packaging tests pass and fixture syntax compiles. The native
HA lifecycle fixture now checks matched ownership, no startup provider calls,
collection denial without consent and journal release after invalid recovery
initialization. Its actual HA execution is pending; local packaging is not proof
of that runtime behavior. Gateway acceptance run `47499082612` passed both native
architectures. Backup/preflight runtime command composition, persistent trusted
activation and final production acceptance remain unfinished. No live changes or
Home Assistant notifications occurred.


### Backup acquisition cancellation propagation

The approved backup adapter now propagates its stop event through acquisition and
into the owned verifier child. Acquisition checks cancellation before source and
metadata work and between download/verification/post-read phases, retaining the
existing private-stage cleanup on every error. The download transport checks a
pre-set stop before connecting and owns a short-lived watcher that interrupts an
established socket on cancellation; the watcher is joined before returning.
Connection establishment retains the existing deadline, and neither socket abort
nor cooperative checks claim to interrupt a blocked filesystem sink write.

Six HTTP transport tests and twelve acquisition tests pass, including cancellation
while waiting for headers, no connection on pre-cancel, partial-copy cleanup,
skipped verification after cancellation, and event propagation into verification.
Six approved-source and two packaging tests also pass. Native validation is pending;
prior approved-source/session runs remain active. Final operator command/preflight
composition, trusted activation and production acceptance remain unfinished.
No live calls, permission changes or HA notifications occurred.


### Managed journal schema/account verification

Archive SQLite verification now selects maintenance/invocation schema checks by
canonical source-owned paths. The isolated memory copy must have the expected
current tables/columns and exact account binding. No checkpoint, migration or
source mutation is performed. Actual owner-created synthetic journals pass;
wrong-account and missing-table images fail despite structural integrity. Three
SQLite tests pass on Python 3.14; backup suite: 30 tests, 29 passes/one Linux skip;
two packaging tests pass. Native approved-source/session runs `47499229415` and
`47499322967` passed both architectures. New schema native validation is pending.
See `cloud-recovery-layout.md` for the remaining semantic/schema/restore checks.
Final operator/preflight integration and production acceptance remain incomplete.
No live calls, permission changes or HA notifications occurred.


### Media backup compatibility and uncertainty preservation

Canonical media-ledger SQLite verification now requires its current six table and
column sets and rejects foreign-account transfer/dispatch rows. An actual synthetic
ledger containing an uncertain send outcome passes unchanged; wrong accounts and
missing tables fail. This performs no replay, reconciliation, migration or source
mutation. Empty-ledger provenance and complete semantic restore safety remain
separate requirements. Four SQLite checks pass on Python 3.14; backup suite has
29 passes/one Linux skip; two package tests pass. New native schema validation is
pending. HA operator run `47499440632` passed both architectures; logs explicitly
confirm matched owners, unapproved collection denial and failed-init cleanup
(`/tmp/wa-operator-recovery-native.log`). Final preflight/activation/production
acceptance remain incomplete. No live changes or HA notifications occurred.


### Pinned WhatsApp schema evidence fixture

Source review confirms the shared archive/device database is created through
`store.New` GORM migrations and `wa.New` WhatsMeow SQL-store upgrades. Added
`TestRecoveryDatabaseLayout` to the pinned patched-backend native build: it creates
an empty synthetic SQLite database through those actual constructors, checks core
archive/device tables exist, and emits only table/column names for review. It never
calls client Start, connects to WhatsApp or reads personal data. Both native
architectures run the fixture alongside operator-health compilation.

The local host has no Go executable, so execution/compilation remains pending in
native CI; Python packaging tests pass. Do not claim WhatsApp schema compatibility
from this source review or fixture addition. Use actual native output to select
and test the next verifier requirements. Cancellation native run `47499586893`
passed both architectures. Final backup/restore verification, preflight wiring,
trusted activation and production acceptance remain incomplete. No live changes
or Home Assistant notifications occurred.


### Private backup-worker capacity correction

A full current three-component catalog plus an accepted 4,096-character Unicode
backup password exceeds the old 16 KiB worker payload bound. Backup verification
now explicitly uses a 64 KiB anonymous-pipe bound; its child enforces that same
limit before parsing. The generic exchange defaults to 16 KiB, and account source
workers and recovery HTTPS still retain their original 16 KiB bounds. No network
or public MCP limits changed. Payloads exceeding the selected bound fail before
spawn; oversized output still terminates the worker. Resource/time limits remain.

Eight local worker checks pass with one Linux skip, including an actual 64 KiB
child round trip, overflow/default-limit rejection and the full catalog with a
maximum Unicode password. Three recovery-worker checks pass with one Linux skip;
two packaging tests pass. Native managed-schema run `47499764660` passed both
architectures; the pinned WhatsApp schema fixture remains active. New capacity
native validation is pending. Final recovery/preflight/activation acceptance is
unfinished. No live changes or HA notifications occurred.


### Isolated SQLite referential integrity

Added foreign-key validation after structural integrity in the bounded in-memory
verifier. The result is limited to detecting declared constraint violations; no
repair or row deletion occurs, and absent expected constraints still require
schema review. A synthetic orphan that passes `integrity_check` is rejected;
the valid related rows pass and source bytes/rows remain unchanged. Five actual
SQLite tests pass with Python 3.14; backup suite: 32 tests, 31 passed/one Linux skip.
A fresh full local suite is running in `/tmp/wa-recovery-composed-suite.log`.
Pinned backend fixture/compilation steps passed on both architectures in run
`47500025678`, but the overall job and its schema-output review remain pending.
No live changes or HA notifications. Final recovery/preflight/activation and
production acceptance are still incomplete.


### Archive permissions and pinned WhatsApp schema evidence

Required archive entries now reject unsafe private/public mode metadata even when
hashes match; public exceptions exactly match the reviewed TLS certificate/host
source paths. Seven local archive-reader/permission checks and two package checks
pass. Actual encrypted-archive permission negatives were added to native CI; their
execution is pending. UID/GID, directory and actual restore validation remain.
The full local suite at `88ec213` passed 1,048 tests with 79 platform skips
(`/tmp/wa-recovery-composed-suite.log`). Native run `47500025678` passed both
architectures and emitted identical 27-table synthetic WhatsApp layouts. Saved
schema-only evidence: `docs/recovery-whatsapp-schema.json`; raw test log:
`/tmp/wa-whatsapp-schema-native.log`. Use it for the next compatibility checks,
without claiming recovered account identity or production usability. Final
installer/preflight activation and acceptance remain incomplete. No live changes
or Home Assistant notifications occurred.


### Pinned WhatsApp backup schema comparison

Canonical WhatsApp backup SQLite verification now selects the source-owned
27-table/column baseline derived from identical native evidence. A parity test
binds the Python constant to the recorded upstream revision/layout. Structurally
valid unrelated databases fail. The native Go fixture now closes the real
constructor-created empty database, verifies sidecars are absent, and runs the
actual Python verifier; its execution remains pending. No WhatsApp connection,
pairing or private device state is involved. Seven local SQLite tests pass on
Python 3.14; backup suite: 33 tests, 32 passes/one Linux skip; two package tests pass.
Native capacity run `47500150244` passed both architectures. Restored account
identity, semantic recovery/replay safety, final preflight/activation and production
acceptance remain open. No live changes or Home Assistant notifications occurred.


### Canonical managed journals through encrypted archive workers

Extended the pinned SecureTar native fixture with actual owner-created maintenance
journals for all three accounts, each retaining a synthetic unknown work record.
Canonical paths trigger schema/account checks through the archive parser and hard-
limited child across plain/v2/v3 compressed/uncompressed formats. A swapped-account
journal has a recomputed matching hash and is expected to fail both direct and
child verification, isolating the account-binding requirement. Source fixture
directories are removed before archive reads; final fixture cleanup still checks
that no extracted database or unexpected file remains.

Fixture syntax and 32 local backup tests pass (one Linux-only skip). Actual new
SecureTar matrix execution is pending; do not count fixture additions as passes.
Referential-integrity native run `47500229825` passed both architectures. Pending
WhatsApp interoperation and final recovery/preflight/activation requirements remain.
No live calls, permission changes or Home Assistant notifications occurred.


### Explicit persistent recovery activation

Added exclusive root-private `cloud-recovery/activation.json` provisioning and
strict loading. The marker records account, explicit enabled state and other
service tokens for credential-separation checks. It is written only after existing
service/TLS/status material validates; existing markers are not overwritten.
Candidate startup loads this marker only when no trusted in-process recovery
binding was supplied. Missing marker stays disabled; invalid/private-state errors
fail startup. Merely provisioning a TLS listener config never auto-enables it.
The marker participates in protected inventory (36 account entries), so reviewed
profile digests change. No marker has been created on live HA.

Local tests cover absent activation and both direct/persisted account startup;
root-private persistence/exclusivity cases are queued for native CI. Nine assembled
account-entrypoint, six gateway-candidate and four inventory tests pass. The added
inventory entry exposed a maximum-Unicode-password request just above 64 KiB with
ASCII escaping. Backup IPC now uses standard UTF-8 JSON encoding, preserving the
exact password and retaining the 64 KiB bound; eight worker tests pass/one Linux
skip, including round-trip password equality. Installer creation of the marker
still requires the staged owner-approved activation; production remains unchanged.
No Home Assistant notifications occurred.


### Gateway persisted activation and current-status reconciliation

Generated gateway tests now cover saved activation loading and malformed-marker
rejection before route launch, with/without the setup panel; cleanup retains the
same service-owner rules. All six local candidate tests pass. Native run
`47500581273` passed both architectures and explicitly emitted
`RECOVERY_SYNTHETIC_GO_TO_PYTHON=PASS`; evidence saved in
`/tmp/wa-whatsapp-schema-interop.log`. Archive-permission native run `47500453442`
also passed. The current-status summaries now distinguish newer unpublished
recovery source from the older image bundle and record the actual latest full-suite
scope. Final restore/preflight/installer and production acceptance remain open.
No live changes or HA notifications occurred.


### Reviewed source-to-archive owner UID binding

Recovery aggregation now adds expected numeric owner UIDs from each independently
reviewed client inventory after fresh source collection. Required manifests retain
strict numeric bounds and copying. Archive members must match a supplied UID as
well as hash, size, private/public mode and selected SQLite checks. Source worker
ownership checks were already enforced; no live ownership is modified. Optional
absences remain absences. Existing generic content-only verifier callers retain
explicitly weaker evidence when no UID requirement is supplied.

Eight manifest/permission, seven collection and six approved-source tests pass;
eight worker tests pass/one Linux skip, including full inventory+UIDs+maximum
Unicode password fitting the private 64 KiB bound. Two package tests pass. Added
an encrypted matching-hash wrong-UID native negative; execution pending. Managed
archive run `47500698933` passed both architectures and explicitly confirms all
six formats and foreign-account denial (`/tmp/wa-managed-archive-native.log`).
Actual restore/directory identity, final preflight/activation and production
acceptance remain open. No live changes or HA notifications occurred.

### Restore quarantine and startup corrections

Native runs `47500939450`, `47501048088`, `47501173643` and `47501459868`
passed both architectures (persistent activation, archive owner binding and
synthetic maintenance/invocation restore). New synthetic media restore tests
retain completed receipts and retry identities while preventing interrupted or
uncertain jobs from being sent again. Media ledger startup now validates private
directory/primary-file ownership, modes and link/type safety before SQLite opens;
it does not repair existing unsafe modes automatically.

The broader local run found a setup readiness delay caused by Python HTTPServer's
reverse-DNS display-name lookup. The presentation server now binds without that
lookup; peer-IP authorization remains unchanged. All 25 setup tests pass after
the fix. The full suite rerun on `8e76e10` passed: 1,059 tests, 983 passed and
76 platform skips (`/tmp/wa-media-private-suite-final.log`). Native UID 65532
checks passed in `47501921106` on ARM64 and AMD64: 37 explicit runtime-UID
tests per architecture, no skips. The later media relationship checks are in
pending native run `47502241741`.
These source changes are not deployed. Production restore, final trusted
preflight/installer composition and live Dot/WhatsApp acceptance remain open.

The config-entry installer registration now snapshots recovery mappings, reviewed
profiles and credential-list containers before a future setup/reload. This closes
the mutation gap between trusted registration and manager startup. The actual HA
fixture checks caller mutation without network or setup; local package checks
pass, and its new native execution is pending. This remains an in-memory binding
registry; persistent trusted provider reconstruction is still required.

### Saved-plan reconstruction for operator restart

The operator can now recover plan inputs from its existing private rollout
journal using `cloud_operator_saved_plan.load_saved_plan(directory, platform=...)`.
This read-only step takes the existing owner lock, rejects sidecars requiring
recovery, validates source identity/size/modes and checks the saved plan against
the current reviewed artifact catalog in memory. It returns no approval and does
not alter consent, claimed operations or journal files. Opening the normal owner
afterward retains the existing uncertain-operation behavior.

`initialize_operator(..., saved_plan_directory=journal_directory, snapshot=None,
bindings=None, ...)` composes that reader with startup. Platform, approval and
trusted providers must still be supplied independently; config-entry data cannot
select a path or grant execution. Five local saved-plan tests, 67 rollout tests
and two packaging tests pass. Actual HA coverage includes already persisted
expired consent and is pending native execution. Remaining provider provisioning,
UI setup, recovery certification and live migration acceptance are unchanged.

Saved-plan/restart validation now also requires intact durable operation records.
An existing journal with missing binding/steps tables, missing component rows or
inconsistent state/job pairs is rejected without recreating an empty rollout.
This prevents lost binding/operation history from being initialized as a fresh
rollout. Missing component rows previously failed later during status reading;
false completion was not established. Preexisting truncated databases are also
rejected; new initialization requires exclusive file creation. The normal owner and read-only saved-plan loader
share the same check. Eight corruption cases preserve source bytes on rejection;
70 rollout tests pass and the full local suite rerun is pending. No deployed
version or live permission changed.

Native operation-history validation (`47503515936`) passed both architectures.
The corresponding local full run had one intermittent controller-stop failure
out of 1,070 tests (76 skips), so it is not a green full-suite result. Isolated
supervisor rerun passed. A separate deterministic subprocess demonstrated the
Event.set/signal-handler lock hazard; the failed suite did not capture its stack.
Maintenance signal handlers now use lock-free main-thread flags and 50 ms polling,
preserving parent acknowledgement and admission rules. Ten daemon tests (one
platform skip) and 16 supervisor tests pass; full and native reruns are pending.


### Recovery coverage and persistent locks — December 5

Native run `47512071161` at `e22c953` passed both architectures, verifying explicit
archive data-file coverage through the encrypted reader and bounded worker.
Source review then found persistent lock files absent from the recovery inventory.
Revision 2 adds all four known account locks (gateway has the gate lock only),
with explicit root-file/service-parent ownership for the media supervisor lock.
The exact-path response check rejects earlier recovery manifests. This requires
matched candidate runtime and operator code; published 0.1.35 / 0.0.13 and installed
0.1.30 / 0.0.8 are unchanged. No live calls or notifications were made.

Local recovery tests: 51 run, 46 passes and five platform/root skips. New native
mixed-UID tests are pending. Full source enumeration, restored directory/GID
checks, final preflight and the remaining owner-approved production/Dot acceptance
are still required. This is not recovery certification or goal completion.


### Recovery file groups — candidate follow-up

Recovery inventory revision 3 declares root/service file GIDs. The source
collector enforces each declared group; approved manifest aggregation carries it
to encrypted archive verification alongside UID/hash/mode checks. No chown,
restoration, credential operation or live HA action occurs. Matching runtime and
operator candidates are required; existing published and installed images remain
unchanged. Local recovery suite: 52 tests, five skips. Backup suite: 38 tests,
one skip. New native matching/wrong-group checks include the bounded worker and
remain pending. Full restored directory/GID semantics and final recovery
certification remain unfinished.


### Separate recovery-inventory binding and native lock acceptance

Run `47512660925` at `7ee7fd0` passed both architectures. Its logs confirm the
actual root-owned lock/service-owned parent test executed successfully. This
predates group checks and the separate inventory response binding.

The candidate now hashes exact recovery revision/account/profile/file ownership
rules/SQLite selection into `inventory_digest`. Source jobs and operator clients
both require that expected digest; old/missing or mismatched bindings fail closed.
This avoids treating the unchanged protected-configuration profile as evidence
that new recovery checks ran. It does not prove deployed source authenticity or
complete inventory. Matching new runtime/operator code is required. Local related
recovery suites: 95 tests, 89 passes, six skips; native binding checks pending.
No live scopes, installed images or notifications changed.


### Closed source regular-file coverage — candidate revision 4

Group-check run `47512912989` at `c746dda` passed both architectures, including
matching/wrong numeric GID through encrypted archive and bounded worker.

The fixed recovery source now scans the full bounded data tree before/after both
hash passes. Every regular file must be selected; only explicitly reviewed socket
paths/UID/GID/mode are allowed as ephemeral objects. Unexpected files, links/FIFOs,
unsafe directories, cross-device traversal and changing trees reject collection.
The catalog digest includes socket rules; all private collection layers require
true source-coverage evidence. Old/partial results cannot be promoted. No source
cleanup, permission repair or live collection is performed by this change.

Local related recovery suites: 100 tests, 94 pass and six platform skips. Native
source-tree/worker validation pending. Complete restored directory metadata,
open-unlinked payload/process evidence, source authenticity and final preflight
remain unfinished. Published/installed images and notifications remain unchanged.


Native inventory-binding run `47513122034` at `7d4804e` subsequently passed both
architectures, including the same-profile/changed-layout digest test. Source-tree
coverage run `47513491220` at `c2e9f02` is pending; do not infer it from the earlier
result. No runtime deployment or live grant was performed.


### Mandatory coverage in the approved backup path

The approved backup adapter now defaults to and requires strict archive data-file
coverage, rejecting any opt-out before source/session/network work. It validates
strict source-stability/content/archive booleans before reporting source regular
file coverage. This connects the new source-roster contract to backup verification
instead of leaving the archive gate optional in the approved path. Nine approved
session tests and 38 backup tests (one platform skip) pass; new native acceptance
pending. Recovery/source-authentication/execution flags remain false. Final trusted
preflight and restored-directory semantics remain open; no live action occurred.


### Native source coverage and source permission parity

Run `47513491220` at `c2e9f02` passed both architectures, including actual bounded
worker clean-tree/extra-file tests. This predates the approved-adapter enforcement
and the following permission changes.

Recovery revision 5 requires owner-readable regular files with archive-equivalent
mode restrictions, and owner-readable/searchable directories without writable
others, set-ID or sticky bits. Rejection happens without permission repair. The
revision is included in the inventory digest. Tests cover private/public parity
and no-read failure on unsafe parent modes. Related recovery suite: 104 tests,
98 pass and six platform skips. A traced test-only SQLite connection leak was
closed; warning-enabled rerun is clean. New native acceptance pending. Exact
restored-directory metadata and final trusted recovery certification remain open.


### Approved-adapter native acceptance and archive directory modes

Native run `47513648898` at `ee54ec9` passed both architectures, including approved
backup opt-out and downgraded evidence rejection. It predates directory-mode work.

Strict archive coverage now enforces safe owner-readable/searchable directory
modes without writable others or set-ID/sticky bits, and zero directory size.
Local backup suite: 39 tests, 38 passes, one platform skip. Native safe/unsafe
parent cases run through encrypted reader and bounded worker; results pending.
Exact source-directory UID/GID/mode equality, empty-directory completeness and
actual restore behavior remain unfinished. No deployment or live scope changed.


The current engineering summary was consolidated to distinguish installed services,
published images, source-only changes and independent production acceptance. It
retains the complete goal and all external gates; dated evidence is unchanged.
Source-permission run `47513905799` at `c280b4b` subsequently passed both
architectures. Logs confirm file-mode parity and pre-read unsafe-parent rejection.
Archive directory-mode run `47514091105` remains pending as of this update.


Archive directory-mode run `47514091105` at `85b3f32` subsequently passed both
architectures. Logs confirm safe/unsafe data-directory tests through encrypted
reader and bounded worker. There are no pending runs from this validation batch.
Exact source/restored-directory metadata and final recovery certification remain
open; this result does not authorize deployment or complete production acceptance.


### Exact private directory requirements — archive/worker candidate

The reader and bounded worker accept a private `required_directories` map with
complete data-root/ancestor paths and exact UID/GID/mode. Strict file coverage is
required. Missing/extra directories, wrong metadata and file/directory confusion
reject the archive; explicit flags/counts bind worker evidence to the request.
Local backup suite: 42 tests, 41 pass, one platform skip. Native encrypted cases
for all components are prepared and pending. This is not yet wired to source
directory capture or the approved backup adapter; that remains the next step.
No source authenticity, restore, execution or live-access claim follows.


### Source-to-archive directory integration — revision 6

Verifier-only run `47514814414` at `9880d95` passed both architectures. Revision 6
now records exact source root/empty-directory UID/GID/mode from stable scans and
carries it through worker, source job, client, collection and approved session.
Approved acquisition requires a structured snapshot, exact archive directory
verification and an unchanged second snapshot within the same held interval.
File-only or missing directory evidence cannot satisfy the approved path.

The new shared metadata validator ships with generated A/B/gateway runtime source
and operator packaging. Local recovery suite: 106 tests, six skips; backup suite:
43 tests, one skip; two packaging tests pass. Integrated native acceptance pending.
No live files, grants or installed images changed. Actual restoration, source
identity, open-unlinked payload/process verification and final trusted preflight
remain open; this is not full recovery certification or end-to-end completion.


### Composed synthetic source-to-acquisition acceptance fixture

The native archive suite now exercises real source collection, root/service file
and directory metadata, encrypted archive generation, acquisition staging and
bounded verification together. Only Supervisor metadata/download I/O is replaced.
Normal completion and directory-mode/unexpected-file drift must produce the
correct results with staging cleanup and unchanged synthetic payloads. This closes
a composition-test gap; it does not simulate a successful production restore or
source authentication. Syntax checks and 14 local acquisition tests pass; native
execution pending. No live endpoint, permission or notification was touched.


### Directory integration accepted; cleanup auditor corrected

Native run `47515432056` at `2c51470` passed both architectures. Logs confirm real
source-directory capture and frozen-snapshot acquisition checks. This does not
prove actual restoration or source authenticity.

The payload auditor now excludes exact known metadata rather than the full ledger
subtree, recognizes archive configuration and validates reserved object types.
Unexpected ledger payloads/deleted-open descriptors can no longer hide behind the
directory exclusion. Ten local tests pass with one Linux skip; the real Linux
ledger-handle case is added to native runtime-UID validation and is pending. No
live storage inspection, notification, deployment or permission change occurred.


### Composed acquisition native acceptance

Run `47515710328` at `bd9f56c` passed both architectures. Logs confirm the composed
real source/directory → encrypted archive → bounded acquisition success, directory
drift rejection, unexpected-file rejection and staging cleanup. This uses isolated
synthetic state and replaced Supervisor I/O; actual restoration and physical live
cleanup remain unverified. Payload-auditor run `47515969873` at `b1034ac` remains
active. No restart, live grant or notification was issued.

### December 5 cloud automation and Drive rollout

Authenticated discovery on the two HA account endpoints now returns
`send_media`, `send_poll` and `typing`. Typing is constrained to each account’s
existing poll recipients. Dot discovery after this change is pending. Source
adds server enforcement of Person B's quoted, robot-prefixed text replies;
the focused scope and reply-contract tests passed. Before enabling reads and
Person A edits, reconcile the existing automation chat scopes and edit rule.
The Drive candidate image build for accounts 0.1.38 and gateway 0.0.16 passed
([publication](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47544608489)).
These images predate the Person B reply guard. The installed account images
were still 0.1.30 with the media coordinator disabled during this check.

The owner supplied a task-level inventory covering 12 automations. Live typing was narrowed to the intersection of mapped invocation routes and approved recipients. History, context and edits still need task-specific binding. Keep private route names outside the shared plan.

Both HA endpoints now expose group_info only for existing mapped group JIDs in the automation inventory (17 on Person A and 22 on Person B at rollout). Catalog checks used tools/list only. Requested both plugin refreshes; Dot discovery remains pending.

December 5 deployment: Person A and B now run verified accounts 0.1.40. Authenticated HA tool discovery returned drive_begin, drive_commit, drive_status, group_info, typing, send_media and send_poll for each account. Requested both private plugin refreshes. Drive delivery and cleanup acceptance from Dot is pending.

December 5 acceptance: Dot sent an original 2,948,433-byte PNG as a document from Person A through private Drive using its cloud computer. Google returned HTTP 200. Dot reported a WhatsApp receipt, media_state=succeeded and drive_state=deleted. At that point cleanup was confirmed through MCP status only. Subsequent tests passed at 100 MB for both accounts and 2 GB for Person A. An operator independently verified all six Drive objects absent and inspected both running workers’ scratch directories and open descriptors. See the [December 5 cleanup record](2gb-file-send.md#independent-cleanup-check-december-5).

Dot reported successful 100,000,000-byte sends and MCP-confirmed Drive deletion on both accounts. Person B size testing is complete. Only Person A runs the 2,000,000,000-byte test. See [live size acceptance](2gb-file-send.md#live-size-acceptance).

Person B’s authenticated HA catalog now includes list_messages, message_context and send_message alongside typing and group_info. Editing remains disabled for Person B.

For Person A, the 0.1.41 release passed image integrity and provenance checks on arm64 and amd64. An offline integration check loaded the staged 11-tool policy against the matching backend catalog and verified that text editing is scoped to exactly three approved chats. After confirmed delivery and Drive deletion, HA activated Person A 0.1.41 and automatic updates were restored. Authenticated discovery verified 11 tools on A and 10 on B. The additional A tool is restricted text editing. A private plugin refresh was requested.

**December 5 cloud catalog acceptance — passed.** Dot independently discovered `list_messages`, `message_context`, `group_info`, `typing`, and `send_message` on both accounts. It also discovered `edit_message` on Person A and verified its absence on Person B. This check used tool discovery only and performed no chat reads, sends, or edits.


The single-app migration now includes read-only `message_reactions` for both accounts. Build integration, scoped grants, and cloud acceptance are tracked in the [multi-account plan](multi-account.md). Dot reported that neither current plugin exposes the tool.

### December 6 worker catalog upgrade check

The offline native catalog reconstruction matched the installed catalog SHA-256 for both account profiles. The review produced separate hashes for adding reaction reads, internal signed notice edits, or both, before any grant changes. To reproduce, run tests/integration/run_cloud_read.py with --cloud-scope --reactions --test-pattern TestReviewAccountCatalogUpgrade and WA_PRIVATE_CATALOG_INPUT pointing to a private JSON file. Supply Account, ordered Recipients, MaxBytes, Baseline (the current approved SHA-256), Identity and Preflight from that account. For a worker that already has reaction reads and signed notice edits, set BaselineProfile to both to compare the installed profile before reviewing the invocation hash. The review stops on a baseline mismatch and uses an in-memory MCP session with a synthetic backend. Keep deployment-specific input outside source control.

The combined app can carry an exact old:new worker build revision pair. At worker startup it rebinds only the generated manifest for the matching reviewed build. Stored policy bytes used for invocation approvals stay intact. Native account, catalog and grant validation still run. A package without the pair uses the stored manifest directly.

Incoming attachments: the native loopback TLS test returned byte-identical document, image and audio fixture payloads in the corresponding MCP content blocks for both accounts. An unapproved message ID and foreign chat were rejected before the provider ran. Agent-side OCR, transcription and real WhatsApp attachment acceptance are still pending.

App release 0.0.25 pins the published 0.1.44 worker. Native tests passed on ARM64 and AMD64 in [run 47576131773](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47576131773). Both platform images were published in [run 47576611464](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/47576611464). Their registry manifests and image labels matched the reviewed source revision. HA deployment and live acceptance remain pending.

Deployment update: Supervisor reports combined app 0.0.25 installed and started. Both shared native routes now include resolve_chat_by_name and named_chat_read_status after an app restart. Named lookup alone grants no message reads. After refreshing the shared plugin, Dot independently discovered all four account-qualified tools. On each account, resolve_chat_by_name requires a string name and accepts an optional chat_type of group or contact. Each named_chat_read_status requires a string alias. This was discovery only; live resolution, grant checks and bounded reads through Dot remain unverified. Live reaction, attachment and progress fixtures require separate authorization and activation.

December 6 live self-chat acceptance attempt: the owner approved a single hour for both accounts. Each account's shared send_media route rejected its harmless image fixture with “Operation is outside the approved cloud scope”. Neither call returned a receipt. No attachment or reaction read, transcription, progress job or edit was tested. The attempt used a conservative cutoff of 01:38:58 UTC on December 6. A local cutoff is not a deployed grant. Before asking the agent to execute, verify the server's effective self-chat fixture scopes, exact receipt bindings, expiry and exposed tools. Preserve standing recipient permissions.

The subsequent Person A self-chat image send returned a WhatsApp receipt using the explicit empty path and source_url required by its live grant. Supervisor persisted a get_media fixture bound to that receipt, account, chat and the 01:38:58 UTC cutoff and reported the app started after restart. Dot OCR and retrieval are pending. Person B's standing media and archive grants exclude its self-chat. No Person B grant was expanded. Live audio, reaction reads and progress edits remain pending.

A second harmless Person A fixture (an Ogg audio attachment delivered as a document) received its own WhatsApp receipt. Transcription has not run. Code review found that the installed temporary reaction read grant limits API reads by message/time, but native reaction event collection is chat-wide. Before activating that pilot, ship the worker change that applies the fixture message and UTC bounds to live and history ingestion. Seven local boundary cases passed, including unrelated IDs, expired collection and historical replay. Deployment and live reaction verification remain pending.

Release 0.0.26 pins worker 0.1.45. Native validation run 47589382859 passed. Both account images passed independent anonymous manifest, config and layer hash checks for Linux ARM64 and AMD64 after publication in run 47589813120. Live installation and the agent’s fixture results require separate verification.

Person A live image retrieval and reading passed at 00:53:55 UTC on December 6. After refreshing the shared plugin, Dot called person_a__get_media once for the exact permitted self-chat receipt. Its visual transcription matched the independently retained fixture answer exactly. This validates the cloud image path on Person A; audio, reactions, progress edits and Person B remain separate tests.

Supervisor verified combined app 0.0.26 installed and started. The Person A attachment fixture was moved to the approved audio receipt after OCR passed. The reaction fixture targets only the original test image. Version 0.0.27 additionally checks the temporary grant and registered job before forwarding either a progress report or sync, while ordinary Drive commits retain their existing account grants. Local progress tests pass. Live progress acceptance is pending.

Person B preflight on December 6: the self-chat identity previously verified by the authenticated account and archive is absent from the live worker send list, inline-media recipients, text recipients, archive read chats and Drive recipients. None of those lists contains a linked-device ID. No B reaction, attachment or notice fixture is configured. Substituting a different allowed recipient would invalidate the self-chat test. Adding the self-chat to the ordinary recipient or history lists would extend standing permissions. A B-only acceptance path needs independent, expiring, exact-message and exact-transfer enforcement at the worker and Drive coordinator before it can be activated under the current approval.

Supervisor confirmed 0.0.28 started. The shared gateway’s live catalog via admin ingress returned Person A’s get_media, message_reactions, drive_begin_with_progress, drive_report_upload and drive_sync_progress. The shared plugin was refreshed. The first progress discovery attempt at Dot found the new begin and report tools missing and stopped before job creation. Gateway discovery alone does not verify the transfer or a WhatsApp notice edit.

### Active goal extension — send emoji reactions

The owner requested outgoing reactions in addition to reaction reads. Deliver account-qualified person_a__react and person_b__react in the shared plugin so an authorized agent can attach an emoji to an exact message. Preserve Unicode modifiers and sequences. Keep the target message bound to its account and chat. Reaction reads, text-send rights and a grant for another account do not authorize this write.

- [x] Implement and document the scoped write path and its discovery schema. Preserve existing recipient and operation grants. An empty emoji removes a reaction upstream; keep removal outside the add-only grant.
- [x] Exercise the scoped native reaction tool with allowed and denied targets in the local harness.
- [x] Verify a real authorized reaction against the target message by readback. On December 6 the shared Person A plugin accepted one 🎧 reaction at 04:04:46.525 UTC. At 04:04:50.633 UTC the scoped read returned exactly that emoji from the same account on the same message (observed_only, truncated=false). Both test grants were then expired and HA confirmed the app restarted. This verifies newly observed reactions; historical archive completeness remains unknown.

Repository implementation: account-local reaction_write_fixture now generates an add-only native react grant bound to one recipient, message, emoji and window. Eleven provisioning checks passed, and the native MCP harness passed eight reaction subcases across both accounts. The same source includes the paired-device-bound self_attachment_fixture for exact incoming receipts. Neither feature is activated in HA. A real reaction write still requires separate owner approval and live readback.

Combined-app worker tests and network-isolated package checks passed on Linux ARM64 and AMD64 in run 47591145252. Release 0.0.29 makes both temporary grants available for operator configuration. Publishing this release does not activate a grant.

December 6, Person A progress: independent targeted archive inspection found the outgoing notice quoting the exact original fixture. Its creation timestamp was 01:01:59 UTC, its edit timestamp was 01:02:48 UTC, and its final text reported WhatsApp delivery. This confirms an in-place edit of the quoted progress notice. Intermediate percentage values and their timing were not reconstructed from the final archive record. Supervisor verified version 0.0.29 running. A second demonstration was authorized using a different owner request and request key within the original cutoff; its execution remains separate.

Second Person A demonstration: exact-message readback observed one quoted WhatsApp notice edited through 15%, 20%, 30%, 35%, 40%, 50%, 60%, 65% and 70%. Sampling did not capture every step. At 01:19:06 UTC the same notice reported “Transfer stopped before delivery”. This confirms multiple visible percentage edits. It does not establish delivery, Drive cleanup, or the underlying stop reason. Reconcile the existing job before any retry.

Second demonstration reconciliation: Dot reported 5,242,880 bytes uploaded in twenty increments, one commit and Google HTTP 200. A separate account-local drive_status returned interrupted, review_required and a null WhatsApp receipt. The Drive coordinator only deletes on confirmed delivery. No delivery retry or deletion was performed. Code review found that progress reports previously dropped the media state already returned by the backend. The report now carries both observed states alongside the monotonic Google offset; a regression test covers 100% acknowledged with interrupted media.

Supervisor lifecycle evidence for the interrupted 5 MiB demonstration: at 03:18:47 local time (+02:00), Supervisor recorded app exit code 1 and a watchdog restart. It started version 0.0.29 again at 03:18:54. The progress notice changed to stopped at 03:19:06. On opening the media ledger, the coordinator marks receiving/verified jobs interrupted and dispatching jobs unknown_outcome. This explains the stopped local job while the independent Google resumable session continued. The exception or event that caused the original app exit remains unknown.

The time-bounded combined-app log contains the fatal traceback: Workers._reconcile called Accounts.deleting and SQLite raised “database is locked”. The exception escaped the main loop. The worker manager now defers that registry scan on SQLite BUSY/LOCKED and retries on its normal tick, preserving running children. Other operational errors still propagate. A regression exercises a real SQLite exclusive lock and verifies the worker set survives both contention and recovery.

### Shared dashboard and invocation rollout, December 6

Home Assistant reports single-app 0.0.39 started. Native worker 0.1.46 passed native validation (47600664347), candidate publication (47601138062), and independent Linux ARM64 and AMD64 image verification. The dashboard includes a Dot entry, connection configuration, action history, searchable backups and persistent Hebrew/English navigation. The Person A self-chat route is configured for compound invocation handling. Dot's 03:10 UTC post-reboot discovery still lacked both invocation operations. The existing shared plugin's Refresh tools action was invoked after that observation. Independent post-refresh discovery and an actual scoped invocation remain separate acceptance gates.

Dot independently discovered both Person A compound invocation tools at 03:14:33 UTC. Its runtime displayed finish as an untyped union. Release 0.0.40 replaces that union with named fields and retains the server-side exclusive choice between final text and cancellation. CI run 47602572004 passed, Supervisor confirmed 0.0.40 started, and the shared plugin was refreshed. Post-upgrade schema verification was requested from Dot. Live invocation latency, acknowledgment editing and cleanup are still pending. Dot reported its Slack test subscription cannot change the designated live automation without an owner instruction.

At approximately 03:20 UTC, Dot confirmed the named finish fields and verified the owner-authorized handler change for one genuine Person A self-chat invocation. Both tools are discoverable. The owner was notified after readiness confirmation. No start/finish execution or latency measurement is implied by this discovery.

First live compound invocation attempt: the verified Person A self-chat source arrived at 03:20:59 UTC and woke Dot at 03:21:00.261 UTC. Dot reported one start call returned a generic authorization error, no confirmed acknowledgment or final send, checkpoint revision 9 recorded, and the lease released. Dot verified the canonical JID, original source ID and supported language were used. The exact denial stage has not been identified. The source was consumed and must not be replayed.

The account-qualified read-only `account_permissions` candidate binds discovery to the current preparing invocation and its live executor lease. Synthetic tests verify current roles after dashboard grant/revocation, rejection of a different executor, and denial after finish. No MCP role mutation operation exists. Deployment and cloud acceptance remain pending.

Reaction read-back: Dot rediscovered both shared Person A reaction tools after a connector refresh. Dot performed no live reaction write or read-back in that run. The native candidate now archives the worker's own accepted reaction under existing ingestion restrictions. The pinned Go reaction tests passed, including read-back without an echo and preservation after a rejected removal. Worker image rebuild, rollout and live positive read-back remain pending.

Delegated chat listing, message listing and search are implemented in the shared catalog candidate. They require native endpoints, a verified preparing invocation, the current directional grant, and the destination's existing tool scope. Local tests cover default denial, scoped target dispatch and revocation while reading. Direct destination tools remain available to existing privileged automations; isolating tools available to user-originated runs is still required before production rollout.

An optional account-bound listener credential now restricts catalog discovery and dispatch to that account's invocation, permissions lookup and allowed delegated reads. HTTP tests verify explicit direct foreign operation calls fail before worker dispatch, even though the privileged connector can call the same target. Dot runtime separation of privileged versus requesting-account credentials is pending and indispensable for live enforcement.

**December 6 invocation follow-up.** A fresh self-chat signal reached Dot at 03:50:17 UTC. Dot reported that the one-use authorization had already been consumed and did not call either invocation tool. A separate typing-off call succeeded at 03:50:21 UTC. This receipt establishes the later cleanup only. Keep the original uncertain outcome in the checkpoint. A regression test reproduces reservation denial with an unresolved prior action; the production denial stage remains unknown. The native edit handler returns the edited original message with its original ID.

Resume with the designated executor after the owner renews the one-use authorization in Dot. Reconcile the outstanding action with distinct evidence, verify the renamed connector binding, and wait for Dot's READY before generating a fresh phone-originated invocation. Record acknowledgment and final edit receipts, typing cleanup, checkpoint advancement and timestamps before marking this test passed.

**December 6 live invocation acceptance — PASS (Person A self-chat).** Dot verified a genuine owner source, one start, one finish, and a single WhatsApp receipt shared by the acknowledgment and edited final answer. Checkpoint revision 11 was read back with zero unresolved actions and the lease released. The one-use grant was consumed. From the 03:59:23.888 UTC Slack wake to start reaching HA took 58.057 seconds. HA accepted typing after 0.321 seconds and the acknowledgment after 0.772 seconds from start arrival. Finish arrived 18.706 seconds after acknowledgment; HA accepted the edit after 0.511 seconds and completed cleanup after 0.527 seconds from finish arrival. One sample establishes functional acceptance. To locate the remaining delay, instrument the cloud handler's connector setup, metadata reads, source lookup and lease acquisition individually before changing the flow.

### Invocation status reactions on the owner's source message

Version 0.0.49 includes opt-in lifecycle calls. The follow-up worker candidate uses a short-lived account-signed proof over the exact source, chat and emoji, and rejects publication of the internal operation. Release 0.0.51 includes signed lifecycle updates and returns the worker’s confirmed reaction outcomes. The installed catalog matched the reviewed catalog. Only the Person A self-chat route was enabled. On December 6 at 05:16 UTC, Dot reported a genuine Person A self-chat invocation. The worker confirmed 👀 and 🤔 at start and ✅ at finish. The acknowledgment and final edit shared one receipt. Checkpoint revision 13 had zero unresolved actions and the executor released its lease. Display of the intermediate reactions on the handset remains unverified. Slack receipt to accepted acknowledgment took 54.874 seconds, including 1.212 seconds from HA receiving start to the accepted acknowledgment. This is one sample.

- After validating a fresh owner invocation, acquiring the lease and reserving its action, place 👀 on the exact source message. Replace it with 🤔 when preparation begins. Scope these reactions to the verified account, chat and source ID.
- After confirmed final send or edit, replace the reaction with ✅. Use ❌ for a definitive failure to answer. On a timeout or uncertain send, retain the last confirmed status until reconciliation determines the outcome.
- Make the feature opt-in per account. The invocation worker owns the updates and needs a scoped server grant for the four status emoji. Preserve quote, edit and recipient rules. Reaction failures must not suppress or duplicate the answer. Reject stale, duplicate and unauthorized invocations before any reaction.
- Test reaction replacement, late or reordered updates, loss of the executor lease, and uncertain final delivery. Verify on one genuine Person A self-chat invocation before enabling ongoing use.

### Who can invoke Dot

Owner-requested group invocation delegation is distinct from cross-account permissions. A grant belongs to a linked account generation, one exact group and one verified WhatsApp participant. The dashboard candidate lists the account, group and participant, supports search in English and Hebrew, and requires confirmation before revocation. Delete/relink invalidates the grant.

Pending API and worker integration: expose an account-qualified operation with grant and revoke actions. Verify owner approval independently of the requesting agent and resolve participant identity using the authenticated group message or roster. Bind the approval to this exact operation and target, and consume it idempotently. A participant can invoke ordinary replies in that group; keep the actual sender identity throughout. Owner-only settings, private history and cross-account access are outside this grant. Recheck membership and grant on incoming new messages and edits, before emitting a wake and before dispatching a response. Test spoofed names, unauthorized senders, stale edits, revocation during preparation and isolation across two groups and two accounts before deployment.

### Next priority after automation backup: invocation response latency

All 25 automation backups passed independent readback of both definition and checkpoint/action digests after the connector refresh. Eleven have empty WhatsApp bindings. Fresh-agent restore remains a separate acceptance step. The designated invocation handler backup at revision 12 includes the owner-approved standing compound reply path. Prioritize the delay from Slack wake to invocation_start reaching HA over other feature work. The measured interval was 58.057 seconds on one successful run. HA accepted the acknowledgment within 0.78 seconds of receiving the call. Capture cloud tool discovery, source lookup, checkpoint and lease timing separately, including overlap. Optimize the measured slow stage while preserving authorization and duplicate suppression. Verify with Person A and report before/after timings and sample count.

Version 0.0.52 moves 👀 to verified local signal intake and handles definitive Slack rejection before agent wake. Verify the new ordering on the next ordinary approved invocation.

December 7, 2026 — Version 0.0.97 adds [account-qualified per-chat execution for Grok](grok-bot-install.md#concurrent-invocations-0097). The integration fixture covers overlapping accounts in one group, independent chats, FIFO, an edited invocation, repeated finishes and exact source quotes. Dot keeps its existing lease and checkpoint contract.

December 7 — 0.0.115 packages the approval-notice worker verified on amd64 and arm64. Requests default to the exact chat. The dashboard owner can confirm all-chat Read or Write for a named account, and revoke it independently of individual grants. Live handset acceptance is tracked separately.

December 7, 2026 · The 0.0.126 hosted permission fixture matched all 71 tools discovered on Grok’s runtime, including individual checks for every nested Write operation. It reproduced the legacy poll-content rejection path and the missing required quote on Person B’s final reply. [Coverage and test boundaries](hosted-permission-checks.md)

December 7, 2026 · Shared dashboard reaction reads and coverage are tracked in [message fidelity](message-fidelity.md#dashboard-reaction-reads) and [the hosted capability matrix](hosted-permission-checks.md). Earlier fixture acceptance applies to its bounded native manifest.

December 7, 2026 · Supervisor installed 0.0.131. The deployed hosted connector lists 80 tools, including both account transcription readers and the delegated reader. Commissioning results are in [the hosted capability matrix](hosted-permission-checks.md).

Automation ownership: release 0.0.147 adds owner-enforced managed claims, assignment discovery, and Slack/webhook change notices. Verify real bot receipt on the next owner-initiated switch. See the assignment section in docs/dot-automation-library.md.

### Authorized member invocations (2026-12-10)

The account-qualified request API, owner dashboard, generation-bound grants and isolated member responder are deployed in HA app 0.0.157. Group member identity is checked against the worker roster during approval, before disclosing chat context and before dispatch. Native worker validation passed for both architectures on source `77d03a4`. Hosted provisioning and acceptance remain pending. See [Authorized Users](authorized-users.md) for the current contract.

## SQLite context handoff · December 13

- [x] Keep the current responder and its local database authoritative throughout export and restore. Preserve pinned assignments. Reject concurrent switch requests and stale forms.
- [x] Export a consistent SQLite snapshot, check size, schema and SHA-256, then publish one private backup slot. Transfer only between authenticated responders for the current switch.
- [x] Wake the target only after backup confirmation. Stage a scoped v4 merge, keep target-only turns and enforce deletion precedence. Block incompatible histories. Require matching digest and integrity acknowledgment before committing the switch. Abort on intervening activity, errors or timeout.
- [x] Settings shows GrokBot and Dot in one segmented selector, the active responder, live steps, backup bytes and update time, and explicit success or failure. Cancel immediately fences further transfers and leaves the original bot and database in use.
- [ ] Exercise both directions, cancellation during both phases, replay, timeout, corruption, assignment and generation races, narrow/desktop Hebrew and English, and synthetic unattended bot acceptance before live transfer.

[Candidate contract and fresh-install procedure](context-handoff.md). Checkmarks describe local implementation only. Both directions, cancellation, timeout, integrity, stale acknowledgments, generation changes and the English/Hebrew layouts passed local synthetic checks.
- [ ] Verify the hosted v4 schema and policy validator, private HTTPS reachability, credential redaction and encrypted storage.
- [ ] Verify unattended backup, FTS and staged import on both control receivers, including recovery after restart. Keep the current assignment until authorized acceptance.
- [ ] Record hosted discovery, native backup digests, independent receipts and a genuine post-switch invocation separately.

### December 13 · 0.0.201 deployment and controller gates

- [x] Both packaged builds and the worker job passed. Supervisor and ingress confirmed 0.0.201 running with Grok selected. The existing HTTPS listener refused an unauthenticated binary request. No production handoff was requested.
- [x] Local TLS adapter test at 817cb24 passed both directions with temporary certificates, synthetic identities, verified metadata fixtures, scoped policy and pre-enable file readback. All 12 local tests passed and [CI passed](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/49049052306).
- [x] Dot rediscovered all five context operations after Refresh tools. The transfer tool requires challenge and switch_id. Discovery only.
- [ ] Hosted Dot reports no native binding for an isolated helper with authenticated callbacks and a durable pre-enable readback gate. A prior scheduled file read does not supply this binding. Keep native activation separate from receipt until resolved.
- [ ] Obtain Grok native worker and hosted discovery readback. Verify independent, trusted receivers on both platforms before recommending a dashboard switch.


### 2026-12-13 · Automatic phone enrollment candidate

See [owner phone pairing](owner-phone-pairing.md). Source-only provisioning requires a verified owner text invocation. HA sends the QR only to the invoking account’s verified SELF. Every other origin gets a notice after confirmed delivery. Scan identity, new profile and both default names are server-managed. No production opt-in, hosted pairing discovery or scan acceptance claimed.

## Recovery after a pre-dispatch failure

The 0.0.305 [resume_request contract](owner-phone-pairing.md#resume-a-group-request) covers verified numbers-only group creation and participant additions blocked before dispatch by an unavailable worker or a parser rejection of an explicit addition to a uniquely resolved group. For an AI-side technical failure, use `owner_chat_request` with `operation=defer_request` before dispatch while the original owner command is active. Require a recovery ID from a confirmed deferral or eligible error, a confirmed original finish, the same assigned responder and the full verified list. Preserve the original ordered participants when already submitted. The 30-minute window begins at the original WhatsApp message timestamp. Existing dashboard resend remains limited to unclaimed queue entries.

Check synthetic success through both responder catalogs, concurrent redemption, restart, superseding requests, revoked access, mismatched source or target, expiry, cancellation and uncertain delivery. No retroactive recovery of older failures. Record hosted discovery separately from live group changes.
