# Back up and restore automations on the shared MCP

See the [new Dot checklist](fresh-dot.md) before creating or restoring a task. On a verified empty library use revision zero to create a definition. A missing private memory or alias record is normal on a new server. Never treat an access error as empty state.

Open **Dot** in the HA dashboard. The shared tunnel, plugin and library status appear above the tabs on every Dot screen. Select **Automation backups** to browse saved definitions. **WhatsApp MCP** lists definitions with a WhatsApp account binding or a declared `whatsapp` or `whatsapp.*` capability (required or optional). **Other Automations** lists the remaining definitions. The number on each tab counts all backups in that category. Search matches the name, description and stable automation key in the selected category. Switching categories keeps the search term. Both tabs use the same backup records and deletion confirmation.

### Back up an automation that uses other connectors

For optional phone notices, bind the routine to its approved Home Assistant connection. Verify that exact connection first, then look up the named action there. Two installations can expose identically named tools. If the connection or action is unavailable or ambiguous, skip the optional notice. Never try another installation or recipient. Record failures separately from WhatsApp delivery and preserve uncertain receipts without replay.

For a Gmail, calendar or other connector-only automation, pass empty arrays for both `definition.accounts` and `definition.routes`. Record each external dependency under `dependencies`, for example `{"capability":"gmail.search","required":true}`. Store the schedule, original instructions and logical connector references. Keep credentials in the connector's secure storage. The private library's revision, checkpoint, digest and disabled-restore APIs apply to these records too. A new agent must connect and authorize its own external dependencies before activation.


HA app 0.0.16 adds an opt-in private library. Set `automation_library_enabled: true` in HA, restart the app and refresh the shared plugin catalog. Clients authorized for this shared connection can read and edit records for configured account generations. Use one stable key per automation (for example `family.schedule`). Re-pairing another identity in a reused slot does not transfer a record.

## Deploy and verify each automation change

