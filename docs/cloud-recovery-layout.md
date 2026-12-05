# Recovery layout review

Source review only; no live files read, no complete recovery inventory certified.
Applies to the reviewed A/B managed-runtime source and pinned upstream commit
`cae6b92eb3d750957beebf4b7d7f64c8033f9097`. A new artifact/layout requires review.
The root is each component's own `/data`; archive requirements use `data/` relative
paths inside that component's backup member.

| State | Relative path | Source evidence | Journal behavior |
| --- | --- | --- | --- |
| Person A/B WhatsApp archive and WhatsApp device session | `store/whatsapp.db` | Account startup sets `DATABASE_URL`; pinned `cmd/whatsapp-mcp/main.go` opens that database and `internal/wa/client.go` passes its SQL connection to `sqlstore.NewWithDB`. | Pinned `internal/db/db.go` explicitly sets WAL. Do not assume stopping one reader removes WAL/SHM files or proves checkpoint completion. |
| Component maintenance state | `cloud-maintenance/gate/maintenance.sqlite3` | [Provisioning](../scripts/cloud_maintenance_provision.py) opens the gate subdirectory; [gate](../scripts/cloud_maintenance_gate.py) owns the database. | DELETE, synchronous FULL. The status owner remains alive while ordinary work is held. Do not open its SQLite database through another process as an owner. |
| A/B invocation queue | `cloud-maintenance/invocations/invocations.sqlite3` | [Publisher daemon](../candidates/invocation_daemon.py) supplies the `invocations` directory; [queue](../candidates/invocation_queue.py) owns the database. | DELETE, synchronous FULL. Retain unresolved outcomes; never interpret recovery as permission to replay sends. |
| A/B media ledger | `cloud-media/ledger/media.sqlite3` | [Media service](../candidates/media_service.py) supplies the ledger subdirectory; [ledger](../candidates/media_ledger.py) owns the database. | DELETE. Retain dispatch identities and uncertain outcomes; completed payload cleanup is distinct from ledger retention. |

Static configuration, aliases, tokens, certificates and component participant
records are described by [protected inventory](../scripts/cloud_protected_inventory.py).
That inventory deliberately excludes mutable databases and cannot alone establish
recovery coverage. Feature switches affect required files. Account and gateway
inventories must remain separate; do not copy one account's state to the other.

Managed child startup sets `umask=0o077` in
[the owned supervisor](../candidates/maintenance_supervisor.py). This is source
behavior for new files, not evidence that existing or legacy files have safe modes.
Observe ownership/modes without silently repairing them or weakening checks.

## Required next checks

- Bind a complete inventory to the exact reviewed artifact and enabled features,
  including relevant startup bindings, journals, sidecars and configuration.
- Correlate source hashes and expected absences with the same approved stopped
  cycle and backup time. A matching old backup or two unchanged reads is insufficient.
- For WAL databases, verify a supported consistent recovery strategy. Do not ignore
  WAL bytes with an immutable SQLite read or assume that a database-file hash covers
  uncheckpointed transactions. Never run a checkpoint on live state implicitly.
- Verify logical database integrity and expected schema compatibility under bounded
  execution. File hashes prove byte identity, not database usability.
- Verify source and restored permissions, account isolation, fail-closed startup,
  expired-grant behavior and unresolved-job reconciliation before recovery approval.
- Keep sensitive manifest paths/hashes in the private worker/acquisition flow;
  return only bounded redacted evidence to the administrator UI.

The new source collector and archive verifier are building blocks. They do not yet
satisfy all these checks, and their `recovery_verified` flags remain false.


## Implemented source selection

[The shared recovery inventory](../scripts/cloud_recovery_inventory.py) combines
protected configuration, optional startup binding, the component maintenance
journal and (for accounts) WhatsApp, invocation and media databases. It lists all
three SQLite sidecar names explicitly. Disabled feature journals remain optional
but are collected when present. Person A/B share paths and ownership rules while
retaining distinct profiles; gateway selection excludes account databases.

The catalog is a reviewed-source selection aid, not a claim of complete deployed
coverage. It retains `inventory_complete=false`. The collector now accepts an
explicit public-file declaration for already-public certificate/host material;
private state remains private by default and writable-by-others files are rejected.
No source mode is changed.

`bind_sqlite_checks` copies the three-role manifest and opts selected present
databases into structural verification only when all required sidecar absences
are present. A missing optional database stays absent. Any present or unaccounted
sidecar fails this strategy; it is never silently omitted or checkpointed. Final
inventory/source provenance and supported recovery for WAL-bearing snapshots
remain unresolved production requirements.


## Managed journal checks in isolated backup verification

For canonical maintenance and invocation database paths selected for SQLite
verification, the archive verifier now requires the current source-owned table
and column sets and the exact component account row. Maintenance phase must be a
recognized value; invocation bindings must contain exactly one matching account.
These checks run on the deserialized memory copy after structural integrity and
original-byte hash verification, without opening or migrating the source journal.
Tests create journals with the actual owner classes and show that a wrong account
or missing table is rejected even when structural SQLite integrity passes.
This is a table/column/account compatibility check, not complete constraint,
row-state or restore validation. WhatsApp and media schema compatibility, restored
permissions and safe uncertain-job reconciliation remain to be established.


