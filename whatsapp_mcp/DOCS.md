# WhatsApp MCP dashboard preview

Install this app alongside the existing workers during the migration pilot. Before starting an existing two-account installation, enable **Reserve existing accounts** in Configuration. This keeps the first two account references available for their original sessions. A new installation can leave this option off.

Choose **Open Web UI**, enter a display name and select **＋ Add account**. Open WhatsApp on the test phone, choose **Linked devices → Link a device**, and scan that worker’s QR code. The account page refreshes while the worker starts, displays the current QR and confirms when the account is linked. Select **All accounts** to return to the dashboard. Each account keeps a separate database in the app’s persistent data volume.

This preview runs local read-only workers. The existing apps continue handling production cloud calls, signals and transfers. Migration and tunnel cutover follow the staged project plan.
