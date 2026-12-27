# Manage invocation names and reactions

**0.0.279.** A phone can encode removal with the optional text field omitted. The worker accepts this form only on a live reaction with a complete matching chat key, explicit target ownership field, no grouping or unknown reaction fields, a sender timestamp within 30 seconds of the envelope time and a strictly older armed marker for this actor and message. Existing account, order, grant and final-dispatch checks still apply. A successful owner cancellation emits `cancelled_by_reaction` with a hashed event reference. Without a received removal event, disappearance in the phone UI alone cannot cancel a request.

Clients must check the original invocation lease at each transfer boundary. A standing chat permission alone does not convey cancellation. An already started provider fetch or outstanding batch may finish. Do not start another batch or release the output after a failed guard.

## Steer an active request

While a task runs, send a **new plain text** message in the same chat starting with the configured invocation name and `הסט` or `steer`, followed by the instruction. For example, `רובי הסט תוסיף גם את יום שני` adds a requirement. `רובי הסט כמה כבר הושלם?` asks about current progress. The original task remains active. Keep the instruction on the same message as the command, without quoting, forwarding or attaching media.

**Priority from 0.0.285.** While a request is active, eligible steers for the same requester, account and chat join that request in arrival order, even across ordinary waiting requests. For example, with a calculation running, “Assistant hello” waits while “Assistant steer subtract 19” updates the calculation. Keep checking the original request until no verified updates remain. The queued greeting keeps its position and gets a separate turn. Never infer the target from nearby text. The existing source, authorization, cancellation and final dispatch checks still apply. Member review stays within the existing same-member grant and five-message context limit.

**Steering reactions (0.0.284).** MCP shows 👀 on receipt. The first full offer of an eligible update, including one caught by the finish guard, marks that message 🤔. A heartbeat alone leaves it unchanged. ✅ means the owner responder acknowledged the update or the member responder included it in its authorized final claim. Delivery still requires the separate reply receipt. A combined answer stays on the original request. An optional short answer uses the existing shared reaction delay. Duplicate polls and acknowledgments do not repeat reactions. Never repair an uncertain marker with a separate call.