Media ledger verification now also checks the six current tables/column sets and
rejects foreign-account rows in transfers and dispatch identities. Empty ledgers
have no identity row, so this check does not authenticate an empty source; approved
source/profile binding remains necessary. An actual ledger with `unknown_outcome`
passes without modifying or reconciling that state. Media semantic relationships,
constraints and replay-safe restoration still need separate verification.


All isolated SQLite checks now include `PRAGMA foreign_key_check`, because
structural integrity alone can pass orphaned references. A violation rejects the
image without repairing or deleting rows. This checks constraints actually present
in the image; it does not prove the expected constraints were declared. Source
schema comparison and safe restore validation remain separate requirements.


Required archive content now receives permission checks: private state must be
owner-readable and owner-only, with no executable/set-ID/sticky bits. Only the two
reviewed public TLS certificate/host paths may retain public read bits. Unsafe
mode metadata rejects otherwise matching bytes. These checks do not prove restored
UID/GID, parent-directory permissions or actual restore behavior.

The pinned synthetic WhatsApp constructors produced identical 27-table layouts on
ARM64 and AMD64 in native run `47500025678`. The schema-only evidence is saved in
[recovery-whatsapp-schema.json](recovery-whatsapp-schema.json), for the cloud-scope
profile without reactions. It contains no user rows or device keys. Runtime
comparison against this layout and restored account identity remain pending.


The runtime verifier now compares canonical `data/store/whatsapp.db` against the
27-table/column baseline in `cloud_whatsapp_schema.py`, with a parity test against
the native evidence JSON. It accepts no missing/changed baseline columns; extra
unrelated tables are not certified by this check. The native constructor fixture
now closes the synthetic DB, confirms sidecar absence, and invokes the actual
Python image verifier. That new interoperation run is pending. This does not
validate a restored device JID, live connection, future schema or reaction-table
semantics; those remain separate requirements.


Fresh approved source aggregation now binds each present archive requirement to
its reviewed source-owner UID. The source worker already checks that UID while
hashing; archive verification additionally requires the same numeric UID in the
tar member. Missing/absent files are not assigned invented ownership. The encrypted
fixture includes a matching-hash wrong-owner negative. This does not establish
restored GID/parent-directory behavior or an actual restoration.

## Synthetic owner reopen checks

Generated maintenance, invocation and media databases are validated then copied
into new private test directories and reopened twice using their actual owners.
Both account fixtures retain held admission/unknown supervision, quarantine
uncertain invocation delivery, preserve completed media receipts and retry keys,
and prevent redispatch of restored interrupted/unknown/completed media jobs.
Maintenance/invocation reject the other account at open; media retains account
scoping at lookup and is checked against the expected account before restore.
This is synthetic byte-copy/reopen coverage, not an HA archive restore or proof
of restored WhatsApp device identity.

Media startup validates the existing directory and primary lock/database file
ownership, modes, regular-file type and single-link status before SQLite use;
it no longer repairs permissions implicitly. Unsafe existing state requires
operator review. The native workflow includes generated journal tests under
UID/GID 65532. A passing fixture will not certify production directory ownership,
sidecar restoration, backup provenance or complete recovery readiness.

The isolated media-image verifier additionally rejects orphaned admissions,
intents, dispatch identities, reconciliation records and retirement records.
Persisted dispatch identities must match their transfer's account/fingerprint
and have the admission/intent records required by the writer. These relationships
are checked explicitly because the source schema does not declare foreign keys.
Legacy transfers without dispatch identities remain supported. This is bounded
read-only validation of the image, not a repair or full semantic certification.

Generated v2 restore tests retain the original planned message ID, return the
same job for a valid identical retry, reject expired admission, and deny a
replacement for the same uncertain file/recipient even under a renewed policy,
new request key, filename and caption. Both accounts are covered; no network or
live authorization is used.

Media-ledger startup also checks existing `-journal`, `-wal` and `-shm` files
before connecting to SQLite, following the rollout journal's existing rule.
Linked, non-regular, non-private or wrong-owner sidecars are rejected without
repair/deletion. Tests cover all five primary/lock/sidecar names with public
modes, hard links, symlinks and FIFOs, and assert SQLite is never opened on those
failures. Safe crash recovery still belongs to SQLite; this check is not a
checkpoint, an archive-sidecar recovery strategy or permission to resume sends.


## Explicit device identity in archive verification — candidate

A trusted private required-file manifest may now include `device_jid` on
`data/store/whatsapp.db` for Person A or Person B, together with `sqlite: true` and
the existing size, SHA-256 and explicit sidecar-absence facts. The value must be
the independently verified exact stored device JID, including any device suffix;
do not infer it from the account label, phone number, target archive or chat ID.
This input is private and travels only through the existing bounded worker pipe.
It must not appear in public docs, logs or Dot prompts.

