# Project rules

Approved WhatsApp source identities and incremental reading checkpoints are in
`docs/whatsapp-state.json`, a git-ignored local file. Load the relevant source
before any approved message read. Keep private identifiers and message content
out of public docs. Identity checks do not advance message coverage. Never read
unrelated chats or expand the owner-approved account/time scope.

The cloud migration gates and current evidence are maintained in
`docs/ha-cloud-implementation-plan.md`. Keep it current; independent Dot evidence
and explicit approval are required before each live-access expansion.

Current owner instruction: do not send Home Assistant notifications, including
attention or completion alerts, until the owner explicitly re-enables them.
Continue independent migration work without requesting input while useful
unblocked work remains; this does not renew expired live-access grants.
