# Connect a new Dot to WhatsApp with Slack triggers

Use the [two current Dot task templates](fresh-dot.md). First prove transport with the diagnostic below. A wake test does not authorize the owner handler or an assignment acknowledgment.

The installation has two connections. **Slack wakes Dot** when the Raspberry Pi publishes a marker. **The shared WhatsApp MCP gives Dot scoped access** to the source chat. A working MCP catalog proves tool discovery; the transport test below proves that a Slack message actually wakes the new Dot. The Mac can be off for both.

## 1. Connect the shared WhatsApp plugin

In the target ChatGPT workspace, connect the private plugin backed by the HA app’s shared tunnel. Discover the account-qualified tools. Record which WhatsApp account each route represents and which operations the owner has authorized. The migrated installation uses the plugin named **WhatsApp MCP Connectivity** for both accounts. A fresh workspace needs its own authorized connection. [Workspace setup](cloud-account-migration.md) · [Account and tool guide](dot-operating-guide.md#first-connection-from-a-new-dot)

## 2. Configure the HA publisher

**Replacing Dot on an existing installation?** Reuse the working publisher and channel. Connect the new Dot as a subscriber in step 3. Both migrated account profiles use the bot transport.

For a new installation, create a dedicated private Slack channel and choose one HA publisher method:

| Method | Slack setup | Fields in the account’s HA signal configuration |
| --- | --- | --- |
| Bot | Create a Slack app, grant the bot `chat:write`, install it in the workspace and invite it to the private channel. | `bot_token` and the channel **ID** in `channel`. HA posts via `chat.postMessage`. |
| Incoming webhook | Enable incoming webhooks on the Slack app and authorize a webhook for the intended private channel. | Put its URL in `webhook` and omit `bot_token`. The webhook selects the channel. |

See Slack’s [bot posting reference](https://docs.slack.dev/reference/methods/chat.postMessage/) and [incoming webhook setup](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/).

In **HA → Settings → Apps → WhatsApp MCP → Configuration**, edit the appropriate entry inside the private `worker_cloud_policies` JSON setting. Merge this example **signal object** into that account’s existing profile under `signal`. Preserve its token, policy, recipients, and any media configuration. Substitute verified values locally.

```json
{
  "label": "PERSONAL_A",
  "invocation_names": "Example assistant,Example helper",
  "watches": {"EXAMPLE_CHAT": "<verified WhatsApp chat JID>"},
  "bot_token": "<publisher bot token>",
  "channel": "<private Slack channel ID>"
}
```

Use a unique `label` per account. Keep a private mapping from each label to its actual MCP account. Store credentials only in HA’s private configuration. Apply settings by restarting the app at a suitable time; it restarts all workers. Each enabled publisher attempts a `DOT-HA-TEST` at startup. The account dashboard can subsequently edit invocation names and manually watched IDs. Adding a watched chat configures signals; chat read and reply permissions are managed separately.

## 3. Subscribe the receiving Dot

Connect **Slack in the target Dot workspace**. Invite its receiving Slack app to the same private channel. Resolve the workspace, channel and publisher identities using the authorized Slack connection and a genuine publisher event. Keep these bindings private. The publisher app and receiving app have different roles.

Create an event-driven automation using Dot’s native Slack **message** trigger. Dot reported the following creation shape; discover the current schema in the receiving runtime and supply its other required fields. For initial testing, use only the diagnostic prompt shown.

```json
{
  "title": "WhatsApp trigger transport check",
  "timing_mode": "condition_watch",
  "schedule": "",
  "default_timezone": "Asia/Jerusalem",
  "triggers": [{
    "connector_type": "slack",
    "webhook_name": "message",
    "params": {
      "channel_ids": ["<verified channel ID>"],
      "author_user_ids": ["<verified publisher user ID>"],
      "include_thread_replies": false
    }
  }],
  "prompt": "Verify the configured Slack origin. For an exact DOT-HA-TEST, report receipt time and event ID privately. Ignore other events. Do not call WhatsApp."
}
```

Use the installation’s timezone. In the handler, verify the workspace, channel, publisher author, bot and app IDs against the trusted binding, and check event type, freshness, thread status and untruncated text. If the selected publisher transport omits an identity field, establish a verified binding for that transport before enabling operational handlers. Display names and matching marker text alone are insufficient. Another agent can implement the same subscription with Slack’s private-channel message event and appropriate channel-history permission. [Slack private-channel message events](https://docs.slack.dev/reference/events/message.groups/)

## 4. Bind verified markers to actions

| Fresh top-level Slack message | Receiver action |
| --- | --- |
| `DOT-HA-TEST` | Record transport success. No WhatsApp read or send. |
| `DOT-HA-ASSIGNMENTS` then `revision=<integer>` on the next line | Independent assignment listener only. Fetch fresh authenticated HA state and apply [repeat activation checks](context-handoff.md#repeat-activations). |
| `DOT-WA-INVOKE PERSONAL_A AUTO_0123456789ABCDEF01234567` then `event_ref=<32 lowercase hex characters>` | Active owner task only. Validate the exact binding and call the qualified start on this reference. No Slack search or marker-only fallback. |
| `DOT-WA-MEMBER` | Ignore in the personal owner task. Only a separately provisioned restricted handler can process member requests. |
| `DOT-WA-ACTIVITY EXAMPLE_CHAT` | Route each tag using the verified account-local map. Activity carries no account label. Skip an unknown or ambiguous route. Run only the existing task authorized for that chat. |

For authorized activity tasks use the discovered account-qualified operation such as `person_b__list_messages`. For owner invocations follow the [start-first procedure](fresh-dot.md) before any optional archive read. For an eligible reply, check the exact recipient, relevant group membership and task grant, use the real same-chat source ID and follow the account’s signature rules. An invocation in an unknown chat follows the [one-time approval workflow](auto-chat-aliases.md). Slack receives marker text and route tags; Dot retrieves the actual WhatsApp content through MCP.

An eligible WhatsApp edit produces a **new Slack post**. Deduplicate Slack deliveries by event ID and WhatsApp actions by account, chat, source message ID and meaningful message version. Assign invocation replies to one handler. An overlapping activity or scheduled handler should recognize work already handled. Reconcile an uncertain send before attempting another.

## 5. Prove delivery and switch executors

1. Keep the old Dot handling production while the new Dot runs only the diagnostic receiver. Observe a genuine startup test, or arrange a publisher test with the operator. Verify the same top-level post in the private channel and the receiving automation’s execution history. A manually typed marker cannot validate the publisher identity.
2. Recreate operational subscriptions in the new Dot with side effects disabled. Dot reported that saved definitions omit the complete native Slack subscription and its filters. Verify the recreated bindings independently. Restore only known checkpoints and independently authorized connections.
3. At cutover, stop the old operational handlers, reconcile in-flight actions, and carry over the last verified cursors. Then enable the replacement handlers. Disable the temporary diagnostic receiver when finished.
4. During the next normally authorized event for each account, record the qualified tool, UTC time and result. A receipt verifies an accepted send. Report gaps or unsupported branches explicitly.

**Delivery limits.** The legacy marker publisher keeps pending signals in process memory. Version 0.0.81 uses a persistent per-responder FIFO for native compound routes; see [queued invocation handling](dot-operating-guide.md#simultaneous-invocations-and-queued-slack-wakes). Invocation batches retry while running at roughly five-second intervals; activity batches are coalesced and throttled. Persistent AUTO alias registration survives restart, but it is not an event replay log. A crash, downtime or a lost acknowledgement can leave a gap or a duplicate. The marker carries no durable WhatsApp event ID. Use only approved, bounded WhatsApp readback to reconcile an identified gap.

**Where to look if a test fails.** If the private channel has no genuine test post, check the HA publisher mode, channel membership, credentials and startup test result. If Slack has the post but Dot has no run, check the receiving workspace, app membership, channel and author filters. If Dot wakes but its WhatsApp call is denied, check the account route and task grant; changing Slack permissions cannot resolve a WhatsApp scope denial.

### Prompt for a new Dot

```text
Set up the receiving side of the WhatsApp MCP Slack trigger runbook. Discover the shared plugin and map the owner-approved accounts. Verify my Slack workspace, private channel and publisher identities. Recreate the native Slack message subscription using the live schema. First run a transport-only DOT-HA-TEST check. Report what was actually verified and any missing binding, without secrets or chat contents. Keep operational handlers disabled until the old executor is stopped and its pending actions are reconciled.
```

Current owner events carry the reference on a second line and may repeat the same value in a context block. A host that flattens the line break to a space must still preserve the complete marker and exact reference. Reject conflicting values, partial batches and missing fields. Legacy marker-only flows must not be used to recover a failed or ambiguous start.

On the maintenance branch, an activity delivery failure throttles that activity retry while HA continues listening for invocations. A complete Slack acknowledgement is required to confirm publication. Queue polling continues after a malformed webhook status response.
