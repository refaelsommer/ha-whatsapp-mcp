## 0.0.310

- Correlate redacted listener, scoped worker, outgoing receipt and response-write timing for timeout investigations. No change to delivery or retry behavior.

## 0.0.309

- Disable group creation, participant additions, related roster workflows and recovery across all accounts. Preserve regular group reads and chat permissions.

## 0.0.308

- Show the running MCP version under the main dashboard and Settings headings.

## 0.0.307

- Keep verified accounts available when a managed phone has no linked identity at startup. Preserve history and existing identity checks.

## 0.0.306

- Allow administrator review of a verified legacy failed document addition within the original deadline. No direct dispatch from admin approval.

- Record private IDs when accepting owner invocations. Save verified numbers-only group work before roster processing. Inspect eligibility with `resume_request` and `status_only=true` without consuming the attempt.

- Exclude the verified linked phone from quoted documents for group creation and additions. Preserve original positions, check the remaining participants and stop on an empty roster.

## 0.0.305

- Add `owner_chat_request` operation `defer_request` for an assistant-side problem during an active owner group request. Preserve the exact target without dispatching or adding permissions.
- Add `resume_request` for deferred group changes and for verified group creation and participant additions when the worker was unavailable before dispatch or the parser rejected an explicit addition to a uniquely resolved group. The assigned responder can use a short-lived recovery ID once with the exact original list. Existing permissions and duplicate protection apply.

## 0.0.304

- Owners can reply to a visible file, message or contact card with a group creation or addition command. The reply supplies the command and target. The quoted source supplies numbers only. Existing permissions, admin and capacity checks still apply.

## 0.0.303

- Explain inline, page and total limits. Support sequential original document reads on older direct clients. Flag truncated message previews and align record and owner request validation with discovery.

## 0.0.302

- Restore tool discovery after upgrading the native worker. Verify that the packaged policy targets the embedded worker revision during each image build. The existing group operations and permissions are unchanged.

## 0.0.301

- A group admin can ask the assistant to add people by name, phone number or both. The worker checks the linked phone’s admin role and available places, skips existing members and reports individual outcomes. The owner can refer to a group created in the same private conversation within 24 hours when the target is clear.

## 0.0.300

- Create a group with saved contact names, phone numbers or both in one owner request. A matching private chat identifies the intended contact even when another person shares the name. Resolve all names together, ask about unclear entries in one reply and resume the draft from the same owner chat for up to 24 hours. The assistant reviews the full roster before creation.

## 0.0.299

- Create a group from a verified owner request after AI review of the full phone list. Support up to 1,023 invitees, report partial additions and prevent duplicate creation.

## 0.0.298

- Check permission as part of each direct action. Named pages and message receipts include `chat_permission` so assistants can skip a separate permissions call.
- Apply the same current-grant handoff to supported polls, typing, reactions, edits, deletions and profile picture reads. Preserve message ownership checks.

- Fix inline PDF and media sends to newly authorized groups and private chats. The worker checks the current single-use authorization for that exact file and destination. Existing permissions and staged uploads are unchanged.

## 0.0.297

- Add a default-off **Image replies** switch per account. An owner in any chat with current Write can receive one requested PNG through the original finish.
- Return the source alias and image eligibility at owner start. Allow a failure explanation with ❌ through the same finish.

## 0.0.296

- Inspect the two current owner switches with an opt-in paired route check. Keep the original response by default and change settings only through the dashboard.

## 0.0.295

- Add per-account switches for owner cross-chat reads and texts and for one-time scheduled messages. Both default off. Recheck access on delivery and cancel affected pending texts when disabled.

## 0.0.294

- Authorize text at handoff for the exact destination under current chat or account-wide Write, including chats outside the bounded invocation list. Remove the misleading worker enrollment warning.

## 0.0.293

- Keep the owner worker policy bounded as account-wide chat directories grow. Prioritize queued requests and isolate configuration failures to the affected worker.

## 0.0.292

- Filter Action history by WhatsApp account alongside text search on both bot dashboards. Show the verified account name on each eligible card.

## 0.0.291

- Show and search the original bot on Action history cards. Preserve its label across switches and background completion. Mark older entries without verified evidence as “Bot not recorded”.

## 0.0.290

- Show searchable owner requests and confirmed WhatsApp replies on new Action history cards. Expand longer messages in English or Hebrew. Hide unavailable text and preserve older metadata.

## 0.0.289

- Distinguish an owner request replaced by a recorded edit from an unverifiable source. Stop the old wake silently and preserve the edit’s independent processing.

## 0.0.288

- Queue verified requests that arrive during first-chat activation behind existing work. Distinguish an unverified trigger from missing permissions. Include current-account naming guidance on the first and every subsequent accepted owner invocation.

## 0.0.287

- Automatically provision eligible dashboard-linked phones with isolated owner invocation settings, including existing unconfigured sessions. Preserve configured routes and require verified identity.

## 0.0.286

- Enable signed progress reactions on every configured owner invocation route, including legacy profiles with a missing or false flag. Preserve existing keys and chat permissions. Verify the signed worker catalog before migrating unsigned installations.

## 0.0.285

- Deliver eligible steers to the active request in order across ordinary waiting requests. Preserve queued order, member visibility limits and final dispatch checks.

## 0.0.284

- Advance reactions on active owner and member steering messages through the shared invocation feedback path. Keep one combined reply and the existing reaction delay.

## 0.0.283

- Accept active steering at task checkpoints. Protect queued and direct replies against a last-moment update. Support one quoted owner status answer and separate member policy review.

## 0.0.282

- Add optional observed read receipts and poll results to direct standing message lists and history searches. Protect anonymous polls and keep both flags off by default.

## 0.0.281

- Report deliberate reaction removal as a terminal user cancellation to the original owner or authorized member workflow. Include queued status and stop parent-agent delivery attempts. Preserve uncertain final claims.

## 0.0.280

- Use current direct chat Write and send_media for staged documents without duplicating legacy Drive recipient enrollment.
- Advertise inline and staged fields, required staged caption prefixes and specific reasons for rejection. Preserve scoped reads, cancellation and receipt checks.

## 0.0.279

- Cancel staged uploads and keyed downloads from the authorized client. Release temporary payloads and interrupt blocked download streams.
- Distinguish stale executor and finish reconciliation errors.

- Confirm cancellation of individual uploads and downloads in Queues. Return a terminal user cancellation to the AI without retry.

- Recognize verified phone reaction removals with omitted text. Check the original invocation lease at transfer boundaries in the reference client.
- Allow opt-in batches of three original file pages with per-page permission checks and ordered verification. Keep existing sequential clients compatible.

## 0.0.278

- Show recent speed and estimated time remaining per upload and download stage in Queues.

- Stop one pending or preparing owner or approved member request when its sender removes their own active reaction. Do not retract an accepted dispatch.
- Continue a previous question with a configured name and `steer` or `הסט`. Keep original instructions and existing permissions. Ask for clarification if the previous turn cannot be verified.
- Check the same executor early when using the invocation-backed file client. Stop on stale or uncertain authorization.

## 0.0.277

- Show live upload and download bars in Queues. Separate bytes transferred from WhatsApp acceptance and hide prior account generations.

## 0.0.276

- Download original attachments up to 2 GB via the existing approved media reader with file_output=original. Keep native previews, audio extraction and transcription separately bounded.

