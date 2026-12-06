# WhatsApp MCP dashboard

Install this app for a dashboard with up to ten isolated WhatsApp accounts. Before starting an existing two-account installation, enable **Reserve existing accounts** in Configuration. This keeps the first two account references available for their original sessions. A new installation can leave this option off.

Choose **Open Web UI**, enter a display name and select **＋ Add account**. Open WhatsApp on the test phone, choose **Linked devices → Link a device**, and scan that worker’s QR code. The account page refreshes while the worker starts, displays the current QR and confirms when the account is linked. Select **All accounts** to return to the dashboard. Each account keeps a separate database in the app’s persistent data volume.

Fresh accounts start read-only. Cloud access requires an account-specific policy and an explicit route through the shared tunnel. The migrated two-account installation serves both accounts through one plugin. Each cloud tool starts with its account reference, such as `person_b__send_poll`.


### Remove a dashboard account

Open **View account → Danger zone → Delete account**, review what will be erased, select **Continue to final confirmation**, then **Permanently delete account**. Cancel on either screen to keep the account. This works during pairing, after login, and after logout even when a local archive remains. If you opened the confirmation screen before an app update, reopen it from the account page. Deletion stops the worker, removes its local session, archive and scratch files, and frees the slot. The next account gets the first available letter. Recovery through the dashboard is impossible. WhatsApp on the phone, delivered messages and existing backups remain. Check Linked devices on the phone to revoke any remaining device entry. Reserved migration accounts and accounts with an operator-configured policy or shared route are protected while those bindings exist.

For a new Dot, start with the [operating guide and first-session discovery prompt](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-operating-guide.md#first-connection-from-a-new-dot).

On a signal-enabled account, **View account → Invocation settings** switches between **Invocation Names** and **Verified WhatsApp chat IDs**. Use **＋** to add one value. **Delete** opens a confirmation naming the entry and account. Cancel keeps the entry. These lists configure signal routing; automatically registered aliases and cloud chat permissions are managed separately. Edits persist in the HA app database and apply on the next app restart.

For Slack-triggered automations, follow the [HA publisher and new Dot subscription setup](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-slack-trigger-setup.md).

Enable **automation_library_enabled** to store portable automation definitions and checkpoints in HA. See [backup, disabled restore and credential recovery](https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/dot-automation-library.md).

### Account permissions

Open a linked account and select **Add permissions**. For each other account, choose **No access**, **Read**, or **Write**, then save that account’s row. Read describes information lookup. Write additionally describes sending and deleting as the selected account. Permissions apply in one direction and a newly linked account starts with no grants. Selecting No access revokes the stored grant. These preferences are staged for source-authenticated agent access. Saving a preference currently leaves live MCP permissions unchanged.

### MCP client API tokens

In Open Web UI → ⚙ Settings → API tokens, enter a distinct name for each installation. Copy the value once into a secure bearer-credential field. HA stores its digest and the last four characters for recognition. Older tokens show only their names and a mask. Revoke an individual token from its row and confirm. New requests using that credential fail immediately after revocation. The token authenticates all shared MCP operations under their existing scopes. Dashboard-only settings and Codex-only destinations remain separately authorized.

The existing tunnel injects a fixed credential. To enforce individual revocation across that tunnel, first configure each client to send its own bearer and verify header forwarding in a separate connection. Then enable forward_client_authorization and restart. This disables the fixed upstream header on the shared tunnel. Clients without a supported bearer credential field need a compatible authentication adapter. Never paste tokens into conversations, tool arguments or automation backups.
