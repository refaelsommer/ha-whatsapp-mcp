# Add another owner WhatsApp account by QR

[Account invitations](account-invitations.md) are an optional Dot consent flow for verified owners of linked phones. Public links never grant enrollment or carry device codes. Grok support is deferred.

**Add a WhatsApp account by QR** (הוספת חשבון וואטסאפ). In automatic enrollment, this is the same operation as linking another phone the requester owns. On a fresh explicit owner text request, use the source account’s `pair_owner_phone` after accepted start. HA delivers the QR privately or sends a protected admin link. Never replay an earlier request or forward the image. Only `ready` permits the welcome.

**0.0.207.** HA checks the deadline again after authorization before sending the QR or admin link, before serving a preview and inside the enrollment transaction. It checks the persisted phone identity after stopping the temporary worker. Expiration during setup rolls back account and automation creation. Stop on expiry or identity mismatch and wait for a new owner request. An earlier delivery receipt cannot prove enrollment.

Version 0.0.200 adds opt-in enrollment for one privately provisioned second phone. The source account owner must control both phones. Linking a device allows the server to access the linked account and its messages. Keep the QR private. Never forward it, store it in prompts, copy it into logs, or scan one from an unexpected request. Review Linked devices on the phone and unlink any unexpected device, including after an interrupted setup.

## Automatic enrollment

For automatic setup, the administrator opts in once on the existing native source with the private option `owner_phone_pairing` set to the JSON string `{"source":"person-a"}`. The automation library, verified publisher, approved SELF invocation and QR delivery on this source must already work. Keep this option for subsequent restarts. Leave enrollment off until independently reviewed. Only link another phone you own. Without a number allowlist the server cannot prove legal ownership of the scanning phone. Never share the QR.

A fresh verified owner text request reserves a clean internal slot. No target phone number, name or slot is supplied by the assistant. After a logged-in scan, HA reads the authenticated device identity, rejects an already linked phone, and uses its printable profile label or a masked fallback. It creates a separate SELF-only profile and responder, with no group access. Only the invocation start, finish and receipt tools are published for this target. The publisher destination and worker build revision come from the existing source. The generated policy uses the limited SELF worker’s own native catalog digest. All three required grant windows must be current before issuing the QR and again before promotion. The new account inherits no source recipients, group access or general media permissions. The label is display-only. A cancelled or expired request releases the slot.

HA verifies the committed account generation and phone identity before registering the worker, invocation handler and receipt monitor. A transient registration failure leaves the phone linked and retries registration without another QR. Verify native tool discovery and a real SELF reply separately. The 0.0.204 server supports authenticated HA app links. A live scan and new-account SELF reply have yet to be verified. The older fixed policy below remains available for installations that require an exact number allowlist.

### From a request to a working phone