- Send ZIP, PDF, MP4 and arbitrary binary files through the same staged document operation. Raise the direct upload limit to 2 GB (2,000,000,000 bytes) per file. Keep 5 MiB per upload call and existing recipient permissions.

## 0.0.275

- Use 5 MiB per original MP4 upload call. This was the fastest reliable size in hosted tests. Smaller files use their actual length. The total remains 800 MiB.

## 0.0.274

- Stage original MP4 documents in up to 10 MiB per call. The private coordinator still handles 256 KiB blocks. Added a synthetic upload check with no job or delivery. Other request and download limits stay unchanged.

## 0.0.273

- Send original MP4 documents and retrieve full MP4 files up to 800 MiB on authorized accounts. Clarify inline limits and identify revoked Drive staging credentials.

## 0.0.272

- Added direct quote filters and connected threads to archive search.

## 0.0.271

- Search the full retained message archive by Hebrew or English text, authorized chats, sender, date, direction or media type. Added indexed word search, restricted SQL SELECT, counts and permission-bound pagination.

## 0.0.270

- Ignore invocation names embedded in longer words on all accounts. Standalone names next to punctuation and configured emoji reactions still work.

## 0.0.269

- Added opt-in JSON image output for inline JPEG and PNG attachments. Native image responses, media limits and permissions are unchanged.

## 0.0.268

- Recognize explicit Hebrew and English summary requests when an owner replies to a video. Explain unavailable source verification without retrying. Direct video captions still require transcription commands.

## 0.0.267

- Tap an account row to open it on phones. The compact toolbar shows the default responder, queue counts and approvals together. The desktop layout stays the same.

## 0.0.266

- Return structured tool errors for authenticated operation failures. Preserve transport authentication and voice outcomes.
- Return the same scoped `not_found` for missing and invisible checkpoint keys. Preserve valid empty checkpoints.

## 0.0.265

- Align restore buttons across snapshot rows and keep file sizes together in both dashboard languages.

## 0.0.264

- Return a scoped `not_found` result for authenticated `automation_get` and `automation_revision` lookups when the library cannot show a matching record. Keep access checks and save semantics unchanged.

## 0.0.263

- Group SQLite health and activity in a compact dashboard view. Align interval and retention controls. Expand saved snapshots or database alerts when needed.
- Highlight how many messages a restore adds and removes. Compare current and proposed totals before confirming.

## 0.0.262

- Enable optional background health checks and a labeled notification test through a local Home Assistant webhook.
- Choose how many verified SQLite snapshots to keep. The default is one. The backup interval stays independent.
- Preview changes to managed responder history before confirming a restore. Keep a separate pre-restore safety copy.
- Clarify English and Hebrew SQLite labels. The rolling 24-hour count includes stored user messages and assistant replies.

## 0.0.261

- Show live managed SQLite storage, chats, saved messages, 24-hour activity, check time and health issues separately from the verified snapshot. Keep existing manual and scheduled backups.

## 0.0.260

- Recheck scope and repeat only a refused native read initialization once. Report worker startup failures separately and distinguish failure stages in sanitized timing logs.

## 0.0.259

- Apply the shared ready-reaction interval before same-chat approved text, edit or media after a reaction. Schedule writers must complete source reactions first.

- Register exact first-use chats across account APIs under existing full account Read/Write, preserving operation checks.

- Surface local archive and mute flags, recently observed group sizes and existing media alias bindings. Return explicit media validation errors and trace affected operations without request arguments.

## 0.0.258

- Add read-only active chat summaries by account and time window, including incoming-only conversations.

## 0.0.257

- Stop automatic owner wake repeats after confirmed acceptance. Check newly queued work immediately and record dispatch timings without message content.

## 0.0.256

- Show list errors inside the dashboard popup and keep the entered trigger available for correction.

- Catch up a missing 👀 before 🤔 when owner start wins the receipt race on a linked account. Preserve single-attempt delivery and the existing ✅ delay.

- Report a localized completion, cancellation or bounded failure reason on the current audio notice. Reject conflicting transcription restarts.

## 0.0.255

- Restore 👀 for verified owner names and configured reaction triggers on first contact. Suppress late and duplicate receipt attempts across chat activation.

- Open Messages on each queue to review active requests and their individual status without changing the queue.

- Extract audio from MP4 videos through 45 minutes for authorized owner transcription and approved chat media reads. Keep ordinary previews unchanged.

## 0.0.254

- Wait 550 ms after an accepted or unconfirmed ✅ before dispatching owner and member replies. Disabled reactions add no delay.

## 0.0.253

- Extend native Dot owner single-job transcription above 300 through 420 seconds. Keep the existing five-minute limits, Grok and paired behavior. Require coordinated responder rollout.

## 0.0.252

- Grok owner invocations use verified local audio retrieval. Remove HA Whisper invocation tools from Grok. Prefer edits and replace an expired local notice once per confirmed window.

- Add invocation_audio_progress for externally transcribed owner audio with one localized signed notice, measured 5% steps and finalization after confirmed delivery.

## 0.0.251

- Retrieve original audio up to 800 MiB through approved chat media. The default and maximum page is 5 MiB with a synthetic check_audio_transfer probe, per-page and full SHA-256 checks, and a 120-second idle timeout. Existing permissions and voice transcription routes stay unchanged.
- Raise the separate inline `get_media` base64 audio limit from 64 KiB to 192 KiB.

## 0.0.250

- Keep up to five minutes of audio together for ordinary staged Dot transcription. Byte pagination, permission checks, longer recordings and Grok retain their existing contracts.

## 0.0.249

- Support a bounded window of up to eight verified parts for compatible offline Dot workers. The default remains one part. Only ordered, verified recognition reports or explicit gaps advance the job.
- Reduce redundant download and splitting edits while preserving the initial notice, phase changes and actual recognition counts. Grok retains its separate provider.

## 0.0.248

- Allow a verified Dot host to retrieve up to 192 KiB per audio page. The default stays at 96 KiB. Keep one offline model per owner invocation and avoid redundant checks during in-memory assembly. Preserve live checks before processing and releasing results.

## 0.0.247

- Echo the validated part and digest on every accepted Dot audio report. Normalize the required robot prefix before owner finish validation on native and paired accounts.

- Dot can post a scoped preparation notice before private speech setup. The same receipt carries download and recognition progress. Preflight retrieves no recording and does not extend the lease. Grok keeps the existing HA transcription path.

## 0.0.246

- Add opt-in, request-language recording progress on one signed notice. Separate measured download, preparation, Dot recognition and translation. Preserve restricted Drive settings.
- Share the ordered transcription lifecycle. Keep late results until the lease deadline, bound local recovery and report missing intervals separately. Dot requires the matching private controller. Grok retains the HA text path.

## 0.0.245

- Accept common single-stream audio recordings on Dot owner routes. Verify container and codec on a private file descriptor, including when the media label is missing or generic. Return distinct format errors. Dot continues to recognize speech privately.

## 0.0.244

- Transfer audio to Dot as verified, bounded structured chunks. The synthetic playback check now spans multiple chunks. Keep HA recognition separate.

## 0.0.243

- Give Dot scoped audio blocks and a synthetic playback check. Block server transcription on its connector. Keep Grok recognition separate.
- Report known failure stages and distinguish audio transfer progress from recognition.

## 0.0.242

