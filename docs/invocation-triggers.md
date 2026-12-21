# Manage invocation names and reactions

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