After file-hash, SQLite integrity, foreign-key and pinned-schema checks, the
verifier requires exactly one `whatsmeow_device` row and an exact JID match. Empty,
foreign, null or multiple-device rosters cannot satisfy this check. The option is
rejected for gateway, another path, a non-SQLite member or an invalid value. It
never rewrites the archive or database. Omitting the option preserves schema-only
behavior and provides no device-identity evidence.

This checks one explicit identity claim; it does not authenticate the source of
that claim, validate the device's live WhatsApp session or cryptographic keys,
certify the entire recovery inventory, restore files or enable execution.
`recovery_verified` and `source_authenticated` remain false. Trusted collection of
the reviewed device binding and final recovery preflight remain unfinished.

Local SQLite/manifest/worker suites passed 30 tests with one platform skip.
Synthetic encrypted-archive and bounded-worker acceptance now includes matching
Person A/B device bindings and foreign-binding denial; native execution is
pending. The new identity fixture uses synthetic database rows, not private
account data or a production restore.


Trusted operator code can supply `expected_device_jids` to
`ApprovedRecoveryCollection` (and its underlying `RecoveryCollection`). It must
contain exactly the two account keys with distinct, independently reviewed exact
IDs. Constructors validate and copy the map before any collection job; later
caller mutations cannot change the review. The map is attached only after the
source's account/owner/schema/sidecar checks and remains the same across the
before/after observations held by `acquire_approved_backup_review`.

This is a private operator binding, not an MCP argument or a new source read.
Missing, conflicting or non-SQLite account files fail rather than silently losing
the requested identity check. Existing callers that omit the optional map retain
schema-only verification. The constructor does not prove where the IDs came
from. Sixteen local collection/approved-session tests pass, including frozen
bindings, invalid-roster rejection before jobs and propagation across both backup
source observations. Final source attestation and recovery certification remain
unfinished.


Native run `47511199193` at `9868255` passed both architectures, including matching
synthetic device identities and foreign-binding rejection through the encrypted
archive reader and bounded worker. Collection propagation is a later change with
its own validation; this run does not prove a live identity or restored session.

The candidate archive result now reports a per-component integer
`device_identities_verified` count without including any identifier. The parent
worker requires that count to exactly match the requested private manifest,
including explicit zero when no identity was requested; missing, boolean or
incorrect counts fail. Thus an older schema-only report cannot satisfy a new
identity-bound request. Parent and worker must come from the same reviewed code
bundle. A manifest that requests the same device for both accounts is rejected.
The local backup suites passed 36 tests (one platform skip); the new report-counter
and duplicate-device checks still require native acceptance.


Native collection run `47511393609`, exact source
`1c531512ad83a59b794f3b3a1230075935654119`, passed both architectures. The executed
checks include copying the private reviewed device map before source jobs and
carrying the same values across both approved backup observations. The subsequent
explicit-result-count change is a separate run (`47511607478`) and remains pending.

### Remaining inventory gate

By default the archive reader verifies every requested file but permits additional
regular files. Therefore `required_content_verified` is not complete `/data`
coverage. A final recovery preflight must distinguish requested-content checks
from complete inventory verification: reject unreviewed data files, retain all
required sidecar absences, and compare the reviewed source roster across the
same held backup interval. Metadata outside `/data` needs its own binding; an
archive file-count equality alone cannot authenticate the source or certify all
restored directory ownership/modes. No unknown file should be silently ignored,
removed or added to a trusted exclusion list. The archive-side regular-file gate is now implemented as described below;
complete source enumeration and full restored-state verification remain unfinished.


## Explicit archive data-file coverage — candidate

Trusted low-level operator calls may set `require_data_coverage=True` in
`acquire_backup_review`, `verify_backup_in_worker` or `verify_backup_archive`.
`acquire_approved_backup_review` now requires this check: it defaults to true and
rejects any other value before opening the approved source session. A reviewed manifest is required. The option is a
strict boolean and follows the existing private worker request; it is not an MCP
parameter or authorization to collect new sources.

With this option, each regular archive member under `data/` must occur in that
component's reviewed manifest. A regular file named `data` is rejected. Existing
hash, missing-file, explicit absence, permissions, schema and identity checks
still apply. Any extra regular data file causes a generic failure without returning
its path or content. The acquisition path still removes its temporary archive on
failure. The result explicitly reports `data_file_coverage_verified`; parent and
acquisition code require the exact requested boolean, so missing or downgraded
evidence cannot satisfy a strict request. The low-level default false retains partial-manifest
review and makes no coverage claim. It is unavailable through the approved adapter.

This covers regular files in the archive's data namespace only. It does not prove
that the source roster was complete, certify empty directories/ownership, validate
metadata outside `data/`, perform a restore or authorize execution. Source roster
collection and final preflight must establish those other requirements separately;
`source_authenticated` and `recovery_verified` stay false.