- Add invocation-bound transcription of directly quoted audio and audio reaction targets for native and automatically enrolled owners. Require current standing media access and recheck the same account, event, chat and live lease. Existing grants remain unchanged.
- Stream supported Ogg/Opus voice notes privately up to 45 minutes and 800 MiB. HA recognizes chunks locally and reports gaps. Eligible routes can show one signed, editable progress notice.
- Return `TRANSCRIPTION_PREPARING` for slow jobs. Authorized owner polls renew the same five-minute chat lease within 60 minutes of the source. Retrieve 6,000-character pages via `next_offset` within 120 seconds of completion. Final WhatsApp replies retain their 4,096-character limit.

## 0.0.241

- Return MCP’s verified owner reply scope and current request on paired phones in approved private chats and groups. Recheck Write on delivery. Preserve SELF pairing and history restrictions.

## 0.0.240

- Give responders explicit failure reporting guidance on blocked reads, including known attachment limits and uncertain source failures.

- Support approved MP4 previews up to the private worker’s 800 MiB stream limit. Slow previews report `VIDEO_PREPARING` with `retry_after_seconds`. Prepared results expire 120 seconds after completion. Inline image and original-file limits stay unchanged.
- Allow the existing chat resolver to recover a previously issued alias from the exact verified canonical chat JID under current standing access. No new grant or display name is needed.

## 0.0.239

- Return sampled JPEG frames for approved incoming MP4 videos up to 64 MiB through the existing attachment reader. Keep originals up to 1 MiB in the response. No new chat access is required.

## 0.0.238

- Add optional `auto_include_linked` for installations using HA-managed history on both responders. Preserve existing account restrictions and enroll verified linked routes automatically. Paired accounts stay SELF-only. No archive backfill or new grants.

## 0.0.237

- Give paired SELF responders the verified reaction target and available same-chat quote. Preserve the separate history and owner-action boundaries.
- Supply a missing 🤖 prefix before validating and sending paired replies. Report scoped finish diagnostics without logging message content.

## 0.0.236

- Return saved invocation names and reactions with owner decisions in English or Hebrew. Allow one change per invocation and explain why the last name or last configured reaction must stay.

## 0.0.235

- Keep HA's verified invocation schemas authoritative when a worker advertises the same tool. Include a sanitized failure category and code locations on the protected catalog diagnostic.

## 0.0.234

- Add and remove invocation names and emoji from a verified owner invocation, including enrolled SELF. Members can propose additions for owner approval or refusal in the same chat.
- Require three letters for new names in both the dashboard and the API. Decline duplicate and invalid entries with reasons. Delay name reload while the current reply is in progress.

## 0.0.233

- Return verified current owner text and trigger kind on accepted event-reference starts for enrolled SELF accounts, including phones outside managed history. No new archive, member or cross-chat access.

## 0.0.232

- Allow automatically enrolled owners to request another QR in their own SELF chat when the administrator enables `include_enrolled`. Use the stable generation-bound pairing tool without granting general media access.
- Supply both empty source selectors required by constrained inline image workers.

## 0.0.231

- Deliver a pairing QR only to the invoking owner’s verified SELF chat. Send a short notice elsewhere only after a receipt. Retire the dashboard link and accept multiple explicitly configured native owner sources.
- Use the verified request language for the QR caption, notice and welcome.

## 0.0.230

- Confirm cancellation of a pending switch. The popup identifies the previous responder and explains which history it will use. Keep switching dismisses the popup without a request. Backup-only cancellation is unchanged.

## 0.0.229

- Confirm a responder switch in English or Hebrew before submitting. Review the destination, history transfer, activation wait, and effect on pinned automations. Cancel or press Escape to close without submitting.

## 0.0.228

- Indicate when recent owner context has earlier rows, and explain how to find older bot replies using the current invocation. Keep the same five-turn window and access boundaries.
- Identify successful owner search pages in the request trace with filtered, continued and more flags. No history, query or chat identifiers are logged.

## 0.0.227

- Fix a request crash when Grok picks up an owner invocation that quotes a message. Use the shared exact same-chat quote reader. Missing or revoked targets remain unavailable.

## 0.0.226

- Retire the temporary SELF recovery operation and archive adapter. Keep scoped read-only diagnostics, bot attribution, and managed history without content heuristics. Existing snapshots remain unchanged.

## 0.0.225

- Match previously approved whole-second SELF targets by exact message ID and exact archive timestamp. Keep deleted, edited, expired and ambiguous entries out of recovery.

## 0.0.224

- Rebuild the derived full-text index inside the SELF repair transaction before comparing it with the content table. Roll back on failure.

## 0.0.223

- Temporary administrator maintenance for individually approved SELF false positives. Match exact existing message IDs, bot, role and time against the local linked archive. Skip unavailable, deleted, ambiguous, edited and disappearing messages. No new bot capability.

## 0.0.222

- Store and retrieve eligible managed turns without keyword, number, URL or word-count filters. Codes can now be retained in context and backups. Existing chat boundaries, approved group rules, size limits and past deletion/redaction markers still apply.

## 0.0.221

- Preserve ordinary Hebrew sentences in managed SQLite. Word count alone no longer redacts text. Explicit secret filters remain. Previously redacted text cannot be restored from SQLite.
- Include timestamps and original bot attribution in visible owner history. Flag hidden gaps in unfiltered scans. Add bounded admin-only SELF metadata diagnostics.

## 0.0.220

- Add an opt-in HA-managed return to Grok with independent SQLite integrity and SHA-256 checks in a fresh process. HA handles subsequent owner context, history search and snapshots after the verified return.
- Expose the current managed selection as `assignment_snapshot.context_binding` to the effective default responder. Preserve the selected switch across backups. Retain a separate previous snapshot and allow cancellation while waiting for an incoming acknowledgment in this mode.
- Extend the managed Grok member route with grant-limited recent and paged history for the originating group. Account defaults can narrow the grant. Personal Dot member processing stays disabled.
- Keep the current backup-only configuration available. Installing this release leaves managed mode off by default. Verify hosted adoption, real pairing and a full managed round trip separately.

## 0.0.219

Settings now explains why responder switching is disabled in backup-only mode. Manual backups and the interval editor remain available. No change to responder tools or permissions.

## 0.0.218

The pairing tool now describes adding an owner’s WhatsApp account by QR in English and Hebrew. Fixed enrollment identifies its preconfigured target requirement. Delivery and permissions stay the same.

## 0.0.217

Opt-in Grok return verification can use the existing authenticated MCP connection. HA checks the transfer, pins the reported merged digest and waits for the matching selected-file acknowledgment before releasing owner traffic. Separate-reader mode remains the default.

## 0.0.216

During a handoff, HA waits for the incoming responder’s switch acknowledgment before waking queued owner requests or granting their leases. This also covers the return to Grok. Original request deadlines still apply.

## 0.0.215

Opening the admin pairing preview now reads the current QR from the pending phone session. If authorization expires or the worker has no valid image, HA withholds the preview. Reloading never sends another message.

## 0.0.214

HA-managed Dot can restrict restore, recording and owner recall to selected account generations. This opt-in is separate from standalone backups. New phones stay excluded by default under this policy.

## 0.0.213

Standalone Grok backups can include new chats on selected phones. New or replaced phones require separate approval. Existing exact chat lists are unchanged.

## 0.0.212

Keep **Back up now** visible during setup and show why it is unavailable. Refresh the responder panel when the app restarts, even when the backup job has not changed.

## 0.0.211