**When it takes effect.** On 0.0.283 an updated bot can pick up the next eligible instruction before final dispatch. For a short owner request check once immediately before finish. During long work also check after the step that crosses about 60 seconds since the last check. Do not add per-step or pre-action steering polls. Keep independent safety and lease checks on their own schedules. This is cooperative. A running tool call or a model generating an answer must yield first. An action already dispatched cannot be undone. After a final reply is committed or queued for delivery, the existing [ordered follow-up](#stop-or-continue) applies.

### Interruptible waits

On a supported direct owner run, classify an explicit delay as long work before choosing a short-answer path, even for simple arithmetic. Set the requested reply time once using a monotonic clock. Sleep only until the earliest of that target, the next steering check (about 60 seconds since start or last check), and any earlier renewal, cancellation, safety or deadline boundary. If already due, check before sleeping. Use the original lease and the [direct owner protocol](#direct-owner-protocol). Stop on cancellation or lost authority.

For example, if a five-minute wait starts at 10:00 and `Assistant steer add Tuesday and answer now` arrives 30 seconds later, check around 10:01. Apply the addition and end the optional wait. Acknowledge once without a separate status answer, drain any further updates, then use the required pre-finish check and one revised reply. Keep the original target for an addition alone. Preserve mandatory approvals, timing restrictions and deadlines. A check is cooperative, so tool and model latency can delay the reply.

### Direct owner protocol

Verify the account-qualified `invocation_steer` schema. Preserve the original accepted start, actor, account, chat, source, checkpoint and deadlines. Use the same four original fields on every call. Do not create a second run or obtain another lease.

1. For a small heartbeat send `chat_jid`, `message_id`, `executor_token`, `epoch` and `pending_only=true`. Success returns just `{"pending":false}` or `{"pending":true}`. This renews the existing live queued lease within the original deadline. Keep existing explicit renewal requirements. Never busy-loop.
2. On true, poll with just the four original fields. `state=idle` means continue. `state=steer_pending` provides the verified update's `event_ref` and `instruction`. Apply it once to the remaining work within current permissions. Preserve required confirmations. Never replay earlier effects.
3. Acknowledge with the original fields and `ack_event_ref` set to that exact event. Expect `state=accepted`. For a question, optionally include `answer` beginning with 🤖, up to 512 characters total. This claims **one** same-chat reply quoting that question. Require `state=answered` and its receipt. Acknowledgment alone sends no WhatsApp text. Never use another send tool.
4. Drain pending updates and finish the original task. Both synchronous and queued `invocation_finish` can return `state=steer_pending` before dispatch. If the event reference is absent, poll again. Incorporate the update before submitting a revised answer under the same lease. A pending result is neither delivery nor a queued job.
5. On [intentional cancellation](#stop-or-continue) stop silently, including in parent agents. On stale scope, uncertainty, mismatched proof or missing receipt, stop and reconcile existing evidence without another send.

### Authorized members

Use only the original member route and its current grant. Refresh `member_invocation_rules` on the same event between steps, apply verified `active_steers` in order under the existing topics and limits, and use the returned policy token. A member context or finish response of `steer_pending` requires a fresh review of the original event before delivery. Only eligible same-member instructions can join the question. The member path produces one reviewed final response and has no owner status-answer privilege.

## Stop or continue

**0.0.281 terminal response.** When verified removal wins before the final claim, the next matching `invocation_start`, `invocation_finish` or `invocation_finish_status` returns `isError=false`. Authorized member rules, context and finish use the same result on their separate route. Check this before interpreting success, extracting a receipt or handling an error. Both `structuredContent` and the JSON text carry the same data.

```json
{
  "state": "cancelled",
  "reason_code": "cancelled_by_user",
  "stop": true,
  "automatic_retry": false,
  "reason": "The user deliberately cancelled this request by removing the reaction.",
  "next_step": "Stop silently now, including parent and recovery agents. Do not retry, resend, react, send separately, start a new request or use another tool to answer."
}
```

Queued status also includes the original `job_id` and `receipt=null`. Propagate this result through every handoff. Discard the draft and partial output, clean up local work and end silently. Never use standing Write to finish a cancelled request, even from a parent agent. No notice, reaction, new invocation or alternate delivery. A fresh independent user request keeps its own scope.

This is a response on a matching call, with no extra polling or push required. If the proof has expired, the lease is stale, fields disagree or a final dispatch was already claimed, stop and reconcile existing evidence only. Do not infer deliberate cancellation or permission to send again.

Version 0.0.278 supports owners and authorized members. Use the same account, chat and sender as the original request.

**Stop.** Remove your invocation reaction from the exact target. If you invoked by name, remove your own 👀 or 🤔 from that message. A member cannot remove the linked account’s reaction. They can add their own 👀 or 🤔 on their original message and then remove it. Adding the status marker alone does not start another run. A steer saying “stop” is an instruction for the responder to interpret at its next check. It does not trigger the server cancellation mechanism.

Only explicit live removal of a previously observed marker counts. Replacements, historical reactions and someone else’s removal cannot stop the request. Ordering must be unambiguous. Marker memory is bounded to 30 minutes and clears on worker restart. The server checks the account generation, exact target and active request, and for members also the participant and current grant revisions. A cancelled preparation loses its authority to finish, including a queued reply still awaiting final dispatch. A model already running may take time to stop. Dispatches already claimed and external actions already performed cannot be recalled. Stop on a closed request. Never retry the send or start it again.

**Continue after completion or on older clients.** Send a new text starting with your configured invocation name, followed by `הסט` or `steer` and the additional instruction. For example, `רובי, הסט תכלול גם את יום שני` or `Rubi steer include Monday too`. This is an ordered follow-up. The original reply can arrive first. Neither edits nor a reaction turn a previous message into a steer command.

Direct owner `invocation_start` returns an optional `steer` object for a recognized command. Use `state=linked`, `instruction`, `previous_event_ref` and `previous_source_text` only with the original current fence. The prior owner text must be verified in permitted managed context with a matching final receipt in the same chat within 30 minutes. Member continuations use only the existing member rules and bounded member source path with matching identity, grant and policy. Never use owner history for a member. Keep the earlier text as context, apply the new instruction under current policy and never repeat a prior action or treat earlier text as fresh approval. With `no_context` or missing proof, ask which request to continue. Never choose a different chat or search for a replacement.

## Name boundaries

From 0.0.270, configured names and phrases match literally, ignoring case, anywhere in the message. The name must stand alone on both sides. Adjacent Unicode letters, numbers, combining marks and connector punctuation such as underscores keep it inside a word. Spaces, line breaks, commas and parentheses separate it.

For example, `מרובים` alone stays silent. Both `רובי, מה השעה?` and `מרובים ואז רובי,` trigger once. The worker checks new messages and edits across accounts before dispatch and before the eyes acknowledgment. MCP rechecks the archived source with the same rule. Reaction triggers remain independent.

## Owner dispatch

Starting with 0.0.257, a new queued owner source triggers an immediate eligibility check. Existing queue order, activation, lease, journal and expiry checks still apply. A Grok HTTP 2xx or validated Slack success stops the 45-second automatic retry for that exact attempt across restarts. Transport acceptance does not prove execution. The source stays in the queue until normal completion or expiry. If accepted but unclaimed, reconcile with the responder before using the dashboard resend. A late response cannot cancel an explicit resend.

After a Grok transport error, timeout, HTTP 408, 500, 502, 503 or 504, the first two retry delays are 3 and 5 seconds. Other responses including 429 retain the normal 45-second recovery interval. Every attempt checks eligibility again. A rejection, timeout or crash before durable acknowledgment can still produce another wake with the same reference. Keep the existing source deduplication and single reservation. Member delivery is unchanged.

For a slow start correlate the short SHA-256 event hash across `owner_dispatch` stages (queued, dispatch, accepted, start_handler) and Grok `owner_webhook`. Compare source time, enqueue, attempt number, POST start, send, HTTP status and duration, and start-handler entry in UTC milliseconds. A gap after HTTP acceptance and before start includes downstream scheduling and return transit. It cannot identify one component alone. For chat queues, waiting and wait_ended record observed intervals for activation, predecessor, lease, journal, unresolved action, timer and awaiting claim. Each publisher samples up to 64 blocked entries per responder. Intervals reset on process restart. No message body, raw reference, endpoint or credential is required.

## Editing dashboard lists

Version 0.0.256 keeps add and delete errors inside the existing popup for names, reactions and chat IDs. Correct a duplicate in place or cancel to return to the same filtered list. If the save cannot be confirmed, refresh the list before submitting again. The browser requests JSON for these forms and refreshes only after a confirmed save. Existing form tokens, account generation and server validation remain required.

## First chat receipt

From 0.0.286 signed progress reactions are mandatory for all configured owner reply routes. Each linked phone has its own owner. A successful reply does not verify progress reactions. For missing feedback, check the invoking account’s signed worker profile and [catalog setup](fresh-install.md#signed-feedback-on-an-existing-account). MCP handles 👀 on detection, 🤔 on start, ✅ before final dispatch and ❌ on confirmed pre-dispatch failure or explicit responder cancellation. A user stop stays silent. Never resend an uncertain reaction.

In 0.0.256, if a background receipt worker is delayed or busy, the fresh owner start can claim an unattempted 👀 under its exact account, generation, chat, source and event. It waits 550 ms after accepted or unconfirmed catch-up before 🤔. An existing claim, including uncertain delivery, prevents resending. Verify ✅ separately before final dispatch. The worker must support signed reactions and have them enabled. Handset display can differ from provider acceptance.

In 0.0.255, a fresh verified owner name or configured reaction can receive 👀 before that chat has an installed invocation route. The existing worker checks the exact owner event and target before sending the fixed receipt. This grants no additional access. Receipt processing uses the same event identity across route activation and suppresses duplicate or late feedback once delivery starts. A missing indicator does not prove that the request failed. Never replay the invocation to recover an indicator.


Available from 0.0.234 on configured native owner routes and automatically enrolled SELF routes. The account must have a live invocation worker, private connector and automation library. Refresh hosted tools after installing. A new trigger changes how existing authorized users can invoke the account. It never grants access to a chat, history or another account.

## Use it in WhatsApp

Start with an existing invocation name. Replace Botfather in these examples if needed. Send one change per message. Dot asks you to split combined requests and leaves the list unchanged.

| Who | Example | Result |
| --- | --- | --- |
| Linked owner | `Botfather add name Ruby` or `Botfather תוסיף שם רובי` | HA saves a valid name immediately and the responder replies Approved. |
| Linked owner | `Botfather add reaction 🔔` or `Botfather הוסף תגובה 🔔` | HA saves one reaction. |
| Linked owner | `Botfather remove name Ruby` or `Botfather remove reaction 🔔` | Remove one existing trigger. Hebrew examples include `Botfather מחק שם רובי` and `Botfather הסר תגובה 🔔`. |
| Authorized member | `Botfather add name Ruby` or `Botfather add reaction 🔔` | HA replies in the originating chat with the proposed value and an expiring request code. Nothing is added yet. |
| Same account owner in that chat | `Botfather approve A12BC34DEF` or `Botfather decline A12BC34DEF` | Use the actual code within 24 hours. Hebrew commands are `Botfather אשר A12BC34DEF` and `Botfather דחה A12BC34DEF`. Only approval saves the trigger. |

Members use the exact command forms above, one addition per message. Hebrew members can use `הוסף שם` or `הוסף תגובה` after the current invocation name. The fixed HA handler reads the verified current member command, checks the live grant, roster, source and write route, and quotes the request once. No personal Dot member tools or history access are needed. The owner must have an authorized invocation route in that same chat. A reaction, a forward, a quoted instruction, another participant, a different chat or a code alone cannot authorize a decision. The owner decision checks the existing account generation, grant, policy revisions, roster, proposal receipt, expiry and current list again. A stale request requires a new proposal. Never retry an uncertain delivery.

Both the dashboard and API require at least three Unicode letters for a new name. Digits, punctuation and spaces do not count. No commas in names. Previously configured short names can still be removed. Duplicate names ignore case and repeated whitespace. Emoji presentation variants count as the same reaction. Lifecycle 👀 🤔 ✅ ❌ are reserved. A duplicate or invalid request receives Declined with the reason. Dashboard reaction batches must contain distinct valid entries. Changes apply automatically. Allow the current reply to finish and the affected worker to refresh before testing a new name.

From 0.0.236 an owner can remove one name or reaction at a time. The dashboard and chat both decline removal of the final name or the last configured reaction and explain why. An account without any reactions still works. Member proposals remain addition-only.

After add, remove or proposal approval, HA returns the current saved `names` and `reactions` arrays in the same transaction. Use the localized `message` verbatim as data, including the updated lists. A declined change includes the reason. An unusually large list that exceeds the single-reply budget remains available in full in the arrays and dashboard. Do not split the reply into additional sends or fetch the worker's pre-refresh list. A second successful change within one invocation is blocked.

## Hosted responder contract

Discover `person_a__manage_invocation_trigger`, the equivalent Person B method, or `paired_phone__manage_invocation_trigger` on the actual connection. Use only the verified owner's explicit original text on a fresh new/edit invocation. After accepted start and before finish, pass exactly its `chat_jid`, `message_id`, `executor_token` and `epoch` plus:

- `operation=add|remove`, `kind=name|reaction`, `value` equal to one literal requested trigger.
- For an owner decision, `operation=approve|decline`, `kind=request`, `value` equal to the code in that owner's command. Do not replace approval with add.
- For paired SELF only, also pass the current verified directory's `account_ref` and `generation_stamp` after the route check. Never substitute a native account.

Return each confirmed `status` (approved or declined) and localized `message` with the reason in one ordinary finish. An authorization error or ambiguous result is not approval. Do not repeat a write, claim a second lease or use general send as fallback. Verify the final receipt and release. For acceptance, verify the dashboard list and a fresh invocation after refresh. Test member pending, refusal, revocation and wrong-chat rejection in fixtures before a live owner-approved trial.

## Discovery troubleshooting

On 0.0.235 HA supplies the compound schemas even if a worker advertises a matching name. The protected HA ingress `GET /cloud-tools` lists the exposed operations. A 503 with `catalog_unavailable` includes a category and code locations. Inspect these before refreshing a connector. Never use a worker's raw tool as an alternative to the verified HA operation.

## Owner identity and first-chat queue

From 0.0.293 registering aliases under all-chat Write no longer copies the entire directory into the 64 KiB native policy. Each account can keep up to 64 dynamic all-chat owner routes ready, with unexpired queued chats in arrival order ahead of recent owner history. A verified request outside that set uses the existing first-chat queue and an account-local policy refresh. The limit applies to ready routes, not permissions or the number of registered chats. Explicit grants and configured routes remain separate. Account, generation, alias and current permission checks still apply. A rejected worker configuration is isolated and retried with backoff. On failed or uncertain delivery reconcile the existing journal, never resend.

From 0.0.289 an owner start referencing a version replaced by a recorded edit to the same account, generation, chat and message returns `isError=false`, `state=superseded`, `reason_code=source_edited`, `stop=true`, `automatic_retry=false`. This applies to direct and paired starts. There is no new lease or replacement content. End the old wake silently without retry, finish, reaction, alternate send or manual start of the edit. MCP handles the newer version independently. This result cannot establish delivery. Check the newer action’s receipt separately. Missing or expired references alone return `INVOCATION_SOURCE_UNVERIFIED` on the shared tool error path and prove neither an edit nor a permission denial.

From 0.0.288, on every accepted owner start including the first, use `owner_name` and `owner_name_guidance` from the current account. Treat names as display data. Address the invoking owner and identify the assistant as theirs, never as the primary account’s assistant by default. A quote, chat partner or reaction target does not identify the owner. Keep the robot prefix and use a neutral assistant signature if the name is missing or unsafe. Do not add a separate introduction.

For an enrolled phone, `self_only` is its base registration. A verified fresh same-account owner invocation can also receive one scoped reply under current Write, including all-chat Write. Only a successful preparing result with the original fence authorizes work. Follow `owner_reply_scope` on the accepted start. Never use another account.

- A verified first request waiting for the worker policy returns `isError=false`, `state=queued`, `reason_code=route_activation`, `operations.write=approved`. A verified request caught behind an earlier request at activation joins the existing FIFO with `reason_code=earlier_invocation`. Both return `automatic_retry=false` and no lease. Stop this wake. Only MCP dispatches a fresh wake when eligible. Never start again yourself, finish, ask for another grant, or send separately.
- On an unverified first-chat source, `INVOCATION_SOURCE_UNVERIFIED` stops the request. A stale name, changed message or invalid source may prevent verification even under all-chat Write. Do not infer denied chat access or retry. A fresh request must use a current trigger.
- A pending permission request remains separate. Preserve the existing approval notices, generation and revocation checks. Never replay a closed or uncertain request.