Local backup suites passed 38 tests (one platform skip), and seven approved-source
session tests passed. Native fixtures now test exact coverage and an unexpected
file in each of Person A, Person B and gateway through both the encrypted reader
and bounded worker. Native run `47512071161` at `e22c953` passed on ARM64
and AMD64, including these cases.

Separately, native run `47511607478` at `62a789a` passed both architectures for
explicit device-identity result counts, worker evidence checks and duplicate-device
rejection. It predates the data-file coverage option.


## Recovery inventory revision 2 — candidate only

Source review found four persistent regular lock files omitted from revision 1.
The candidate now hashes and requires explicit present/absent evidence for
`cloud-maintenance/gate/owner.lock` on all components and, on each account,
`cloud-maintenance/invocations/owner.lock`, `cloud-media/ledger/owner.lock`, and
`cloud-media/supervisor.lock`. They remain optional because disabled features may
never have created them, but existing files are never ignored. A restored lock
file is not evidence of an active process or permission to resume an unknown write.

The first three locks belong to UID 65532. The media supervisor runs as root and
creates its root-owned lock inside the UID-65532 media directory. The private
source inventory explicitly declares `parent_owner: 65532` for that one file.
Collection still verifies the leaf owner, private permissions, single link,
no-follow traversal and stable content twice in the same held maintenance cycle.
This declaration only changes acceptable directory ownership for that path; it
does not relax the file owner or allow writable parent directories.

This changes the recovery manifest contract. Source and operator must ship from
the same reviewed revision-2 candidate; the published 0.1.35 / 0.0.13 recovery
runtime is not upgraded by an operator-only change. The protected-configuration
profile digest intentionally remains unchanged; it is not a recovery inventory
version. The client independently derives the exact full path set and rejects an
old response missing these lock entries. No fallback to partial coverage is allowed.
No runtime images or stable HA manifests were changed by this source update.

Local recovery tests: 51 run, 46 passed, five platform/root skips. A root-native
test exercises the actual mixed-UID directory/file layout, foreign leaf/parent
owners and writable parents; native run `47512660925` at `7ee7fd0` passed
on both ARM64 and AMD64, including that test.
Complete source enumeration, directory/GID restore verification and final recovery
certification remain open; `inventory_complete` and `recovery_verified` stay false.


## Recovery inventory revision 3 — explicit file groups

The next candidate adds expected numeric file groups to the reviewed catalog:
root-owned runtime files require GID 0, and service-owned files require GID 65532.
The source collector checks both UID and declared GID while hashing, without
changing either. Existing legacy files with different groups fail review and need
an explicit layout decision; ownership is never repaired during collection.
The parent-directory exception for the root media supervisor lock remains separate
from its root:root leaf identity.

Approved source aggregation now binds `gid` alongside `uid` for present files;
absent optional files retain only their absence marker. Archive verification
requires the declared numeric GID as well as content hash, UID and permissions.
Malformed GIDs (including booleans) are rejected. Optional explicit inventories
without a group retain their earlier behavior and make no group-coverage claim.
This is another matched runtime/operator candidate requirement, not an update to
published images or the live HA installation.

Local checks: recovery suite 52 tests (47 pass, five root/platform skips); backup
suite 38 tests (37 pass, one platform skip). Native encrypted-archive and bounded
worker fixtures test matching and mismatched groups; run `47512912989` at
`c746dda` passed both architectures, with the group-check markers confirmed.
These checks establish declared regular-file group matching only. Full source
coverage, restored directory owners/groups/modes and complete restore behavior
remain required before recovery certification.


## Separate recovery inventory binding

The candidate now derives `inventory_digest` from the exact recovery revision,
account, protected profile, file selection/ownership rules and SQLite selection.
It is separate from `profile_digest`: changing recovery requirements must be
observable even when protected configuration did not change. Canonical encoding
makes input dictionary order irrelevant.

Account recovery results include this digest. Both the source job owner and the
operator client require their independently derived expected digest, before
publishing or consuming a ready manifest. Responses missing it (including earlier
candidate contracts) or carrying a different value are rejected. Exact path and
fact validation still apply. There is no compatibility fallback and no automatic
retry, upgrade, deployment or permission change. Source and operator must be built
from matching reviewed code. This binding identifies an expected layout; it does
not authenticate actual deployed software or prove source completeness.

Local related recovery suites passed 95 tests with six platform skips. Tests cover
missing/mismatched result bindings at server and client, exact digest emission,
account separation, order stability and a changed recovery owner rule under an
unchanged protected-profile digest. Run `47513122034` at `7d4804e` passed
both architectures, including the digest-layout test. It predates source-tree
coverage; run `47513491220` at `c2e9f02` is validating that addition.


## Recovery inventory revision 4 — closed regular-file source coverage

The fixed account recovery source now requests a bounded metadata scan before
and after each of its two content-reading passes, within the same held maintenance
cycle. Every regular file encountered under that component's data root must be in
the reviewed file inventory. Unknown files are rejected before being read by the
roster scanner; no file is deleted, repaired or automatically added to the catalog.
Unlisted payloads, interrupted temporary configuration writes and other unexpected
regular files therefore block collection instead of disappearing from evidence.