Select **Back up now** to request a standalone snapshot from active external Grok. HA uses its existing backup webhook and rejects stale or overlapping requests. The selected bot stays active.

## 0.0.210

Standalone backups can require an exact set of reviewed account generations and chat fingerprints. A changed set fails verification without replacing the previous backup. This mode keeps switching and managed history access off.

## 0.0.209

Edit the interval in hours beside the SQLite backup slot. The dashboard shows whether scheduling is ready, waiting or off. HA starts periodic backups only for active external Grok after a verified snapshot exists. Seed a new installation with an approved standalone backup before relying on the timer. No automatic first upload or additional bot schedules.

## 0.0.208

Verify owner-self history against the linked phone. Pairing behavior is unchanged.

## 0.0.207

Recheck pairing deadlines at QR dispatch, preview and enrollment. Verify the final phone identity after the staging worker exits. The optional external worker adapter now checks its committed switch record before opening a selected database. Update the separately installed worker files together.

## 0.0.206

Add optional HA-managed restore verification and scoped owner history in Dot starts. Keep new Dot reservations pending until the incoming controller acknowledges that switch. Verify the external worker’s selected database and restore the previous pointer on readback failure. Context remains off by default.

## 0.0.205

Recheck uploaded SQLite bytes before accepting backup completion. A missing, replaced or corrupt upload leaves the previous verified slot intact. Cancellation remains available during readback.

## 0.0.204

Accept a protected HTTPS Home Assistant app link for owner pairing. Continue rejecting credential-bearing URLs, queries and fragments. The 400 ms reaction delay is unchanged.

## 0.0.203

Increase the shared delay after an accepted or unconfirmed ✅ from 300 to 400 ms before owner and member text replies. Disabled reactions incur no delay. No responder change required.

## 0.0.202

- Require the incoming assignment acknowledgment to identify the exact pending handoff. Ordinary changes retain revision-only acknowledgment.
- Prevent a second switch until the incoming responder acknowledges activation. Refuse handoffs when the direct responder is pinned. Preserve unrelated pins.
- Local and server history scope refusals surface as `scope_review`. Synthetic checks confirmed the last verified backup survives and a local refusal sends no database.
- Added read-only `paired_phone__route_check` for the active responder. Reject standby history recall before calling the account handler.
Bound recent owner recall to turns before the exact leased event, including edits. Distinguish the preceding user input from a bot reply. Record the verified reaction target for managed owner continuity. Allow normal turns to continue during scheduled online backups.

Add an optional active-bot backup interval in hours and a Grok backup API independent of switching. Accept legacy v4 and role-aware v5 snapshots. Preserve the previous backup if an upload omits required columns, contains unrelated tables or links replies across caller roles. Gate handoff on target responder readback with separate credentials. Publish an authenticated replacement directory on enrollment or handoff and support generation-bound paired phone invocation tools.

Add automatic owner phone enrollment from an opted-in SELF account with post-scan identity and an automatically selected slot. Preserve fixed enrollment. Allow owner requests from approved chats with admin-only QR links or a receipt-confirmed SELF fallback.

## 0.0.201

Add a two-stage SQLite handoff with private transfer tools, live backup status and cancellation. Keep the existing responder active until a verified restore. Hosted workers still require provisioning.

## 0.0.200

Add opt-in owner SELF enrollment for a separately provisioned second phone. Unused QR sessions stay outside the account list.

## 0.0.199

Automatically reload the affected account worker and invocation verifier after dashboard name changes.

## 0.0.198

Expose consistent chat and requester identity on verified owner and member invocations.

## 0.0.197

Architecture review candidate for in-place testing. The dashboard uses shared English and Hebrew views. Invocation admission, queue recovery and scheduled-post receipt checks include the maintenance-branch fixes.

The local and optional xAI member-policy reviewers require a complete HTTP response and unambiguous JSON fields before accepting a model decision.

Media coordinator shutdown preserves in-flight Drive fetches until they drain or the process exits for restart reconciliation. A failed listener or worker startup releases the private socket so the account can start again.

Drive retains the original upload session if the local fetch worker cannot start. The job status remains `awaiting_upload` until a commit starts successfully.

Alias registration and backup staging now reject the same ambiguous mappings. A valid manual rename for the same chat remains supported.

A failed activity notification no longer adds a 15-second wait before the next invocation can be processed. Queue polling continues after an invalid webhook status line. Slack wake delivery requires a complete acknowledgement.

Malformed automation requests return an invalid-arguments response before they can affect a lease or checkpoint.

A standing write can wait for its WhatsApp receipt while another account sends or starts its worker. Writes and removal for the same slot remain ordered.

Other accounts can start and recover while a crashed account's media coordinator drains.

Incomplete worker responses no longer confirm a dashboard login, return a partial pairing image, or confirm Drive cancellation.

Malformed or incomplete worker replies report an account-service error. For an attempted write, check its status before retrying.

The dashboard can save registry changes while a standing chat write waits for its worker receipt. A permission change applies to subsequent writes. The existing receipt check still determines the outcome of the dispatched request.

Inline image sends reject a JPEG/PNG label that conflicts with the supplied bytes. The MIME field remains optional.

Standing chat reads of group details, message context, message lists and reactions check permission again after retrieval. A slow read allows a concurrent permission change. Approved chat writes also verify that the bound account still occupies its original slot before handing off a Drive request.

Account removal waits for the native worker, media worker and signal publisher to stop before deleting files or reusing the slot. A busy registry retries cleanup on the next supervisor poll.

Dashboard actions report a database outage and ask the administrator to check current state before retrying. Previously a locked registry during account removal could close the HTTP connection without a response.

Chat attachment and profile-picture reads allow permissions to change while the worker responds. An in-flight read verifies the current permission and worker again before returning media.

Account setup rejects conflicting form fields. Chat approval issuance and activation check that the reviewed account is still active when the approval is recorded.

Verify a queued owner reply and its worker lease before dispatch. An unsent job can release its original lease after worker credential rotation. A conflicting receipt or prior dispatch fingerprint keeps the job available for reconciliation.

Keep fresh member events eligible after a refused webhook connection or an archive timeout. Recheck the destination and policy before sending prepared content. A lost response after POST keeps the event claimed.

The optional stateless member reviewer requires an explicit boolean approval from a completed assistant response. Malformed replies leave the answer unauthorized.

Accept a member invocation before contacting WhatsApp for 👀. Other accounts can continue updating while the worker responds. The same separation covers member source reads, with a fresh policy check before context is returned or a reply is reserved.

Account settings use side navigation on desktop and a compact selector on phones. Names, reactions and chat IDs have distinct Add actions and entry instructions.

Validate optional listener configuration before activating delivery monitors and the one-time member-routing cutover.

Assignment notices pick up intervening switches before contacting the next responder and skip a revision the responder already acknowledged.

Settings detects a responder or assignment change made in another tab before switching responders or revoking a webhook. Review the refreshed selection and assignments before saving again.

Keep an approval notice uncertain when its account worker returns an incomplete or malformed acknowledgement. Rechecking the notice reads the original outcome.

Member invocation diagnostics now reject ambiguous source IDs and stop returning status when account removal begins.

Preserve the selected list, search and scroll position when saving access to another account. Stale forms can no longer regrant a revoked delegation. Permission dialogs show one role per row and use the shared Close and Cancel controls.

Keep legacy bookings visible in Queues and the notification bell when their creation-time table is missing.

