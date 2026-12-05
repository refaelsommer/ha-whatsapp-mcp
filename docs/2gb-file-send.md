# Focused 2 GB file sending

Owner narrowed the task on December 5: permanent file sending on Person A/B
without the Mac. Broader migration and restart infrastructure are out of scope.
No HA notifications.

## Verified current state

- HA reports A/B 0.1.30 and gateway 0.0.8 started. Both accounts allow sends;
  their existing recipient lists must remain unchanged.
- Cloud policies still expose the expired December 4 receipt-bound download
  pilot. No cloud file sending is currently enabled.
- Existing account source supports HTTPS document streaming up to
  2,000,000,000 bytes and unlinked encrypted temporary upload storage.
- Secure MCP Tunnel has a 120-second absolute request deadline and 10 MiB
  serialized envelope limit: https://developers.openai.com/api/docs/guides/secure-mcp-tunnels
- Dot verified a 29-byte Library upload, but cookie-free download returned 401.
  Dot reports no connected storage service with verified 2 GB upload, temporary
  download links and deletion. Its cloud computer has approximately 19.9 GB free.
- Earlier live cloud acceptance proved only small-file sends/downloads.

## Focused implementation

Prepared whatsapp_mcp_gateway/file_send.py, reusing the existing streaming
sender, TLS transport and durable send ledger. It returns a job immediately,
keeps one active send per account and records uncertain outcomes without resend.
Only explicit configured recipients are accepted; the account server still
enforces its own permissions. URLs/file bytes are not stored in the job ledger.
Six focused file tests pass, including real loopback HTTP on both routes and
restart uncertainty. Sixteen existing pilot/read/write configuration tests also
pass. Startup, tool dispatch and image packaging now include the module; both
accounts default to disabled. No image was built/deployed and Dot has not seen
these tools. No new HA permissions have been applied.

## Remaining work

1. Owner selects/approves a file-transfer route. R2 is a possible private
   temporary store, but no account/billing/bucket changes are authorized yet.
2. Local background tools and disabled configuration are integrated. Build and
   deploy only after the transfer route is approved; configure each account with
   its existing allowed recipients and pinned private upstream. Preserve tunnels
   and legacy integrations.
3. Refresh plugin tools/descriptions and verify Dot's actual discovery.
4. Send a small fixture, then an actual 2,000,000,000-byte document from each
   account to an owner-approved test destination. Verify WhatsApp receipt, size
   and content integrity; do not infer success from synthetic tests.
5. Verify deletion of temporary transfer objects and HA upload payloads.

Do not claim completion until both actual 2 GB sends and cleanup are verified.

R2 private temporary storage was proposed; owner approval is still pending.
Do not interpret an automatic goal continuation as that approval.
