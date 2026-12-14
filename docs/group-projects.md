# Project answers for approved group members

**Optional 0.0.250 candidate.** Deployment, hosted discovery and group delivery still need verification. Leave `member_projects` unset to keep the existing member tools. This feature belongs to the restricted Dot member responder. The [personal SELF workflow](dot-operating-guide.md#project-questions-through-codex) and Grok cannot use it.

## Choose what the group may see

A dashboard-approved member can request published changes and tests (`status`), public schema names, types and descriptions without values (`fields`), or one approved dashboard URL (`link`). Use `overview` only when the member requests all three together. It requires **all three** permissions and ends with the exact approved URL alone on the last line. Never put `overview` in the configuration. Use a dedicated, group-safe Codex thread containing only facts everyone in the group may see. Keep it current separately. The relay cannot verify live deployment or discover other projects.

## Configure the private relay

Use a private Unix host and two separate identities. The WSGI broker owns the relay configuration and journal. A different, **non-root** account owns the isolated workspace, with a dedicated Codex home and group-only thread. Give the broker the OS capability to switch the child to that UID and primary GID and clear supplementary groups. Avoid granting an Internet-facing process these privileges. Keep personal history, project records, unrelated files, MCP tools and credentials out of this environment. The CLI resumes the thread and may retain the fixed prompt and answer. Restrict its storage accordingly. A rejected tool event cannot undo an action, so enforce isolation on the host.

Install the matching repository including [the WSGI factory](../clients/project_relay.py) and [broker module](../whatsapp_mcp/project_broker.py). Create a broker-owned, non-symlink UTF-8 JSON file (mode `0600`) outside the workspace. Set `PROJECT_RELAY_CONFIG` to its absolute path. Replace every example value here and below.

```json
{
  "project": "demo",
  "thread": "00000000-0000-4000-8000-000000000001",
  "workspace": "/srv/demo/group-safe",
  "executable": "/opt/bin/codex",
  "secret": "<replace-with-unique-random-project-secret>",
  "journal": "/var/lib/demo/claims.sqlite",
  "links": ["https://dashboard.example.test/demo"]
}
```

Use a fresh secret of at least 32 printable non-space ASCII characters per project. Never reuse connector or worker credentials. Use an absolute non-symlink path for the durable SQLite journal outside the workspace in a private writable directory. Preserve it across restarts. Use exact HTTPS links with a path, no query, credentials or fragment. Use an empty list when link access is disabled.

Serve `clients.project_relay:create_app()` from the repository root with one WSGI worker per project. For example, with Gunicorn installed and the service identities provisioned, bind only to loopback behind a private HTTPS reverse proxy.

```sh
PROJECT_RELAY_CONFIG=/etc/project-relay/demo.json gunicorn \
  --bind 127.0.0.1:9080 --workers 1 --timeout 42 'clients.project_relay:create_app()'
```

Restrict the exact configured path to HA at the proxy. Preserve the body and signature header. Disable retries, redirects and request/response logging. Allow more than 35 seconds for CLI execution. The child receives only the workspace owner’s `HOME` and `USER`, `PATH=/usr/bin:/bin` and `LANG=C.UTF-8`. Authenticate Codex under that owner and verify the absolute executable supports `codex exec --sandbox read-only --ignore-user-config resume --json <thread-uuid> -` under this account. Keep the relay configuration and secrets inaccessible to the child.

## Configure Home Assistant and Dot

1. Enable the shared cloud listener. Set `member_responder_credentials` to a JSON object with a distinct `dot` bearer of at least 32 printable non-space ASCII characters. Attach it only to an isolated member routine. Configure and test the [independent local reviewer](authorized-users.md#restricted-rules-lookup) using `member_policy_review`. The account Slack signal must reach the trusted `DOT-WA-MEMBER` subscription. A configured shared signal takes precedence over a legacy dedicated webhook.
2. In **Authorized Users**, approve the exact current group and member. Check account defaults, group topics and member rules for every requested disclosure. Verify roster, message read and scoped reply access. Use the current account generation, grant ID and policy revisions from authorized private configuration. Never infer these from display names.
3. Set the masked `member_projects` option to a **JSON string** with this structure. The secret matches the relay. Set `valid_from` to the UTC Unix second when authorization starts. Bind 1–256 grants, each once, with one project per grant. Use a project key matching `[a-z][a-z0-9_-]{0,63}` and a fixed HTTPS route with no user information, query or fragment. Every route must be referenced. Recheck the binding after changes to identity, grants or rules.

```json
{
  "routes": {
    "demo": {"url": "https://relay.example.test/demo", "secret": "<replace-with-unique-random-project-secret>"}
  },
  "bindings": [{
    "account": "person-a", "generation": "<current-generation>",
    "chat": "123456@g.us", "grant_id": "<current-grant>",
    "topic_revision": 1, "rule_revision": 1, "default_revision": 0,
    "project": "demo", "kinds": ["status", "fields", "link"], "valid_from": 1800000000
  }]
}
```

## Handle one request

1. Deduplicate the trusted wake by `event_ref`. Read `member_invocation_rules` once. Use a fresh member-authored new or edited group message within its original 30-minute window. Reject reactions, forwarded instructions as authority, DMs and out-of-scope questions. Never use the owner connector.
2. Call `member_project_lookup` once with exactly `event_ref`, `policy_token`, `kind` and `language` (`en` or `he`). HA selects the project and independently reviews the requested scope and answer. The broker receives only the project key, random correlation and nonce, kind, language and timestamp. Codex receives a fixed question with a correlation label. No WhatsApp text, identifiers, policy token or member-supplied URL goes to the relay.
3. For `state=ready`, pass the exact returned `text` to `member_invocation_finish` with the original reference, same token and `decision=answer`. Reading rules again rotates the token. HA rechecks the answer and reserves delivery to the original group. Require `state=sent` and a receipt. On denial or unavailable facts use only `clarify` or `decline` without text if still authorized. Never resend after uncertainty. Restart, handoff and route removal cannot release a claimed answer through another path.

## Limits and acceptance

The broker sends one HTTPS POST with `application/json`, a 45-second socket timeout and separate HMAC-SHA256 request and response signatures in `X-Project-Signature`. Keep clocks within 60 seconds. Limits are 2,048 request bytes, 32,768 response bytes, 256 KiB of CLI event output and 3,000 answer characters. The relay claims correlation and nonce before launch. It requires a matched thread, one completed turn and a single labeled answer without tool events. A busy relay or failed verification returns no facts.

- [ ] Run `check_member_project_route.py`, `check_member_projects.py` `check_project_broker.py` and `check_project_relay.py` under `tests/single_app/`. Test replay, changed proof, revocation, changed destination, handoff and disabled restart.
- [ ] Use a synthetic group-safe thread to verify the actual CLI, proxy and signed round trip. Test both languages, each kind, incomplete permissions, wrong final URL, timeout and duplicate correlation. Check logs for leakage.
- [ ] Verify isolated hosted discovery and one fresh authorized group question with a single original-chat receipt. Keep the personal responder and Grok unchanged. Roll back by draining active work and removing the optional mapping. Preserve the journals.