Show invocation recovery conflicts on the recovery action and keep a committed closure visible if the optional WhatsApp reaction fails.

Keep account-wide permission confirmations tied to the reviewed role. Return administrators to their filtered permission list and scroll position after saving.

Retain queued reply results for seven days after the worker records the outcome. Process waiting replies for each account in sequence without an idle polling delay between jobs.

Stop accepting Supervisor Drive cancellation commands when app shutdown begins, including when the input pipe holds a partial command.

Reject an old Add account form once removal begins. A new form can register another account in the freed slot.

Keep the language preference scoped to the dashboard with Home Assistant’s current or legacy ingress header.

Unify account and backup deletion confirmations in English and Hebrew. Report stale permission changes and malformed confirmation tickets on the relevant action.

Account setup and pairing now discard stale results if the account is removed or its slot is reused during a read.

Reorganize Accounts around the selected responder, account list and live queue counts. Use shared list cells, page headings and navigation across account and responder screens. Give queue reset a distinct destructive confirmation.

## 0.0.196

Wait 300 ms between the ready reaction and text dispatch after the phone preview still showed the reaction last at 200 ms.

## 0.0.195

Wait 200 ms between attempting the ready reaction and dispatching a text reply. The chat preview could still end with ✅ at 120 ms.

## 0.0.194

Set the ready-reaction delay to 120 ms after the phone preview passed at 100 ms and regressed at 50 ms.

## 0.0.193

Reduce the ready-reaction delay to 50 ms after the 100 ms phone preview test passed.

## 0.0.192

Reduce the ready-reaction delay to 100 ms after the 300 ms phone preview test passed.

## 0.0.191

Reduce the ready-reaction delay to 300 ms after the 500 ms phone preview test passed.

## 0.0.190

Reduce the ready-reaction delay to 500 ms after the 800 ms phone preview test passed.

## 0.0.189

Reduce the ready-reaction delay from 1,000 ms to 800 ms for phone preview testing.

## 0.0.188

Separate the ready reaction and final text dispatch by one second on reaction-enabled routes so they carry distinct timestamps.

## 0.0.187

Owner and member text replies now follow the configured ✅ reaction so the reply can remain the chat preview. Delivery still requires a receipt.

## 0.0.186

Owner invocation starts return the linked account display name as `owner_name`. Account-bound Grok owner webhooks with an event reference also include it.

## 0.0.185

Queues can resend the notification for the same waiting invocation after administrator confirmation. The publisher rechecks the original reference, freshness, journal and lease.

## 0.0.184

Both operational connectors return a revisioned native assignment snapshot through automation_assignments and the unfiltered automation_list response. Revision-only Slack notices and per-host acknowledgement support automatic reconciliation of paused native routines.

## 0.0.183

Assignment notifications identify the effective owner and role of the direct WhatsApp responder on Slack and the Grok webhook.

## 0.0.182

Closing an interrupted invocation or resetting a started queue entry sets a terminal reaction on the exact source after the journal transaction commits. A confirmed original dispatch receives ✅. An administratively stopped request with unknown delivery receives ❌. Disabled reactions and unavailable or superseded sources are skipped. Repeating closure does not repeat the reaction.

## 0.0.181

The Queues toolbar button displays live counts for distinct active chat queues and outstanding invocation messages. Stale bookings keep their queue visible without inflating the message count. After 24 hours, dated stale bookings appear only in the bell for review. Their delivery evidence and replay protection are retained.

## 0.0.180

Revoking a permission keeps the current list, search and scroll position. Queues refreshes every three seconds while visible and preserves open confirmations. Per-chat owner executions use a five-minute renewable lease. Expired unsent preparations retire while media reservations remain uncertain. Authenticated media validation errors have categorized responses and sanitized operation logs.

## 0.0.179

Bell entries show localized event times, with Now, today’s time, yesterday, or a date. Older bookings use their recorded call time where available.

## 0.0.178

Dashboard list rows have individual borders, including in the approvals bell and Queues. Empty permission and queue lists show plain status text.

## 0.0.177

The bell and Queues page offer confirmed closure of individual stale invocation child bookings. Existing delivery evidence is retained.

## 0.0.176

Queued reply status checks can wait up to 15 seconds for a receipt.

## 0.0.175

Dot and GrokBot now show the same action history, automation backups, authorized users and chat permissions. Each page shows its own connection indicators.

## 0.0.174

Owner replies support queued finish, account-scoped finish status, and optional atomic lease release. Starts include checkpoint data and hosted source context. Approved route installation wakes pending work. Added compact message context, conditional definition reads and filtered revision lists.

## 0.0.173

Adds read-only automation_revision and returns the Grok responder rules metadata on accepted hosted owner starts for both accounts.

## 0.0.172

Queues now offers a confirmed Reset queue action for waiting and outstanding invocations in each chat. It preserves delivery evidence and rejects a reset while final dispatch is in progress.

## 0.0.171

Ingress-only administrative closure of an exact uncertain final dispatch requires the account, event reference, source message and dashboard form token. Use after the finish call has terminated. It retires the action without another provider call, records delivery as unknown and releases only the matching epoch.

## 0.0.170

Hosted Grok now selects fresh invocations for every current dashboard member grant. The former single-grant and one-event options only preserve existing work during migration; they are no longer runtime allowlists. Account, chat, sender, roster, policy revision, expiry and responder assignment still apply. A new grant requires no webhook edits or restarts. The bot should evaluate each verified event using its attached rules, without a saved list of pilot groups.

## 0.0.169

Ingress member status accepts an optional exact message_id and returns its event_ref. With an existing hosted pilot, member_grok_webhook_event admits one additional exact reference through the normal pending, freshness, assignment, membership and policy checks. It does not reset events or enable another grant.

## 0.0.168

For explicitly authorized member media and polls, use the existing account delivery tools in the originating chat before text finish. Refresh member rules before dispatch and use the latest policy token. Confirm only with a receipt. Existing account-level tools enforce their own grants; the hosted responder checks the member’s rules and destination.

## 0.0.167

A member invocation with a WhatsApp reply includes reply_to in the rules response and enriched webhook: HA resolves the exact quoted ID in the same account and chat. Available text (including captions) and media type are untrusted context. No media bytes or nested quotes are copied. An unresolved target is marked unavailable. Finish on the original invocation.

## 0.0.166

Compact authorized member rows, full policy dialogs, per-account default rules and a single editable list per member.

## 0.0.165

Explicit default denial of member configuration changes.

## 0.0.164

Send the same explicit owner-rule precedence instruction with webhook and reference-based member requests.

## 0.0.163

Authorized member invocations use the account’s existing signed status reactions: 👀 on admission, 🤔 on preparation, and ✅ after a confirmed reply (including a policy refusal).

## 0.0.162

Single-grant hosted Grok webhook pilot with origin-bound completion.

## 0.0.161

Dot member references support the account’s existing Slack bot and channel in addition to incoming webhooks.

## 0.0.160

Optional stateless Grok execution for authorized members with an independently evaluated answer.

## 0.0.159

Authorized member wakes use the selected owner delivery endpoint when a restricted member credential is configured.

## 0.0.158

Admin ingress can inspect the latest retained invocation for one approved member. See the Authorized Users guide.

## 0.0.157

Add account-local Authorized Users with chat and member selection, approval from the bell, revocation, shared topics and individual rules. Name and emoji invocations from approved members use a separately configured, restricted responder. Free-text replies require policy review. Existing owner responders retain their own routes.

