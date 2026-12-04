# Text pilot configuration — gateway 0.0.6 / account apps 0.1.28

Do not enable these settings until the owner approves the exact recipient, quote,
text, account, validity window and deployment. These versions support the bounded
cloud write tools. The owner-approved A/B activation and its fixed validity window
are recorded in [the Dot handoff](dot-text-acceptance.md); expiration is not
authorization to renew it. Preserve both tunnels and existing recipient permissions.

## Account app

`cloud_write_preflight` defaults to false. True exposes only `check_text_send`, a
read-only permission/identity/quote check on the existing authenticated endpoint.
It does not enable allow_send or add recipients. The actual send handler retains
its normal authorization. Both account images include the preflight patch in 0.1.28.

## Gateway

Each account has a separate prefix, `person_a_write_` or `person_b_write_`.

| Suffix | Value |
| --- | --- |
| enabled | Strict boolean; default false. |
| approval_id | Unique owner-approved send intent; never reuse for another send. |
| chat_ref | Exact approved account-local alias or direct reference. |
| canonical_jid | Privately verified destination bound to that reference. |
| text | Exact approved text, starts with 🤖, at most 2,048 UTF-8 bytes. |
| reply_to | Verified archived message ID in that same account and chat. |
| starts_at | Inclusive UTC whole-second timestamp. |
| expires_at | Exclusive UTC whole-second timestamp; at most one hour after start. |
| upstream_url | Verified HTTPS IP endpoint ending in /mcp; no redirect or query. |
| token | Account's protected bearer token; HA password field. |
| ca_pem | Verified trust certificate, matching the endpoint IP SAN. |

No credentials or private recipients belong in Git or pasted prompts. HA stores
options on disk: protect its configuration and backups. Exact text is held in
these temporary approval options, not in the durable job ledger; remove the
approval's sensitive options after acceptance/rollback while retaining dedup
metadata. Do not erase the ledger to allow retries of an uncertain send.

All enabled account settings are validated before opening durable state. Disabled
accounts create no transport; fully disabled writes create no ledger. Invalid
configuration aborts startup with a generic error. Changes require gateway restart.
`/data/text-jobs` stores metadata with owner-only permissions and one process lock.

## Discovery and calling

After explicit activation and catalog refresh, discover the actual runtime names
under the existing account namespaces. Do not assume Dot's cached catalog updated.

- `approved_text_send`: exactly `approval_id` and `idempotency_key`; both are short
  identifiers. No caller-selected text or destination. Same key and approval
  returns the same job. A different key cannot reuse a consumed approval.
- `approved_text_status`: exactly `job_id`; only the selected account can query it.

The result contains `job_id`, `state`, and `message_id` (null before success).
Poll status; never generate a new key to work around a timeout. States are queued,
dispatching, succeeded, failed_before_dispatch, cancelled, expired or unknown_outcome.
Unknown means delivery may have happened; no automatic resend is permitted.
Success means the upstream returned a validated send receipt, not proof that a
recipient has read the message. Approval does not permit other WhatsApp operations.

Only configured accounts expose status. After grant expiry, status remains
available but send disappears and execution rejects new work. If workers fail,
send also disappears/rejects; status remains available. Health reports configured
capability (`approved_text_write` when sending is available), not delivery proof.

Shutdown stops new dispatch and lets an in-flight bounded request drain. Process
death recovers dispatching jobs as unknown outcomes. Queued jobs resume only under
the same policy fingerprint and a still-valid grant. Changing text, recipient,
quote or window cannot repurpose an earlier queued job.

## Rollback and pending acceptance

Disable write_enabled for both accounts and restart the gateway; refresh plugin
catalogs. Disable account-app cloud_write_preflight and restart those apps if
removing that optional tool. Do not change allow_send, recipient lists or tunnels.
Disabling does not retract a message already in flight. Preserve protected job
metadata for reconciliation; completely disabling an account hides its status tool.

Local policy, dispatch, configuration and real MCP/TLS tests exist. Native image
builds, deployed lifecycle checks and independent Dot live acceptance are still
pending. This guide is not authorization to activate the candidate.
