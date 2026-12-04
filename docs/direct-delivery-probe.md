# Direct A/B delivery probe

Status: operator CLI and bounded orchestration implemented. Six Python tests and
six paired TLS/MCP cases pass locally, using synthetic WhatsApp delivery. Native
ARM64/AMD64 validation passed run 47378579817; approved live WhatsApp acceptance
remains pending.
No live probe has been run. Existing expired pilot grants cannot be reused.

This addresses direct MCP testing without requiring a Dot relay for the transport
check. It does not replace independent Dot acceptance or the owner-authored
invocation tests. The CLI uses the existing bounded HTTPS `/mcp` adapters directly;
it does not use the tunnel/plugin or silently switch between routes. It can run
from an explicitly authorized operator environment, including the Pi when a
supported execution path is available. A Mac run is not evidence of Mac-off use.

## Exact scope and operation

Obtain fresh owner approval for one sender, one receiver, an exact quoted message,
marker and observation interval. Resolve both account self identities beforehand;
private JIDs or LIDs must be verified, not inferred from names. The sender's
recipient must equal the receiver's verified self identity, and the receiver's
read source must equal the sender's verified self identity. A/B reverse-direction
tests use a separate approval and persistent ledger binding.

The marker must be `🤖 Cloud direct probe ` followed by 32 lowercase hexadecimal
characters generated once for the approved intent. The bot prefix deliberately
avoids invocation loops. An incoming A-to-B marker is not an owner-authored B
invocation, and the probe never sends a reply or changes invocation settings.

The existing write gateway enforces the exact text/recipient/quote and preflight
permissions. Its durable ledger reserves the intent before dispatch and preserves
unknown outcomes after restart. The probe then makes at most 12 approved reads
(limit 20), one second apart, stopping at the approved send-window expiry. Reads
are bounded by the existing transport's response limits and timeout, and results
arriving after expiry cannot pass. Any truncation or duplicate marker stops the
check; it never broadens the query to find missing evidence.

A pass requires the receiver archive to contain exactly one matching marker,
with the exact send receipt ID, incoming direction and approved timestamp. This
proves only direct archive observation for those connections. It does not prove
recipient-device display, full history completeness, a Slack wake or Dot use.

## Private input

Create a protected JSON configuration with exactly these top-level fields. It
must remain outside Git/chat/logs. The configuration's enabled flags are not
proof that the owner approved it.

| Field | Required value |
| --- | --- |
| `write_grant` | Existing `WriteGrant` fields: `account_id`, `approval_id`, `chat_ref`, `canonical_jid`, `text`, `reply_to`, `starts_at`, `expires_at`, `enabled`. Account is `person-a` or `person-b`; window at most one hour. |
| `read_scope` | Existing `ReadScope` fields: opposite `account_id`, `chat_ref`, `canonical_jid`, `since`, `until`, `expires_at`, `enabled`. The approved interval must contain the send window, with no earlier expiration. |
| `sender_self_jid`, `receiver_self_jid` | Independently verified, distinct private-account identities. Group destinations are not supported by this probe. |
| `sender_connection`, `receiver_connection` | Exactly `url`, `token`, `ca_pem`, for that account's explicitly approved direct HTTPS IP endpoint ending `/mcp`. Verified IP SAN and certificate required. No redirects or unverified TLS. |
| `request_key` | Stable identifier for this approved intent; retain it across retries. |

Do not place secrets in command-line arguments. Use a protected input pipe/file:

```sh
python3 scripts/direct_delivery_probe.py \
  --ledger-directory /private/persistent/direct-probe-ledger \
  < /private/path/approved-direct-probe.json
```

The directory must persist between retries and across operator restarts. Do not
reset or replace it to clear an unknown outcome. The report contains only state,
job/receipt IDs, counts and proof flags; it omits marker text, chat identities and
credentials. Exit 0 requires direct delivery observation; all other outcomes
return 2. Exceptions are not echoed with private upstream bodies.

On `unknown_outcome` or `send_status_requires_review`, stop and inspect the same
ledger/job under the existing recovery procedure. No automatic resend occurs.
After a successful send with observation failure, rerunning the same approved
intent/key/ledger can only recheck the receipt while its grant remains active.
It must not issue another send. Expired authorization stops before adapters run.

## Separate end-to-end evidence

The output always leaves these false: `owner_invocation_verified`,
`slack_wake_verified`, `dot_cloud_execution_verified`, `reply_verified`.
They require independent evidence: an owner-authored new or edited message,
the corresponding Slack signal, Dot's actual private-plugin tool execution and
the exact reply in the correct account/chat. A direct probe cannot turn any of
those flags true. The independent handoff remains separate from this command.

## Paired TLS fixture evidence

`TestDirectDeliveryProbeCLIOverPairedTLS` starts separate authenticated Go MCP
servers over verified TLS, with distinct credentials and archives. The actual
operator CLI runs twice in separate processes against the same persistent ledger.
Both A-to-B and B-to-A pass these cases:

- Successful send and incoming archive observation: same job/receipt on retry,
  exactly one synthetic provider send.
- Provider archives the message but loses confirmation: unknown outcome persists
  across process restart; no observation claim and no resend.
- Receiver credential is rejected after a successful send: observation fails.
  Correcting the fixture connection and retrying observes the existing receipt
  without another send or any change to server permissions.

All four independent invocation/Slack/Dot/reply flags stay false. The fixture
exercises the real TLS, MCP, preflight, identity, archive-query and CLI layers;
only the WhatsApp delivery implementation is synthetic. This is not live Pi,
network-fault, recipient-device or Dot cloud acceptance.