## 0.0.156

Expose account-scoped drive_cancel to full Drive transfer routes.

## 0.0.155

Add administrator cancellation and verified staging cleanup for uncommitted Drive uploads.

## 0.0.154

Both Drive begin APIs preserve spaces and parentheses in ZIP filenames with MIME type `application/zip`.

## 0.0.153

Drive transfers preserve spaces and parentheses in PDF, text, CSV, DOCX, XLSX and PPTX display names. The direct and approved-chat tools use the same document checks.

## 0.0.152

Raise the automation definition and checkpoint limits to 256 KiB each, including invocation finish checkpoints.

## 0.0.151

Show the current bot after Follows Default in each assignment row.

## 0.0.150

Show an accessible refresh icon opposite Back on list and status screens, and omit Refresh from Settings.

## 0.0.149

Allow the direct WhatsApp responder to be pinned and route new invocation triggers to its effective owner.

## 0.0.148

Group automation assignments in responsive Dot and GrokBot tables. Expand an editable assignment to change and save it.

## 0.0.147

Add automation assignment lists, persistent pins, owner checks on new work, and change notices for both responders.


## 0.0.146

Place Settings opposite the accounts title, group dashboard navigation below it, and move language selection into Settings and refresh into the accounts list.

## 0.0.145

Allow a privately reviewed prior-day uncertain edit to coexist with a verified later replacement schedule when its receipt is unavailable.

## 0.0.144

Add opt-in scheduled WhatsApp updates bound to verified daily posts, existing write permissions and the current scheduler lease. Edits and replacements share a deduplication record.

## 0.0.143

A fresh invocation in a per-chat queue can start and finish a text reply after an older invocation has settled, even when its file action remains uncertain. That action keeps its journal evidence and continues to block new child writes in the chat until reconciled. Do not retry the original file. Active leases and unresolved parent replies still block the next start.

## 0.0.142

Support operator-bound independent calendar reminder reservations under the existing scheduled automation lease. Historical uncertainties retain their evidence.

## 0.0.141

During a Grok-to-Dot handoff, existing per-chat queues and checkpoints retain their account and chat boundaries. Dot can answer other eligible chats. Use the checkpoint and revision returned by invocation_start when present. An unresolved action continues to fence its own chat.

## 0.0.140

Open **Queues** on the WhatsApp accounts dashboard to see waiting and started invocation counts by responder, account and chat. **Empty queue** asks for confirmation and discards the waiting entries shown for that queue. New arrivals and started or uncertain actions are preserved. A delayed start for a cleared entry is rejected.

## 0.0.139

After switching from Grok to Dot, HA holds queued Slack wakes while a previous Grok invocation lane has a live lease or an unresolved action. An outstanding action requires receipt reconciliation. Repeated triggers must never cause a second send. Invocation start reports specific coordination errors.

## 0.0.138

Invocation events and their replies stay eligible for 30 minutes from the source timestamp. Queue deadlines, executor leases and native worker freshness checks use the shared invocation timing policy.

## 0.0.137

Fix document-action reservations inside Dot invocations and report actionable journal errors.

## 0.0.136

Resolve SELF from the paired account identity. Accepted invocations expose a verified destination alias for same-chat file and other approved operations.

## 0.0.135

Configure invocation reactions separately for each linked account. A fresh matching reaction from that account starts a response about the original message. MCP initialization now reports the installed app version.

## 0.0.134

Expose Delete for everyone for an outgoing Person A message through an approved chat Write grant.

## 0.0.133

Allow longer CPU recognition runs to complete and populate the four-hour transcript cache.

## 0.0.132

Reuse successful voice-note transcripts for four hours under the current chat permissions.

## 0.0.131

Transcribe Hebrew and English WhatsApp voice notes by account, chat and message ID with local Whisper. Existing standing read permissions cover the same-account and delegated readers.

## 0.0.130

Expose incoming inline attachment reads for standing Read or Write chat grants, including voice notes. Standing message lists identify media types.

## 0.0.129

Publish the standing reaction reader even when an account route still lists an expired native pilot. Keep one discoverable reader per account and preserve active pilot calls for their original targets.

## 0.0.128

Expose observed emoji counts on standing named-message reads and a dedicated reader for both accounts and approved delegated routes. Update native reaction observation as dashboard grants change. Older history can have gaps.

## 0.0.127

Accept older clients’ explicit empty path and URL fields when sending inline data under Write. Preserve the existing scoped transport for direct non-inline file sources.

## 0.0.126

Apply dashboard approval to poll content, typing, eligible edits, inline media and chat metadata on the resolved account. Always quote the invocation source on Person B’s reply-only connection. Add individual hosted-catalog checks for both accounts, delegated routes and automation controls.

## 0.0.125

Route media journal operations to the active invocation lease. Isolate each send reservation from the parent final-reply action and from other invocations.

## 0.0.124

Expose permission-checked profile photos by resolved alias and support inline JPEG/PNG sends under an approved destination Write grant.

## 0.0.123

Stop repeat invocation wakes for deleted or superseded sources and coalesce duplicate new-message envelopes with different timestamps.

## 0.0.122

Dynamic Write-approved invocation groups now enter the worker’s existing constrained group metadata grant.

## 0.0.121

Grok start can return the invoking group’s archived name when its account grants all-chat reads.

## 0.0.120

Final invocation answers quote their source when another visible message intervenes or ordering is unknown.

## 0.0.119

Group metadata is available through paired read routes within the target endpoint’s scope. Legacy delegated reads also require an explicitly granted role.

## 0.0.118

Account details fill the available dashboard width with 12–24 px side gutters.

## 0.0.117

Widened account details and kept account tabs on one line with horizontal scrolling on phones.

## 0.0.112 · Standing chat access and live approvals

## 0.0.116

Consume approval-pending invocation references atomically with the dashboard request and retire their queued wakes.

## 0.0.115

Verified owner invocations can receive a quoted approval notice in a revoked chat. Edited invocations have distinct action records. Add owner-controlled read and write access to all chats with explicit scope selection and revocation.

## 0.0.114

Refresh the affected worker and its compound invocation route when dashboard Write approvals change.

New chat requests offer Read or Write. Either allows reading the approved chat’s available HA archive across all dates. Write additionally allows the linked account’s supported chat writes. A requested message count sizes the result; it does not consume an allowance. Use the paired tool for a delegated account. Pass the returned next_cursor as before_cursor to continue a standing named read (up to 500 per page) until next_cursor is null. Deleted, expired or unsynced messages may be unavailable. Older limited grants keep their original scope until the owner approves standing access. The dashboard refreshes the bell, open inbox and account permission lists every five seconds while visible.

## 0.0.111

Choose a directional grant under the requesting account’s **Access to other accounts**. **Read · All chats** covers named archive reads across the target account. **Write · Approved chats only** uses existing target permissions. **Write · All chats** includes account-wide reads and supported writes as the target account. For a named chat resolve its target alias, then use paired list_messages or write_approved_chat. Use the originating invocation to finish the reply. All-chat access has no consumable message quota. Per-call limits and native worker capability checks still apply. Existing grants retain approved-chat scope until the owner changes them. Declining a pending chat request removes it; approving adds it to Approved.

## 0.0.110

Show eligible target-account chat approvals in the requesting account’s Approved tab.

## 0.0.109

Return next-step instructions for missing exact-chat grants and pending approval requests.

## 0.0.108