Unix sockets are permitted only at explicitly listed runtime paths, with exact
UID/GID and mode 0600. The account catalog lists maintenance participant sockets,
observation status, media provider/RPC/archive and invocation datagrams. Gateway
lists only its observation status socket. Socket names and ownership rules are
part of the revision-4 inventory digest. A regular file at a socket path, an
unlisted socket, symlink, FIFO or other special object is rejected. No socket is
connected to or restored by this scan.

The traversal uses directory descriptors and no-follow opens, rejects different
filesystem devices and writable-by-others directories, and bounds the tree to
512 entries and depth 16. It verifies directory/object identity around traversal
and compares both complete metadata snapshots with each other and the file-read
passes. Existing hard wall/CPU/memory limits remain enforced by the private worker.
Known file hash/UID/GID/mode checks still run separately.

The result field `regular_file_coverage_verified` reports whether this explicit
check ran. Direct low-level collectors may omit `socket_inventory` for historical
partial selection, returning false. Fixed account sources always supply their
catalog. Worker, account source, job owner and client reject missing or downgraded
coverage evidence; they never promote partial selection to a complete roster.
This changes the private contract and requires matching new runtime/operator code.

Local related recovery suites: 100 tests, 94 pass, six platform skips. Added tests
cover extra files, unknown/wrong-type sockets, ownership/mode failures, links/FIFOs,
unsafe/deep directories, changes during hashing and evidence downgrade. The actual
Linux worker fixture now tests both clean-tree success and rejection of an extra
file. Native run `47513491220` at `c2e9f02` passed both architectures,
with source-tree and actual bounded-worker test execution confirmed.

This proves bounded observed regular-file coverage, not full restoration or
source authenticity. Empty directory metadata is observed for stability but is
not yet bound to restore requirements. Open unlinked payload descriptors need
independent process/maintenance evidence. `inventory_complete` and
`recovery_verified` remain false until those remaining requirements are satisfied.


## Approved backup path requires both coverage checks

`acquire_approved_backup_review` always requests exact archive regular-data-file
coverage. Omitting the keyword selects true; explicit false, numeric true and
other values are rejected before any source session or backup request. Low-level
partial-manifest inspection remains a separate API and cannot satisfy this path.

The approved adapter additionally requires the underlying acquisition result to
confirm source-content stability, required-content verification and archive data
coverage with strict true booleans. Only then does it return
`source_regular_file_coverage_verified: true`, reflecting the fixed approved
source/client chain's inventory-digest and source-tree checks. Both fresh source
observations remain inside the same approved hold session; partial or downgraded
results cannot be promoted. Temporary archive cleanup still precedes success.

Nine approved-session tests and 38 backup tests (one platform skip) pass locally,
including default enforcement, rejection before I/O and missing/false/numeric
coverage evidence. Run `47513648898` at `ee54ec9` passed both architectures;
the opt-out and downgraded-evidence tests executed successfully. The
result still has `recovery_verified: false`, `source_authenticated: false` and
`execution_authorized: false`; directory restore verification and trusted final
preflight remain necessary. No live backup access or new grant was performed.


## Recovery inventory revision 5 — source permission parity

Source file checks now match the archive permission rules: owner-read is required;
executable, set-ID and sticky bits are rejected; private files remain owner-only;
explicitly public files may retain public read permission only. This prevents a
root collector from accepting unreadable or special-mode source files that the
archive verifier would later reject. Collection never repairs permissions.

Traversed source directories must have owner read/search permission and must not
be group/world writable or have set-ID/sticky bits. These checks run both during
closed-tree scans and selected-file traversal, before content reads. Existing
root/service owner binding and no-follow/identity checks remain in effect. Revision
5 changes the recovery digest so an older source cannot satisfy the new contract.
This is safe-source validation, not exact restored-directory metadata binding.

The related recovery suite passed 104 tests, with six platform skips, and no
ResourceWarning on a rerun with warnings enabled. Tests compare source-file
acceptance against archive modes and verify unsafe parent rejection before reads
without chmod repair. A pre-existing unclosed read-only SQLite connection in an
invocation recovery test was identified with allocation tracing and explicitly
closed; no runtime change was needed for that warning. Native validation of the
permission changes passed both architectures in `47513905799` at `c280b4b`,
including file parity and pre-read parent rejection. No deployment, live access
or notifications occurred.


## Strict archive directory mode checks

When `require_data_coverage=True` (mandatory through the approved adapter), every
explicit archive directory at `data` or below it must have owner read/search
permission, no group/world write permission, and no set-ID/sticky bits. Directory
entries must have size zero. Unsafe directory metadata rejects the archive before
any restore; no content is extracted or chmod applied. Low-level partial archive
inspection retains its prior behavior and cannot certify directory safety.

This is a minimum permission check, not exact source-directory equality. Missing
explicit directory entries, directory UID/GID, empty-directory coverage and actual
restored ownership/modes remain to be bound and verified. The archive still does
not claim `recovery_verified` or `source_authenticated`.