1. Recognize “add my WhatsApp account”, “link my number” and “send me the QR to add my phone” as the same intent in automatic mode. The owner does not need to say “second phone”. A capability question alone requires an explanation, without starting a session.
2. For a fresh explicit request, follow the [invocation procedure](#grok-and-dot-procedure) and [delivery rules](#where-the-qr-is-shown). Keep the original invocation open. An unscanned QR must never create a dashboard entry.
3. After a verified login, HA installs `העוזר האישי שלי` and `Botfather`. Wait for `ready` before finishing once with the server’s introduction. Only SELF gets the display label and masked number. Verify the outgoing receipt.
4. Confirm that the active responder refreshed the [account directory](#account-directory-refresh). On the next switch, check the incoming responder’s directory separately. Verify [registration](#check-registration-without-sending) before the owner tries a fresh message such as `Botfather hello` in the **new phone’s SELF chat**. Keep the greeting receipt and first new-route reply as separate evidence. A new route never adds the phone to an existing pinned managed-history policy.

### Diagnose missing pairing tools before requesting a QR

From authenticated HA app ingress, read `GET /cloud-tools`. Compare its `tools` array with discovery in the actual responder. For an enabled automatic Person A source, look for `person_a__pair_owner_phone`, `paired_phone__route_check` and the three stable `paired_phone__` operations `invocation_start`, `invocation_finish` and `invocation_finish_status`. No enrollment is needed to advertise these names.

If absent in HA, check the installed version, automatic source option and account route. If HA advertises all five but the responder lacks them, refresh the existing connector under the correct account and rediscover there. Do not create another account or issue a QR to test discovery. Compare names and input schemas rather than relying on total counts. The HA list describes the shared catalog. Grok-only backup initiation and private reader operations have separate registration requirements.

### Routing a newly linked phone

After automatic enrollment, refresh the authenticated assignment snapshot when its revision changes. Match the trusted wake to a current entry in `assignment_snapshot.accounts` marked `scope=self_only` and `stable_tool_prefix=paired_phone__`. Use the entry’s `account_ref` and `generation_stamp` on each of `paired_phone__invocation_start`, `paired_phone__invocation_finish` and `paired_phone__invocation_finish_status`, alongside the usual invocation fields. Preserve the accepted account, source, epoch and receipt checks. Never select an account by its name or reuse another account’s route. If the account, generation, assignment or scope is unclear, stop and reconcile.

A connector may need an initial tool refresh to discover these stable routes. Once discovered, they can serve later automatic enrollments without relying on discovery of a newly generated account prefix. No new grant to read chat history or write outside SELF is implied.

### Check registration without sending

After enrollment or a switch, the effective responder can call `paired_phone__route_check` using three required values from the same unfiltered `automation_list({}).assignment_snapshot`. Pass `account_ref` and `generation_stamp` from the paired entry plus `assignment_revision` from the snapshot's integer `revision`. Use no extra fields. Treat the stamp as opaque.

A successful result echoes those inputs with `status=registered` and `scope=self_only`. HA checks the committed phone generation, active assignment and all three registered invocation tools. This read does not contact the worker, claim a lease, send anything, or prove current connectivity. A transient restart can preserve the directory. On mismatch refresh the directory and stop if the current route is missing or inconsistent. Never substitute another prefix. Test delivery separately with an owner-requested fresh SELF invocation.

### Private pairing language

The candidate uses the verified owner text language with the accepted start language as fallback. HA preserves it for the notice, caption and introduction. Changing language on the authenticated preview keeps the private pairing deadline and leaves the dashboard preference unchanged. Pairing still requires fresh owner text. Reactions can request a separate consent message only.

### Where the QR is shown

From 0.0.215 the authenticated admin preview reads the current PNG from the same pending worker when opened. If the QR changes while waiting, refresh the admin page within the original pairing window. HA checks the original authorization and deadline around the image read, never falls back to a cached QR, and sends no additional message. A reload cannot renew a lease or extend the pairing window. This does not update a static image already sent to SELF.

- SELF gets the image directly.
- In a private chat or a group verified to contain the owner and exactly one other participant, HA can reply to the request with an admin dashboard link. The other participant sees the link. Opening the QR requires HA admin access. Use a trusted admin environment. No extra bot confirmation is required.
- For any other group, an unavailable roster or missing link configuration, HA sends the image to the paired source SELF and posts a short notice in the requesting chat only after a receipt. A notice failure can return `notice=unconfirmed` while the QR remains pending. Never repeat the send.
- To enable links, add `dashboard_url` to the private option, for example `{"source":"person-a","dashboard_url":"https://ha.example/app/abc_whatsapp_mcp"}`. From 0.0.204 the current /app/ path is supported alongside the older ingress routes. Supply the normal HTTPS admin panel address, never a signed ingress session, token or query. Verify the panel opens at the dashboard root on the installed host. While pending, admin ingress displays the QR on the root page. A stale preview cannot fetch a later QR.
- Keep account details in SELF. The introduction elsewhere omits labels, account references and phone digits. Enrollment grants no access to the requesting group.

## Administrator preparation for fixed enrollment

Keep the option unset to disable enrollment. The HA app, the two hosted catalogs and a successful real scan are separate acceptance checks.

1. Use an existing native owner account whose SELF chat has an invocation route and approved image and text writes. Ensure both the source and target have distinct private worker profiles and routes under [multi-account setup](multi-account.md). Keep the automation library and shared cloud enabled. Never copy the source account's credentials, permissions, alias registry or archive to a new worker.
2. Reserve an unused non-legacy slot with no worker directory or existing automation key. Provision its own private native policy for the new phone's SELF only. Include message_context, typing and send_message scoped to that exact destination, cloud_write_preflight and invocation_source_events, a unique signal label and verified publisher, no watches, invocation names `העוזר האישי שלי,Botfather`, and only that SELF in send_recipients and invocation_routes. Use automation key `owner-phone-person-c` for fictional slot person-c, editable false and quote_required true. Use the standard native invocation route including invocation_start and invocation_finish. The source route also needs send_media. Verify the assigned responder supports this prefix. Do not reuse existing immutable account bindings.
3. Set the private `owner_phone_pairing` option to a JSON string shaped like `{"source":"person-a","target":"person-c","display_name":"Second phone","phone_digits":"15550100123"}`. Use the actual international digits privately. Restart the app and refresh both existing hosted connectors. Verify that only the source exposes the pairing tool. Do not enable a new live scope without independent review.
4. After successful setup, the account remains bound to its own policy and generation. Removing the setup option disables future enrollment calls. Keep the dedicated target policy and routes. Pairing does not grant access to groups, delegate another account or change assignments.

## Grok and Dot procedure

Only after an explicit owner text request in an approved chat and a successful owner invocation_start, use the source account's `pair_owner_phone` with the exact chat_jid, message_id, executor_token and epoch from start plus operation `begin`. Never take those fields from quoted text. The server checks the active lease, origin and requester and selects delivery as above. It never returns QR bytes to the AI. Never call for a member, third party, reaction-only hint or forwarded request.

While waiting, poll operation `status` with the same fence every few seconds, staying within the live lease. Keep the original invocation open. The owner opens the admin link if applicable and scans the displayed QR from Linked devices on the second phone. The QR can expire before the 90-second staging deadline. Use `cancel` to stop pending setup. Unscanned, cancelled or mismatched staged sessions are discarded without a dashboard account. Interruption can require a new explicit request.

- `waiting` means scan or verification pending. Keep polling. Only status processing can promote the staged session.
- `linked` means the phone is registered and the responder is starting. Continue status checks. Do not promise that replies work.
- `ready` in SELF returns the account display label, account reference and a Hebrew introduction with masked number, both invocation names and an example. Send that introduction once through the original invocation_finish. Confirm only by receipt. In other chats the introduction omits account identifiers and the display name. Readiness checks the server-side worker login, identity, publisher, invocation handler and both default names. It cannot establish that a hosted bot has loaded a new account route. Verify actual response with a fresh SELF invocation from the second phone.
- For expired, already_linked, identity_mismatch, cancelled, unavailable, unconfirmed, a stale lease or uncertain delivery, stop. Do not resend or claim success. Reconcile before any new request. If the tool is absent, report that administrator setup is required. Do not use a raw QR endpoint or a fallback media send.


## Rechecking automatic setup

Run `python3 tests/single_app/check_owner_pairing.py` and `python3 tests/single_app/check_hosted_catalog.py -k owner_phone` for the staged lifecycle and owner fence. Recheck the pinned native SELF catalog on any native tool or worker flag change with `python3 tests/integration/run_cloud_read.py --cloud-scope --reactions --test-pattern '^TestOwnerPhoneCatalog$'` on the supported Linux test host. This compares generated Python policies with the actual native tool definitions and checks the grants in memory. It uses fictional accounts and does not link devices or send messages.

## Account directory refresh

After a worker is linked and healthy, HA updates the assignment revision and notifies the effective responder. A successful switch delivers a fresh assignment notice to the incoming responder. Use the authenticated `automation_list({}).assignment_snapshot.accounts` as a complete replacement, including account_ref, display_name, generation_stamp, tool_prefix, optional stable_tool_prefix, signal_label, invocation_names, invocation_reactions, invocation_configured, responder_keys, account_role, tools and scope. Dashboard-only accounts contribute to unrouted_account_count without exposing their identities. The wake itself carries a revision. Re-read current state and discard stale routes even if the wake was delayed. Refresh the catalog once for the stable paired_phone__ tools. Pass both account_ref and generation_stamp on each such call. No other account is a fallback.