Discover the executing agent’s live API before deployment. Apply only the intended native change, reopen the saved automation, then save its portable definition under the same MCP key using the current revision. Read it back and compare instructions, account bindings, routes, dependencies, schedule and enabled state with the reopened native record. Verify the snapshot digest using the procedure below. Record the revision and any unsupported capability. Preserve the independent checkpoint and existing subscriptions. For explicit WhatsApp invocations follow the [designated responder procedure](dot-operating-guide.md#combined-invocation-handling).

## Missing or inaccessible automations

From 0.0.264, when the library cannot show a matching record for an authenticated `automation_get` or `automation_revision` lookup, the listener returns HTTP 200 with `result.isError` set to `false`. Both `result.structuredContent` and the JSON in the text block carry the same result.

```json
{"state":"not_found","found":false,"reason":"No matching automation in the current library view."}
```

From 0.0.266, `checkpoint_get` returns the same negative result for a missing or invisible automation. It omits `checkpoint_revision`, `checkpoint` and `actions`. Stop without retrying or advancing progress. Resolve the exact logical `key` in `automation_assignments({})` and verify ownership and readiness. Use its returned `execution_key` for the checkpoint, lease and action journal. For a single-bot routine this can be the prefixed record name. Never construct a prefix or fall back to a backup by guessing. A visible first-run record can explicitly return `checkpoint_revision: 0`, an empty checkpoint and an empty action list. An unavailable record cannot.

A checkpoint read uses the exact visible automation key and requires no execution lease. A visible automation with no runtime state can legitimately return `checkpoint_revision: 0`, `checkpoint: {}` and `actions: []`. Require a valid revision, checkpoint object and actions array before using the result. Writes still require the current lease.

The negative lookup result omits the revision and definition. An absent key and a record outside the current account bindings look identical. Check this state before processing a conditional read or comparing digests. A successful HTTP exchange alone cannot confirm a backup.

Stop any dependent operation. If authorized, check the exact key with `automation_list` in the same library view. Never infer a global absence, a need to reconnect, or permission to overwrite or create. Use revision zero only for a separately authorized new definition. Invalid credentials still fail authentication. Writes, chat aliases and media permissions keep their existing behavior.

## APIs

| Tool | Use |
| --- | --- |
| `automation_save` | Create with revision 0, or update with the last definition revision. Return the assigned revision. Identical retries are safe. |
| `automation_list`, `automation_get` | Enumerate accessible keys and read their full definitions. |
| `automation_revision` | Check the revision and digests of a visible record. Handle [missing results](#missing-or-inaccessible-automations) before comparing. |
| `checkpoint_get`, `checkpoint_save` | Read progress or save it with its own revision and executor lease. Record unknown cursors explicitly. |
| `automation_backup` | Read one consistent SQLite snapshot containing the definition, checkpoint, actions, revisions and SHA-256 digests. |
| `automation_restore` | Supply the key, both snapshot digests and independently discovered capabilities. Returns a disabled-restore validation report including missing dependencies, connector setup and unresolved actions. The agent creates and verifies its own disabled scheduler entries. |
| `automation_lease` | Claim with epoch 0 and a private, randomly generated executor token (32–128 URL-safe characters). Renew or release with the returned epoch. The general automation lease is distinct from an owner invocation. For an accepted chat use its returned `lease_expires` (UTC seconds), epoch and lane checkpoint. Renewal cannot extend source freshness. Store the token privately outside the backup. A fresh claimant after expiry receives a higher epoch. |
| `automation_action` | Under the current lease, reserve a deterministic action key before dispatch. Only a new reservation returns `may_execute:true`. Repeated keys remain suppressed after restart. Record completion evidence or uncertainty. A pending reservation blocks another reservation for that automation until reconciled. |

A fresh scheduled claim always supplies `epoch: 0`. Never substitute the assignment revision, definition revision, checkpoint revision or a prior run’s epoch. A fresh token with a nonzero epoch yields `Lease unavailable` even on an idle key. The same error with epoch zero can indicate an active holder. Preserve the checkpoint and stop that attempt. Never force release, guess another epoch or replay a skipped run.

On the maintenance branch, invalid journal argument types and out-of-range epoch or revision numbers return an invalid-arguments response before HA opens the journal transaction. Correct the indicated field and use the existing lease for subsequent authorized work.

### Definition and checkpoint

Each definition and each checkpoint independently accepts up to 256 KiB of UTF-8 encoded JSON and includes `schema_version:1`, `name`, full `instructions`, `accounts` (actual slot references such as `person-a`), `intended_enabled`, structured arrays `triggers`, `routes`, `dependencies`, and an `extensions` object. Each route's `account_ref` must be a declared account. Dependencies contain a string `capability` and boolean `required`. Preserve full schedule rules, local timezone, DST semantics, event filters, verified Slack origin bindings, exact task scopes and disabled branches. Use namespaced extensions for agent-specific metadata. Preserve an unavailable subscription filter as unknown.

Save a separate checkpoint object with verified per-source cursors, processed IDs, pending jobs, disposition, receipts and cleanup evidence. To verify readback independently, SHA-256 the UTF-8 bytes of Python `json.dumps(obj, sort_keys=True, ensure_ascii=False)` (default separators). For the definition use the returned definition object. For the checkpoint digest use the object containing exactly `checkpoint_revision`, `checkpoint` and `actions` from the same snapshot.

### Schedule watcher checkpoints

For a watcher authorized to handle future plans, classify each new or edited item **before** deciding whether today's agenda changed. A quiet day can still have work due. Apply the existing calendar, timezone, recurrence and notification policy independently of the daily agenda. A one-week exception must leave the rest of a series intact. For a new recurring appointment, verify the series, its local time and its first applicable occurrence.

Keep observation and completion separate. Normalize time before filtering. A named-chat Unix timestamp in seconds needs conversion to milliseconds before JavaScript date comparisons. Parse RFC 3339 strings separately. An unrecognized time must remain unresolved. A latest-seen ID says how far the scan reached. For each actionable source and version, persist a pending disposition before moving the scan past it. Retain unresolved items across quiet scans, restarts and executor changes. If the checkpoint cannot be saved, keep the previous safe boundary. Reconcile a known gap by exact source and version under current grants.

Check the action journal and provider evidence before writing. Verify the intended calendar result by reading it back. If a required invited copy has not appeared yet, retain the organizer event identity and check again without creating another event. If a group update is required, track its receipt separately. A verified calendar change with an uncertain post still needs reconciliation. Never recreate the event, repeat an uncertain send or report success on the strength of a scan alone. Preserve blocked work and the reason under the existing lease and approval rules.

Rehearse with synthetic inputs before activation. Cover a future one-off change, a recurring event with no change today, an already-seen unresolved item, an edit, a restart between calendar write and post, and a duplicate scan after both receipts. Check that each authorized effect happens once and no unresolved item disappears.

### Restore rehearsal and handoff

1. The original agent exports all saved definitions and reads each back. Keep existing schedules running. If the executor already has a lease, coordinate with it for checkpoint export.
2. A second, independently authorized agent calls shared `list_accounts({})` and matches the saved account references to the returned routes. If a binding is missing or its identity is uncertain, keep the automation disabled. The agent discovers the library, reads every backup, calls restore validation, and reconstructs definitions **disabled**. Use a native disabled-create operation only when its semantics are verified. If the scheduler can only create enabled entries, stage offline and report the limitation. Reopen disabled definitions and compare their semantics and hashes with the source. Never call WhatsApp to prove a disabled restore.
3. Use logical references for connector credentials. Stop the old executor at an agreed boundary and verify it has no in-flight sends. Reconcile pending outcomes before taking over, update the final checkpoints, release the old leases, and verify the replacement owns the new epochs before enabling schedules. Old and new agents must both use the lease/action protocol on every side effect. Ordinary WhatsApp tools remain separately authorized; they do not independently require a library lease. A crash after reservation requires reconciliation, even if no receipt was recorded. Never use a different key to retry an uncertain send.
4. To preserve future changes, save and read back each new or edited automation; checkpoint normal runs. HA cannot infer an agent's private scheduler definitions from WhatsApp calls.

### Slack and credential recovery

**Changing Dot, same Raspberry Pi:** the HA app already holds the Slack publisher token or webhook, tunnel runtime key, worker credentials and configured Drive credentials. They continue working on HA. Save the non-secret workspace/channel and verified publisher identity bindings, subscription intent, account routes and last verified event checkpoint. Reauthorize the new agent's Slack, ChatGPT and other external connectors with their own providers. Recreate the native Slack subscription and run a transport-only test. [Slack trigger runbook](dot-slack-trigger-setup.md)

**Recovering the Pi:** create an encrypted HA app backup including **WhatsApp MCP** after exporting the automations and after any credential rotation. Preserve the HA backup emergency kit separately in owner-controlled storage. This archive contains private app data, including the registry, linked sessions and HA-held connection settings. Restore it through HA under owner control with the former instance stopped. Confirm paired identities and provider credentials are still valid. Never place credential values, signed URLs, Slack webhook URLs, executor tokens or approval receipts in portable instructions, chat, or automation snapshots. Credentials owned by external providers or held exclusively by the original agent require fresh authorization.

### Migration acceptance record

Keep a private manifest of stable keys, definition and checkpoint revisions, both digests, export time and verified/unknown checkpoint quality. For each task record its required Gmail, calendar, HA, project, file and other dependencies by logical reference. Capture the schedule timezone and daylight-saving behavior. Document unavailable subscriptions and unsupported branches explicitly.

Rehearse on the receiving agent while the original runs. Verify the private channel and trusted publisher with a transport-only marker. Check rejection of wrong sources and account routes, duplicate-event suppression and uncertain-send handling with synthetic inputs. Preserve account-specific edit restrictions. Reconcile the original Drive job and receipt before permitting any retry. A fresh receiver must validate its own grants. On HA 0.0.81, native compound invocations have a durable FIFO with a ten-minute freshness limit. Legacy marker and activity signals have different delivery guarantees. Record the handoff boundary and any gap. Rollback uses the same fencing and reconciliation procedure in reverse.

Take another encrypted HA app backup after the source agent has verified the entire export. A snapshot taken before export protects connection settings but cannot recover subsequently added definitions. Keep the emergency kit separately. Record a disabled rehearsal, external reconnections, ownership transfer and normal-run evidence as separate milestones.

### Dashboard and first save

Open the HA app Web UI for the saved count, definition and checkpoint revisions, last recorded change (UTC), and outstanding actions. Older records show an unknown date until their next change. A checkpoint indicates saved progress; it does not certify an HA snapshot or a rehearsal. Review deletion opens the danger zone. Both confirmation steps are required. Deletion removes the MCP record and its action history. Stop the native schedule first. Active leases and unresolved actions block deletion. On the maintenance branch, saving a checkpoint or recording an action in a per-chat invocation also updates the parent backup’s change stamp. Reopen the review if the backup changes before final confirmation. On this branch, a fresh queued invocation or an unfinished outbound reply also blocks deletion. Let it finish or clear it in Queues. A successful backup deletion removes its terminal queue entries together with their journal records.

Call the shared, unprefixed automation_save. Example arguments:

```json
{"key":"example.daily","revision":0,"definition":{"schema_version":1,"name":"Example daily","instructions":"Use only the approved destination.","accounts":["person-a"],"intended_enabled":true,"triggers":[{"kind":"schedule","ical":"RRULE:FREQ=DAILY;BYHOUR=7;BYMINUTE=0;BYSECOND=0","timezone":"Asia/Jerusalem","catch_up":"skip"}],"dependencies":[{"capability":"whatsapp.send_message","required":true}],"routes":[{"account_ref":"person-a","chat_alias":"EXAMPLE_CHAT","operations":["send_message"]}],"extensions":{}}}
```

Account entries are slot strings. Each route uses a declared slot in account_ref. Put additional agent-specific fields inside extensions. On a rejected save, read the error and check the existing revision before retrying.

Every dependency must include a nonblank capability and a JSON boolean required. Set it from the saved behavior: true when the automation requires the capability, false when an explicitly optional branch may be skipped. setup and on_missing may accompany those fields. Trigger and extension objects accept installation-specific metadata; each route must name a declared account in account_ref. Field diagnostics use zero-based array indices.

Use the optional definition.description field for a one- or two-sentence summary (1–320 characters) of what triggers the automation and what it does. Fetch the current definition, change only description, save with its current revision, and verify the returned backup. The dashboard and automation_list show the saved description. Existing backups can omit it.

### Independent scheduled calendar reminders

In 0.0.142 the HA administrator can set the private add-on option `scheduled_calendar_actions` to a JSON object keyed by scheduled automation. Each entry has `definition_sha256` from its reviewed backup, `reminders` with the exact stable action keys of independently authorized calendar operations, and `independent_uncertain_edits` listing the exact historical edits verified to be unrelated. Bind only a reminder whose destination, event, intended change, independence and original action key have been verified. Keep real IDs in HA. With no matching policy the original journal barrier applies.

Use the normal authenticated automation lease and automation_action API. Only a new reservation with may_execute=true permits the already authorized calendar operation. A changed definition, an unlisted action, an additional unresolved operation or a stale lease prevents the exception. Reconcile an uncertain reminder by its original calendar event ID before proceeding. Record a confirmed calendar receipt, complete that reminder, and release the owned lease. The prior edit retains its evidence and state.

### Daily WhatsApp schedule updates across occurrences

As of 0.0.143, an uncertain scheduled WhatsApp edit blocks a new schedule post under the same automation key. The calendar reminder policy above covers its reviewed calendar operations only. A date embedded in an action key, an executor-supplied checkpoint, and an expired WhatsApp edit window do not establish independent journal ownership. Preserve the pending change and the original uncertain record.

The occurrence-aware reservation and dispatch contract is:

1. Under the existing authenticated automation binding and current lease, verify the account generation, authorized destination, and outgoing morning post against worker-side evidence. Bind the schedule date in the configured schedule timezone to that post's receipt and its trusted schedule origin. Preserve that occurrence identity for later edits and replacement posts.
2. Bind the original stable action key to an occurrence and a specific schedule change. Editing and posting a replacement for the same change must share a deduplication decision. Issue at most one executable reservation under concurrent calls. Check the binding again at dispatch. Later edits in the same occurrence must wait for an uncertain predecessor to be reconciled.
3. For legacy uncertainties, require an independently verified or administrator-reviewed occurrence binding before isolating them. Leave original action keys, state and evidence intact. Keep unknown legacy records blocking by default.
4. Confirm the actual edit or replacement receipt before completing the reservation. Preserve uncertainty after an interrupted dispatch. Never send a replacement solely because an earlier edit timed out.

Release tests must exercise the public reservation and dispatch paths with synthetic fixtures: two independently verified dates; same-date competing edit and replacement; duplicate calls, restart and lost receipt; wrong chat, account, date or receipt; a stale lease; changed bindings; expired edit window; and a legacy action with no provable occurrence. Require one confirmed dispatch for the new occurrence and preservation of the old uncertain action.

#### Configuring the scoped dispatch (0.0.144)

An HA administrator reviews each concrete schedule change. Set the private add-on option `scheduled_post_changes` to a JSON object keyed first by the original automation key, then by the original action key. Each entry binds the following fields:

| Fields | Source |
| --- | --- |
| `account`, `generation`, `chat`, `alias` | Verified native account generation, exact destination JID and its existing authorized chat alias. |
| `post`, `source_sha256`, `day`, `timezone` | Administrator-verified morning schedule receipt and SHA-256 of its current exact UTF-8 text, local occurrence date (YYYY-MM-DD) and IANA timezone. The worker independently checks the outgoing message, destination, timestamp and contents. |
| `definition_sha256` | Digest of the approved automation backup. |
| `change_id`, `text_sha256`, `method` | Stable identity of the schedule change, hash of the exact updated UTF-8 schedule, and either `edit_message` or `send_message`. A replacement quotes the morning receipt. For an already expired edit window, choose replacement before dispatch. An edit and its proposed replacement use the same change identity. |
| `legacy_posts` | Map each specifically reviewed, independent historical action key to an object with `day` and `post` for its earlier occurrence. Since 0.0.145, an administrator who has reviewed the specific older edit and authorized an independent later replacement may use {"day":"YYYY-MM-DD","owner_reviewed_edit":true} when its receipt is lost. This applies only to a later-day send_message through this binding. The original action remains uncertain and cannot be retried. Use an empty object when none are verified. |

After applying the option, confirm that the hosted shared catalog exposes `scheduled_post_update`. Claim the existing automation lease. Call that tool with `key`, `action_key`, `executor_token`, `epoch` and `text`. HA reserves and dispatches internally. A completed operation returns the original receipt on repeat. On the maintenance branch HA checks the stored generation, chat, source post, day, change ID and proposed text digest before returning it. A mismatched or missing occurrence binding requires administrator review. A lost result, worker rejection or expired lease after dispatch can leave an uncertain record. Check provider evidence before any further action. Never call a separate WhatsApp send for the same change. Save the checkpoint and release the owned lease. Binding this tool does not change WhatsApp permissions, grant calendar access or publish an update.

### Automation assignments

In Settings open **Automation assignments** to see the current owner of each managed WhatsApp job. Matching Dot and Grok backups use one execution key. The default follows **WhatsApp responder**; an administrator can pin a shared scheduled job to either available bot. Single-bot jobs start pinned to that bot. The designated direct-reply responder can also be pinned. Its shared display title is מענה לפניות ישירות בוואטסאפ; the table heading identifies its owner. New name and emoji invocations route to that owner. Select Follow default to restore switching. Revoking the Grok webhook removes a direct-reply pin to Grok. The list describes saved routine availability; native schedules and subscriptions require independent verification.

Read global `automation_assignments({})` after a reconnect or assignment notice, and before a scheduled job reads chats, accesses a calendar, or performs any other work. Use the returned canonical execution key and claim the existing lease before side effects. A standby result means exit quietly. A transport delivers the same notice more than once if delivery acknowledgement was lost; reload current assignments every time. The bot handling an already admitted job retains its token and may finish, checkpoint and release. Neither bot replays completed work. Direct account APIs retain their ordinary grants; assignment enforcement is at the managed claim and invocation reservation boundaries.

The notification to Dot is the Slack marker `DOT-HA-ASSIGNMENTS`. Grok receives an authenticated webhook with kind `automation_assignments_changed`. Configure these as read-only assignment refreshes; they never represent a WhatsApp message. A wake accepted by Slack or the webhook does not prove native routine execution. When no destination is configured the corresponding wake stays pending. Check the assignment API on every scheduled wake even if a notice was missed. Default and pin changes do not install, enable or pause external routines. Use separate Dot and Grok runtime credentials. Clients sharing Dot’s credential share its execution identity.

Owner-rule cache (0.0.173): after a successful hosted Grok owner start on either account, inspect `structuredContent.responder_rules` for the Grok responder backup. If absent, call `automation_revision({"key":"<responder-key>"})` on the normal library connection. It returns key, revision, instructions_sha256 (exact UTF-8), definition_sha256 (same digest as automation_backup), and updated_at (UTC, null for migrated definitions until changed). Compare the key, revision and instruction digest to the cached rules. On a miss, load automation_get once and verify the returned revision and instruction digest before caching. A cached rule set grants no additional permissions. Member runs continue to use their member policy.