Expose standing and bounded chat permission requests across approved account pairs.

## 0.0.107

Publish scoped rankings for accounts with exact message-read grants even when general chat listing is unavailable.

## 0.0.106

Expose outgoing chat rankings through the existing directional cross-account read path.

## 0.0.105

Add account-scoped outgoing chat rankings with observed coverage.

## 0.0.104

Move chat permission lists into each account and refresh the combined approval bell across accounts.

## 0.0.98

Add credential-safe listener diagnostics for rejected and authenticated invocation requests.

## 0.0.97

Grok invocation queues, leases and checkpoints are separate for each linked account and destination chat. A newly accepted start includes that chat’s checkpoint and revision. Finishing quotes the invoking message, including an edit that introduced the invocation name.

## 0.0.96

Recover abandoned pre-dispatch invocations after lease expiry.

## 0.0.95

Return the verified invoking message in a newly accepted Grok self-trial start.

## 0.0.93

Add separately authenticated runtime access for the Person A self-chat Grok trial.

## 0.0.92

Allow the hosted Grok credential to read the selected paused-restore definitions and HA route assignments.

## 0.0.91

Add an optional WhatsApp-only metadata inventory to the hosted discovery connector.

## 0.0.90

Add an opt-in, independently authenticated discovery listener for hosted Grok setup.

## 0.0.89

Verify and activate Grok with one Save in Settings, hide stored credential fields, and confirm revocation before switching back to Dot.

## 0.0.88

Accept copied Grok authorization headers and show field-specific validation in the responder form.

## 0.0.87

Add an HA-originated Grok webhook rehearsal with a unique test ID, preserving the active responder. Accept the exact routine host api2.cursor.sh.

## 0.0.86

Provision eligible compound invocation routes from exact dashboard Write approvals at startup.

## 0.0.85

Open pending approvals in a dashboard popup. Place collapsed responder settings below permissions and show webhook fields only for GrokBot.

## 0.0.84

Accept permission requests for resolved chats before the worker recipient is configured. Report that prerequisite separately.

## 0.0.83

Add a dashboard bell with the pending approval count and a direct approval list.

## 0.0.82

Add the GrokBot dashboard and a persistent choice of Slack or authenticated Grok routine webhook for HA wakes. Existing installations default to Dot.

## 0.0.81

- Queue fresh invocations across account workers in the HA registry and wake the designated responder in acceptance order.

## 0.0.80

- Allow HA to issue the private executor token for a fresh reference-based invocation.

## 0.0.79

- Include the invocation reference in Slack message text for clients that receive only plain text.

## 0.0.78

- Automatically route invocations in eligible private and group chats to the configured account responder.

## 0.0.77

- Attach an opaque source reference to unambiguous Slack invocation signals and accept it in invocation_start. Report HA listener arrival separately from processing.

## 0.0.76

- Align Refresh list and All accounts in a wrapping toolbar with equal button heights and a 12 px gap.

## 0.0.75

- Filter lists while typing and clear the filter using the search field’s native ×.

## 0.0.74

- Search chat permission lists and confirm revocation in a popup from the approved row.

## 0.0.73

- Show earlier chat-specific account policies and named reads in Approved, with scoped revocation.

## 0.0.72

- Preserve dashboard navigation across ingress reloads and add a Refresh list control.

## 0.0.71

- Show preparation with typing and the configured 🤔 reaction. Send the final invocation answer once.

## 0.0.70

- Remove the duplicate approved-chat reaction shortcut. Use the general Write tool with `react`.

## 0.0.69

- Expose a flat reaction schema backed by the existing approved-chat Write handler.

## 0.0.68

- Upgrade an existing approved text-only chat to Write from its dashboard card.

## 0.0.67

- One shared Write approval per chat covers supported write operations. Existing text-only approvals retain their scope.

## 0.0.66

- Honor the selected permissions tab when opening its link.


## 0.0.65

- Separate pending and approved shared chat permissions into counted tabs and improve page spacing.

## 0.0.64

- Replace named client tokens with owner-managed shared chat permissions. Approve reading and text sending separately and reuse each decision until revoked. Existing secure tunnel authentication remains in place.

## 0.0.63

- Expose read-only connection identity so clients can verify the credential received by HA.

## 0.0.62

- Issue client-neutral API tokens, list active credentials first, and allow permanent deletion of revoked token records after confirmation.

## 0.0.61

- Retain one intermediate HA fetch measurement with its byte count and time for later transfer verification.

## 0.0.60

- Identify new tokens by name and a masked four-character ending after leaving the creation page.

## 0.0.59

- Show newly created tokens in a responsive confirmation card with masking, copy and reveal controls.

## 0.0.58

- Enlarge the Settings gear and separate it from the label on desktop and mobile.

## 0.0.57

- In English and Hebrew, the progress notice confirms a completed Drive upload when WhatsApp delivery is interrupted and awaiting review.

## 0.0.56

- Manage API tokens for all MCP clients under Settings on the accounts dashboard.

## 0.0.55

- Create multiple named Dot API tokens, reveal each once, and revoke them individually in the dashboard.

## 0.0.54

- Request, approve and revoke bounded named-chat reads in the dashboard, including optional standing limits.

## 0.0.53

- Support a separately authenticated Codex-only text connection for selected destinations.

## 0.0.52

- Mark verified invocation sources with 👀 while HA dispatches the Slack wake. Show 🤔 when the executor starts and ❌ on a definitive Slack rejection.

## 0.0.51

- Report worker acceptance of individual invocation reactions in start and finish results.

## 0.0.50

- Package the worker that verifies source-bound signatures for opt-in invocation reactions.

## 0.0.49

- Add optional server-managed invocation reactions through the account’s scoped reaction tool.

## 0.0.48

- Report source verification and action reservation timestamps on fresh invocation starts.

## 0.0.47

- Give the Dot dashboard more vertical space between the heading, connection details, tabs and search results.

## 0.0.46

- Show saved outgoing account permissions on the account card, including role labels and an explicit empty state.

## 0.0.45

- Keep connection details above the Dot dashboard tabs. Browse WhatsApp and other automation backups separately and save connector-only definitions.
- Add confirmed, account-local group participant invocation grants on explicitly configured routes.

## 0.0.44

- Allow explicitly configured native account routes to report invocation names and pending dashboard changes through a read-only discovery tool.

## 0.0.43

- Persist Google’s deletion acknowledgment before checking file absence. A failed verification can resume after restart without sending or deleting again.

## 0.0.42

- Archive an accepted outgoing reaction in its approved chat and message scope even when the linked device receives no event echo.
- Configure directional account role preferences in the dashboard. Restricted agent connections can inspect the requesting account’s roles and use permitted delegated reads. These connections require separate provisioning and runtime isolation.

## 0.0.41

- Recheck staged Drive jobs held for review every five minutes. Cleanup can resume if the account ledger later confirms delivery with a valid receipt. A job without a receipt stays under review.

## 0.0.40

- Present named finish arguments to cloud schema importers and enforce final text or cancellation server-side.
- Advertise the packaged logo and display name to MCP clients negotiating protocol 2025-11-25.

## 0.0.39

- Use directional back buttons throughout account, Dot and confirmation screens.

## 0.0.38

- Open Dot from the accounts screen to inspect connection configuration, recent automation actions and backups. Search lists and select a persistent English or Hebrew interface.
- Package native invocation source events and opt-in combined start/finish operations. Each route requires explicit account configuration.

