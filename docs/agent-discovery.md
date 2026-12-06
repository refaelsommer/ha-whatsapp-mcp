# Discover an existing WhatsApp MCP installation

Connect through the owner-authorized shared private plugin. Read its live tool catalog, call shared `list_accounts({})` when visible, then use the returned account prefix for all account operations. A restored automation uses its saved account reference and independently verified route. A display name can change or be shared. Keep the automation disabled if an account or chat binding cannot be verified.

## What agents can discover today

| Question | API and limits |
| --- | --- |
| Which operations does this plugin expose? | MCP `tools/list` returns actual operation names and input schemas. Discovery alone establishes neither permission for a specific destination nor provider health. |
| Which accounts are routed here? | Shared `list_accounts({})` is implemented in 0.0.37. Each returned row has `account_ref`, `display_name` and `tool_prefix`. Dot verified both existing account bindings through the shared cloud plugin on December 6. Discover the tool in each new agent runtime before restoring. |
| Which archive chats can I look up? | Where exposed, account-qualified `list_chats({"limit":20})` returns a bounded list of matching archive chats inside the active constrained read scope. Optional `query` filters results. The maximum is 50 per call. This is a lookup, not a complete permission export or a send-recipient list. |
| Is this named-chat read valid? | Resolve one exact display name using `resolve_chat_by_name`, then call `named_chat_read_status({"alias":"<returned alias>"})`. Resolution does not grant reads. |
| Which words trigger the owner’s assistant? Which destinations allow a particular action? | Invocation names are managed in the HA dashboard. There is currently no dedicated cloud tool listing effective invocation names or the full operation-specific chat grants. Watched chat IDs route signals; receiving a signal grants no authority. |
| How do I resume jobs and automations? | Use the [automation library](dot-automation-library.md) to discover definitions, checkpoints, leases and action outcomes. Inspect an existing Drive job through its original account’s `drive_status`. Reconnect and verify external subscriptions using the [Slack guide](dot-slack-trigger-setup.md). |

## Planned read-only discovery APIs

These proposed contracts are part of the current goal. Use them only after discovery confirms availability. Example names below omit the account prefix except for the shared directory.

| Operation | Inputs | Expected response and use |
| --- | --- | --- |
| `list_invocation_names` | `{}` | Return the running account’s effective Unicode invocation names. Report whether signal routing is enabled and whether dashboard edits await application. Keep Slack credentials private. |
| `list_chat_grants` | Required `operation`, optional `cursor` and `limit` (default 20, maximum 50) | Return only the caller-visible, currently effective routes for that operation. Each entry contains an account-local reference, permitted time window, applicable technical limits and requirements such as a same-chat quote. Include a JID only when that caller already has permission to discover it. Return an opaque alias for alias-only routes. Return a next cursor for more results. |
| `chat_grant_status` | Required `chat_ref` and `operation` | Check a known route before planning work. Return a scoped decision and enforced constraints. Treat unknown, expired and unauthorized targets uniformly when distinguishing them would disclose a private chat. Recheck at execution, including message-level and owner-invocation requirements. |
| `account_readiness` | `{}` | Report account routing and observed worker health, signal publisher configuration, enabled Drive/backup features and observation time. Report unknown when health cannot be observed. Only the receiving agent can verify its own subscription and wake. |

### Recovery workflow and acceptance

1. Discover the current catalog and authorized accounts. Validate saved account bindings before interpreting chat aliases. Scope all subsequent calls to one account at a time.
2. Compare invocation names and the verified Slack publisher, channel and event filters to the saved definition. Reuse the existing publisher when recovering on the same HA installation.
3. For each saved automation route, check its required operations individually. A read grant, an invocation alias, a signal watch and permission to send a file are four different facts. Keep task-level purpose restrictions and server-side limits. An absent grant requires owner action; importing a backup cannot mint it.
4. Run restore validation and stage the automation disabled. Reconcile outbox and checkpoint state before the executor handoff. List missing tools, grants and external connectors explicitly.
5. Implement discovery from the same effective policies used for dispatch, including dynamic approvals, account generation, expiry, deletion and tool binding. Bound and paginate responses. Do not export credentials, tokens, raw manifests, private webhook URLs or message contents. Never probe authorization by sending a message.
6. Test filtering, expired grants, slot reuse, concurrent revocation, alias-only privacy, and read/write separation with local fixtures. Verify each new API once successfully from Dot on Person A, within authorized scope. Record the actual schemas and results before marking these planned tools available.


### Invocation name discovery candidate

An explicitly bound native route can expose `person_a__list_invocation_names({})` (use the discovered account prefix). The source implementation returns `account_ref`, `names`, `signal_configured` and `changes_pending`. Names reflect startup configuration. Pending dashboard edits take effect at restart. Signal configuration alone cannot confirm publisher health or the agent's Slack subscription. New and deleting slots require a valid current account binding. Deployment and independent cloud discovery are pending.