The local backup suite passes 39 tests with one platform skip. Native fixtures
now exercise safe 0700/0755 and unsafe writable, set-ID/sticky and unsearchable
parents through both encrypted archive reader and bounded worker. New native
results passed on both architectures in `47514091105` at `85b3f32`; the
reader/worker mode-test markers were confirmed. No live backup or installation
was touched.


## Explicit exact directory manifest — verifier candidate

Trusted callers of `verify_backup_archive` and `verify_backup_in_worker` may now
supply `required_directories` together with strict regular-file coverage. The
private map has exactly Person A, Person B and gateway keys; each maps canonical
`data`/`data/...` paths to exact integer `uid`, `gid` and `mode` facts. The data root
and all directory ancestors must be declared. Inputs are copied, bounded to 512
total directory entries and checked against the existing safe-mode floor. These
are caller-reviewed requirements, not paths discovered by the archive itself.

Every explicit data-directory archive entry must match that component's map, with
no omitted or extra directories; empty directories count. File parents must be
present in the directory requirements, and a file cannot satisfy a directory
entry. UID/GID/mode mismatches reject otherwise identical bytes. The result reports
`directory_metadata_verified` and per-component `required_directories_verified`.
The worker checks strict boolean/count evidence against its private request;
missing, false or numeric-boolean evidence cannot satisfy a requested directory
check. Without a directory manifest, no exact directory claim is made.

Local backup suite: 42 tests, 41 pass, one platform skip. Native fixtures test
matching empty-directory metadata and wrong UID/GID/mode for each component,
plus missing/extra directories, through encrypted reader and bounded worker.
Run `47514814414` at `9880d95` passed both architectures; exact metadata and
missing/extra-directory test markers were confirmed.

The subsequent revision-6 integration below connects this verifier to source
directory capture and the approved acquisition adapter. That integration needs its
own native evidence; the verifier-only run does not prove it. Actual restored state,
source authenticity and final preflight remain separate requirements. All
recovery/execution authority flags remain false; no live files were collected.


## Recovery inventory revision 6 — source-to-archive directory snapshots

Stable closed-tree scans now return exact private `required_directories` facts,
including the data root and empty directories. Values come from observed stat
metadata (UID/GID/mode), not a guessed ownership map. Both scan passes and their
surrounding file reads must retain identical metadata. Partial low-level source
collection reports no directory map; fixed account sources always scan the tree.

A shared bounded validator enforces canonical data paths, complete ancestors,
strict numeric ownership and safe modes. Worker, source job and client contracts
include directory facts and reject missing maps or unobserved parents of present
files. Revision 6 changes the inventory digest; older candidates cannot satisfy
this response contract. The shared module is included in both generated runtime
variants and the operator package. Matched runtime/operator artifacts remain
required; no previously published image was rebuilt by this source change.

`RecoveryCollection(...)(include_directories=True)` returns the structured snapshot
`{required_files, required_directories}`. Approved sessions preserve their existing
hold continuity and now expose that form to `acquire_approved_backup_review`.
The approved adapter always requests directory snapshots; it cannot silently use
the older file-only selection. Low-level callers may still inspect file-only
manifests without claiming exact directory verification.

Acquisition validates and copies the first snapshot, passes its directory map to
the bounded archive worker, and requires an identical second fresh snapshot before
returning success. Changes to directory UID, GID, mode or empty-directory presence
reject otherwise identical file bytes. Missing directory-verification evidence
also fails. Temporary archive cleanup still precedes any successful result and
runs on failure. Only bounded counts/flags are returned to the administrator;
private directory paths/facts remain inside the source/worker protocol.

Local results: 106 related recovery tests (100 pass, six platform skips), 43 backup
tests (42 pass, one platform skip), and two operator packaging tests pass. Tests
cover actual root/empty-directory capture, directory-only mutation during hashing,
source/client parent validation, frozen approved snapshots, directory drift around
acquisition and cleanup on missing evidence. The Linux worker fixture also asserts
its actual returned root metadata. Integrated native run `47515432056` at `2c51470` passed both architectures;
source capture and frozen-snapshot acquisition tests executed successfully.

This verifies a source/backup metadata relationship, not an actual restoration.
Restored runtime startup, source/software authenticity, open-unlinked payload
cleanup and final trusted preflight still require evidence. Recovery and execution
flags remain false. No live collection, permission change or deployment occurred.


## Composed synthetic source/acquisition fixture

The pinned native archive suite now includes `backup_source_roundtrip_check.py`.
It creates isolated Person A/B/gateway trees with root-owned data roots and
UID/GID-65532 payload files and empty directories. Real maintenance gates remain
held; real source collection derives file hashes, ownership requirements and
exact directory snapshots. A synthetic encrypted HA-format archive contains those
bytes and metadata. The actual acquisition staging and bounded archive worker
verify it, then a second real source collection checks stability.