## 0.0.37

- Add the read-only shared `list_accounts` tool. Agents can match restored automation bindings to current dashboard account names and tool prefixes.

## 0.0.36

- Drive begin retries and commits consult the existing media job before returning an upload session or fetching the file. Interrupted jobs enter reconciliation.

## 0.0.35

- Operators can scope history retrieval to specific chats, batch sizes and wait times, and restrict identity lookups and profile thumbnails to approved targets.
- Location and contact-card sends can be bound to an exact recipient and payload.
- Person A can receive a time-limited deletion grant for one approved outgoing message. Each new operation requires explicit configuration.

## 0.0.34

- Add optional account-local scopes for an exact poll result, a specific forward and bounded archive queries.
- Restrict shared directory and contact search results to approved archive chats when those routes are enabled.
- Add an internal transaction for reserving a verified invocation acknowledgment and its executor lease.

## 0.0.33

- Add an optional byte-preserving text response for authorized audio attachments up to 64 KiB.

## 0.0.32

- Return Ogg Opus documents as MCP audio for transcription through the shared plugin.

## 0.0.31

- Retry account registry scans after SQLite lock contention while keeping active workers and transfers running.

## 0.0.30

- Return observed media and Drive states with acknowledged upload progress so agents can detect interrupted deliveries.

## 0.0.29

- Support a temporary reaction write scoped to one approved recipient, message and emoji.
- Verify the paired device identity before enabling a temporary self-chat attachment read.

## 0.0.28

- Provide live shared tool names through the admin ingress for plugin discovery diagnostics.

## 0.0.27

- Enforce the temporary progress-test job and expiry before forwarding a progress report or sync.

## 0.0.26

- Bound reaction collection to the exact test message and time window when a fixture is configured.
- Permit paired image and audio receipts in one same-chat attachment test window.

## 0.0.25

- Include the reviewed worker for job-bound transfer notice edits and preserve existing account policies during upgrade.

## 0.0.24

- Resolve exact account-local chat names and issue separate bounded read permissions for their opaque aliases.

## 0.0.23

- Allow a temporary reaction or attachment read for one designated message in one authorized chat.

## 0.0.22

- Add an opt-in upload offset reporting tool for existing account-bound Drive jobs.

## 0.0.21

- Support opt-in account-local incoming attachments through the native get_media tool.

## 0.0.20

- Include Pi fetch progress in Drive job status when measured.

## 0.0.19

- Show optional automation descriptions in the backup list and dashboard.

## 0.0.18

- Publish dependency and route requirements and return indexed field errors for automation saves.

## 0.0.17

- Show automation backup revisions, change dates and checkpoint health. Add two-step removal and actionable save validation errors.

## 0.0.16

- Add the optional shared automation library, revisioned checkpoints, executor leases, durable action reservations and disabled-restore validation.

## 0.0.15

- Remove the separate chat approval form from the account page.

## 0.0.14

- Manage invocation names and configured chat IDs in the account dashboard. Each removal requires confirmation.

## 0.0.13

- Align account rows and forms across phone and desktop layouts, with separate dashboard, tunnel and slot summaries and coordinated light and dark themes.

## 0.0.12

- Package offline account staging for an authorized HA-local handoff. The importer checks the paired session, invocation aliases and settled Drive ledgers before registration.

## 0.0.11

- Use a plain display-label box with autofill disabled when adding an account to reduce saved-login suggestions.

## 0.0.10

- Allow removal of a previously linked account after phone logout using both full local-data deletion confirmations. Reserved accounts remain protected.

## 0.0.9

- Add owner-issued approval references for invoked chats on explicitly configured native account routes. Dot can record the approved chat for bounded reads and text replies. The worker applies the approval at startup.

## 0.0.8

- Package the offline migration commands for reserved accounts and their Drive receipts. Support account-specific media coordinators, recipient grants, identity checks and write preflight. Existing accounts require an explicit import.

## 0.0.7

- Give the dashboard a viewport-sized paint layer on iOS to address blank first opens. The owner confirmed the fix on a physical iPhone.

## 0.0.6

- Follow the device light or dark appearance on the accounts, pairing and deletion screens. Pairing QR codes keep a white background.

## 0.0.5

- Display the WhatsApp MCP icon in the HA app store, app details and account dashboard.

## 0.0.4

- Delete a dashboard-managed account during QR setup or after linking, with two confirmations and cleanup isolated to its account slot.

## 0.0.3

- Serve the dashboard and account pages when an ingress URL includes a query string. Support HEAD requests for the same routes.

## 0.0.2

- Follow pairing in Open Web UI from worker startup through QR scan and login confirmation.
- Keep account credentials, policies, media scratch files and database storage separate across ten account slots.
- Optionally route scoped tools through one shared tunnel during migration. Private cloud routes and tunnel startup default to disabled.

## 0.0.1

- Initial account dashboard preview with reserved migration slots and QR pairing.

### Grok runtime access

An operator can promote the separate Grok trial bearer by moving its verifier from `/data/grok-self-trial.sha256` to `/data/grok-runtime.sha256` and restarting the app. The runtime uses Dot’s live catalog, account bindings and permission checks. The discovery credential stays read-only. Moving the verifier back and restarting restores trial scope. Credential changes do not enable routines. Grok receives the verified source text on a newly accepted start.

## 0.0.99

Finish reports actionable tool errors for invalid response format or a mismatched lane checkpoint.

Version 0.0.100: if HA observes that the invoking message was deleted before final dispatch, finish returns `state=cancelled`, `reason=source_deleted` and `expires=0`. The action is settled without sending a reply or reaction. Treat this as terminal. Local-only deletions invisible to HA and deletions after dispatch cannot retract a reply.

### Cross-account chat operations (0.0.101)

Discover the account pair's live tools, e.g. `person_a_on_person_b__resolve_chat_by_name`.
Use the requesting owner invocation's chat_jid, message_id, executor_token and epoch as the outer fields.
Pass the target operation's ordinary inputs inside target_arguments. For a named contact, resolve its
exact display name with chat_type=contact, then pass its returned alias to the pair's list_messages
with a bounded limit. An absent chat list in account_permissions is normal. Ambiguous names require
clarification. Read and Write roles permit chat reads; only Write permits target-supported chat writes.
Target chat grants and worker restrictions still apply. For discovery of already permitted chats,
use the pair's list_chats query where available. Never substitute a direct target-account tool.
Account setup, grants, automation state and executor lifecycle are outside chat delegation.

In 0.0.102, delegated chat operations use the ordinary account-qualified MCP dispatcher after checking the directional grant. Target validation, account selection and worker execution follow the same path as direct calls.

In 0.0.103, pass `match_mode="smart"` to resolve_chat_by_name (also available through the same cross-account resolver).
Exact matches take precedence. A distinctive approximate match returns its actual display name and alias.
For needs_confirmation, offer the numbered display names and chat types in the invoking chat, remember the candidates
for that requester and chat, and use the selected alias after the user answers. If identical labels cannot be
distinguished, ask for identifying context. Continue checking the selected alias's permissions.
Confirm an approximate destination before sending, editing or deleting. Default mode remains exact.

In 0.0.113 a fresh event-reference start outside configured routes verifies the owner source and creates a pending Write request for the exact chat. Report its actual state. Receipt reactions require an active route. After approval the app loads the route at startup; use a fresh invocation. AUTO labels alone do not mean synthetic traffic.
