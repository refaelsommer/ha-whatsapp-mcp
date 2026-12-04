# Independent completion queue

The full objective remains production WhatsApp/cloud access for both accounts,
including supported tools, invocation routing, reliable media and cleanup. This
queue does not narrow completion to the existing pilots. No HA notifications;
no questions or blocked status while independent work remains.

## Engineering that can proceed without Dot

- [x] Complete native validation of schema-export/spool-failure changes and
  publication-profile checks: runs 47353493062 (`36c8e9c`) and 47354379682
  (`1ec48f4`) passed. Later admission/manager work needs its own native validation.
- [ ] Prepare a reviewed release candidate and compatibility/rollback inventory
  without installing it or changing live grants.
  Publication now requires matching reaction-profile native evidence and carries
  a verifiable image feature label; artifact publication/verification is pending.
- [ ] Complete production media authorization beyond single-file pilot grants,
  including scoped admission, bounded concurrency and cross-account disk admission.
  A pure, unwired admission-policy candidate now validates account-bound recipients,
  metadata and deadlines. Atomic ledger admission persists first acceptance and
  enforces per-account active-job caps under concurrency. Coordinator/provider
  integration and live enforcement remain open. The unwired multi-file manager
  now shares a process-local payload quota across A/B and has tested retry,
  terminal cleanup, expiry and restart behavior. Separate-process disk budgeting
  remains open. The versioned Python/Go provider and explicit v2 service lifecycle
  now pass fake-backend integration. Trusted provisioning, daemon selection and
  matching MCP schemas are wired in the candidate, with eight A/B protocol/outcome
  acceptance cases. Native validation and approved rollout remain open.
  Strict v2 configuration parsers now agree across Python/Go, and the v2 provider
  uses its real bounded private listener in integration tests. The candidate
  explicitly selects versioned configuration; installed images remain unchanged.
- [ ] Complete durable uncertain-write reconciliation without automatic resends;
  distinguish upstream writes from dedicated job-based writes.
- [ ] Define and implement safe metadata retention/compaction without erasing
  retry tombstones while replay remains possible.
- [ ] Complete optional capability/recipient/source authorization cases and
  message-fidelity coverage for text, captions, quotes, edits and reactions.
- [ ] Complete one setup experience, compatibility checks and partial-upgrade
  recovery; the existing CLI report is only static configuration inspection.
- [ ] Prepare automated direct-test tooling with exact marker/source binding,
  bounded observation and no response loops. Distinguish direct delivery from
  owner-authored invocation and from Dot cloud execution provenance.
- [ ] Complete operator/account-portability instructions and synchronize HA
  Documentation tabs and release notes with the final candidate.
- [ ] Prepare exact consolidated acceptance inputs, expected results and rollback
  for the remaining external gates. Do not request them until independent work
  is exhausted.

## External evidence or approval still required

- New live scopes and deployment/restarts require owner approval. Historical
  media grants expired; successful tests do not renew them.
- Independent Dot discovery and execution for newly enabled capabilities and
  full invocation/edited-invocation reply flow, including physical Mac-off proof.
- Physical Pi/HA cleanup and resource measurements through an authorized working
  inspection path; the prior SSH app was unavailable. Do not equate synthetic
  release or CI filesystem tests with this inspection.
- Actual Pi/gateway restart and network interruption acceptance within an
  approved maintenance window.
- Progressive cloud transfers through the actual runtime, up to the supported
  maximum; local 2 GB storage measurements exclude provider and tunnel overhead.
- Owner-controlled account pairing, workspace eligibility/installation approvals
  and one-time Dot recipient approvals when applicable.

These dependencies are not reasons to stop other work. Record evidence in the
[main plan](ha-cloud-implementation-plan.md) and reconcile this queue as work lands.