Only Supervisor metadata/download I/O is replaced with in-memory synthetic data.
No live HA endpoint, WhatsApp account, credential or owner approval is used.
Success must retain false authenticity/recovery/execution flags, return strict
coverage/directory evidence, and remove the staged encrypted copy. Separate runs
change only a directory mode or add an unreviewed file before the second snapshot;
both must fail and still clean staging. Original fixture payloads remain unchanged.

The fixture is syntax-checked and the 14 local acquisition tests pass. Actual
fixture execution requires the pinned Linux/root/SecureTar environment and is
verified on both architectures in `47515710328` at `bd9f56c`; the composed
success/drift/cleanup marker was confirmed in both logs. It composes the real
local collector/acquisition/worker path;
it does not establish live Supervisor transport, remote source authenticity,
actual restoration, or complete production recovery certification.


The separate payload auditor now excludes only exact known configuration, socket
and ledger paths rather than the entire ledger subtree. Unexpected named or
unlinked files within that subtree must be reported. Its Linux descriptor test is
verified in native runtime-UID run `47515969873` on both architectures.
This improves future cleanup evidence;
no physical live Pi audit or new cleanup certification has been performed.

## Isolated restoration fixture

The composed encrypted-archive fixture now materializes its own synthetic A/B
and gateway data into a separate temporary destination. It accepts only the exact
fixture members and types, creates files exclusively, and restores UID, GID and
mode, including the empty directory. The real source collector compares restored
content and directory facts with the original source. Altered restored bytes and
directory modes must produce a mismatch for each role; reverting those changes
must restore equality. Source data remains untouched, and the enclosing temporary
fixture removes both copies at exit.

This is test-only restoration of generated fixtures, not a production restore API,
HA Supervisor restore, or proof of durable WhatsApp/SQLite recovery. Production
`recovery_verified` and execution flags remain false. Syntax validation passed;
execution requires the pinned native Linux/root/SecureTar workflow.

The first restoration run `47516671579` failed in the fixture's outer-name
assertion: pinned SecureTar writes component names without `./`, while the manual
backup metadata member retains it. A local reproduction using SecureTar 2026.10.0
confirmed those exact names. The fixture now normalizes one optional leading
`./`, rejects duplicate normalized names and non-regular outer members, and still
requires exactly the generated fixture inventory. The restored payload round trip
passed locally with the current UID; root/service ownership and full source
comparison require the corrected native rerun. This was a fixture defect, not a
runtime or published-image change.


## Encrypted durable-state restoration without replay

A separate fixture now creates the actual maintenance, invocation and media
SQLite databases for both accounts, plus the gateway maintenance gate. It closes
the owners, writes a SecureTar v3 encrypted archive, restores only its own exact
fixture inventory into a new temporary directory, verifies contents and metadata,
and opens the restored databases through their real runtime classes.

The local pinned-SecureTar test passed: maintenance still refuses new work;
claimed invocations become unknown and cannot be claimed again; uncertain media
becomes `unknown_outcome`; successful media retains its receipt; identical retries
reuse the original job; neither job is dispatched again; foreign-account status
queries fail. This exercises durable-state semantics beyond byte equality. The
native workflow adds the same fixture under UID/GID 65532 on ARM64 and AMD64.

No WhatsApp connection, recipient, payload transfer or live backup participates.
This does not prove actual HA Supervisor restoration or authorize reconciliation,
rollout or new sends. Synthetic temporary copies are removed at fixture exit.

Native durable-state restore validation is running in `47517199169` at `4bd1117`.


Corrected isolated restore run `47516950742` at `82c84c5` passed both native
architectures. Both logs contain the restored bytes/ownership/modes/empty-directory
and drift-detection pass, followed by the composed source/archive/acquisition
success/drift/cleanup pass. Saved log: `/tmp/wa-isolated-restore-native-pass.log`.
The additional durable-state restore run `47517199169` remains in progress.


Both `Verify encrypted durable-state restore without replay` steps in
`47517199169` now completed successfully under UID/GID 65532. The broader native
workflow is still running; this is a pass for that exact restore step, not a claim
that the entire workflow has completed.


## Private recovery continuity binding

`ApprovedRecoveryCollection.binding_digest()` performs a fresh approved-hold
observation and returns a domain-separated SHA-256 binding of all three roles'
held cycles, protected state, parent runtime/approval/plan identities, independently
reviewed inventory digests and optional verified device bindings. It excludes
observation timestamps and transport nonces. Raw identifiers, paths and credentials
are not returned. Concurrent source collection is rejected.

The approved backup acquisition now checks this binding before and after its
existing single source session and returns `approved_source_binding_digest` only
when it is unchanged. Later trusted preflight can re-observe and compare it;
missing approval, revocation, replacement or layout drift must reject reuse.
This comparison does not independently prove source authenticity, complete
recovery or a continuously enforced host-wide barrier. Existing false authority
flags remain false; no new execution path is enabled. The field belongs to the
private operator result, not Dot's public tool schema.

Local dependency validation passed 42 tests covering approved collection, backup
acquisition, source collection/transport and operator packaging. The earlier
native durable-state run `47517199169` at `4bd1117` is terminal PASS on both
architectures; exact no-replay restore markers were confirmed in both logs at
`/tmp/wa-durable-restore-native-pass.log`. It predates this new continuity API.

