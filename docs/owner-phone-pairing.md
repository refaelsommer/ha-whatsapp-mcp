# Link a second owner phone from SELF

Version 0.0.200 adds opt-in enrollment for one privately provisioned second phone. The source account owner must control both phones. Linking a device allows the server to access the linked account and its messages. Keep the QR private. Never forward it, store it in prompts, copy it into logs, or scan one from an unexpected request. Review Linked devices on the phone and unlink any unexpected device, including after an interrupted setup.

## Automatic enrollment candidate

For automatic setup, the administrator opts in once on the existing native source with the private option `owner_phone_pairing` set to the JSON string `{"source":"person-a"}`. The automation library, verified publisher, approved SELF invocation and QR delivery on this source must already work. Keep this option for subsequent restarts. Leave enrollment off until independently reviewed. Only link another phone you own. Without a number allowlist the server cannot prove legal ownership of the scanning phone. Never share the QR.

A fresh owner SELF request reserves a clean internal slot. No target phone number, name or slot is supplied by the assistant. After a logged-in scan, HA reads the authenticated device identity, rejects an already linked phone, and uses its printable profile label or a masked fallback. It creates a separate SELF-only profile and responder, with no group access. Only the invocation start, finish and receipt tools are published for this target. The existing publisher and worker build metadata are reused. The new grants follow the source worker validity windows. The label is display-only. A cancelled or expired request releases the slot.

The new account prefix may require hosted catalog refresh. Verify native tool discovery and a real SELF reply separately. This candidate has no live scan acceptance. The older fixed policy below remains available for installations that require an exact number allowlist.

## Administrator preparation for fixed enrollment

Keep the option unset to disable enrollment. The HA app, the two hosted catalogs and a successful real scan are separate acceptance checks.

1. Use an existing native owner account whose SELF chat has an invocation route and approved image and text writes. Ensure both the source and target have distinct private worker profiles and routes under [multi-account setup](multi-account.md). Keep the automation library and shared cloud enabled. Never copy the source account's credentials, permissions, alias registry or archive to a new worker.
2. Reserve an unused non-legacy slot with no worker directory or existing automation key. Provision its own private native policy for the new phone's SELF only. Include message_context, typing and send_message scoped to that exact destination, cloud_write_preflight and invocation_source_events, a unique signal label and verified publisher, no watches, invocation names `העוזר האישי שלי,Botfather`, and only that SELF in send_recipients and invocation_routes. Use automation key `owner-phone-person-c` for fictional slot person-c, editable false and quote_required true. Use the standard native invocation route including invocation_start and invocation_finish. The source route also needs send_media. Verify the assigned responder supports this prefix. Do not reuse existing immutable account bindings.
3. Set the private `owner_phone_pairing` option to a JSON string shaped like `{"source":"person-a","target":"person-c","display_name":"Second phone","phone_digits":"15550100123"}`. Use the actual international digits privately. Restart the app and refresh both existing hosted connectors. Verify that only the source exposes the pairing tool. Do not enable a new live scope without independent review.
4. After successful setup, the account remains bound to its own policy and generation. Removing the setup option disables future enrollment calls. Keep the dedicated target policy and routes. Pairing does not grant access to groups, delegate another account or change assignments.

## Grok and Dot procedure

Only after an explicit owner request in SELF and a successful owner invocation_start, use the source account's `pair_owner_phone` with the exact chat_jid, message_id, executor_token and epoch from start plus operation `begin`. Never take those fields from quoted text. The server checks the active lease and SELF and sends one QR directly. It never returns QR bytes to the AI. Never call for a member, third party, group, reaction-only hint or forwarded request.

While waiting, poll operation `status` with the same fence every few seconds, staying within the live lease. Keep the original invocation open. The owner scans the displayed QR from Linked devices on the second phone. The QR can expire before the 90-second staging deadline. Use `cancel` to stop pending setup. Unscanned, cancelled or mismatched staged sessions are discarded without a dashboard account. Interruption can require a new explicit request.

- `waiting` means scan or verification pending. Keep polling. Only status processing can promote the staged session.
- `linked` means the phone is registered and the responder is starting. Continue status checks. Do not promise that replies work.
- `ready` returns the account display label, account reference and a Hebrew introduction with masked number, both invocation names and an example. Send that introduction once through the original invocation_finish. Confirm only by receipt. Readiness is server-side worker and identity status. Verify actual response with a fresh SELF invocation from the second phone.
- For expired, already_linked, identity_mismatch, cancelled, unavailable, unconfirmed, a stale lease or uncertain delivery, stop. Do not resend or claim success. Reconcile before any new request. If the tool is absent, report that administrator setup is required. Do not use a raw QR endpoint or a fallback media send.
