# Invite someone to WhatsApp MCP

**Opt-in candidate for Dot.** An invitation asks whether someone wants to join. Anyone holding the link can respond. Acceptance records interest only. It does not prove identity, link a device, enroll a phone or grant access to WhatsApp. The public page has no device QR, WhatsApp login or Home Assistant sign-in. Private [owner pairing](owner-phone-pairing.md) remains a separate operation.

## Ask for an invitation

Any verified owner with a working native invocation route can request a message for sharing. This includes a new SELF-only phone. Linking a phone without configuring an owner responder does not create an invocation route. Group membership, a member grant and delegated Write access never qualify someone as an owner.

- Type the configured invocation name followed by “Prepare an invitation for my brother” or “תכין הזמנה לאחי”.
- Alternatively use a configured owner reaction on your **own explicit text request**. A reaction on someone else's words cannot issue an invitation.
- The message and consent page start in the request language. HA checks the verified text after dropping the invocation name. For a reaction it checks the target text. When word counts tie or there is no usable language signal, it uses the accepted start language. A routing notice usually contains no message body. Never read history before starting or repeat a start just to set language.
- The recipient can select English or עברית, review the access notice and accept or decline. Changing language keeps the same invitation and expiry. It leaves HA language settings alone.

## Prepare and deliver once

After an approved owner start, resolve the correct recipient and delivery scope. Use the invoking account's qualified `prepare_account_invitation` with its exact `chat_jid`, `message_id`, `executor_token`, `epoch` and a short `recipient_label` for the dashboard. For an automatically enrolled phone use `paired_phone__prepare_account_invitation` with the exact current `account_ref` and `generation_stamp` too. Never guess a different prefix. The label is descriptive only.

`prepared` returns `language` and `text`. Return that message in the ordinary authorized reply when the owner asks for a shareable link. For a separately requested direct delivery, follow existing exact Write, recipient verification, child action and receipt rules. No new send permissions are implied. A SELF-only account can receive the message in SELF for the owner to share. Never claim a third party received it without a matching receipt. `already_prepared` returns no second link. Reconcile an uncertain result and never resend automatically.

Do not put links, recipient names or delivery details into diagnostic logs or checkpoints. The invitation registry stores a hash of the random link code. The original message and any approved history of that message can contain the link. Treat it as private. The first decision wins. Revocation prevents later use of that link.

## Administrator setup

1. Use the combined app with the automation library, shared connector and verified owner routes. Keep invitations disabled unless authorized. This feature is independent of the primary phone's `owner_phone_pairing` setting.
2. Configure a dedicated HTTPS hostname under your control. Set the optional app option `account_invitation_origin` to its origin, for example `https://join.example.org`, without a path or trailing slash. This enables the feature for all configured native owners. Omit the setting to disable the invitation listener and tool.
3. In a trusted reverse proxy, map only GET and POST on the exact path `/invite` to the app's internal invitation listener on port 18123. Keep this port private. Preserve the browser Origin, require TLS externally, enforce rate, body and timeout limits, and disable caching, request body logs, analytics and redirects. Never route to the admin, worker or MCP ports. The MCP tunnel alone does not publish this website.
4. Refresh the hosted catalog. Verify the tool and role in the actual Dot responder. If it is absent, do not issue a link or substitute `pair_owner_phone`. Grok execution remains disabled for invitations.
5. Review **Settings → Account invitations**. The list shows up to 100 recent entries across accounts with the source account, recipient label, language, UTC creation and expiry, decision and Revoke. A pending entry means prepared, with no claim of message delivery. Each link lasts 15 minutes. The list hides entries a day after expiry and the next preparation purges those older records. A relink or account deletion invalidates the old account's links.

## Verify a deployment

From the repository root run the offline checks.

```sh
python3 tests/single_app/check_invitations.py
python3 tests/single_app/check_invocation_provider.py
python3 tests/single_app/check_owner_pairing.py
```

The invitation fixture exercises the owner invocation, paired route, language choice, same-chat finish, receipt and lease release with a simulated transport and archive verifier. Check both languages and viewport widths, wrong origin, stale account, replay, revocation and expiry. Check that the public host cannot serve admin pages or MCP. With permission, test one genuine invocation and receipt, then confirm the recipient can respond without creating an account. A production hostname, live hosted delivery and any separate phone enrollment require separate verification.