## Fresh recheck before later maintenance decisions

`recheck_approved_backup_review` consumes a privately retained approved-acquisition
record and the same explicitly bound source, backup, location and component
versions. It first requires complete content/directory/source coverage, encrypted
archive verification and finished staging cleanup in that historical record.
Authority flags must still be false. It reads current approved holds, performs the
existing two-read Supervisor backup metadata review, and reads approved holds
again. Both hold bindings, protected backup metadata digest and byte count must
match. A single 30-second wall/monotonic budget covers these checks; clock reversal,
timeout, revocation or any mismatch fails closed with a redacted error.

The result labels the old payload hash `historical_archive_sha256` and explicitly
returns `archive_content_reverified=false`. Fresh metadata does not rehash the
stored archive, prove restoration, or authorize rollout. No password, download,
plaintext, staging file, backup creation or grant renewal is used. This is a
private continuity input for the still-unfinished final preflight, not an MCP tool
or a replacement for actual recovery/source-authenticity verification.

All 33 relevant local tests passed, covering changed backup size/digest/protection,
changed holds, incomplete records, deadline/clock reversal, existing acquisition
and metadata checks, and deterministic operator packaging.

## HA operator device identity binding

Trusted `initialize_operator` callers may now supply `recovery_device_jids`, an
exact map for Person A and Person B containing independently verified, distinct
WhatsApp device IDs. Values are validated through the same shared device-binding
validator and passed to `ApprovedRecoveryCollection`; no identity is discovered,
inferred from a contact name or copied between accounts. Providing identities
without bound recovery sources is rejected. Omitting them retains the existing
partial collector and does not establish device identity verification.

Both HA config-entry registration and asynchronous operator startup freeze this
map before yielding, so caller mutation cannot replace identities before reload
or deferred initialization. The collector also retains its own copy. These are
private trusted startup bindings, never HA config-entry data or Dot parameters;
no value is added to prompts, public Git configuration or error messages.

Fourteen local collector/packaging tests passed and modified fixtures compile.
The actual pinned HA fixtures now test constructor propagation, duplicate/missing
identity rejection, registration-time freezing and mutation while the HA executor
is waiting. Native results remain pending; this adds no live access or activation.

## Persisted reviewed devices and exact-file pin

`initialize_operator_recovery(..., device_jids=...)` now writes a version-2
root-private `recovery.json` and returns its SHA-256 pin. Its caller must retain
that pin separately in trusted installer state. The private file holds the same
three independently reviewed recovery endpoints/credentials plus the two reviewed
device identities. Provisioning validates inputs offline and never overwrites an
existing directory or discovers identities.

`load_operator_recovery_configuration(..., expected_digest=...)` checks the exact
file bytes against the retained pin before constructing clients. Version 2 without
a pin, wrong pins, malformed/duplicate devices, unsafe file metadata and changed
files fail closed. The original version-1 client-only loader remains supported;
it cannot silently load version 2 and discard its identity bindings.

HA operator startup accepts `recovery_digest` with its existing private recovery
directory/reviewed inputs. It forwards the checked saved identities to the source
collector and rejects competing explicit and persisted device mappings. A digest
without its recovery directory is rejected. Existing live files are not migrated,
replaced or read by this code change. The disabled review bootstrap remains
non-executable; final trusted production activation is still outstanding.

Local validation: 19 tests, 17 passed and two root-only persistence skips. Native
fixtures cover actual root-private provisioning/reload/change rejection and the
HA initializer wiring. No credentials or real identities are emitted in results.


HA identity startup native run `47518408244` at `401a031` passed on both
architectures. Actual Core lifecycle and entry-registration/reload markers were
confirmed in `/tmp/wa-device-startup-native-pass.log`. The full local suite at
`b776a76` passed 1,150 tests (1,069 passes, 81 platform skips) in 130.402 seconds;
log `/tmp/wa-recovery-startup-full-suite.log`. Pinned saved-configuration native
run `47518695854` remains active. No production activation is implied.

Combined setup version 2 now provisions the same pinned recovery configuration
and a private startup descriptor together with the existing providers. It checks
expected profile equality and cross-purpose token separation before writing.
The offline loader checks the fixed child path, descriptor stability, exact-file
pin and reviewed profiles before returning private clients/device bindings.
Review bootstrap authority remains disabled. See the version-2 schema in
[setup instructions](unified-cloud-setup.md#include-recovery-in-the-combined-provisioning-command).

HA operator startup now supports the combined providers directory directly through
`recovery_setup_directory`. It requires the typed preservation collector and
explicit other-provider tokens, derives all three expected recovery profiles from
that collector, and rejects conflicting direct configuration before invoking the
loader. The loaded device bindings reach the same approved recovery collection.
Local validation: 21 tests, 19 passes and two root-only skips; actual HA fixture
coverage verifies the profile/argument wiring and all conflicting-input cases.
Native validation is required before claiming the new startup path passed there.
