# Independent completion queue

The full objective remains production WhatsApp/cloud access for both accounts,
including supported tools, invocation routing, reliable media and cleanup. This
queue does not narrow completion to the existing pilots. No HA notifications;
no questions or blocked status while independent work remains.

## Current checkpoint

- Managed worker adoption native run `47534136057` passed both architectures;
  logs confirm actual replacement-process adoption and cleanup in
  `/tmp/wa-managed-worker-adoption-native-pass.log`.

- Generated A/B startup now accepts an explicit trusted resume factory, verifies
  the service's account/profile/runtime against the owned standby parent, owns
  listener start/cleanup and supplies copied backend settings, unchanged media
  configuration and the publisher replacement factory. The same replacement
  owner reaches polling and final cleanup. Default remains disabled; no HA option
  or private-file activation. Account build contexts include required resume
  modules. Ten generated-entrypoint tests, 32 resume tests, 14 standby request
  tests and three operator packaging tests pass locally; direct server binding
  validation passed in the TLS test. Gateway hook, provisioning/consent/evidence,
  new artifacts and live acceptance remain unfinished. Full local regression is
  running in session `11957`, output `/tmp/wa-account-resume-hook-full-suite.log`.
  Source `b18d60f` is pushed; native run `47534904520` was dispatched.

- Found that publisher startup transfers/closes the parent event socket, so a
  restart cannot reuse it. Added explicit one-use clean-stop replacement with
  saved configuration and exact old socket/directory identity checks. Rebind
  preserves ownership/mode; failure retains state and forbids retry. Actual child
  tests verify both accounts deliver after replacement, configuration mutation
  cannot leak in, changed paths/unclean exit deny, and failed startup is reaped.
  Eight publisher and nine generated-entrypoint tests pass locally. Added this
  publisher suite explicitly to native validation. Generated startup factory
  selection and complete resume listener wiring remain pending. Source `bd2f1fc`
  is pushed; native run `47534429213` was dispatched.
- Reserved startup native run `47533828336` passed both architectures; logs
  confirm start expiry/drain and partial failure tests in
  `/tmp/wa-reserved-worker-start-native-pass.log`.

- The optional managed parent loop now consumes the acknowledged start handoff,
  adopts replacement handles and monitors them. Final cleanup receives the same
  owned worker object and selects the new handles, automatically retaining failed
  startup uncertainty. Real-process A/B/gateway tests cover replacement shutdown
  and stop-after-reservation/before-start; no factory runs in the latter case.
  Local: 24 supervisor, 20 managed-runtime, nine generated-entrypoint tests pass;
  partial-failure cleanup through the new argument passed separately. An older
  standby test was changed from call-count mocking to a real stop event after its
  initial mock exhausted on the additional stop check. No production activation.
  Source `654a47c` is pushed; native run `47534136057` was dispatched.
- Resume listener lifecycle native run `47533511998` passed both architectures;
  logs confirm close-before-drain and running/held listener-loss coverage in
  `/tmp/wa-resume-listener-lifecycle-native-pass.log`.

- Reserved worker startup source `e43a83e` is pushed; native run `47533828336`
  was dispatched. No HA deployment or live permission change.
- Resume reconciliation native run `47533268584` passed both architectures.
  Logs confirm same-parent receipt recovery after operator reconstruction and
  invalid/unknown status handling: `/tmp/wa-resume-reconciliation-native-pass.log`.

- Added a one-use, five-second worker-start handoff after acknowledged controller
  reservation, plus an explicit owned-worker startup candidate. Configured local
  factories are invoked once; handles are retained before liveness checks. Partial
  failure drains and attempts known-worker cleanup without acknowledging clean
  supervision. Process tests cover A/B/gateway success, partial media startup,
  duplicate consumption, expiry/drain and lost acknowledgement. Local results:
  23 maintenance-supervisor, 20 managed-runtime and nine generated-entrypoint
  tests pass; the added lost-ack start denial also passed separately. Generated
  parents do not yet select these factories or enable this path. Process liveness
  does not prove WhatsApp health or cloud acceptance.
- Controller binding native run `47533117415` passed both architectures; logs
  confirm real inherited-pipe handler/retry coverage in
  `/tmp/wa-controller-resume-native-pass.log`.

- Full local regression at `3488508`: 1,255 tests, 1,167 passed, 88 platform skips,
  141.382 seconds, exit 0. Log: `/tmp/wa-resume-reconciliation-full-suite.log`.
  This predates the listener-lifecycle change, which separately passed 20 managed
  runtime and nine generated-entrypoint tests. Source `f1bb298` is pushed; native
  run `47533511998` was dispatched for that change.

- Private resume transport native run `47532930422` at `0ef0055` passed both
  architectures. Logs confirm the composed two-hop TLS reservation and exact
  receipt validation: `/tmp/wa-resume-transport-native-pass.log`.

- Added optional resume-listener ownership to managed parent polling/shutdown.
  Listener health is checked while running and held; shutdown closes it before
  drain/worker cleanup. Failed close still attempts cleanup but prevents clean
  worker acknowledgement and external owner release. All 20 local managed-runtime
  tests and nine generated-entrypoint tests pass. Generated parents still do
  not construct/pass the service; actual
  configured-worker restart and production activation remain unfinished.

- Added status-only reconciliation of an existing uncertain resume intent. Exact
  saved scope/request and fresh nonce are validated; no claim, preflight or resume
  delivery occurs. Recovery after operator reconstruction and consent revocation/
  expiry passes against the same parent receipt; foreign/mutated/unknown or lost
  responses preserve uncertainty. All 32 local resume tests pass. Parent boot loss
  and actual worker-state reconciliation remain unfinished; no live action added.
  Source `7c1d35f` is pushed; native run `47533268584` was dispatched. Operator
  packaging: three local passes. Full local regression completed successfully;
  see the newer checkpoint above for counts and source scope.

- Added opt-in `MaintenanceChild.resume_requests` binding the resume handler to
  the owned account/controller. Reads the actual held cycle around authorization
  and reserves through the same inherited pipe with one-second exchange bounds.
  Actual daemon tests cover Person A/B/gateway, exact retries/status and lost
  reservation acknowledgement: no replay, unknown ownership retained. All 21
  maintenance-supervisor tests pass locally. Source `4cd18aa` is pushed; native
  run `47533117415` was dispatched. Default startup remains disabled;
  no listener, worker startup, published-image update or live configuration change.

- Resume-authorization native run `47532405035` at `80018c5` passed both
  architectures; logs confirm the actual TLS callback, credential separation and
  nonce/digest/expiry checks: `/tmp/wa-resume-authorization-native-pass.log`.

- Added an explicitly constructed private parent resume HTTPS transport and
  runtime-pinned client. A composed two-hop TLS test verifies durable intent,
  independent consent callback, one reservation, status and identical retry.
  Wrong credentials, foreign request scope, altered response scope/nonce/flags
  and late replies are denied without automatic retry. Local resume suite:
  29 passes; operator/integration packaging: four passes. Included in packaging
  and the native workflow test loop. Source `0ef0055` is pushed; native run
  `47532930422` is running.
  Production listener ownership/provisioning, real held-state evidence and worker
  startup remain unfinished; this does not enable live resume or WhatsApp access.
- Native reader run `47532153822` and parent-handler run `47531907784` passed
  both architectures. Logs retained in `/tmp/wa-resume-reader-native-pass.log`
  and `/tmp/wa-parent-resume-native-pass.log`. These are synthetic checks,
  not production acceptance.

- Added explicitly constructed resume-consent RPC/server/client with a distinct
  HTTPS path, pinned CA, separate credentials and fresh nonce/request digest.
  Real loopback TLS authorization passes while the dispatch lock is held; wrong
  credentials, standby-shaped requests, altered replies, expiry, revocation and
  closed RPC deny access. Local resume suite: 26 passes; packaging: seven passes.
  No production registration, provisioning or parent startup; callback lifecycle
  and complete production evidence remain unfinished.
  Source `80018c5` is pushed; native run `47532405035` is active.
- Receipt-pinning native run `47531655734` at `8d18f00` passed both architectures.
  Logs confirm request-mutation and immediate-pre-send expiry regressions:
  `/tmp/wa-resume-receipt-pin-native-pass.log`.
- Added an independent read-only resume consent/claim reader, reusing private
  file/owner checks without acquiring the operator application lock. Requires
  exact active proposal, committed claimed intent and verified installation.
  Composed callback-thread test passes while dispatch holds its lock; database
  bytes remain unchanged. Local resume suite: 23 passes; packaging: seven passes.
  Canonicalized a Mac temporary test path after initial fixture rejection; no
  production path checks weakened. No callback transport or live wiring enabled.
  Source `8ad79ce` is pushed; native run `47532153822` is active.
- Native held-cycle run `47531304236` and original resume-dispatch run
  `47531553814` passed both architectures. Logs confirm lost-cycle-response
  handling and commit-before-send/revocation checks:
  `/tmp/wa-held-cycle-native-pass.log`, `/tmp/wa-resume-dispatch-native-pass.log`.
  The later receipt-pinning fix and parent handler have separate pending runs.
- Added an unregistered parent-local resume handler with exact scope/token checks,
  held-cycle checks around explicit authorization, a five-second processing budget
  and one reservation per parent instance. Ambiguous reservation stays unknown;
  repeats/status do not release again. A composed dispatcher/committed-intent/
  handler test passed with synthetic authorization/reservation providers. Local
  suites: 17 resume, five parent-handler and seven packaging tests passed.
  No listener or generated-parent activation; real authorization, fresh evidence,
  parent lifecycle and worker startup remain incomplete.
  Source `8de4aa8` is pushed; native run `47531907784` is active.
- Corrected resume receipt validation to freeze expected scope before transport
  I/O. A provider-mutated request can no longer redefine accepted account/runtime/
  nonce. Added final consent check immediately before transport; expiry retains
  the claim as unknown without sending. All 16 resume tests passed locally,
  including both regressions. No live provider or endpoint is enabled.
  Source `8d18f00` is pushed; native run `47531655734` is active.
- Added a single-attempt resume dispatcher composing separate consent and durable
  intents with trusted fresh preflight/request providers. Checks bracket commit;
  replies bind every scope field and nonce. Timeout/mismatch remains unknown, and
  retries call neither provider. All 14 resume tests plus seven packaging tests
  passed locally. Only synthetic providers tested: production evidence, private
  parent transport/authentication, reconciliation and HA wiring remain unfinished.
  Source `4386f9e` is pushed; native run `47531553814` is active.
- Resume intent native run `47531020947` at `66f5f1e` passed ARM64/AMD64;
  both logs confirm process-loss no-replay and post-commit revocation handling:
  `/tmp/wa-resume-intent-native-pass.log`. Cycle-query run `47531304236` is active.
- Added opt-in private held-cycle inspection over the inherited parent pipe,
  providing the exact resume target without guessing from protected digests.
  Reads require stopped held state, do not release/reserve, and retain uncertainty
  on lost responses. Actual subprocess tests cover all roles, repeated reads,
  subsequent changed cycle, default denial and lost-response shutdown. Supervisor
  suite: 20 passes; daemon: ten passes/one skip. Production proposal/evidence and
  parent integration remain incomplete; nothing is exposed through HA or Dot.
  Source `d1f9c97` is pushed; native run `47531304236` is active.
- Resume-consent native run `47530805880` at `c22e4bd` passed both architectures;
  logs confirm separation from maintenance consent and fractional/invalid clock
  rejection: `/tmp/wa-resume-consent-native-pass.log`. Intent run `47531020947`
  remains active.
- Added the private resume intent ledger: exact account/runtime/cycle and proposal
  binding, commit before delivery, no fresh claim on retries, claimed-to-unknown
  reconstruction and blocking unresolved earlier intents. Separate consent and
  verified installation observations are required; post-commit revocation retains
  uncertainty. Four focused tests and seven package tests passed locally.
  No transport, HA action or live delivery is enabled; current evidence checks,
  receipt validation and owning-parent integration remain incomplete.
  Source `66f5f1e` is pushed; native run `47531020947` is active.
- Added a distinct durable resume-consent library, bundled but not exposed or
  connected to dispatch. Exact plan/account/profile/runtime/cycle/evidence/window
  binding is separate from maintenance consent; revocation persists and retries
  cannot change scope/actor or renew expiry. Five focused tests and seven package
  tests passed locally. Fresh runtime/evidence validation and authenticated
  recording/delivery integration remain unfinished. No live authorization.
  Source `c22e4bd` is pushed; native run `47530805880` is active.
- Lost-ack native run `47530296858` at `1e0e39e` passed both architectures.
  Both logs confirm no replay and retained unknown runtime after actual-process
  acknowledgement loss: `/tmp/wa-lost-restart-ack-native-pass.log`.
- Full local regression at `3675568` passed: 1,216 tests, 1,128 passes, 88
  platform skips, 135.818 seconds, exit 0. Includes the lost-ack fix; log:
  `/tmp/wa-reviewed-restart-full-suite.log`. The following commit only updates
  the resume integration plan; no live services were used.
- Parent-pipe restart native run `47530093036` at `b34372e` passed ARM64 and
  AMD64. Logs confirm all-role actual-pipe reservation, default-disabled startup
  and malformed/out-of-order command rejection:
  `/tmp/wa-parent-pipe-restart-native-pass.log`. Lost-ack native run `47530296858`
  remains active; do not infer that later result from this pass.
- The main plan now specifies the remaining distinct resume consent, durable
  intent, fresh evidence, owning-parent worker startup, reconciliation and
  post-resume cloud acceptance sequence. This is unfinished implementation,
  not authorization to enable the new local primitives.
- Fixed restart-acknowledgement uncertainty: the parent helper latches uncertainty
  before writing and clears it only after the exact acknowledgement. Failed
  delivery/ack blocks replay and subsequent control commands, leaving shutdown
  available. Real subprocess lost-ack test confirms one new reservation retained
  as unknown and closed admission after shutdown/reopen. All 19 supervisor tests
  passed locally; source remains opt-in and unconnected to live parents.
  Source `1e0e39e` is pushed; native run `47530296858` is active.
- Native atomic release run `47529822793` at `8378b0b` passed ARM64/AMD64;
  logs confirm atomic rollback, crash closure and controller ownership tests:
  `/tmp/wa-atomic-restart-native-pass.log`.
- Parent callback command native run `47529622686` at `a78287b` passed both
  architectures; logs confirm all-role stdin preparation without activation:
  `/tmp/wa-parent-callback-command-native-pass.log`.
- Added opt-in reviewed restart reservation over the inherited parent pipe.
  Default startup remains disabled. Ordered held-state commands are bounded and
  acknowledgement resets phase flags; the controller starts no worker. Real
  subprocess tests passed all three roles and subsequent clean hold. Supervisor
  suite: 18 passes; final daemon suite: ten passes/one skip including malformed
  command rejection. Native run `47530093036` at `b34372e` is active.
  Generated parents do not opt in; approval/evidence,
  worker-start and health wiring remain incomplete. No live release endpoint.
- Added atomic reviewed gate release plus next supervised-runtime reservation,
  and a trusted controller method requiring stopped held state. Failed database
  mutation rolls back release and reservation together; owner loss makes the new
  reservation unknown and recloses admission. Gate/controller local tests: 42
  passed (one test typo corrected before the final run). No RPC, daemon, HA or
  Dot exposure; approval/evidence and parent lifecycle wiring still unfinished.
  Source `8378b0b` is pushed; native run `47529822793` is active.
- Composed version-2 private TLS native run `47529221233` at `b12452d` passed
  both architectures. Both logs confirm real private provider preparation and
  selected reload with sockets prohibited:
  `/tmp/wa-composed-maintenance-tls-native-pass.log`.
- Added stdin-only parent callback provisioning to the existing runtime module,
  covering Person A, Person B and gateway without manual Python calls. It uses
  existing account-bound private services, writes exclusively, emits redacted
  status and never restarts or activates. Local checks: two boundary tests and
  seven package tests passed; 22 root/TLS tests skipped. Added native all-role
  command test with sockets prohibited and repeat-write rejection. Published
  images and prepared operator artifacts have not been changed/replaced. Source
  `a78287b` is pushed; native command validation is active as `47529622686`.
- Packaged HA entry native run `47528890532` at `07741c0` passed ARM64 and
  AMD64. Both logs explicitly confirm invalid-selection rejection with no
  fallback or provider calls: `/tmp/wa-packaged-selection-denial-native-pass.log`.
  Prepared `559072d` ZIPs contain the same implementation (documentation-only
  difference); their artifact note now records this native evidence. Additional
  composed-TLS run `47529221233` remains active. Nothing has been installed.
- Grouped standby provisioning native run `47528777042` at `2e9e2af` passed
  ARM64 and AMD64. Logs confirm real TLS provisioning with sockets prohibited,
  account/profile bindings and distinct-token rejection, plus version-2 derived
  path validation: `/tmp/wa-grouped-standby-native-pass.log`. Packaged entry run
  `47528890532` and composed TLS run `47529221233` remain active. This proves
  offline candidate provisioning, not deployment, parent callback distribution,
  approved resume or production WhatsApp acceptance.
- Added a composed native TLS test for the complete version-2 preparation input,
  actual private callback/parent provisioning, pinned selection reload and real
  client reconstruction. It prohibits all sockets and verifies unchanged consent
  and exact expiry. Local bootstrap run: 14 passes, this native test skipped;
  native run `47529221233` at `b12452d` is active. No live calls or permissions.
- Prepared fresh uninstalled operator/integration artifacts from clean source
  `559072d`, replacing neither the old frozen files nor live installation.
  Both rebuild deterministically; every manifest hash and bounded integration
  archive verification passed. Exact paths/hashes are in
  `docs/cloud-operator-artifacts.md`. Native runs `47528777042` and `47528890532`
  remain active; artifact preparation does not establish their success.
- Added an actual packaged HA entry-manager negative test: a present invalid
  maintenance selection fails setup, owns no runtime/panel and calls no provider;
  explicit fixture removal restores disabled review. Syntax checked locally;
  native execution running as `47528890532` at `07741c0` (HA is not installed in
  the local test environment). Existing grouped-provider run was rechecked and
  remains active on both architectures; no run was restarted.
- Preparation command native run `47528441287` at `0171e80` passed both
  architectures. Logs confirm private selection and retained-partial-state tests:
  `/tmp/wa-maintenance-command-native-pass.log`. Grouped provider run `47528777042`
  remains active and is separate evidence.
- Maintenance preparation version 2 now provisions all three operator callback
  and parent bindings from explicit private inputs, deriving profiles from the
  pinned original inspection. It requires distinct tokens/addresses, performs no
  network I/O or consent, and retains partial state for review. Fourteen local
  bootstrap tests and seven packaging tests passed. A real root/TLS offline
  provisioning test was added to the existing native standby suite. Source
  `2e9e2af` is pushed; native run `47528777042` is active. No deployment.
- HA entry selection native run `47528265295` at `fe0ec1c` passed both
  architectures. Logs confirm selection/pin tests:
  `/tmp/wa-maintenance-selection-native-pass.log`. The preparation-command run
  `47528441287` remains active; do not infer its outcome from this earlier run.
- Added a packaged stdin-only maintenance preparation command, combining the
  private record and selection APIs without manual Python-object wiring. It
  preserves exact proposals, outputs no private details, records no consent and
  retains partial records for explicit review. Thirteen bootstrap/preparation
  and six packaging tests passed locally. Full regression passed: 1,200 tests,
  1,115 passes and 85 platform skips in 132.646 seconds, exit 0. Log:
  `/tmp/wa-maintenance-selection-full-suite.log`; this run
  started before the command was added, so command coverage is the focused run.
  Source `0171e80` is pushed and native validation is running as `47528441287`.
  An additional extracted-package subprocess test passed: the command runs
  outside the checkout, rejects invalid input and emits only redacted JSON.
- HA entry startup now reads an optional private `maintenance-selection.json`.
  Explicit trusted selection pins both the review bootstrap and maintenance
  record; absence retains disabled review, while invalid/stale/non-private
  selection fails without fallback. It preserves the stored window and writes
  no consent. Ten bootstrap and six package tests passed locally. Native HA
  validation of this loader change is running as `47528265295` at `fe0ec1c`.
  No deployment or live access.
- Native runs `47527432499` (shared preservation startup) and `47527797389`
  (private maintenance configuration) passed both architectures. Relevant test
  markers are present in `/tmp/wa-shared-preservation-native-pass.log` and
  `/tmp/wa-private-maintenance-native-pass.log`. Earlier pending entries below
  are historical. Provider provisioning and approved resume remain unfinished.
- Private maintenance configuration can now be written exclusively and loaded
  under a separate hash pin. It retains an exact approval proposal/window,
  validates the saved plan and both inspection pins, derives installed backup
  bindings, and supplies explicit maintenance initializer kwargs. It records no
  consent, never refreshes expiry, leaves the review bootstrap disabled and does
  no network I/O. Eleven local bootstrap/build tests passed. Automatic HA entry
  selection, provider provisioning and approved resume remain unfinished.
  Source `a8b4dde` is pushed; native validation is running as `47527797389`.
- Executor evidence native run `47527062942` at `c2def23` passed both architectures;
  logs confirm missing/stale/foreign evidence rejection. Log:
  `/tmp/wa-executor-evidence-native-pass.log`.
- Explicit HA executor run `47527236827` at `69e27a8` passed ARM64 and AMD64.
  Both logs confirm actual HA startup wiring and the newly included standalone
  executor held-readiness sequence, preserving preflight and false cloud
  acceptance: `/tmp/wa-explicit-ha-executor-native-pass.log`.
- Maintenance startup now reuses the inspection-owned preservation collector for
  recovery when omitted, rejecting a competing object. This removes duplicate
  object wiring for persisted activation and binds backup/inspection to the same
  sources. Native HA fixture now omits the object and asserts exact shared
  ownership; its result is pending. No runtime source was queried or changed.
  Compilation and 23 local inspection/build tests passed. Source `196d38e` is
  pushed; native validation is running as `47527432499`.
- Native approved custody run `47526798451` at `b7cb9f4` passed ARM64 and AMD64;
  both logs confirm hold bracketing and changed-custody rejection. Log:
  `/tmp/wa-approved-custody-native-pass.log`.
- Trusted HA startup now has explicit `maintenance_executor=True` selection,
  requiring `observe=None`, `preflight=None` and all owned maintenance providers.
  It binds both executor interfaces to the same verified-evidence adapter and
  live controller dispatcher map; default custom-provider behavior is preserved.
  Focused regression passed 37 tests; native startup assertions added but pending.
  Source `69e27a8` is pushed; native validation is running as `47527236827`.
- Corrected HA lifecycle run `47526600500` at `8481cf6` passed ARM64 and AMD64.
  Both logs confirm real HA replacement-provider wiring without startup writes,
  plus journal maintenance-readiness validation. Log:
  `/tmp/wa-corrected-ha-replacement-native-pass.log`.
- Coverage correction: that workflow did not include the standalone
  `test_cloud_rollout_executor.py` module. Its held-mode sequence was locally
  tested, but earlier native green runs do not prove it. The module is now
  explicitly included in native validation alongside the controller tests.
- `ApprovedMaintenanceExecutorEvidence` now converts complete fresh approved
  custody/backup/configuration evidence into the executor's preflight and held
  observation interfaces. It rejects stale/incomplete evidence, foreign recovery
  references, artifact/configuration drift and enabled automatic updates, and
  rechecks consent before returning. It does not re-download archive bytes or
  claim a physical HA restore/live WhatsApp health. Focused regression passed 64
  tests. Production initializer wiring remains unfinished; no deployment.
  Source `c2def23` is pushed; native validation is running as `47527062942`.
- Current parent custody is now checked around backup/configuration continuity
  for all three roles, bound to exact journal/consent/approval, phase profiles and
  original-versus-replacement runtimes. Changed holds or approval deny the read;
  the combined operation has a wall/monotonic budget and returns no execution
  authority. Focused regression passed 54 tests; the 19-test inspection module
  was rerun after adding clock-regression checks. Final preflight adapter remains
  unfinished.
  Source `b7cb9f4` is pushed; native validation is running as `47526798451`.
- Native run `47526439312` at `a176f1b` failed with the same unmocked synthetic
  provider initialization issue as `47526227506`, before readiness validation
  completed. It does not establish a native pass. Corrected run `47526600500`
  remains active. Log: `/tmp/wa-readiness-inherited-fixture-failure.log`.
- Native HA lifecycle run `47526227506` at `b5e4858` failed on both architectures
  in the new replacement-wiring fixture: that fixture left private provider
  loaders unmocked and attempted to open synthetic `/private/...` paths. The
  initializer denied startup; no replacement lifecycle pass is claimed. The
  fixture now scopes synthetic providers around construction, matching the
  earlier inspection fixture. Compilation and 17 focused controller/build tests
  passed locally; the corrected native HA fixture still requires execution.
  Failure log: `/tmp/wa-ha-replacement-wiring-failure.log`.
  Corrected source `8481cf6` is pushed; native run `47526600500` is pending.
- Integrated all-role replacement control-path run `47525973200` at `a7ccca9`
  passed ARM64 and AMD64. Both logs confirm the full synthetic identity,
  callback and durable dispatch round trip without duplicate requests. Log:
  `/tmp/wa-integrated-replacement-native-pass.log`.
- Private rollout observations now explicitly distinguish maintenance readiness
  from live `healthy` evidence. Exact held-mode fields preserve artifact/config
  checks and existing executor approval/backup/quiescence gates, without claiming
  WhatsApp connection health or cloud acceptance. Focused regression passed 58
  tests, including all-role synthetic execution and blocked non-quiescent work.
  Final trusted observation/preflight construction and approved resume remain
  unfinished; no live observation schema or scope was changed.
  Source `a176f1b` is pushed; native validation is running as `47526439312`.
- Native configuration preservation run `47525802147` at `5777edc` passed ARM64
  and AMD64; both logs confirm the continuity test with per-role configuration
  drift rejection. Log: `/tmp/wa-config-preservation-native-pass.log`.
- Candidate HA startup now binds replacement preparation into the existing
  standby action when backup, paired inspection, callbacks and original clients
  are all configured. The controller retains one prepared dispatcher per updated
  role, avoids re-preparation/resending, and stops after preparation failure.
  Focused controller/inspection/build regression passed 35 tests. Added a native
  HA lifecycle fixture for binding/frozen-client/no-startup-write verification;
  this fixture is pending execution. Final executor preflight remains unfinished.
  Source `b5e4858` is pushed; native validation is running as `47526227506`.
- Native preparation run `47525673187` at `81dd783` passed ARM64 and AMD64;
  both logs confirm preparation composes evidence/callback/durable-dispatch
  without sending. Log: `/tmp/wa-replacement-preparation-native-pass.log`.
- Integrated synthetic replacement flow now covers all three roles using real
  private journal/consent, parent identity protocol, callback TLS listeners,
  phase-bound preparation and durable dispatch/reconciliation. Each replacement
  sends once despite a retry; held evidence is denied after revocation. The
  17-test authorization module passed. Image/archive continuity is explicitly
  stubbed in this composition fixture, so it proves the control path only, not
  live HA replacement, archive integrity or complete rollout acceptance.
  Source `a7ccca9` is pushed; native validation is running as `47525973200`.
- Callback handoff native run `47525443820` at `92f8493` passed ARM64 and AMD64.
  Both logs confirm listener retention/new-intent requirements and rejection of
  in-flight old-reader results: `/tmp/wa-callback-handoff-native-pass.log`.
- Closed a preservation gap in composed continuity: fresh configuration digests
  now must match the approved journal for all three components, in addition to
  the existing account-file/backup checks. Replacement preparation requires that
  result. Focused regression passed 44 tests, including per-role configuration
  drift rejection. Live settings were not read or changed.
  Source `5777edc` is pushed; native validation is running as `47525802147`.
- Native approved replacement inspection run `47525234760` at `26a5c43` passed
  ARM64 and AMD64; both logs confirm original client/phase binding and late
  consent checks. Log: `/tmp/wa-approved-replacement-native-pass.log`.
- Candidate replacement standby preparation now composes backup continuity,
  phase-bound identity inspection and callback handoff, returning the existing
  durable dispatcher without sending a request or creating an intent. It checks
  the same journal file/approval and a common freshness budget. The focused
  regression passed 52 tests. HA action/executor wiring remains unfinished.
  Source `81dd783` is pushed; native validation is running as `47525673187`.
  The 18-test inspection module passed again after adding the common monotonic
  budget. No live requests, deployments, grants or notifications were made.
- Native replacement identity run `47525116623` at `fd7c93f` passed ARM64 and
  AMD64. Logs confirm all-role old-pin preservation, same-boot denial and
  mid-read restart rejection: `/tmp/wa-replacement-identity-native-pass.log`.
- Candidate callback handoff now retains listeners and credentials while moving
  one reader to a verified replacement identity. Journal/account/approval remain
  fixed; in-flight old-reader results are discarded. A new committed intent and
  active consent are still necessary. Focused transport, authorization,
  inspection and packaging regression passed 50 tests, with a nonfatal SQLite
  ResourceWarning. Final lifecycle/executor wiring remains unfinished.
  Source `92f8493` is pushed; native run `47525443820` is pending. The 16-test
  authorization module also passed after adding foreign-approval rejection.
- Composed continuity native run `47524687416` at `673bdc7` passed ARM64 and
  AMD64; both logs explicitly confirm metadata bracketing, drift and expiry
  rejection. Log: `/tmp/wa-composed-continuity-native-pass.log`.
- Replacement-parent inspection is now bound to the backup source's original
  client, journal, consent and approval. Target profiles come from the reviewed
  descriptor. Only verify/verified phases or explicit current unknown-job
  reconciliation permit identity reads; consent is checked again afterward.
  No journal mutation or standby dispatch occurs. This is still read evidence;
  approved custody and executor wiring remain unfinished.
  Source `26a5c43` passed 46 focused tests (a nonfatal SQLite ResourceWarning
  remains); native validation is running as `47525234760`.
- Explicit replacement-parent identity inspection is implemented without
  rebinding the old client. It reuses endpoint/trust/credentials, requires the
  caller's exact prior boot pin, and pins a distinct replacement across two
  identity reads. Same-boot and mid-read restart checks reject; all three roles
  are covered, with no standby event or authorization callback. The 14-test
  standby transport module passed locally. Final approved custody integration
  remains unfinished; this API alone does not permit updates or writes.
  Source `fd7c93f` passed 32 focused transport/dispatch/build tests (one existing
  nonfatal SQLite ResourceWarning). Native validation is running as
  `47525116623`; do not infer a pass before checking its terminal result.
- Native run `47524298631` at `bbd5269` passed ARM64 and AMD64; both logs
  explicitly confirm backup-bound held comparison, journal binding and late
  consent rejection. Log: `/tmp/wa-backup-held-native-pass.log`.
- Native run `47524502039` at `cb613d7` passed both architectures; both logs
  confirm metadata-only checks avoid retired parents, retain the original
  selection and reject revoked consent. Log:
  `/tmp/wa-metadata-continuity-native-pass.log`.
- Full local regression at `4a587a0` passed: **1,183 tests**, 1,098 passes,
  85 platform-specific skips, 128.982 seconds. Log:
  `/tmp/wa-composed-continuity-full-suite.log`. Native composed-check run
  `47524687416` subsequently passed both architectures, as recorded above.
- Candidate composed backup/held inspection now brackets the held-state read
  with metadata-only rechecks, uses one wall/monotonic freshness budget and
  rejects late revocation or changed private evidence. Local focused regression:
  58 tests passed; no authority is promoted. Replacement-parent custody and
  final source authentication remain required before executor integration.
  Source `673bdc7` is pushed; native validation handle `47524687416` is pending.
  The focused 16-test inspection module was rerun after adding monotonic-budget
  coverage and passed. Earlier native handles `47524298631` and `47524502039`
  were still running at this checkpoint; no terminal result is inferred.
- Backup metadata continuity can now be checked after a planned parent
  replacement without querying the retired parent. The operation preserves its
  original backup selection, consent gate, single-call ownership and shutdown
  draining. It explicitly does not verify current holds or grant execution.
  Local focused regression: 58 tests passed, including changed metadata/size,
  missing coverage evidence, original-parent isolation and revoked consent.
  Final preflight still needs the separate custody and held-state composition.
  Source `cb613d7` is pushed; native ARM64/AMD64 validation is running as
  `47524502039`. Do not count this run as passed until its terminal result and
  relevant test markers are checked.
- Held-maintenance inspection at `521597e` passed native run `47523499595`
  on ARM64 and AMD64. Logs confirm explicit held-mode image/state inspection
  without calling the stopped backend, and rejection without hold bindings.
  Local log: `/tmp/wa-held-inspection-native-pass.log`.
- Candidate backup-bound held inspection now compares fresh cycle, protected
  state and inventory digests against the private backup baseline, binds both
  operations to one journal, and rechecks consent after inspection. It does
  not grant execution authority or replace final custody/metadata preflight.
  The focused local regression covers drift, foreign journals and revocation.
  All 42 focused tests passed at `bbd5269`; native ARM64/AMD64 validation is
  running as `47524298631` (not yet accepted). Private-baseline source `1a188b3`
  passed both architectures in `47523881871`; logs confirm the detached private
  binding record omits parent/device identifiers. Log:
  `/tmp/wa-backup-baseline-native-pass.log`.
- Latest operator work (uninstalled): asynchronous backup review/status and
  cancellation, internal backup continuity checks, and journal-derived mixed
  original/target inspection are implemented. Native runs `47521462371`,
  `47521726455`, `47522036959`, `47522421560` passed both architectures.
- Paired original/target descriptor restart run `47522625940` at `a389bef`
  passed both architectures; actual HA restart and changed-pin rejection markers
  were confirmed. It preserves disabled/expired review approval.
- Unified private setup of both descriptors is implemented at `ea36d1e` and
  passed native validation in `47522907997` on both architectures. Logs explicitly
  confirm root-private combined target provisioning, paired reload and partial
  second-descriptor failure without a bootstrap.
- Remaining independent integration: bind authenticated source, backup continuity,
  maintenance cycles and current image/health observations into final preflight;
  handle uncertain replacement outcomes without resend; provision activation
  configuration and prepare final reviewed bundles. Existing tests and historical
  pilots do not prove those unfinished paths. External live acceptance remains
  exactly as described below; all earlier live grants remain expired.

- Coverage correction: native runs `47519582902` and `47519765179` passed
  their configured checks, but omitted `test_provision_cloud_setup.py`.
  The latter verified the HA initializer's combined-loader wiring on both
  architectures; neither establishes the new version-2 root provisioning cases.
  A dedicated root-private setup step now runs all eight setup tests with a
  runner-generated synthetic TLS fixture. Native run `47520495720` at `a158db7`
  passed both architectures. Logs explicitly show all eight setup tests passing,
  including all three new root-private version-2 recovery cases, without skips.
  Local focused regression: 17 tests, nine passes and eight root-only skips.
- Published and registry-verified: accounts **0.1.36**, gateway **0.0.14**, frozen
  source `8e20563`; [artifact record](cloud-candidate-0.1.36.md). Not installed.
- Native encrypted restoration of files/metadata passed `47516950742` on both
  architectures. Native actual maintenance/invocation/media database restoration
  without replay passed `47517199169`, including service-UID execution.
- The private approved-source continuity binding passed `47517838405`; fresh
  backup metadata/hold rechecks passed `47518117928`, both architectures.
- HA startup now carries and freezes independently reviewed device identities.
  Native validation `47518408244` at `401a031` passed both architectures;
  actual HA lifecycle and entry-reload markers were confirmed in both logs.
- Source `b776a76` adds pinned version-2 private recovery configuration and restart
  loading of those identities. Local checks: 19 tests, 17 passes, two root skips.
  Native persistence/HA validation `47518695854` passed both architectures,
  including actual root-private reload and HA initializer checks.
- The tested operator and integration ZIPs are prepared and manifest-verified;
  [frozen source, hashes and rebuild instructions](cloud-operator-artifacts.md).
  Neither artifact has been installed or provisioned.
- The full local suite at `b776a76` passed: **1,150 tests**, 1,069 passes and
  81 platform skips, 130.402 seconds, exit zero. Log:
  `/tmp/wa-recovery-startup-full-suite.log`.

## Engineering and external dependencies

The next source change connects a server-bound asynchronous backup-copy review
to the HA operator lifecycle and owner-only `backup_review` command, with admin
`backup_status`. Consent expiry/revocation cancels acquisition; shutdown joins
the real worker before closing the journal. Duplicate starts do not repeat the
read, and advance/reconcile/standby are held while it runs. Reviewed backup slug,
installed versions and account bindings must match the proposal. Local operation,
controller and packaging checks: 21 passes; frontend coordinator: 14 passes.
Native integration run `47521090711` at `25d518d` passed both architectures;
its HA backup-operation lifecycle marker and operation test module are present
in the logs. This verifies synthetic acquisition, not a live HA backup read.
No credentials enter browser arguments or public status. Success remains
historical copy evidence with recovery/execution flags false. The private result
is memory-only; restart never resumes acquisition or assumes prior success.
Panel controls and scope-bound client status validation are now implemented.
Focused Python checks: 24 passes; coordinator checks: 17 passes. Synthetic
desktop/mobile visual checks passed at 1280/390 px, including running-state update
blocking, available revocation and verified-copy text. The isolated browser and
loopback fixture server were closed after testing. Native validation of these
latest panel/status changes passed separately as `47521462371` at `0d4368e`
on both architectures. Logs include scoped backup client cases, HA owner/schema
denials and the bound backup-operation lifecycle marker.
Remaining integration: trusted startup configuration provisioning,
fresh final preflight and production acceptance. This does not enable rollout.

The backup operation now has a trusted internal continuity recheck using the
original frozen selection and private acquisition record. It takes a separately
supplied credential without retaining the backup password, rejects concurrent
rechecks, and drains/discards late results during shutdown. Focused operation,
acquisition, source and packaging checks: 37 passes. This connects job evidence
to the existing metadata/hold checker; it does not yet compose final preflight,
rehash the archive or support replaced-parent continuity. Full local regression
at `601351a`: 1,162 tests, 1,078 passes and 84 platform skips, 131.285 seconds,
exit zero. Log `/tmp/wa-backup-panel-full-suite.log`; nonfatal SQLite resource
warnings remain in the test output. Native recheck run `47521726455` at
`601351a` passed both architectures; logs contain both frozen-selection and
shutdown-drain cases. This is distinct from panel run `47521462371`.

Backup worker fault tests reproduced a cancellation race across a blocked
consent read: failed watchdog startup could otherwise let acquisition be entered
after cancellation. `_active` now checks cancellation both before and after
consent. Worker/monitor startup failures and abrupt worker exit drain correctly,
clear operation-owned credential references and suppress private thread errors.
The deterministic regression failed before the fix and passes afterward.
Focused operation/controller/acquisition/packaging regression: 40 passes.
These later fault fixes are not covered by the earlier 1,162-test full-suite run.
Native fault-regression run `47522036959` at `3ec7909` passed both architectures;
logs explicitly contain worker exit, worker startup and watchdog startup cases.

Mixed-version inspection is implemented in candidate source: trusted original
and target descriptors are frozen into the HA operator, and every read derives
exact per-role image/profile expectations from its live journal. Pending uses
original artifacts; verify/verified uses target artifacts. In-flight, unknown
and failed states are denied, with unchanged endpoints/names/socket bindings.
The original private Docker descriptor must still match. Local inspection and
packaging checks: 26 passes. Native lifecycle run `47522421560` at `3cb7fe9`
passed both architectures, with journal-bound startup and mixed-phase selection
markers confirmed. Uncertain-operation reconciliation, maintenance/backup
composition and final preflight remain unfinished; no live capability is enabled.

Target descriptor persistence now reuses the existing private inspection file
and pin, with explicit paired startup arguments. The optional version-2 review
bootstrap reconstructs both original/target pins while keeping approval disabled
and expired. Partial pairs, conflicting in-memory input and changed pins are
denied. Local bootstrap/inspection/packaging checks: 21 passes. Native HA restart
coverage passed as `47522625940` at `a389bef` on both architectures, with the
paired-descriptor restart and changed-pin rejection markers. No live files were provisioned.

Combined setup version 2 now optionally consumes reviewed `target_profiles`,
derives catalog-bound target images, validates both descriptors before writes,
and provisions both pins plus the disabled bootstrap. Direct private review
version 2 also supports a target descriptor. Original Docker/provider files
remain unchanged. Pair validation is shared by provisioning and phase reads;
bad endpoint/profile inputs are rejected before output, and second-descriptor
failure leaves retained state without a bootstrap. Local focused regression:
38 tests, 31 passes and seven root-only skips. New root combined-path test and
native lifecycle checks are running as `47522907997` at `ea36d1e`; verify the
root combined-target case as well as the ordinary test modules. Final maintenance/backup preflight and
uncertain-operation reconciliation are still unfinished; nothing was deployed.

An explicit read-only unknown-target inspection path is now implemented for
trusted reconciliation composition. Only the current unknown/no-receipt journal
role may be selected; ordinary inspection still rejects uncertainty. Other roles
keep their exact original/target expectations. Pending, claimed, live-job and
failed states cannot use the probe. Tests confirm no journal mutation or provider
request during reconstruction. Focused phase/executor/packaging checks: 42 passes.
It does not authorize reconciliation or resend and still needs the final trusted
consent, backup and maintenance composition before executor use.
Native run `47523248640` at `11230af` passed both architectures. Logs confirm
the explicit current-role unknown-target probe and rejection of pending/live-job
states. This proves read selection and unchanged journal state, not successful
production reconciliation or fresh preflight authority.

Lifecycle integration finding: `enter_managed_standby` stops the WhatsApp backend,
so a normal connection-health probe cannot certify the held maintenance phase.
An explicit `inspect_held` path now uses cycle-bound bracketed maintenance reads
without probing the stopped backend. Results identify maintenance-held inspection
and explicitly deny observed connection health/authority. Normal inspection still
fails on unavailable backend health. Missing bindings or changed held evidence
are rejected. Forty focused inspection/review/packaging tests passed; the final
health assertion was also rerun in the 13-test inspection module. Native coverage
for this mode is running as `47523499595` at `521597e`; retain this specific
handle. Live WhatsApp readiness remains a separate requirement.

Approved backup acquisition now retains a private detached component baseline
alongside its source digest, from the same before/after approved-hold reads.
Acquisition rejects changed records. Device/parent runtime identities remain
inside the digest, not the returned baseline, and public backup status is
unchanged. Forty-one focused source/acquisition/operation/packaging checks pass.
This supplies baseline evidence for final mixed-parent continuity composition;
the existing exact-source recheck remains unchanged and no authority is promoted.
Native run `47523881871` at `1a188b3` is active. Confirm its detached-baseline
and approved acquisition tests separately from the earlier digest-only evidence.

The final trusted recovery/preflight composition and executable setup activation
are still unfinished. The existing source includes authenticated review UI,
private provisioning, collectors, journals and approval controls; the installed
services do not gain those features from Git updates. The review bootstrap stays
disabled and cannot become an executable rollout from a matching digest alone.

Continue implementation and isolated verification without expanding live scope.
Then obtain one concrete owner review for deployment and bounded acceptance.
Physical Pi cleanup/recovery, full live tool and message-fidelity acceptance,
large cloud transfers, and Mac-off invocation/edit → Slack → Dot reply still need
actual authorized evidence. Keep both accounts, existing integrations and tunnel
identities separate and intact. All HA notifications remain disabled.

## Earlier implementation evidence

The following records retain the chronology and limits of earlier work. Use the
current checkpoint above and the main plan for current validation status.

Current setup evidence (all candidate-only, no live installation):

- Broader native HA regression run `47510405270` at `965372a` passed both
  architectures, including the integrated installation/review/panel/HTTP fixture.
  It predates combined provider provisioning.

- Combined stdin-only provider/review provisioning is implemented. It accepts
  explicit existing credentials and reviewed bindings, validates before writing,
  refuses existing/partial state and finishes with the disabled bootstrap. Two
  local input tests and six packaging checks pass; three actual root/provider
  tests could not run in `47510678838` because the HA image lacks the fixture
  OpenSSL executable. The workflow now creates its synthetic certificate on the
  runner and mounts it read-only; corrected run `47510861397` at `79c73ce` passed all five tests on both
  architectures. Backend credential generation/activation
  and source attestation remain separate requirements.

- The HA confirmation flow creates an empty entry only for a validated private
  bootstrap. Disk reload reconstructs a disabled review, never previous consent.
  Native flow run `47507817683` passed both architectures.
- Automatic administrator panel registration, collision/replacement preservation,
  unload cleanup and stopped-startup rejection passed `47509656426` at `4579ebd`.
  The earlier frontend failures were fixture auth/registry initialization defects.
- Exact public assets and unknown/unloaded-file 404s passed through actual HA HTTP
  in `47509840609` at `1b9150b`, on ARM64 and AMD64. No private directory is served.
  Actual HA browser rendering remains pending; synthetic desktop/mobile checks
  passed previously. Server/client schemas must be deployed together.
- The local review provisioner creates the private journal, pinned descriptor and
  bootstrap without remote calls or execution authority. Existing private provider
  files are still required. The local code installer checks an independently
  approved archive hash and complete file manifest, refuses existing installations,
  and retains partial staging for deliberate recovery. Each command's five tests
  passed on both architectures in `47510153654` at `ed28f42`.
- The composed fixture now uses these actual commands before HA entry/panel/HTTP
  checks. Run `47510255077` at `2cc69aa` passed both architectures, proving the
  composed synthetic installation → provisioning → HA entry/panel/HTTP path.
- Read-only Supervisor, Docker, health and preservation provider loading, saved
  inspection descriptors, exact plan pins and bootstrap reconstruction have
  native evidence. Source details and earlier runs are in
  [the setup document](unified-cloud-setup.md). Initial credential onboarding,
  approved execution activation and complete recovery certification remain open.
- The latest full local suite before the installer addition passed 1,104 tests:
  1,028 passes and 76 platform skips. Later installer/package checks passed; this
  is not a current-head full-suite claim.

An optional exact private device JID can now be bound to WhatsApp archive
verification. Local SQLite/manifest/worker suites passed 30 tests (one skip);
matching/foreign identity through encrypted archive and bounded worker passed
both architectures in `47511199193` at `9868255`. Private reviewed device maps
now propagate through approved recovery sessions and both source observations;
16 local collection/session tests pass, and native run `47511393609` at
`1c53151` passed both architectures with the frozen-map and two-observation tests
executed. This does not attest the binding source
or certify recovery. The archive now emits an identifier-free identity-check
count, validated by the parent against the private request, and rejects duplicate
account device identities. Local backup suites passed 36 tests (one skip); these
new report checks passed both architectures in `47511607478` at `62a789a`.

Recovery remains incomplete: source/account identity, complete restored inventory,
UID/GID semantics, unknown-write protection and fresh held-state evidence must
support the final preflight. Native archive/SQLite checks are not complete restore
certification. Actual Pi cleanup/failure evidence and all live acceptance gates
still require appropriately scoped approval. The archive currently permits extra
regular files outside the requested manifest by default. An explicit
`require_data_coverage=True` option now rejects extra data files throughout
acquisition/worker/archive verification and requires matching result evidence.
Local backup suites passed 38 tests (one skip), with seven approved-session tests
also passing; native coverage passed both architectures in `47512071161` at
`e22c953`. This archive check still must be paired
with complete source enumeration and full restored-state verification.

Recovery inventory revision 6 includes persistent gate, invocation, media
ledger and supervisor lock files. Exact path-set validation rejects old source
responses; matching operator/runtime candidates are required. The root-owned
supervisor lock has an explicit service-owned parent declaration, with private
leaf and traversal checks retained. Local recovery suite: 51 tests, 46 passes,
five skips; actual mixed-UID acceptance passed both architectures in
`47512660925` at `7ee7fd0`. Revision 3
also declares file GIDs and carries them through collection and archive checking;
52 recovery tests (five skips) and 38 backup tests (one skip) pass. New native
matching/wrong-group reader and worker checks passed both architectures in
`47512912989` at `c746dda`. See
[recovery layout](cloud-recovery-layout.md) for compatibility and remaining scope.
The recovery response now has a separate inventory digest, checked by source job
owner and client against their own reviewed catalog. Missing/old contracts and
changed layout digests are rejected even if the protected profile is unchanged.
Related recovery suites passed 95 tests (six skips); native binding checks passed
both architectures in `47513122034` at `7d4804e`.
Revision 4 now scans the source tree around both read passes: unlisted regular
files and special objects are rejected, with only exact reviewed Unix sockets
permitted. Source coverage evidence is required across the worker/source/job/client
chain and bound to the inventory digest. The expanded recovery suites pass 100
tests (six skips); actual Linux worker source-coverage checks passed both architectures in
`47513491220` at `c2e9f02`. Empty
directory restore requirements and open-unlinked payload evidence remain open.
The approved backup adapter now requires strict archive coverage by default and
rejects opt-out before I/O. It returns source coverage only after strict source
stability/content/archive evidence; nine session tests and 38 backup tests (one
skip) pass. Native adapter validation passed both architectures in
`47513648898` at `ee54ec9`. Lower-level partial inspection
cannot satisfy the approved recovery path.
Revision 5 aligns source file permission acceptance with archive requirements and
rejects set-ID/sticky or unreadable/unsearchable parent directories before reads.
The related 104-test recovery suite passes (six skips), with the prior fixture-only
SQLite leak fixed and no ResourceWarning on the enabled-warning rerun. Native
permission validation passed both architectures in `47513905799` at `c280b4b`;
exact restored-directory metadata remains open.
Strict archive coverage now rejects explicitly stored data directories with unsafe
permission bits or nonzero sizes. Local backup suite: 39 tests (one skip). Native
encrypted reader/worker mode cases passed both architectures in `47514091105`
at `85b3f32`. This is a safe-mode floor, not
exact source directory UID/GID/empty-directory attestation.
The archive reader/worker now additionally accept an exact private directory map,
require complete ancestors, and reject missing/extra directories or UID/GID/mode
mismatch. Boolean/count evidence is bound to that request. Local backup suite:
42 tests, one skip. Native verifier fixtures passed both architectures in `47514814414` at `9880d95`.
Revision 6 now captures root/empty-directory UID/GID/mode from stable source scans,
passes them through the private worker/job/client contract and structured approved
session, and requires unchanged source directories plus exact archive metadata.
Local tests: 106 recovery (six skips), 43 backup (one skip), two packaging passes.
Integrated native acceptance passed both architectures in `47515432056` at
`2c51470`. Actual restoration, source authenticity,
open-unlinked process evidence and final trusted preflight remain unfinished.
A new native composed fixture uses real root/service source files and empty
directories, real collection, encrypted archive creation and the acquisition
worker, with only Supervisor I/O replaced. It checks normal completion plus
directory-only drift and unexpected-file failures with staging cleanup. Syntax
checks and 14 local acquisition tests pass; native fixture execution passed both
architectures in `47515710328` at `bd9f56c`.

Current candidate runtime: both generated parents supervise controller,
publisher, media and backend behind the default-off maintenance switch. Shutdown
uses acknowledged admission closure, clean-exit checks and a durable runtime
completion handshake. Invocation recovery has correlated inspection, exact saved
review requests and an offline resume command. These changes are now included in
the published, registry-verified 0.1.35 / 0.0.13 candidate, with managed activation
default-off. The last verified installation remains 0.1.30 / 0.0.8, rechecked through read-only
HA metadata Dec 5 at 04:00 UTC: all three started, matching store versions. A/B
auto-update remains enabled; gateway auto-update is disabled. Core 2026.12.0 on
ARM64 matches the native target. This does not establish WhatsApp/cloud health.

The latest full local Python suite at `ae88c77` ran 1,071 tests: 995 passed and
76 platform-specific skips (`/tmp/wa-signal-shutdown-suite.log`). The previous
1,070-test run had one intermittent shutdown failure; the source now avoids a
separately reproduced signal/Event lock hazard, without claiming that stack was
captured in the failed run. Native
run `47501921106` passed both architectures, including all 37 runtime-UID
privacy/startup/restore tests per architecture with no skips. Newer media
relationship validation passed in `47502241741`; registration and sidecar runs
`47502415598` and `47502574872` also passed both architectures. The gateway routing fixture now explicitly supplies the disabled
startup binding and verifies that read; production behavior was unchanged. Integrated lifecycle native run
`47428393294` passed on source `96127db`, including actual runtime-UID A/B checks
on ARM64 and AMD64. Offline runtime-review run `47429463688` also passed. Container-exit observation run `47430139661` passed on `1308e06`. Keep the active
[source/deployment status table](ha-cloud-implementation-plan.md#current-engineering-and-remaining-gates)
current. Entries below are implementation history unless explicitly identified as
remaining work; older phrases such as “unwired” describe their original stage.

Next independent work is Supervisor lifecycle evidence integration (normal HA stops remove containers; retained-exit inspection is diagnostic), latest native/fault acceptance, trusted runtime/orphan
recovery, complete preservation/image/health/recovery collectors, and the unified
setup/consent/rollout experience. Approved cutover, actual Pi evidence, production
Dot parity and Mac-off invocation/reply acceptance remain unfinished.

- [ ] Resolve the large-file timing budget across admission, transport and
  cleanup. Current 256 KiB chunks require 7,630 sequential calls for 2 GB.
  Published candidates through 0.1.32 cap jobs at one hour; 0.1.33 permits an
  explicitly configured v2 maximum of 24 hours, preserves v1 one-hour bounds,
  and retains fixed retries and policy expiry. No live deadline or permission
  has been extended. An offline calculator and [acceptance gates](media-transfer-budget.md)
  separate assumptions from actual cloud throughput. Native run 47382569621
  passed both architectures and PostgreSQL jobs on source `df97487`.
  Publication and registry verification passed for 0.1.33 / 0.0.11.
  Production maximum-size acceptance remains open.

- [x] Complete native validation of schema-export/spool-failure changes and
  publication-profile checks: runs 47353493062 (`36c8e9c`) and 47354379682
  (`1ec48f4`) passed. Later admission/manager work needs its own native validation.
- [x] Prepare a reviewed release candidate and compatibility/rollback inventory
  without installing it or changing live grants.
  Publication now requires matching reaction-profile native evidence and carries
  a verifiable image feature label. Accounts 0.1.31 / gateway 0.0.9 are published
  and fully registry-verified; exact source, digests and rollback boundaries are
  recorded in [the earlier bundle record](cloud-candidate-0.1.31.md). The updated
  [0.1.32 / 0.0.10 bundle](cloud-candidate-0.1.32.md) is also published and fully
  registry-verified, including recovery, retention and parser fixes. The latest
  [0.1.33 / 0.0.11 bundle](cloud-candidate-0.1.33.md) adds opt-in longer v2 staging
  and is also fully verified. These candidates are not installed.
- [ ] Complete production media authorization beyond single-file pilot grants,
  including scoped admission, bounded concurrency and cross-account disk admission.
  The candidate now wires account-bound policy, atomic admission, per-account
  concurrency, private provider, daemon and matching MCP schemas. Eight A/B
  protocol/outcome cases pass locally, including retries, unknown outcomes and
  cleanup. V2 now reserves actual filesystem blocks across independent processes;
  native bounded-filesystem contention/crash acceptance passed in run 47361167499.
  The reserved 2 GB benchmark and review command passed native run 47362184807. Configuration
  and catalog binding preserve separate account authorization. Approved rollout
  and actual Pi storage measurements remain external gates.
- [ ] Complete durable uncertain-write reconciliation without automatic resends;
  distinguish upstream writes from dedicated job-based writes.
  V2 now durably blocks matching replacement keys after an unknown send and
  prevents matching simultaneous claims. Verified reconciliation remains open.
  An account-filtered, read-only offline review command and evidence runbook are
  implemented; they cannot change outcomes or clear resend guards.
  V2 binds the persisted send ID through provider preflight, actual send and
  receipt checks. Native runs 47366353148 (send-ID wiring) and 47368600724
  (archive configuration/private round trips) passed on both architectures.
  The newest generated HA entrypoint provisioning and bounded recovery worker
  pass 211 local Python tests and A/B worker round trips. Default-off options
  preserve existing permissions. Native lifecycle validation passed run 47369548283;
  approved live recovery acceptance remains. This work is newer than the
  already-published 0.1.31 images.
- [x] Define and implement safe metadata retention/compaction without erasing
  retry tombstones while replay remains possible.
  Non-destructive compaction and bounded account-local audit review are tested,
  including old schemas and retained reconciliation history. Safe retirement
  now retains all evidence while removing completed jobs from admission counting
  30 days after grant expiry. Unknown outcomes never retire; a separate total
  retained-record cap fails closed. Deleting metadata remains unsupported and
  would require durable replacement tombstones. Native run 47374174942 passed
  both architectures. This bounded, non-deleting retention policy remains a
  candidate; actual Pi sizing and deployment are external gates.
- [ ] Complete optional capability/recipient/source authorization cases and
  message-fidelity coverage for text, captions, quotes, edits and reactions.
  Cloud argument checks now reject duplicate keys and alternate case spellings
  of constrained fields before backend dispatch; all five local Go suites pass.
  Added 32 A/B synthetic dispatch/denial cases for reactions, edits, deletions
  and read receipts, including lost confirmations without automatic resends.
  All five local Go package suites pass. Native run 47387869069 passed both
  architectures and both PostgreSQL jobs for this coverage.
  Native validation of this parser correction passed run 47374825551 on both
  architectures, including both PostgreSQL jobs.
  Identical reaction event identities with conflicting payloads now converge to
  hidden conflict state until a newer event arrives. Local SQLite tests cover
  restart, identity merge, cloud Unicode output and concurrent target deletion.
  A/B TLS message tests preserve complex Unicode, edited captions, reply IDs and
  scoped quote retrieval while rejecting deleted/unauthorized quoted content.
  Local expiration-race coverage now passes with target-first cleanup ordering.
  Native run 47372175681 passed on both architectures with ten executed
  PostgreSQL reaction subtests each; independent live coverage remains open.
  Added A/B TLS archive paging/search fixtures for foreign/deleted-content
  exclusion, same-second paging, edits, alias changes and exact read constraints.
  Forty-four synthetic A/B group-admin subcases now cover all five tools,
  capability/recipient/member gates, invite links and partial-change outcomes.
  Sixteen status/call cases cover broadcast permission, archived caller binding,
  read-only mode, exact arguments and lost confirmations without resend.
  Forty-two chat-action cases cover location/contact payloads, flags/timers and
  typing, including implicit unpinning and explicit typing-recipient rules.
  Sixteen A/B TLS identity/profile cases cover aliases, exact image bytes,
  backend read-policy differences and denial before unrelated lookups.
  Additional A/B TLS attachment/receipt/history flows verify bytes, observed
  receipt data and pending/fetched/empty history status without broadening reads.
  Eight A/B directory/activity TLS flows additionally cover multiple matching
  sources, call metadata and status-author/time exclusions; listings retain their
  original read scope independently of write-recipient permission.
  Eight original inline-media A/B TLS cases cover payload fidelity, independent
  recipient/read-only checks and lost confirmation after a single dispatch.
  The guide distinguishes original-tool sends from durable media jobs.
  Dot guidance now distinguishes search relevance and unbounded historical
  scope from approved time-window reads; live acceptance remains open.
- [ ] Complete one setup experience, compatibility checks and partial-upgrade
  recovery. Separate static configuration and immutable artifact snapshot checks
  now identify mixed reviewed bundles without claiming live compatibility.
  `scripts/cloud_setup_report.py` combines both snapshots into one readable
  A/B/gateway report, with secret-free output and independent failure gates.
  A standalone HTML view now displays the same results, visually checked at
  desktop and actual 390-pixel mobile viewport widths. It is not an HA installer.
  Supported Supervisor behavior is now documented; the offline rollout planner
  rejects store-version mismatches and unsafe downgrade assumptions.
  A durable rollout journal now records intent before an operation, preserves
  known job IDs, and makes lost receipts/restarts non-retryable. Eight local
  fixture tests cover sequential verification, partial failure and immutable
  bindings. An adapter-based coordinator now requires a disabled-by-default,
  exact-plan maintenance grant and fresh recovery/job/store checks. Ten fixture
  tests cover timeout/restart/expiry and drift. There is no connected Supervisor
  adapter or actual consent UI yet.
  The Supervisor protocol layer now has six parser tests and three coordinator
  fixtures, including child-job failure and a successful mutation with no
  returned receipt. Live transport and independent image/configuration/recovery
  evidence remain required; version strings cannot substitute for those checks.
  Canonical HMAC-SHA256 preservation fingerprints now cover complete supplied
  options/system/protected-state snapshots without retaining raw values. Six
  tests include recipient drift reaching the journal's refusal path. Trusted
  live collection remains to integrate. Explicit private key initialization/loading
  now has six fixture tests, including restart continuity and uncertain publication;
  actual installer provisioning and protected recovery still need wiring.
  Native run 47389721298 passed all four jobs, covering key storage and partial
  rollout drift checks. The latest candidate now also has verified per-platform
  image config digests. A bounded inspection parser now binds supplied container
  ID/name and image ID to those records, with six fixture tests and no private
  inspection data in output. The baseline and both earlier candidates now also
  have registry-verified config digests; seven parser tests cover all 24 reviewed
  component/platform combinations and refusal of missing evidence. Authenticated
  installed-image collection remains missing.
  A fixed-internal-origin HTTP transport now has six loopback fixture tests,
  including whole-request deadlines and lost confirmations with no retry.
  Explicit credential injection remains unwired; no HA permissions were added.
  An explicit lost-receipt reconciliation path now records verified target
  observations without inventing a job ID or resetting an operation for resend.
  Four new fixtures cover restart, drift, expiry, recovery/quiescence checks and
  preventing the next account from advancing before another verification.
  Earlier verified components are now rechecked before later submission,
  verification and reconciliation. Five drift/freshness fixtures prevent stale
  historical verification from allowing progress through a mixed installation.
  Verification now requires fresh maintenance preflight, including already-target
  components. Final completion rechecks all three current artifacts/configurations
  and health instead of trusting persisted verified rows. Six new fixtures cover
  lost recovery/quiescence, drift, stale checks and expiry.
  A read-only inventory collector and exact-three-app transport now distinguish
  store-installed state from app-info defaults, bind repository/slug/version and
  discard private options. Eight fixtures cover scope, races, absence, malformed
  responses and bounded reads. Live credential wiring and complete preservation,
  image, health and recovery evidence remain missing.
  Inventory and reviewed planning are now composed into one read-only preparation
  library, with five fixtures for mixed install/update/verify states, mismatched
  offers, unknown targets and stale inventory. It still authorizes no execution.
  Combined preparation passed native run 47397259608 on both architectures
  and both PostgreSQL jobs. The remaining maintenance-barrier contract now
  explicitly covers legacy/original calls, accepted async jobs, invocation
  deferral and recovery ownership; an empty media queue is insufficient.
  A durable admission/drain core now persists accepted work, closes admission
  before drain and retains unknown outcomes after abrupt controller exit. Eight
  local fixtures cover racing calls, restarts, stale cycles and ownership. It is
  not wired to live calls/workers or Supervisor; controller IPC, approval/recovery
  verification and invocation deferral/replay remain to implement.
  A private participant IPC candidate now exposes only namespaced admit/finish
  calls with distinct fixed credentials and allowed kinds; eight real-socket
  fixtures cover account/worker separation, no admin access and deadlines.
  Runtime callers, provisioning and trusted administrative review remain unwired.
  A worker-side private-socket client now waits for exact admission confirmation
  with bounded I/O and no retries; nine fixtures cover lost/malformed responses
  and private-path checks. It intentionally has no auto-finish execution wrapper.
  Original Go callers and full async ticket lifetimes still require integration.
  MediaWorkers now accepts an optional exact-account participant map and holds
  a provider ticket through dispatch/cleanup; eight integrated fixtures cover
  real worker/socket/ledger lifetimes and unknown outcomes. Default behavior
  and installed daemon wiring are unchanged. Upload/download/original-call and
  other background coverage remain required before claiming live quiescence.
  Archive reconciliation also has optional ticket accounting through its full
  read/reconcile call; six fixtures cover A/B, closed admission and uncertainty.
  Guarded failures stop retries; default unguarded behavior remains unchanged.
  A Go participant client now implements bounded private-socket admit/finish
  for future original-call/download coverage, with real Unix HTTP fixtures.
  Cross-language interoperability now passes against the actual Python controller;
  optional download lifecycle accounting is implemented; actual startup wiring
  remains pending; optional original-call middleware is now implemented and
  passes authorization composition tests in the complete local Go suite.
  Installer UI, coordinated upgrade execution and live partial-upgrade recovery
  remain unfinished.
- [x] Prepare automated direct-test tooling with exact marker/source binding,
  bounded observation and no response loops. Distinguish direct delivery from
  owner-authored invocation and from Dot cloud execution provenance.
  The direct-delivery CLI now binds exact marker/account/receipt/window and
  reuses the persistent send ledger. Six synthetic tests cover both directions,
  retries, uncertain restart outcomes and negative observations. Six paired
  real TLS/MCP cases now pass locally using synthetic WhatsApp delivery, including
  process restart and receiver-authentication failure. Native run 47378579817
  passed both architectures; separately approved live execution remains pending.
- [ ] Complete operator/account-portability instructions and synchronize HA
  Documentation tabs and release notes with the final candidate.
  Generic A/B HA documentation entry points now exist; Dot and gateway guides
  distinguish expired completed pilots, cloud v1/v2, and legacy Mac execution.
  The gateway Documentation tab now leads with current direct-route configuration
  and explicit installed/candidate/operator boundaries; old pilot schemas remain
  available through an immutable historical reference. Both account tabs now
  document original cloud media and job distinctions. The main plan has a concise
  current-state table and the relay checklist reflects completed bounded evidence.
  All 93 checked repository links resolve and A/B account tabs match exactly.
  Final release notes and artifact-specific rollout instructions remain pending.
- [ ] Prepare exact consolidated acceptance inputs, expected results and rollback
  for the remaining external gates. The [consolidated handoff](cloud-remaining-acceptance.md)
  now maps all stages, evidence limits, packet fields and stop/rollback rules.
  Exact live parameters still require fresh verified configuration and concrete
  owner approval. Do not request them until independent work is exhausted.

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

## Latest independent evidence

The Go client and actual Python maintenance controller now pass a joint
subprocess/Unix-socket test for both synthetic accounts, including draining,
unknown outcomes and account/participant isolation. Download and original-call
lifecycle wiring remains unfinished; this test does not close those queue items.

The optional download hook now tracks fetch plus ready-file lifetime and refuses
to treat cancellation as a drained worker. Startup activation and durable unknown
reconciliation remain pending, so the production maintenance barrier stays open.

Optional ordinary MCP middleware now accounts for handler lifetime and preserves
successful write receipts on accounting failures. Production wiring across cloud
and legacy routes, detached work and invocation buffering remains unfinished.

Optional upload staging accounting is implemented and passes ten real-controller
fixtures. It retains tickets through receiving/verified stages and concurrent
provider work; startup/factory activation, idle-expiry scheduling and recovery
remain open alongside the other maintenance integration tasks.

Optional upload/provider participants are now integrated into MediaService's v1
and v2 construction paths. Existing worker polling settles idle uploads and
post-drain shutdown cancels staging; actual daemon credential/provisioning wiring
remains open. No HA configuration has activated these dependencies.

Native run 47404058648 failed the ARM64 interrupted-upload fixture. The test now
waits for confirmed partial backend receipt before disconnecting, retaining EOF
and temp-file cleanup checks. Native verification of that fix remains pending;
do not treat the earlier run as an all-architecture pass.

Protected participant loading and optional media-daemon injection now exist,
including candidate module packaging and isolated A/B import checks. Configuration
is fail-closed when requested, but no HA activation/provisioning is present yet.
Go loader, controller lifecycle and remaining integration work stay open.

Protected Go participant loading is now integrated into optional managed cloud
construction, covering original calls and download jobs. A/B TLS fixtures verify
scope-before-admission ordering. Main-process activation, legacy paths and
controller provisioning remain open. Native proxy synchronization run 47404938026
passed, resolving the earlier fixture failure without changing production Nginx.

An optional legacy MCP constructor now loads protected account credentials and
attaches ordinary-call maintenance tracking. Original catalog/recipient/read-only
behavior passed A/B synthetic TLS cases. Main entrypoint activation, direct HTTP
paths and background work remain unfinished; the working Mac route is intact.

An optional direct HTTP media wrapper now covers handler/stream lifetime and
observable response failures. Real route activation, cleanup evidence, pairing,
background and invocation paths still need integration before maintenance is
complete. The existing working route remains unchanged.

The existing invocation pending set is not durable. A new private account-bound
queue now preserves chat-level generations and quarantines uncertain batches;
ten focused fixtures pass. It is not yet packaged or connected to Slack. Publisher
integration, maintenance deferral and review/reconciliation remain independent
work, without requiring a new live send or notification now.

The durable invocation dispatcher now orders maintenance admission, queue claim,
existing alias registration, publication acknowledgement and finish. Synthetic
integration verifies closed-gate deferral and uncertain-delivery handling. The
actual publisher loop and recovery path remain unwired; no live trigger changed.

Both publisher loops now support injected durable dispatch and guard test/activity
signals. Candidate modules are packaged; default/live startup still supplies no
factory. Remaining integration includes queue ownership, orderly drain, unknown
review and upstream events lost before durable receipt. Do not equate queue
persistence with guaranteed delivery of every WhatsApp edit.

Invocation uncertainty now has bounded private inventory and reviewed resolution
primitives with snapshot-bound audit receipts. These neither inspect evidence nor
authorize themselves; operator review/UI and coordinated maintenance reconciliation
remain open. No live batch or permission was changed.

A configured invocation owner now counts active callbacks and preserves the
journal through timed-out shutdown. It is packaged but not started by HA.
Entrypoint thread joining, explicit initialization and controller supervision
remain open; storage drain does not imply whole-process maintenance completion.


A local controller owner now validates separate component endpoints and drains
admission before releasing sockets/storage. Timeout keeps finish IPC and the
owner lock alive; unknown work still requires trusted review. Eight actual Unix
socket/lifecycle tests passed. Provisioning, HA startup/process supervision and
complete runtime coverage remain open. This has not been activated on HA.


Explicit maintenance initialization/opening now provisions an account-bound held
ledger, exact component credential files and optional invocation journal. Existing
or incomplete roots are not regenerated. Six local A/B tests cover all eight roles,
private files, persisted credentials, exact-roster checks and interrupted setup.
Candidate packaging includes the controller and provisioning modules. Operator
setup/approval and actual HA entrypoint/process integration remain open.


Candidate Go startup now connects the legacy, direct HTTP and cloud maintenance
helpers behind an explicit default-off environment switch. Media CLI/supervision
propagates a fixed maintenance directory through the existing protected loader.
All five Go suites passed with the entrypoint patch. Controller startup/readiness,
publisher ownership, shutdown ordering and complete background coverage remain
unfinished; no HA option or live activation has been added.


The maintenance controller now has a packaged process entrypoint with a readiness
line, explicit component profile and bounded signal-driven drain. Five actual
subprocess fixtures passed, including A/B held readiness/clean restart, completion
IPC during shutdown and retained uncertainty after timeout. Parent readiness and
exit monitoring, worker shutdown ordering and trusted stale-socket recovery remain
open. No HA process or grant was changed.


Parent-side controller ownership now waits for bounded exact readiness, reaps
failed startups, detects unexpected exit and preserves an unclean forced-stop
result. Six subprocess-backed fixtures passed, including both accounts and
unfinished-ticket recovery. Both candidate builds package the helper; actual HA
parent construction/check/shutdown calls and publisher ownership remain unwired.


Publisher privilege review found that `/data/slack-watch-chats.json` cannot be
atomically replaced by an unprivileged child without parent-directory access.
A reviewed writable-location migration (preserving aliases/backend/rollback) is
required before that child is wired; broadening `/data` permissions is not the fix.
The existing A/B registry code now syncs its directory after replacement and on
load before publishing/reusing mappings. Failure-path tests prove no Slack send
on registry directory-sync failure; Pi filesystem acceptance remains open.


An explicit reviewed-digest registry migration primitive now preserves exact
source bytes in a fresh private runtime-owned destination, validates account-bound
completion on later loading and refuses ambiguous/partial destinations. Six A/B
fixtures cover alias preservation plus new writes, changed source, missing source,
unsafe files and interrupted sync. It is packaged but never automatically invoked.
Stopped-writer proof, atomic configuration cutover, rollback reconciliation and Pi
ownership acceptance remain open; the original source becomes stale after cutover.


The durable publisher has a packaged process entrypoint using bounded private
stdin configuration and an inherited private datagram socket. A/B subprocess
fixtures use a fake Slack sink and verify migrated-alias publication, held-gate
pending receipt, unknown acknowledgement persistence and wrong-account/config
rejection. Parent launch/pipe/descriptor handling, backend registry cutover and
ordered shutdown remain unwired. No live Slack request occurred.


Parent-side durable publisher launch now bounds stdin transfer/readiness, inherits
only the event descriptor and transfers socket ownership only after success.
Five real-child/fake-Slack A/B fixtures passed; controller supervision fixtures
also pass after sharing readiness/exit handling. Actual HA parent integration,
registry path cutover and coordinated shutdown remain open, with no live changes.


A fresh-container native fixture is prepared for actual su-exec UID/GID switching,
private descriptor handoff, held invocation receipt and migrated registry writes
without /data write permission. It runs with no network or WhatsApp process on
both candidate accounts/architectures. Syntax passed locally; Docker is unavailable
locally, so native execution is still pending and must not be claimed as proven.


Maintenance unknown tickets now have a bounded local metadata inventory with
account-bound observation fingerprints. Four new tests cover pagination,
nonmutation, account separation/reopen and changing-ledger cursors. No remote
admin API or automatic reconciliation was added. Correlation with actual jobs,
trusted evidence review and recovery UI remain independent work.


Real-UID fixture run `47418596058` failed before worker checks on both architectures:
/tmp → /data tmpfs rename returned EXDEV. Bootstrap staging now uses the destination
filesystem, without changing /data permissions or production code. Syntax/diff
checks pass; corrected native execution remains pending.


Explicit closed-gate stale-socket recovery now restores private controller IPC
without clearing unknown work or changing credentials. Ordinary/HA startup does
not select it. Tests reject live/uncertain/changed/unsafe endpoints and verify A/B
process recovery leaves admission closed. Operator evidence, old-worker quiescence,
reviewed release and actual Pi recovery remain open.


Corrected real-UID run `47419576903` passed all four jobs. Logs confirm A and B
runtime identity, held durable receipt, migrated-registry writes and shutdown on
both ARM64 and AMD64. Earlier EXDEV runs remain failed. This completes the fresh
container identity fixture, not Pi storage/production setup acceptance. New explicit
socket-recovery changes have 499 local Python passes; native validation is pending.


New maintenance admissions now durably record their authenticated component and
local work ID. Historical records remain unattributed. Migration is account-checked
and preserves old records/fingerprints; older internal positional-INSERT writers
need a compatible rollback plan. Four new tests cover migration, restart, integrity
and RPC spoof rejection. Attribution is not remote-outcome proof or permission.
Explicit socket recovery native run `47420624134` passed all four jobs.


Authenticated-origin native run `47421597300` passed all four jobs. A new internal
cross-journal invocation review commits the queue outcome before clearing the
matching maintenance ticket; exact retries survive interruption and preserve new
arrivals. It does not send or reopen admission. Six focused tests and the full
509-test Python suite pass; native validation pending. Trusted evidence collection, terminal/orphan cases, operator integration
and actual Pi recovery remain independent work. No HA notifications or deployment.


Known-terminal invocation recovery now audits retained delivery/no-dispatch
receipts and clears only the matching maintenance uncertainty. Later queue work
is unchanged. Four additional focused tests include real dispatcher/Unix IPC
lost-finish recovery for A/B without another post. Ten focused tests and the
full 513-test Python suite pass; new native validation pending. Orphan-ticket recovery, operator integration and actual Pi/Slack/
Dot acceptance remain open. No deployed changes or HA notifications.


Recovery now has a bounded correlated inspection library: unknown, recorded,
retry-original or manual-investigation paths, without JIDs or state mutations.
Four new tests verify both accounts, no-change snapshots, interrupted review,
unattributed/orphan cases and malformed scope. Fourteen focused tests and the
full 517-test Python suite pass. This supplies the inspection step for future operator integration,
not permission to clear outcomes or reopen admission.


Recovery review requests now persist before outcome commits and can resume from
an exact request ID after restart. Inspection exposes bounded saved proposals;
missing historical inputs remain missing, stale snapshots require fresh review,
and no state is automatically released/replayed. Five new fixtures cover request
storage/restart/integrity/migration boundaries. Expanded full suite: 522 passed;
all 19 focused recovery tests passed after the final integrity guard.
Terminal-receipt native run `47423183056` passed all four jobs; inspection run
`47423671633` also passed.


The offline recovery command now makes the internal review/resume library usable
from a trusted checkout, with explicit offline assertion and documented JSON
input/exit semantics. Four A/B subprocess tests and the full 526-test Python suite
pass. It does
not initialize, manage processes, send, release or expose cloud administration.
Operational UI, full barrier coverage and live Pi acceptance remain unfinished.


Managed shutdown now acknowledges durable admission closure separately from
controller termination. The controller retains its owner lock and finish IPC
until dependent processes stop, including when tracked work is already empty.
Three real-child supervisor tests, existing parent ordering tests and the full
529-test Python suite pass. No live coverage/release claim or deployment is implied. Full
background coverage and trusted container-exit evidence remain required.


Managed cleanup now treats forced/nonzero media/backend exit as unclean, while
still attempting controller cleanup and retaining explicit parent ownership on
failure. Legacy cleanup keeps its default behavior. Four new tests include real
SIGTERM/SIGKILL child outcomes; full 533-test Python suite passed. External delivery/physical Pi
cleanup remain unproven by process exit. Offline-command native run `47424904612`
passed; acknowledged-shutdown native validation remains pending.


Managed A/B parents now supervise required media-process liveness before backend
start and during polling. Dependency failure triggers ordered cleanup; default
legacy behavior remains unchanged. Three new tests and the full 536-test Python
suite pass.
This is not coordinator readiness, durable process-failure evidence or actual Pi
fault acceptance. Acknowledged-shutdown native run `47425705427` passed.


Durable supervision responsibility is now implemented at the gate/controller
layer: reserve before workers, explicitly confirm after closed-admission clean
exit, retain unknown after restart, and never clear unrelated work. Five tests
pass, along with the full 541-test Python suite. Daemon/parent handshake wiring remains the immediate
next integration; no active runtime coverage is claimed yet. Strict-exit native
run `47426354681` passed.

Required-media supervision native run `47426877067` also completed successfully.


The supervision contract is now wired into managed controller startup before
readiness and parent shutdown after all clean dependent exits. Pending parent
exceptions skip completion. Unconfirmed termination persists runtime responsibility
for unknown-on-reopen review; confirmation never releases admission. Three new
tests, updated ordering fixtures and the full 544-test Python suite pass. Integration remains
default-off and requires native real-UID plus actual Pi acceptance.


Interrupted managed runtime records now have an explicit offline snapshot/evidence
review path, separate from invocation review. The CLI omits/rejects queue scope
for maintenance-only actions and leaves unrelated unknowns/admission unchanged.
Four new tests and the full 548-test Python suite pass. Actual process/container exit evidence must
still be collected independently; the command is not a verifier or live approval.


Container-exit observations now have a separate exact-run validator with strict
state, zero-exit, nanosecond timestamp and freshness checks. Five focused tests
pass, as does the full 553-test Python suite. It consumes supplied bounded bytes only and explicitly
does not authenticate them or verify a live barrier. Trusted HA/Docker collection,
restart exclusion and integration with held recovery evidence remain open.


### Collector authority decision recorded

Official-source review is recorded under “Collector privilege boundary” in
`cloud-installation-design.md`. Keep Docker/manager authority outside cloud tools
and WhatsApp workers. A restricted operator-side collector and isolated transport
fixtures remain to implement; no live privileges or extra service were added.
Runtime-review native run `47429463688` passed all four jobs on `d894cc3`.


Restricted operator transport is now implemented in `cloud_docker_inspection.py`
and tested with local Unix HTTP fixtures. The remaining collector work is trusted
HA app/run binding, image/exit validator orchestration and deployment-boundary
selection, followed by actual Pi evidence; the transport is not live-wired.


Combined stopped-bundle collection now joins image/exit validators and transport,
with complete second-pass reinspection and no partial public results. The remaining
collector work is trusted app/run provenance and held restart exclusion, then
joining preservation/recovery/health evidence into the reviewed operator flow.

Transport native run `47431315413` passed on `a4da5a4`. The actual Unix transport
and combined collector now also have a focused integration fixture (`17a2c19`),
with all seven collection tests passing locally; native collector run
`47431706953` is still pending and predates that additional fixture.


An explicit local collector command and operator guide are now available:
[container inspection](cloud-container-inspection.md). The command does not
supply the remaining trusted HA bindings or held restart barrier, and is not
packaged as a cloud tool or enabled in existing HA apps.


Source review corrected the collector direction: normal upstream HA app stop
removes the container, so an after-stop Docker snapshot is not a universal gate.
Keep retained-object inspection diagnostic; use durable managed-runtime records,
correlated Supervisor operations and restart exclusion for the production path.
See the correction in `cloud-installation-design.md`; installed behavior is not
yet verified. Missing objects remain errors, never automatic clean-exit evidence.

Combined collector native run `47431706953` passed on `a6e963f`. The operator
command run `47432295384` is still active; latest removed-object regression
passed all five focused transport tests locally.


Durable supervision history is now available through ledger-only
`inspect-supervision`, with recorded/reviewed/unresolved outcomes kept distinct.
Exact Supervisor/container-run correlation remains unfinished; random runtime IDs
and lexical pagination do not establish chronological identity.


New managed reservations now record an atomic durable per-ledger `run_sequence`;
old records remain unsequenced. This supplies reservation order, not HA container
identity or successful startup. Operator command native run `47432295384` passed
on `d1c305a`; history native run `47432935191` is still active.


Cleanup audit now covers nested deleted payload handles consistently with named
file recursion and rejects symlinked audit directory entries. Local fixtures
passed; actual Pi storage/process inspection remains an external acceptance gate.


Added real Linux `/proc` acceptance coverage for unlinked payloads and duplicate
handles. This new test is explicitly skipped on macOS; wait for native CI evidence
before treating it as passed. Actual HA namespace/storage acceptance remains open.

Managed sequence native run `47433308719` passed. Actual Linux descriptor
fixture run `47434017333` is active on `535afed`; do not substitute the earlier
audit run for evidence of that new test.


Cleanup audit now refuses clean results when surviving processes lack an fd
inspection surface or no process was inspected, and reports descriptor/process
races separately. Linux native and actual Pi coverage remain separately tracked.


Native run `47434017333` hit an oversized-request test-client broken-pipe race on
AMD64. The fixture now verifies header-only early 413 rejection; production
behavior is unchanged. Nine focused RPC tests passed after correction. New native
source validation is required before treating this test cycle as fully passed.


Read-only HA inspection refreshed at 2026-12-04 22:04 UTC: all three apps started
at A/B 0.1.30 and gateway 0.0.8, with protection on and Docker/Supervisor/Core API
access off. A/B auto-update remains enabled; gateway auto-update is disabled and
it has no ingress panel. No live settings changed. This closes stale inventory
uncertainty, not image provenance, account health or installer acceptance.


Read-only setup preparation now has one operator command, `cloud_prepare_setup.py`,
using the existing restricted inventory transport/planner. Live installer UI,
trusted complete evidence and approved execution remain unfinished. Corrected
native run `47434506298` passed all jobs, including 581 tests without skips on
both architectures; real Linux descriptor acceptance is now verified in CI.


Next setup implementation: bounded Supervisor-only ingress review surface, then
separate presentation-process supervision and candidate metadata, with native/UI
verification. Keep operator execution external to the gateway and its self-update;
full consent/provenance/rollout wiring remains required. See the selected boundary
in `cloud-installation-design.md`; this is not an installed panel.


Ingress presentation HTTP boundary is implemented and locally socket-tested in
`candidates/setup_ingress.py`. It has no report loader or management authority;
next wire a separately supervised presentation process and reviewed candidate
ingress metadata, then validate the actual rendered view and route isolation.


Presentation daemon/launcher are implemented with bounded stdin delivery, exact
readiness, minimal environment and explicit cleanup. Next: candidate packaging
and startup integration, presentation filesystem/UID boundary, trusted view
production, then actual UI/ingress verification. No installed panel is claimed.


Optional gateway panel profile now packages/starts the presentation child and
fixed route review; default profile is unchanged. Desktop/mobile visual review
passed. CI now builds the optional image and exercises its actual child without
network. Next: verify native profile results, presentation OS/filesystem isolation,
full trusted setup observations and external approved coordinator/consent flow.


Optional setup profile now requests a dedicated unprivileged presentation UID/GID,
clears supplementary groups and inherited descriptors, and fails closed without
root fallback. Local focused/full tests passed. Native actual identity checks are
pending; filesystem credential isolation and live ingress remain separate gates.


Optional panel storage precondition now checks private root-owned data/options
metadata without reading credentials or changing permissions; invalid storage
keeps the panel off while routes launch. Local regression passed. Packaging native
run `47437836684` passed; identity/storage native evidence is tracked separately.
Actual HA provisioning, other credential locations, trusted setup snapshots and
external coordinator integration remain unfinished.


Native panel identity run `47438218861` passed on both architectures. The next
native fixture also tests real private synthetic storage denial under that UID;
its result must be recorded before claiming that additional boundary verified.
This does not replace actual HA provisioning/permission inspection.


Storage-prerequisite native run `47438620216` passed all four jobs. The later
actual filesystem-denial probe remains active as `47438969624`; retain that run
and inspect its exact optional-panel step rather than treating the prior identity
checks as proof of the new probe. No deployment or notifications occurred.


Native private-storage probe `47438969624` passed both architectures; optional
panel checks are now natively verified for the synthetic boundary. Next core
integration work: complete authenticated preservation providers and trusted
rollout observations. A new two-pass bound preservation collector rejects drift
and returns only role-keyed HMACs; it does not assert provider completeness or
make a maintenance grant. Actual HA acceptance remains separate.


Supervisor app-info preservation now has a bound provider joined to the two-pass
collector in tests. It rejects redacted options, missing persistent fields and
account mismatches. Next: actual protected runtime-file/secret inventory and
verified-absence provider, then trusted coordinator observations. No live token
loading or management access has been enabled.


A bounded protected-file reader now supplies keyed private-state fingerprints
without returning contents. The exact artifact-specific inventory and trusted
root binding still need implementation/review; no live files have been read.
The final focused reader tests passed, including directory replacement and
permission metadata drift. Bound-collector native run `47439755306` passed.


Source-layout inventory now covers current account/gateway provisioning files,
with explicit effective feature flags and expected owners. Optional leftovers
remain fingerprinted. Reader supports explicitly reviewed traversable directories
and public TLS files without changing modes; secrets remain private. Actual image
layout/profile/root binding and live completeness remain unverified. Supervisor
provider native run `47440202688` passed.


A native integration fixture now joins source-layout files through the Supervisor
provider and HMAC collector to actual journal drift refusal for A/B/gateway.
Verify its exact-source run before treating that composition as tested. The test
uses synthetic health/artifact observations and is not live rollout acceptance.


Operator preservation collection is now available as an explicit private-stdin
command, with existing key loading and canonical separate account roots. Local
composition/refusal/redaction tests passed. The command is not a cloud tool or
live authorization; exact deployed profile/root/authority, maintenance and
recovery evidence still need integration with the rollout coordinator.


The native preservation fixture now covers the operator entry point, real key
loading, root-binding failure and missing-key non-regeneration, with private
stdin/output checks. Its exact-source run must pass before claiming those added
checks verified. No live environment configuration is implied.


Operator implementation native run `47442373200` passed; expanded entry-point
fixture run `47442672862` remains active. README and Dot guide now distinguish
operator collection from discovered cloud tools, and the obsolete historical
0.1.16 installation imperative has been removed. No code/deployment change.


Official HA sources identify a separate admin custom-panel/`supervisor/api`
frontend route for future setup controls. Prototype an exact-bound read adapter
without exposing credentials or mutation, then connect durable consent and server
coordination. Do not convert the current static ingress panel into an arbitrary
management proxy or replace the journal with browser state.


Expanded operator entry-point native run `47442672862` passed all four jobs.
Synthetic preservation composition now includes the CLI/key/root failure cases
on ARM64 and AMD64; live source/profile/authority and rollout integration remain
unverified. No native run is currently pending from this preservation sequence.


Bound frontend read adapter is implemented with eight passing Node tests and
native CI wiring. Next: integrate the read review in an uninstalled local custom
panel candidate, verify rendering and actual admin/connection behavior in a
synthetic harness, then connect durable consent/coordinator work. No write control
or cloud-visible management method exists.

- [x] Build and locally inspect the explicit-refresh HA admin review candidate
  with synthetic A/B/gateway data. Desktop/mobile, admin/context loss, invalid
  binding and error-redaction checks passed; 8 adapter tests passed. Adapter
  native run `47444226640` passed both architectures.
- [ ] Validate custom-panel registration against the actual HA frontend during
  approved deployment; add durable consent/rollout integration before exposing
  installation or upgrade controls. Candidate has no mutation controls.
- [x] Package the admin review UI reproducibly with exact A/B/gateway bindings,
  admin-only configuration snippet and module checksums. Three local builder
  tests pass, including refusal to overwrite an existing output or symlink.
  Approved HA registration and durable rollout backend remain pending.
- [x] Add running-image observations for intermediate mixed-version rollout:
  exact reviewed per-role bundle/run bindings, second-pass restart detection,
  redacted output and explicit operator CLI mode. Twenty-two collection tests
  pass. Trusted live identity wiring and independent account health still remain.
- [x] Join inventory, running images and preservation through a single private
  operator command, with repeated agreement checks and total freshness budget.
  Five integrated review fixtures, two command tests and 42 rollout-family tests
  passed. This connects existing collectors but does not establish source trust,
  health, recovery or maintenance authority; executor wiring remains gated on
  those independent facts.

- [x] Preserve a redacted run-identity comparison token across joined image
  collections; reject reused preservation timestamps between passes. Two new
  regression cases pass. Expanded Linux private-file operator fixture prepared;
  its native execution remains to verify.
- [x] Research and document the supported HA custom-panel → admin-only Core
  WebSocket handoff for durable consent. The design keeps consent/journaling out
  of browser storage and the cloud gateway, with explicit unknown-outcome rules.
- [ ] Implement and test that optional Core integration against a pinned supported
  HA version after defining its authenticated collector channel. Core admin access
  alone does not supply other apps' private roots, Docker provenance or recovery
  verification. Do not replace those dependencies with browser assertions.
- [x] Add durable exact-plan maintenance consent to the existing rollout journal
  and executor checks. Six consent cases and all 50 rollout-family tests pass.
  Missing/revoked/expired consent prevents dispatch; revoked claims remain
  uncertain without automatic retry. Authenticated HA endpoint/UI integration
  must still supply this store and actual owner/admin consent.
- [x] Prepare the next runtime candidate release record with exact source/profile,
  publication verification steps and managed-runtime activation/rollback limits.
- [x] Publish and independently registry-verify candidate 0.1.34 / 0.0.12: native
  run `47447304416` and publication `47448013448` passed; all six images and three
  indexes independently verified. HA version fields remain unchanged.
- [x] Verify the expanded joined-review/private-file fixture natively: run
  `47446856063` passed both architecture pipeline steps and all four jobs on
  `ac29f77`. Publication source `3b016bf` still requires its separate run result.
- [x] Join server-owned plan review/status, mandatory durable consent and one-step
  rollout actions behind a strict internal admin controller. Six controller cases
  and all 56 rollout-family tests pass. Actual HA authentication/command registration
  and trusted collectors remain to wire; this library is not an exposed endpoint.
- [x] Implement candidate HA command registration using actual 2026.12 admin/owner
  decorators, exact payloads and executor-thread dispatch. Nothing installed.
- [x] Run the pinned official-Core bridge fixture on AMD64 and ARM64: run
  `47449425387` passed both jobs on `fac76b4`, including the explicit fixture
  PASS markers. Connections and Supervisor operations were synthetic.
- [ ] Finish trusted integration initialization/collector access, browser consent
  wiring, actual WebSocket/session acceptance and approved packaging.
- [x] Add fixed-command browser coordinator with explicit review binding, strict
  response validation, owner/window guards and read-only behavior after an
  uncertain write. All 14 JavaScript tests pass.
- [x] Connect optional visible review/consent/status controls with lifecycle
  invalidation. Synthetic desktop/mobile interaction and visual checks passed;
  default bundle config keeps them disabled. Uncertainty survives reconnects.
- [ ] Connect the trusted backend initializer and validate actual HA session/UI
  behavior during separately approved installation. No live control is enabled.
- [x] Run the expanded pinned-Core fixture through loopback authenticated
  WebSocket sessions on both architectures. It uses real ephemeral HA users,
  refresh/access tokens and ActiveConnection dispatch, checking member/admin/owner
  boundaries and server-derived consent identity. Only rollout operations remain
  synthetic; the HTTP app is a minimal test harness, not integration startup or
  deployed HA. Credentials stay inside the isolated container and are not printed.

  Native run `47451566011` passed AMD64 and ARM64 on `97df3e0`, with
  explicit authenticated WebSocket PASS markers in both logs. Earlier harness
  runs exposed missing registry initialization and a client-value echo assertion;
  both were corrected without bypassing authentication or weakening server-data
  redaction. Deployed session/UI acceptance remains separate.
- [x] Verify bridge stop/drain lifecycle natively: registration now returns an
  async hook that removes only its own commands, rejects late handlers and waits
  for executor work before journal closure. Caller cancellation cannot cancel
  the underlying worker. The expanded fixture tests a cancelled drain waiter,
  pending work, repeat stop and foreign command replacement. Native run
  `47452127613` passed both architectures on `d83b032`, with both lifecycle and
  authenticated-session PASS markers. Trusted integration bootstrap is still pending.
- [x] Add an opt-in authenticated account-health transport restricted to
  `connection_status` with empty arguments. It retains only exact boolean
  connected/logged_in/pairing fields, preserves unhealthy observations and never
  changes grants. Nine local TLS transport tests pass. A real Go MCP A/B fixture
  now checks this path too; local execution could not start because Go is absent.
- [x] Verify the new health probe against real Go MCP in native CI: run
  `47452778749` passed all four jobs on `88e436f`, including both A/B TLS steps.
  Endpoint metadata alone is not cloud, media or recipient acceptance.
- [x] Connect optional A/B health probes inside the read-only review's repeated
  image/configuration checks. The CLI takes explicit private endpoint/CA/token
  bindings, enforces separate tokens and fixed five-second transport deadlines.
  Eleven focused review/CLI tests pass; malformed probes, errors, restarts and
  elapsed deadlines reject the whole review. Unhealthy states remain explicit.
- [x] Verify the joined health path natively: `47453319637` passed both
  architectures on `cd913dd`, including private-file/HMAC health composition
  and authenticated bridge lifecycle checks.
- [ ] Finish trusted executor observation/preflight wiring. Review output still
  grants no execution authority and does not establish gateway health, account
  identity provenance or recovery.
- [x] Reproduce and fix ambiguous upstream response parsing: duplicate JSON
  fields (including conflicting nested health), NaN/Infinity literals and RPC ID
  type coercion are rejected in JSON/SSE. Initial regression exposed five
  accepted-invalid cases. Full regression passed 665 tests (one Linux-only skip);
  native run `47454220553` passed both architectures on `687b208`, including all
  ten TLS tests, bridge lifecycle and private review. No automatic resend was introduced.
- [x] Add exact named-backup metadata review with a read-only transport. Two
  bounded reads require the selected copy, three baseline app versions and an
  explicit creation window; mismatches fail without returning raw identifiers.
  Five local cases pass. Metadata never sets recovery_verified or authorizes
  a restore/update.
- [ ] Establish archive integrity/decryptability and supported recovery evidence,
  then connect that evidence to trusted preflight. Backup metadata alone is not
  sufficient. No live backup read, creation, download or restore has occurred.
- [x] Inspect pinned Supervisor/SecureTar format and distinguish first-member
  password validation from all-required-member verification; document legacy
  versus authenticated-encryption limits.
- [x] Run synthetic archive conformance on both architectures: `47455391260`
  passed on `95295a2`, including plain/v2/v3 payload reads, password rejection,
  second-member corruption/truncation and temporary fixture cleanup.
- [ ] Wire trusted backup acquisition and independently approved recovery evidence
  around the native-tested verifier and worker. No real backup, password or
  restore access was involved in format conformance.
- [x] Verify the new archive verifier core natively: `47456701377` passed on
  `daf848a` for AMD64 and ARM64. It binds a private regular
  input to the caller's expected hash, checks all three app versions and streams
  complete plaintext/ciphertext without extraction. Limits are cooperative;
  hard resource enforcement and live provenance remain to integrate. Synthetic
  cases include damaged archives, unsafe/duplicate members, bad hashes, input
  permissions, expansion/member/time limits and no plaintext output files.
- [x] Implement a Linux child-process wrapper with bounded anonymous IPC, generic
  errors, minimal environment, CPU/address-space/core/file-growth limits and
  parent wall timeout/process-group cleanup. Native run `47457382966` passed on
  `c68c46d` for both architectures: all six archive profiles match, and five
  process/resource tests pass. Local backup regression: ten pass, one Linux skip.
- [x] Implement exact-copy streaming download transport with explicit location,
  expected size, fixed Supervisor origin, bounded chunks/deadline, generic errors
  and no retry. Native run `47457943642` passed all five loopback cases on
  both architectures at `eb46366`; strict MIME type matches pinned Supervisor.
- [x] Compose metadata review, private staging, download, resource-limited archive
  verification and metadata recheck; native run `47458485374` passed both
  architectures with full synthetic acquisition and normal/error/crash cleanup.
  Live acquisition and trusted recovery evidence remain unapproved/unwired.
- [x] Implement acquisition composition and exclusive private staging: repeated
  metadata, exact download/hash/size binding, worker verification, cleanup before
  success, failure cleanup and next-entry orphan reaping. Six local/native cases
  and the real HTTP/archive-worker composition pass on `84c711b` in native run
  `47458485374` for ARM64 and AMD64.
- [ ] Connect startup orphan reconciliation and trusted operator provisioning;
  current acquisition code is not installed or exposed. Namespace deletion does
  not establish physical media erasure or operational recovery.
- [x] Add explicit credential-free staging reconciliation and an async HA bridge
  registration gate that awaits cleanup. Native run `47458899422` passed on
  `0f8ebe5` for both architectures: failed/cancelled startup exposes no commands,
  successful cleanup precedes registration, and seven staging cases pass. No
  live installation.
- [ ] Provision the trusted integration bootstrap to use the staging gate and
  bind operator credentials/backup selection. A helper alone is not deployed
  startup cleanup or verified recovery.
- [x] Harden the journal prerequisite for trusted operator initialization: reject
  unsafe existing directory/file permissions, hard links, symlinked SQLite
  sidecars and nonregular files without chmod/repair. Reproduced old acceptance;
  61 local rollout and nine adapter/configuration cases pass. Native run
  `47459352415` passed on `094fcb0` for both architectures, including eleven
  journal cases and the existing HA/startup/acquisition checks.
- [x] Implement explicit operator resource ownership: staging reconciliation,
  journal/consent/adapter/controller initialization, failure/cancellation cleanup,
  command registration and drain-before-journal-close lifecycle. Native run
  `47459744968` passed on `33435dc` for both architectures. No automatic provider call
  or consent is introduced; trusted providers/provisioning remain to connect.

- [x] Track/drain cancelled startup cleanup with an integration-wide barrier;
  native run `47460124052` passed both architectures on `dd4ead6`. Actual
  integration unload/stop-event wiring still must invoke this barrier.
- [x] Implement shared operator lifecycle ownership and a shutdown barrier for
  pending/cancelled startup cleanup. Stops reject new starts and retain runtime
  ownership until journals close. Native run `47460124052` passed on `dd4ead6`
  for both architectures, including overlapping/cancelled start/stop cases.
- [x] Wire the candidate barrier into actual HA STOP and explicit unload/reload;
  native run `47460544972` passed both architectures on `f46e975`. A configured
  integration package and live installation remain unfinished.
- [x] Add candidate lifecycle wiring for the actual HA STOP event and explicit
  unload/reload ownership. Native run `47460544972` passed on `f46e975` for
  both architectures, including real-Core shutdown and reload acceptance. No
  live integration installed.
- [x] Build deterministic namespaced operator library bundles with import closure,
  relative imports, colocated catalog and source/generated hash manifests. Two
  local packaging tests pass. Native run `47461038441` passed on `34d1dee` for
  both architectures, including generated lifecycle and encrypted child worker.

- [x] Recheck installed non-secret capability metadata (Dec 5, 01:28 UTC): A/B
  0.1.30 and gateway 0.0.8 all report started/protected, with no Supervisor/Core/
  Docker/full/host access. A/B auto-update remains enabled; advertised versions
  remain unchanged. No WhatsApp read or runtime mutation was performed.
- [ ] Define and implement the authenticated provider channel with explicit
  account-owned state versus host image/recovery sources. The installed gateway
  has no privileged API access; a Core admin UI does not itself supply the
  missing app-private or Docker evidence. Preserve current permissions.
- [x] Implement fixed read-only account observation protocol with separate credential,
  server-selected role/profile, random request nonce, bounded strict JSON and
  non-authoritative redacted facts. Seven local isolation/replay/malformed/time
  cases pass locally and on amd64/arm64 in native run `47461835363`
  (source `00c6fe24e5b95537c14a6b706a23ac7049f5e8a0`). No listener or live
  reader is activated.
- [ ] Connect authenticated bounded transport and account-owned complete-state
  readers; protocol authentication checks alone do not establish deployed source
  provenance or usable rollout preflight.

- [x] Implement opt-in observation HTTPS client with explicit account CA/IP,
  fixed observe route, bounded framing and total network deadline. Seven loopback
  TLS tests pass locally and on amd64/arm64 in native run `47462546917`
  (source `aec1809eccc508fd3ce70aad5cd59bd3db62df50`). No production listener,
  credentials or live reader is activated.
- [ ] Wire a separately authenticated observation endpoint and real account-owned
  readers, with private credential/certificate provisioning and startup lifecycle.

- [x] Implement explicit private observation TLS listener with bounded concurrency,
  closed request contract and stop/retry ownership. Eight tests pass locally and
  on amd64/arm64 in native run `47463127998`, exact source
  `ef515214bbe86fb459ac519a555e75396b2a2f65`. No startup activation or provisioned credentials.
- [ ] Connect the listener to actual account-owned readers and private provisioned
  credentials/certificates; prove full preservation coverage separately from the
  read-only digest/count response.
- [x] Separate local protected-state observation from the full host configuration
  digest: protocol v2 uses protected_state_digest and rejects v1. Real file/gate
  reader is implemented; all nine tests, including eight real UID-specific cases,
  passed on amd64/arm64 in native run `47463694326`, exact source
  `0e2c4fcbdd22b123b5f781bb2ad33809d6b61493`. Local profile binding also passes;
  UID-specific cases are not claimed as Mac acceptance.
- [x] Implement operator composition of account-local fingerprints and host
  metadata without account host-API grants. Six collector tests pass locally and
  on amd64/arm64, together with the real TLS/files/gates integration fixture, in
  native run `47464141681`, source `d0cf8112f13a6e1efcea2f4822b0cf2d66e9dd1b`.
- [ ] Wire and provision the composed collector in the operator runtime; verify
  endpoint/source roots, UID access, artifact/profile provenance and host identity
  before activation. No live permissions are implied by the synthetic tests.
- [x] Implement separate authenticated read-only maintenance status for root-file
  readers and non-root owners, preserving modes/UIDs/SQLite ownership. All nine
  status cases and the real UID 65532 fixture passed on amd64/arm64 in native run
  `47464757883`, source `7918c3588282f773f3eff2d3d3442d479e9fdb5b`. Three protocol
  cases also pass locally; Linux-only cases are not claimed as Mac acceptance.
- [x] Implement explicit status-credential provisioning/loading and optional
  maintenance-daemon/child lifecycle wiring. Four config, seven daemon and eleven
  supervision cases pass locally; isolated A/B assembly imports pass. Native run
  `47465640941` passed four config/all eight daemon cases plus the provisioned
  cross-UID fixture on amd64/arm64, source `59f17d0cf0794f6e112438c812042679a4b81106`.
  No default activation.
- [ ] Wire root observation service setup and account startup options, include
  all new private configuration in protected inventory, provision operator endpoints
  and verify deployed source coverage under explicit activation approval.

- [x] Implement fixed-path root observation service setup and include its private
  files/status binding in preservation inventories. Local inventory/file checks
  and isolated A/B imports pass. Native run `47467041961` passed the provisioned
  service fixture and nine listener cases on amd64/arm64, exact source
  `95bb6b8bd83593e1ebab731500f59ab74c1b06d1`, including same-port restart and
  rejection of encrypted keys without password prompts.
- [x] Separate artifact authentication from preservation equality in protocol v3.
  Reproduced the false-drift bug with a failing regression, then excluded artifact
  binding from material HMAC/full-config equality while retaining account/inventory
  binding and expected software-profile validation. Eight collector cases pass
  locally and natively. Run `47467613565` passed on amd64/arm64 at exact source
  `5ec3f473941db83e03dde7f2b336080388533c85`, including ten real-reader cases,
  artifact-replacement/TLS preservation, stale-profile denial and root/cross-UID fixtures.
- [ ] Wire expected before/target profiles from reviewed artifacts into operator
  setup/upgrade configuration; never adopt a server-advertised profile as approval.
  Treat inventory coverage changes as a separate reviewed baseline transition.

- [x] Add lifecycle-only observation checks and optional managed-runtime polling/
  ordered-close hooks. Ten listener, ten runtime and five entrypoint tests pass
  locally. Native run `47468245242` passed ten listener/ten runtime cases and
  the root service fixture on amd64/arm64, exact source
  `55a59783b0149c61c1250d327b38eec4bbafd8f3`. No account startup activation.

- [x] Wire explicit trusted-launcher observation binding into both assembled account
  entrypoints, fixed status path, dependency checks and ordered cleanup; default
  script entrypoint stays disabled. Four binding, six entrypoint and ten runtime
  tests pass locally. Native run `47468674010` passed on amd64/arm64, source
  `e0f96008c298facb992bc92e00c147c35a7d14af`, including assembled-entrypoint
  lifecycle tests and the separate real root service fixture.
- [ ] Supply independently verified artifact bindings through the installer/launcher,
  provision private observer material and wire the gateway startup path. No options
  or server-advertised identity may stand in for independent image verification.

- [x] Implement gateway-only empty participant roster with durable lifecycle
  supervision, without claiming request admission coverage. Local provision,
  actual-child supervision, controller and inventory tests pass. Native run
  `47469168532` passed on amd64/arm64, exact source
  `15b83614c3a8f98890f7edc0e4a4cd0bba5b1b95`, including the real cross-UID
  status and root TLS fixtures with the gateway-only roster.
- [ ] Wire gateway parent to its lifecycle owner and root observer; preserve
  tunnel behavior and retain uncertainty after forced/unconfirmed child exits.

- [x] Wire opt-in gateway observation/lifecycle ownership into both candidate
  parent variants, with native Linux UID selection and failure-aware shutdown.
  Local assembled/lifecycle/binding/supervision tests pass. Native run
  `47470220219` passed on amd64/arm64, exact source
  `8df2e4007fbff552a85a94d4046d4cc1b42074b6`.
- [x] Verify the assembled gateway root/non-root/TLS fixture natively: passed
  on both architectures in `47470220219`. Synthetic fixture only.
- [ ] Complete trusted launcher/provisioning and explicit deployment acceptance.

- [x] Fix held-supervision observation mismatch found by the native gateway
  fixture; retain active/unknown counts and false authority flags. Regression
  reproduced failure before the fix; eight protocol/all eleven status cases and
  the gateway fixture passed natively on both architectures in `47470220219`.

- [x] Implement exclusive root observation-file provisioning with in-memory TLS
  identity verification, independent secrets and refusal to repair partial state.
  Two local cases pass. All seven cases and gateway composition passed natively
  on amd64/arm64 in `47470652228`, exact source
  `4bf57e520d749b707f2f1b540cad41db1cf53b6d`.
- [ ] Wire explicit provisioning into the reviewed installer transaction and
  distribute private endpoint/CA/token bindings without exposing credentials.

- [x] Add root-private operator endpoint binding initialization/loading and construct
  the existing remote preservation collector with independently supplied profiles.
  Local non-root denial passes. Native run `47471199398` passed all five cases
  and full TLS composition on amd64/arm64, exact source
  `fdc3d9d121873545d18fefe586ed64ae9137a2d2`.
- [ ] Connect explicit binding creation/loading to the installer transaction and
  operator lifecycle without permitting caller-supplied approval or image identity.

- [x] Correct operator STOP listener double removal found in native logs; add
  a real-Core ERROR assertion to direct and packaged lifecycle acceptance.
  Two local bundle tests pass. Native run `47471579082` passed direct/packaged
  real-Core STOP acceptance on amd64/arm64 without the previous logged error,
  exact source `04c1b3af11e19c40c0b612bca13ad9f7782d4145`.

- [x] Connect remote private observation bindings to the existing installation
  review command alongside image/inventory/health composition; reject mixed
  modes and fail without local fallback. Four command/nine review cases pass
  locally and natively on amd64/arm64 in `47472003467`, exact source
  `2e0980b6b425e597c15a1e4cbd171454520e02a7`. This does not authorize execution.

- [x] Add optional server-bound remote inspection to the HA operator lifecycle,
  namespaced bundle and read-only authenticated `inspect` command; return only
  a fresh redacted summary without changing consent or rollout state. Local
  provider/admin/bundle tests pass. Corrected native run `47472784708` passed
  real-WebSocket access and isolated packaging on amd64/arm64, exact source
  `a00b79d7bcbe2ad66c65d26f6bdaf7c1655d44ad`. No live registration.

- [x] Bind coordinator inspection to the reviewed proposal and fresh canonical
  server summary; preserve uncertain-write restrictions. Nine Node/seven admin
  tests pass locally and on both native runners in `47473174502`, exact source
  `c6a693d9a60fa8e1c333f910b94e2516bffe96f6`, alongside real HA access and
  packaged lifecycle checks.
- [x] Add the explicit inspection control/display to the setup panel. Synthetic
  browser checks at 1200px and 390px confirm readable rows without overflow,
  administrator-only reads, owner-only approval, error redaction and snapshot
  reset on identity change. Nine coordinator and three panel-build tests pass.
  Source only; no live HA installation or permission change.

- [x] Implement an offline, root-only service-to-operator binding transfer with
  exact reviewed URLs, per-account source validation and source rechecks. No
  private service keys are copied and existing destination files are preserved.
  All eight client-binding cases passed natively on AMD64/ARM64 in
  `47474061285`, exact source `2024c423b5cd8b76fe2d72a92fb71341eb61b384`,
  alongside HA bridge, packaged lifecycle and TLS composition checks.
- [ ] Connect this transfer to trusted installer mounts and activation; the helper
  alone does not establish deployment or endpoint health.

- [x] Verify provisioned service-to-operator binding transfer through the real TLS
  composition fixture on both native architectures. Run `47474412721` passed at
  `55a2d1c83b14080025f943501e708b26866fcb59`: generated independent credentials
  and preservation keys, restart, drift, isolation and redaction.

- [x] Connect optional root-private startup binding loading to ordinary A/B and
  gateway entrypoints; add exclusive installer initialization with account checks.
  Native run `47474888137` passed all nine startup cases, account entrypoints
  and gateway composition on AMD64/ARM64 at exact source
  `515df9b3015200a79abc37007bc04d1625cf4ed1`.
- [ ] Implement reviewed startup-binding replacement/rollback in the installer
  transaction with independent image verification; binding metadata is not
  artifact attestation and cannot renew cloud grants.

- [x] Run the full local regression suite after persisted startup binding work:
  793 total, 760 passed, 33 platform/ownership fixture skips. Correct the old
  gateway routing fixture to exercise route launch and overlap denial after the
  new private startup read. Five focused gateway routing tests pass.
- [x] Verify those routing tests in the native workflow using the existing
  synthetic TLS certificate fixture. All five passed on AMD64/ARM64 in
  `47475529536`, exact source `26933e23ffbcd809936133f4a2a6a8540f196fca`.

- [x] Implement root-only exact startup binding replacement and inverse operation;
  prevent account/feature changes, preserve interrupted staging and distinguish
  an already-observed target. All thirteen startup cases passed natively on both
  architectures in `47475979060`, exact source
  `55efe491b493293bf2277739d36e45d128e67c5e`. This helper does not authorize or
  activate an installation.
- [ ] Connect transitions and reviewed pending-state cleanup to the installer
  journal, verified image checks and owner consent; test actual upgrade/rollback.

- [x] Refresh actual HA app and host baseline without WhatsApp calls or mutations
  (Dec 5, 04:00–04:01 UTC). Versions and started state remain as above; host reports
  healthy/supported. Record A/B auto-update as a rollout coordination requirement;
  do not promote candidate versions to the stable store before approved deployment.

- [x] Add read-only automatic-update checks to the actual Supervisor adapter
  preflight before journal claim/mutation. All eight cases passed natively on
  AMD64/ARM64 in `47476760136`, exact source
  `0fd633046a47feab80f5736e806120ab383e31d0`. The guard changes no app settings
  and is not a maintenance barrier.
- [ ] Integrate explicitly approved automatic-update coordination/restoration
  with the reviewed installer baseline and existing recovery/quiescence checks.

- [x] Show strict, read-only automatic-update status through inventory, combined
  review, authenticated inspection, coordinator and panel. Local data/packaging/
  Node checks and desktop/mobile synthetic visual checks pass. Native run
  `47477312376` passed on AMD64/ARM64, exact source
  `4febf85dc3b60ab51753bbecb50db6ee2a57c58f`.
  Missing fields fail closed and changing auto-update state invalidates review.

## Tracked supervision diagnostics — source only

The read-only maintenance observation now distinguishes `supervision_active`
from total `active` work. Only active runtime reservations recorded by the trusted
supervision path count; ordinary tickets labelled `supervisor` do not. Unknown
or finished reservations do not count. A controller restart still makes unresolved
active work unknown and closes admission.

Account-observation wire protocol is now 4; local maintenance-status IPC is 2.
Clients and services require matching bundles and reject older responses. The
preservation fingerprint retains its existing `account-observation-v3` material:
these diagnostic counters are not configuration changes.

This is not a maintenance barrier. A supervised parent may still own background
WhatsApp/archive work. Neither subtracting the count nor seeing a held phase
permits backup, update or release. Admission/drain/release rules are unchanged;
`live_barrier_verified` and `execution_authorized` remain false. No deployed
service, permission or tunnel was changed. Full local regression: 806 tests,
769 passed and 37 Linux/root fixture skips. Native run `47478282859` passed on
ARM64 and AMD64 for source `8116b1239d438dc885784dba9defc1e7ac41cda3`. Logs
confirm tracked/untracked counter checks, malformed-response rejection, held-gate
admission denial, actual UID-separated status and assembled gateway TLS coverage.
This is source validation, not image publication or HA installation.

## Parent control channel — source candidate

Managed Person A/B and gateway controllers now require a dedicated inherited
stdin pipe for ordered `drain` then `workers_stopped` commands. The parent uses
one deadline for writing and waiting for the exact acknowledgement. Tracked
controllers ignore SIGUSR1/SIGUSR2; those signals cannot complete supervision.
EOF, malformed/oversized/combined commands and confirmation before drain fail
closed. Unconfirmed runtime work remains unknown on restart. Ordinary untracked
cleanup remains available, but tracked startup without its pipe is rejected.

This replaces the earlier signal handshake in source only. There is no network
management endpoint, admission release or live change. Matching parent/controller
bundles are required. Descriptor possession is not protection against privileged
or same-UID OS debugging compromise. Trusted deployment/process isolation and a
live held barrier remain separate requirements. Full local regression passed:
809 tests, 772 passed and 37 Linux/root skips. Native run `47478965955` passed
on ARM64 and AMD64 for source `4b29f8077ab055a7e3a92af12359de9aeb93f49d`.
Both logs confirm unsolicited-signal denial, invalid/closed pipe handling, startup
binding rejection and assembled gateway/root-observer operation with UID 65532.
The daemon suite remains in its existing native lifecycle step; a redundant
second invocation was removed after reviewing the logs. No candidate image was
published and no HA installation changed.

### Next barrier integration: keep observation alive after workers stop

Source audit after native run `47478965955`: `finish_managed_children` closes the
root observer before confirming worker completion, then exits the status owner.
That is correct for final shutdown, but cannot supply a fresh remotely observed
held barrier to the installer. Normal Supervisor stop also removes the container;
retained-exit inspection cannot fill this gap reliably.

- [ ] Implement an explicit parent-owned maintenance state: close admission,
  confirm clean publisher/media/backend exits, retain controller and read-only
  observation, and hold only when both active and unknown work are zero.
  Parent lifecycle APIs and explicit generated request/wait hooks are implemented
  (see below); authenticated operator dispatch and installed acceptance remain pending.
- [ ] Exercise failure, parent loss and repeated requests without automatic worker
  restart, release, replay or uncertain-outcome erasure. Add an authenticated
  operator control path separately; observation credentials must remain read-only.
- [ ] Bind that state to exact account/runtime/image and maintenance consent before
  supplying rollout preflight facts. A counter snapshot still cannot authorize it.
- [ ] Separate maintenance-process health from WhatsApp connection acceptance.
  Current `connection_status` passes through admission middleware, so it is denied
  while held; stopping the backend also makes it unavailable. Do not require a
  live WhatsApp connection as proof of a stopped runtime or waive either test.
  Full account health must be checked during the separately authorized resume.

These are implementation obligations, not permission to stop or resume live apps.

## Observed standby lifecycle — source candidate

The trusted account-parent API `enter_managed_standby` now drains admission,
stops publisher/media/backend and checks clean exits, confirms supervision,
then requests a hold while retaining the controller and read-only observer.
`GatewayObservation.standby` performs the corresponding route-worker/panel stop.
Neither path releases external media ownership or route certificates. Final
shutdown still closes readers before the status owner and cleans resources last.

The inherited parent protocol adds ordered `hold` after `workers_stopped`. The
controller requires its own completed supervision and refuses active or unknown
participant work. Repeated successful calls remain held; no worker restart,
resume, reconciliation or permission change is provided. Missing owners, failed
drain, unclean exits and lost observation/hold confirmation fail without claiming
standby success. The caller still owns final cleanup on errors.

These are parent lifecycle APIs, not an installed operator action. Generated
entrypoints now have the explicit in-process request/wait hook described below. A separate
authenticated control path, exact runtime/image/consent binding, maintained parent
wait loop, recovery verification and authorized resume remain required. Observation
credentials remain read-only and all observation authority flags remain false.
Full local regression passed: 816 tests, 779 passed and 37 Linux/root skips.
Native retained-observer run `47479670353` passed on ARM64 and AMD64 for source
`83b5ad67677eb8a7051e18f5297d7ed838f89c0a`. Logs confirm real account-child
standby, active/unknown hold rejection, and actual gateway UID 65532 status/TLS
observation after worker exit, repeated hold and final cleanup. No live apps or
published images changed.

## Generated parent standby wait — source candidate

Generated A/B and both gateway profiles accept an optional in-process
`standby_requested` threading event. It requires bound observation, and A/B also
require managed runtime. The default is absent; no HA option, signal, MCP tool,
HTTP action or environment variable creates a request. Invalid request types are
rejected before startup, and missing observation prevents worker launch.

Once requested, the owned workers enter standby and the parent stays alive,
checking controller/observer liveness until final stop. It does not poll stopped
workers as a restart trigger, clear/release admission, or resume when the event is
cleared. Observation failure propagates through existing failure cleanup. Tests
exercise actual generated A/B parents and gateway with/without setup panel;
fixtures provide controlled child objects and a parent stop signal.

An authenticated owner-approved dispatcher still needs to create and bind this
request to the exact running parent and consent. Ordinary production entrypoints
pass no event and retain their existing behavior. Full local regression passed:
820 tests, 783 passed and 37 Linux/root skips. Native run `47480062218` passed
on ARM64 and AMD64 for source `27ca6f21e17dbd5abb93425551bb4ad0a1d83e70`.
Both logs confirm generated A/B and gateway wait-loop tests plus retained
standby when a request is cleared. Nothing was deployed.

Next source work: implement the [authenticated standby dispatch contract](cloud-installation-design.md#planned-authenticated-standby-dispatch-contract),
starting with exact runtime/request binding and durable intent/reconciliation.
Reuse the existing HA owner/consent checks; keep observation access read-only.
The successful native wait-loop tests do not complete that control path.

## Parent-local standby request handler — source only

`cloud_standby_request.ParentStandbyRequests` implements the request state for
one parent boot, with an independent control credential that must differ from
its observation credential. Identity discovery is authenticated; standby/status
bind exact account, profile, boot ID, request ID, approval ID and plan fingerprint.
A fresh boot receives a fresh random identity and cannot accept an old request.

The first request requires an injected authorization provider to return literal
true within a checked five-second clock interval. There is no default approval
provider. Identical accepted retries return current state without signalling
again; changed or competing requests are denied. Read-only status reconciliation
remains possible after consent revocation for an already accepted request.
Acceptance alone stays `requested`; only the trusted parent callback can mark
`held` after its real lifecycle checks. Failed requests cannot become held again.
Closing the handler denies further calls and never clears an accepted event.
All responses retain false barrier/execution authority flags.

Thirteen local tests pass, including concurrent identical/conflicting requests,
read-token denial, cross-binding/restart denial, lost-response reconciliation,
malformed/evidence-field rejection, authorization failure/delay, and closure during
authorization. Native run `47480724281` passed on ARM64 and AMD64 for source
`6712ebd724d81a84817b211a28fa093e63a516d5`; logs confirm concurrent retry/conflict
and restart isolation checks. This does not establish live transport or consent provenance.

This module is not yet packaged or instantiated by the generated parents. There
is no new listener, network route, credential provisioning or live invocation.
Authorization-provider provenance, parent held/failure callbacks, TLS transport,
HA owner-consent wiring and durable operator intent/reconciliation must be composed
before use. In-memory parent status is not a durable operator journal or proof
of a real deployed barrier. Existing integrations and permissions are unchanged.

## Durable standby dispatch — source only

`cloud_standby_dispatch.StandbyDispatch` uses the existing private rollout journal
and durable consent. A trusted caller supplies an independently verified exact
account/profile/parent-run binding and authenticated, bounded transport callback.
It commits one immutable intent before its one possible standby submission,
rechecks consent after commit, and never resubmits an existing intent. Construction
after process loss converts abandoned claims to unknown. There is no discovery,
approval creation, new listener, reset operation or automatic replacement key.

Reconciliation sends only status for the same stored request, including after
approval expiry. Replies must match the nonce, account, profile, boot and request,
use the exact schema, and arrive within the checked five-second interval. Failed
or late reads retain historical evidence with `observed_now=false`; a saved held
phase never becomes proof of a current barrier. Unknown, requested and failed
intents block a new parent request for that account. After a previously observed
hold, a separately verified new parent binding may receive its own distinct
intent under still-active consent; this is not replay to a replacement boot.

Twelve local tests pass. They use real SQLite and the parent request handler;
a separate SQLite connection proves the claim is committed before callback I/O.
Coverage includes all roles, concurrent callers, lost acknowledgements, restart,
revocation/expiry, binding drift, malformed/late replies and storage failure.
Native run `47481158059` passed on ARM64 and AMD64 for source
`0fd36a409865ba12c1b87a9ca09a091bc2493d06`, including committed-intent, concurrent
caller and lost-response/restart tests. The HA action integration below is newer
source; actual authenticated transport and parent lifecycle callbacks remain
unfinished. No deployment or live permissions changed.

## HA standby actions — uninstalled source candidate

The HA bridge now registers `whatsapp_cloud_setup/standby` as an owner-only write,
using the same exact `plan_fingerprint` and `approval_id` fields as other writes.
It accepts no caller-selected account, endpoint, runtime/profile or credentials.
All three `StandbyDispatch` providers must be bound server-side to the same
journal, approval and consent. Consent is checked before each role; any uncertain
result stops the remaining dispatches. Repeating the action cannot resend an
existing intent. `standby_requests_recorded` means requests were recorded, not
that maintenance, backup or rollout is authorized or complete.

`whatsapp_cloud_setup/standby_status` is an authenticated administrator read with
no scope arguments. It reconciles only stored requests, including after consent
expiry/revocation, and returns redacted per-role phase/current-read results.
It never resumes workers or creates requests. The operator initializer optionally
accepts trusted `standby_bindings` (profile digest, parent-run ID and request
callback per role); it constructs the dispatchers without calling those providers
or recording consent at startup. With no bindings these actions fail closed.

Full local regression passed: 847 tests, 810 passed and 37 Linux/root skips.
Native run `47481754088` passed on ARM64 and AMD64 for source
`b8c99fe43076e17b42aa92273f22576cfc9f4ce0`: actual pinned HA owner-only schemas,
durable consent, one request per role, read-only reconciliation, no resends and
operator startup without provider calls all passed. Invalid bindings released
the journal. No HA registration, app configuration or live permissions changed.

### Maintenance panel controls — source only

The panel now exposes explicit **Prepare maintenance** and **Check worker status**
actions for all three roles. Preparation requires an owner, active durable consent,
configured providers and no claimed, waiting, unknown or failed rollout operation.
The backend independently enforces the operation guard. Status is an administrator
read; saved results whose current status is unavailable are visibly marked.
No polling, automatic retries or worker resume is introduced. Plan changes and
request failures discard the displayed standby snapshot.

The matching server/coordinator status schema now requires `standby_available`
as a boolean. It means providers are configured, not that transport works or a
live maintenance barrier is proven. Deploy the matching server and panel together;
older or missing metadata fails closed.

Twelve coordinator, ten controller and three panel-build tests passed locally.
Synthetic desktop (1200×1000) and mobile (390×844) visual checks passed with no
horizontal overflow; owner, configured-provider and pending-operation button
guards were exercised. The isolated browser and local preview were closed.
Native run `47482489011` passed on ARM64 and AMD64 for source
`fcf6edc258d05001ba194a5ca06a43da1824d66c`, including all twelve coordinator tests
and actual HA owner/schema, startup-binding and no-resend checks. Authenticated parent
transport/provisioning, lifecycle progress callbacks and installed HA acceptance
remain required.


## Parent request lifecycle integration — source only

Generated Person A/B and gateway parents now accept an optional server-owned
`ParentStandbyRequests` instance. The entry point requires the exact handler type,
rejects a simultaneous external event, and validates account/profile against its
loaded observation binding before starting workers. Account mode must still be
managed. The handler is packaged with each candidate; no option or listener
constructs it automatically.

The account wait loop and gateway parent mark the accepted request held only
after the existing clean-worker-exit and controller-hold sequence returns.
Final cleanup closes the request channel **before** dismantling the observation
and controller; the outer wrapper also closes it on early return or startup
failure. Closing never clears the request event or resumes workers. This is
local lifecycle evidence, not rollout permission or production acceptance.

Local coverage: eight generated-account tests (both accounts, successful hold,
failed acknowledgement and wrong-profile startup), five gateway assembly tests
(with/without panel, observer loss, wrong profile and status denial during
cleanup), fourteen parent-handler tests and fifteen managed-runtime tests passed.
The final full local regression passed: 850 tests, 813 passed and 37 Linux/root
fixture skips. Native run `47483070905` passed on ARM64 and AMD64 for lifecycle source
`4fe848b21a14c7b7b5b1b49e87351c9b1571172f`. Logs verify generated A/B
acknowledgement handling, wrong-profile/closed-handler rejection and gateway
held-state lifecycle (including both panel profiles). Trusted transport,
credential provisioning, current authorization-provider composition and actual
HA activation are still required. Existing installed images, tunnels, recipient
permissions and expired live scopes are unchanged.


## Private standby HTTPS transport — source only

`cloud_standby_transport` adds an explicit private-IP HTTPS endpoint at
`/internal/parent-standby`, separate from the read-only observation route.
`StandbyServer` accepts only a `ParentStandbyRequests` handler; its independent
control token cannot be substituted by the observation token. Stopping the
listener closes that handler after confirmed listener shutdown. Construction
neither starts a listener nor records permission.

`StandbyTransport` reuses the bounded TLS/framing implementation: explicit CA,
TLS 1.2 minimum, IP literals only, no system trust, redirects, encodings, chunked
responses or automatic retries. Standby restricts destinations to private or
loopback unicast addresses. Responses are limited to 16 KiB and the entire
transport exchange has a maximum four-second deadline. The listener uses the
existing two-second socket bound and one-request-at-a-time ownership; the supplied
authorization provider must itself be bounded.

Trusted operator composition creates `StandbyClient(account, profile_digest,
control_token, transport)`, then explicitly calls `identity()`. This read returns
the nonce-verified parent boot identity without requesting standby. Once bound,
the client rejects a replacement boot instead of silently rebinding. Supply its
`request` method and verified runtime ID to `StandbyDispatch`; the dispatcher's
durable consent and committed-intent rules still govern every write. The client
accepts only exact `standby`/`status` packets for its account/profile/boot and
checks exact replies, false authority flags and a five-second exchange bound.
No network response creates permission or a verified maintenance barrier.

Nine local tests passed over real loopback TLS, covering all three roles,
independent credentials, wrong routes/duplicate headers, pinned CA, parent
replacement, forged replies, lost-response status recovery and a real SQLite
intent committed before the parent authorizer runs. Seven existing transport
and ten listener regression tests also passed. Full local regression passed: 859 tests, 822 passed and 37 Linux/root skips.
Native run `47483643458` passed on ARM64 and AMD64 for source
`c0e538f410aa00d926ec5f637408b80b0a78ab8f`, including the nine real TLS standby
checks and existing observation transport/listener regressions. It includes the
reviewed artifact catalog mount missing from initial run `47483579621`.

The generated candidates package the module but do not activate it. Private
credential/certificate provisioning, a current authorization provider, trusted
startup/HA operator composition and approved installation remain unfinished.
No live listener, port, tunnel, WhatsApp grant or recipient setting changed.


## Private standby provisioning and service — source only

`initialize_standby` exclusively creates root-owned `cloud-standby` material:
0700 directory, 0600 certificate/key/configuration, independent generated control
token and `service.json` written last. The same account's private observation
configuration must already exist. It validates private IP/TLS identity without
networking, returns no credentials and neither replaces nor repairs existing or
partial state. Failed initialization requires explicit review.

`open_standby` loads that material without creating or repairing files, verifies
ownership, modes, symlink/hardlink exclusion, bounded reads and unchanged files
across TLS validation. It takes trusted artifact/features and an explicit bounded
current-authorization callback. Opening or reading identity never calls that
authorizer, grants permission or starts WhatsApp workers. `StandbyService` retains
the handler/listener, exposes `check`, and invalidates the handler before close.
The caller must retain and close this service as part of parent ownership.

**Binding correction:** generated parent entry points now derive and validate the
observation **profile digest**, including account, image and effective inventory,
instead of incorrectly comparing the handler profile to the image digest alone.
Updated A/B and gateway tests use the real derivation and reject the old image-only
binding before worker launch. No affected code was installed on HA.

The protected source inventory now includes all three optional standby files for
every role, with secrets kept private even when the listener is disabled. This
changes derived inventory/profile hashes; operator and parent must use matching
candidate code and freshly derived expected profiles. Credentials are not replaced
or permission expanded by that profile derivation.

Generated account/gateway assembly and inventory tests pass locally. The non-root
provisioning/open boundary passes locally; eight root TLS/filesystem/service tests
require the native ARM64/AMD64 fixture. Full local regression passed: 868 tests,
823 passed and 45 platform/root skips. Native run `47484075171` passed on ARM64 and AMD64 for source
`e2fbb7f32b65ad84887f5b1444cdd35cd1ff75d4`, including all eight root-only
TLS/provisioning/service tests without skips in the native fixture. The service is packaged but not automatically
activated: trusted startup service ownership, HA credential distribution/current
authorizer composition and an owner-approved installation remain required.


## Parent-owned standby startup — source only

Generated A/B and gateway `main` entry points now accept an explicit trusted
`standby_authorize` callable. It is mutually exclusive with externally supplied
standby events/handlers. Without an explicit callable or installer-created private callback configuration, behavior stays disabled. Once the
parent has validated its actual observation/image/features binding, it opens the
pre-provisioned private service and registers cleanup before worker startup.
No browser field, HA option or environment variable grants this activation.

The parent checks listener health during normal operation and while held.
Shutdown invalidates the handler before dismantling evidence; listener closure
participates in ordered cleanup. An unconfirmed close still attempts worker,
observer and controller cleanup, but prevents a clean runtime acknowledgement,
resource release or automatic resume. An outer cleanup owner also covers early
startup returns/failures. Successful service closure is idempotent.

Local generated-parent tests cover both accounts and both gateway panel profiles,
explicit startup, no authorizer call during startup, startup failure and listener
loss while held. Six gateway ownership tests and sixteen account runtime tests
include listener-close failure while remaining cleanup proceeds. Full local
regression passed: 870 tests, 825 passed and 45 Linux/root skips. Native run `47484543546` passed on ARM64 and AMD64 for source
`1d7764f7fc7b8e97b39c098fe6f8ffb051c8fe3a`, including generated A/B/gateway
listener startup/loss and cleanup-failure ownership checks.

The live authorization provider and HA/operator credential composition are still
required. In particular, do not implement the parent callback by reacquiring the
same rollout-journal lock: `StandbyDispatch` holds it during the network exchange,
and `RolloutConsent.is_active` also acquires it. A callback into that locked path
would deadlock. The integration must use a bounded independent read of committed
intent/consent state, preserve revocation/expiry and exact request/account binding,
and receive separate acceptance coverage. No live configuration changed.


## Independent committed-consent reader — source only

`StandbyConsentReader` checks the operator's existing private journal using a
separate SQLite `mode=ro` connection with `query_only=ON` and
`trusted_schema=OFF`. It never takes the dispatch thread's Python journal lock,
creates tables/files, records approval or changes an intent. It belongs in the
trusted operator environment; no journal is mounted into a WhatsApp container.

The constructor binds an absolute, private, owner-matching directory/database,
owner-lock identity, exact maintenance approval, account, profile and parent boot.
Every call requires the exact six-field parent request. A consistent transaction
must contain the matching plan, unrevoked durable consent from a recorded actor,
and exact **committed claimed** intent. Missing/uncommitted, unknown, already
accepted, mismatched, expired or busy-rollout state returns literal false. Each
request rereads consent; there is no cached permission. A nonblocking kernel-lock
probe denies orphaned claims when the operator has closed; it does not attest
operator process identity or replace callback lifecycle ownership.

Storage/sidecars are bounded to 16 MiB and retain private modes, no symlinks or
hardlinks and the original file identities. SQLite waits at most 50 ms for locks;
progress/final checks reject exchanges beyond 500 ms, clock regression or expiry.
Filesystem/SQLite uncertainty denies access rather than repairing storage.
Thirteen local tests pass, including a real dispatch invoking a parent callback
on another thread while holding its journal lock, all three roles, exact request
binding, revocation, uncommitted visibility, storage/owner changes and timeout.
Database bytes and modification time remain unchanged by the read.

Native run `47485072129` passed on ARM64 and AMD64 for reader source
`47d2c7a72d6ff4823da7edf19205df84e3215451`, including all thirteen consent checks,
actual cross-thread dispatch callbacks and closed/replaced owner-lock denial.
The authenticated callback protocol,
response freshness/expiry checks, server lifecycle, credential distribution and
HA operator composition remain required before activation. This reader alone is
not a remotely callable authorization service and does not authorize deployment.


## Authenticated consent callback — source only

`cloud_standby_authorization` adds an explicit private HTTPS read endpoint,
`/internal/standby-consent`, with an independent callback credential distinct from
both parent-control and observation credentials. Its exact `check` packet contains
a nonce and the six-field standby request; no approve/revoke/write operation is
accepted. The server uses one exact `StandbyConsentReader` bound to the reviewed
account/profile/boot/approval and returns only a boolean decision, request digest,
nonce and timing fields. It never records permission or returns journal rows.

The parent-side callable checks the entire request digest, unique nonce, exact
schema, boolean result, response freshness and expiry **after arrival**. A private
CA and IP-bound TLS transport have a one-second callback timeout; there are no
cached decisions or automatic retries. Server close invalidates pending results
before waiting for listener shutdown. A closed/late/mismatched/expired/denied
callback returns false to the parent and cannot set its standby event. Closure
does not undo a previously accepted request or resume stopped workers.

Ten local tests pass, including nested real TLS exchanges for Person A, Person B
and gateway: committed operator dispatch → parent request → authenticated consent
callback → independent read-only transaction → parent acceptance. The dispatch
thread retains its journal lock throughout, without deadlock. Tests also cover
replay/forgery, distinct credentials, revocation, expiry on arrival, closure during
read, private CA and protocol boundaries. Isolated subprocess imports prove the
packaged parent client imports neither the operator journal nor consent-reader
module. Two operator-bundle checks pass. Native run `47485567680` passed on ARM64 and AMD64 for source
`98f0d04e7fecc9f91ebf1d68a4f9ad8d7d67ae1b`, including nested TLS authorization
for all roles and isolated parent imports without operator journal modules.

The client module is packaged in the generated candidates; activation requires an explicit callable or installer-created private callback configuration (see the later provisioning section).
Trusted startup must establish parent identity, bind/start the operator callback,
and only then make standby dispatch available. Callback TLS/credential provisioning,
private configuration distribution, HA lifecycle/reader composition and explicit
approved activation remain unfinished. No live port, permission or integration
was changed by these source-only fixtures.


## HA operator callback ownership — source only

The operator accepts optional server-owned `standby_callbacks` for exactly the
same three roles as `standby_bindings`. Each entry supplies a private host/port,
server TLS context and independent callback/control/observation token bindings;
callback tokens must also differ across roles. Browser commands cannot supply
these fields. Constructor validation copies scalar mappings and starts no listener,
performs no parent discovery and records no consent.

`OperatorState.start` explicitly starts the callback group in HA's executor before
registering the command bridge. Cancellation or failure during that phase closes
all partially started listeners before releasing storage. Once registered, command
admission is removed and active commands drained before callback/storage cleanup.
Readiness checks run before each standby dispatch; an unavailable callback group
cannot create a new intent. This is listener ownership/readiness, not proof of
remote connectivity or live maintenance permission.

The group invalidates every RPC before attempting every listener close. Failed
closure retains state and journal ownership; the manager keeps an explicit set of
unclosed states, including failures from registered runtimes. Shutdown attempts
remaining cleanup but retains its historical review-required failure result even
if that retry releases resources. No automatic listener restart, request replay,
permission creation or worker resume is introduced.

Fourteen local callback tests cover real TLS groups for all roles, partial startup,
close failures and copied credential bindings; eleven admin tests include rejecting
standby before intent creation on readiness failure. Two package checks pass.
Extended real-HA lifecycle fixtures cover explicit startup without consent/sends,
partial failure, cancellation during callback startup and retained failures from
both startup and registered runtimes. Full local regression passed: 898 tests,
853 passed and 45 Linux/root skips. Native run `47486320244` passed on ARM64 and AMD64 for source
`4d4631035940c31af124ee3e3867a055ea841308`, including the actual HA callback
ownership lifecycle marker and 14 callback tests on each architecture.

Trusted certificate/context provisioning, private configuration distribution,
verified parent identity acquisition and actual HA integration bootstrap remain
required. Starting listeners is now an explicit lifecycle phase, but no instance
was configured, installed or started on live HA.

Private parent callback configuration is now implemented in source for all three
roles. Installer-created root-owned callback/CA files enable startup loading;
absence disables it and partial/invalid state fails closed. No consent is inferred.
See [the canonical provisioning section](ha-cloud-implementation-plan.md#persisted-parent-callback-configuration--source-only)
for schema, ownership, test scope and remaining bootstrap/deployment work.

Operator-side private TLS/config provisioning and explicit executor loading are
implemented in source. See [the canonical operator configuration section](ha-cloud-implementation-plan.md#private-operator-callback-tls-configuration--source-only)
for the schema and remaining installer/bootstrap work. Parent-side native validation
passed run `47487163998` on both architectures; operator-side private configuration and HA startup passed `47487524722` on both architectures.

Next independent integration work:
- Validate operator config against the root TLS and actual HA lifecycle fixtures.
- Bind private parent control endpoints to fresh, account-specific boot identities
  before registering standby dispatch. Construction/loading must remain offline;
  only an explicit trusted startup phase may perform identity reads.
- Compose these providers into the installable HA integration and test startup,
  cancellation, unload and recovery with synthetic services before live approval.

Explicit all-role parent identity acquisition is now wired into trusted HA startup
as an alternative to preverified bindings. It reads identities only, returns no
partial mapping and sends no standby requests. See [the canonical bootstrap section](ha-cloud-implementation-plan.md#explicit-parent-identity-bootstrap--source-only).
Private endpoint loading and complete config-entry/provider wiring remain open;
this source is not installed; native identity/bootstrap validation passed `47487818911` on both architectures.

Saved parent endpoint loading now composes with private callback loading and fresh
identity acquisition through one explicit HA initializer input. See [saved operator parent connections](ha-cloud-implementation-plan.md#saved-operator-parent-connections--source-only).
Configuration loading stays offline; only the separate bootstrap reads identity.
Native validation and complete installable config-entry/provider wiring remain open.

The candidate operator bundle includes a HA config-entry lifecycle adapter with
entry-owned runtime data, trusted in-memory binding registration and retained
ownership on failed unload. See [the canonical adapter section](ha-cloud-implementation-plan.md#ha-config-entry-lifecycle-adapter--source-only).
Native validation, custom-integration packaging, persistent provisioning and
actual config-entry manager acceptance are still open; nothing is installed.

Config-entry adapter validation passed native run `47488477410` on both architectures.
A reproducible uninstalled custom-integration candidate and actual HA loader/entry
manager fixture are now prepared; validation is pending. See [candidate packaging](ha-cloud-implementation-plan.md#custom-integration-candidate-package--uninstalled).
Persistent provisioning, user setup flow and approved installation remain open.

Custom-integration manager run `47489376698` found a fixture-only registry startup
ordering error before integration loading. The device registry is now explicitly
initialized before loading; corrected native acceptance is pending.

The candidate also includes the config-flow version handler required by Core for
existing entries. User setup still aborts pending private provisioning; no creation
or approval path was added. Manager acceptance must include this correction and
the registry-order fixture fix, not just the earlier adapter passes.

Custom-integration manager acceptance passed native run `47489659578` on both
architectures after registry and version-handler corrections. Setup/unload/reload
and rejection without provisioning are verified with the actual packaged library.
Persistent provisioning/user setup remains unfinished. A scoped combined Supervisor
inventory/rollout transport is implemented with targeted local tests; see [the canonical transport section](ha-cloud-implementation-plan.md#scoped-supervisor-operator-transport--source-only).
No live HA or notification changes.

Private saved Supervisor credentials can now be loaded by explicit HA startup,
with an exact account/app mapping and no network or consent during loading.
See [saved Supervisor binding](ha-cloud-implementation-plan.md#saved-private-supervisor-binding--source-only).
This source remains uninstalled. Native run `47490266736` passed on ARM64 and
AMD64, including actual HA startup and the three root-private configuration tests.
Complete persistent installer recipes and observation/preflight providers remain
open; see [the current composition review](ha-cloud-implementation-plan.md#remaining-production-provider-composition--code-review-december-5)
for the concrete restart, image replacement, maintenance and recovery dependencies.


Fresh private image bindings can now be acquired after container replacement,
with exact reviewed names/targets and restart-race rejection. See
[replacement image binding](ha-cloud-implementation-plan.md#replacement-image-binding--source-only).
Local acceptance passed; native validation and production provider composition
remain open. Existing bindings are never silently replaced.


Installation inspection now optionally uses fresh exact-name image binding on each
call, then pins that run for the complete review. See [inspection composition](ha-cloud-implementation-plan.md#fresh-bindings-in-installation-inspection--source-only).
This connects replacement acquisition to the review path, not to execution authority.


The standby dispatcher now exposes a read-only current-approval hold check;
[details and remaining preflight requirements](ha-cloud-implementation-plan.md#current-approved-hold-observation--source-only).
Historical holds cannot satisfy it, and it neither sends standby nor grants rollout.
Fifteen dispatch tests pass locally; latest native validation remains pending.


Preflight composition must distinguish old stopped workers from replacement
supervision under closed admission. The A/B controller restart test now verifies
that distinction over real participant sockets; see [maintenance phases](ha-cloud-implementation-plan.md#maintenance-phases-across-replacement--verified-local-contract).
Next: phase-aware observation/health composition, without reopening ordinary
account admission or treating the old parent hold as replacement evidence.


Replacement inspection now has a concrete exact-name Unix Docker transport,
separate from existing pinned-ID reads. Nine local transport tests and seven
inspection tests pass; see [transport contract](ha-cloud-implementation-plan.md#exact-name-docker-transport-for-replacement-inspection--source-only).
The current-approved-hold native run `47491197084` passed both architectures.


Prepared an unmounted private connection-health handler, keeping the ordinary MCP
maintenance gate intact. [Contract and validation status](ha-cloud-implementation-plan.md#private-connection-health-handler--prepared-unmounted).
Native compile/tests, private startup/client wiring and complete phase-aware
preflight remain unfinished. No live health scope or permission was added.


Private health client source is now packaged, with explicit account/nonce/schema
checks and real TLS local tests. See [client contract](ha-cloud-implementation-plan.md#private-connection-health-client--source-only).
Next: verify actual Go-handler/Python-client interoperability, then private startup
wiring without granting general MCP calls during maintenance. Named Docker native
run `47491549465` passed both architectures.


The Go private health handler passed both native architectures (`47491788934`).
A real Go-TLS-server/Python-client interoperability fixture is now prepared for
both accounts; [scope and pending evidence](ha-cloud-implementation-plan.md#cross-language-private-health-acceptance--prepared).
Private startup/provisioning and production preflight composition remain open.


Saved health credentials now load explicitly into installation inspection without
network I/O or conflicting provider sources. [Configuration contract](ha-cloud-implementation-plan.md#saved-private-health-bindings--source-only).
Local inspection/package tests pass; private root-file tests need native acceptance.
Private-client native run `47492018233` passed both architectures. Backend handler
startup and production preflight remain open.


Go/Python private health interoperability passed for A/B on both architectures
(`47492125767`). A dedicated default-disabled owned TLS listener is prepared with
shutdown/ownership tests; [details](ha-cloud-implementation-plan.md#owned-private-health-listener--source-only).
Native listener validation and backend private provisioning/startup remain open.


Prepared a default-disabled backend private-file health startup hook; [schema,
validation and remaining lifecycle work](ha-cloud-implementation-plan.md#backend-health-private-file-startup-hook--source-only).
Its Go tests await native execution. Operator-side saved health configuration
passed both architectures in `47492315261`. No backend activation has been wired.


Backend health installer material now targets the non-root account runtime with
private modes and offline TLS validation. [Provisioning contract](ha-cloud-implementation-plan.md#backend-health-material-provisioning--source-only).
Root-native tests are pending; six local package checks pass. Account-main
startup/shutdown ownership is still the next integration dependency.


Account main now has explicit default-off private-health ownership, listener-failure
supervision and callback-before-backend cleanup. [Integration contract](ha-cloud-implementation-plan.md#account-main-private-health-ownership--source-only).
Pinned-source patch checks and eight local managed-entrypoint tests pass; complete
patched Go compilation is queued next. Parent activation/protected inventory and
production preflight are not complete. No live enablement or image deployment.


Health configuration/certificate/key now participate in A/B preservation under
runtime UID 65532; [inventory impact and validation](ha-cloud-implementation-plan.md#private-health-preservation-inventory--source-only).
This changes expected profile digests and requires matching reviewed components.
Native provisioning passed `47492824637`; full patched Go compile/health steps
passed in the still-running `47493044622`. Full local regression is running.


Generated parents now derive health activation from validated private files and
managed observation binding, clearing inherited enable flags. [Activation contract](ha-cloud-implementation-plan.md#generated-parent-health-activation--source-only).
Eight local parent tests and six package tests pass; root-native activation checks
are pending. Prior full local inventory regression completed: 946 tests, 67 skips.


State readers now distinguish a recreated maintenance cycle from unchanged
counters, using internal IPC protocol 3 and a private cycle fingerprint.
[Continuity contract](ha-cloud-implementation-plan.md#maintenance-cycle-continuity-during-state-reads--source-only).
Local related tests pass; root/native continuity acceptance remains pending. External
account observation still lacks the cycle evidence needed by production preflight.
Health preservation inventory passed native run `47493201113` on both architectures.


Account observation now carries private maintenance-cycle evidence through strict
protocol 5; configuration preservation keeps that evidence separate from drift.
[Current contract](ha-cloud-implementation-plan.md#account-maintenance-cycle-evidence--source-only).
Full local regression passed: 952 cases, 71 environment skips. Native validation
is pending for this protocol revision. Parent health activation passed both native
architectures in `47493453878`. Production preflight and recovery verification
remain unfinished; no live access or deployments were changed. HA notifications
remain disabled under the owner's standing instruction.


Phase-aware held-account inspection now brackets installation review, requiring
exact cycles and distinguishing stopped parents from supervised replacements.
[Contract and remaining composition](ha-cloud-implementation-plan.md#phase-aware-held-account-inspection--source-only).
Local preservation/inspection tests pass (22 cases). This is read-only evidence,
not rollout authorization. Recovery verification, approved-parent/run correlation
and persistent installer construction remain outstanding. No notifications sent.


The installation CLI now uses the same dedicated private health endpoint as the
inspection provider; legacy MCP health fallback was removed. [Usage contract](cloud-installation-design.md#installation-review-cli-private-health-contract).
Protocol-5 cycle evidence passed both native architectures in `47494046726`,
including actual owner UID separation. Phase-aware inspection validation remains
in progress; production deployment and final recovery/preflight are not complete.


Approved old-parent holds now bind fresh cycle observations through the existing
journal/consent/parent RPCs, including before/after validation around inspection.
[Contract and evidence](ha-cloud-implementation-plan.md#approved-old-parent-hold-and-cycle-binding--source-only).
Thirty targeted local tests pass; new native composition tests are queued next.
Prior phase-aware inspection passed both architectures in `47494203909`. Final
recovery/provenance/admission preflight and durable installer construction remain.


Native CLI validation found one stale integration-fixture mock for the removed MCP
health transport. The fixture now exercises the real private health roster parser
and verifies exact A/B client binding; fresh native validation is required.
[Failure and correction](ha-cloud-implementation-plan.md#native-cli-fixture-correction).


Backup verification now supports exact required-content manifests through
acquisition and the bounded worker, without extracting plaintext. [Contract and
limits](ha-cloud-implementation-plan.md#required-recovery-content-verification--source-only).
Local backup checks pass (23 cases, one Linux skip), plus two package checks.
Native encrypted-format/content tests are queued; deriving a complete quiescent
state inventory and proving restore compatibility remain required before rollout.


Approved-hold composition and private health review passed both architectures in
`47494701662`. A test-only SQLite read-connection leak observed in those logs is
fixed; 21 related local tests pass, native warning-removal verification remains.
[Evidence limits](ha-cloud-implementation-plan.md#approved-hold-native-acceptance-and-fixture-cleanup).


Recovery manifests can now require absent paths as well as exact file contents;
unexpected journal/sidecar paths or descendants reject archive verification.
[Required absence contract](ha-cloud-implementation-plan.md#required-absence-checks-and-local-regression).
The prior full local suite passed 969 cases (71 environment skips); the new
backup subset passes 24 cases (one Linux skip). Native archive checks are pending.


Account-local recovery content collection is implemented for explicit inventories
under an unchanged stopped maintenance hold, with streamed hashes and absence
entries. [Source collector and remaining production wiring](ha-cloud-implementation-plan.md#account-local-recovery-manifest-collection--source-only).
Six local reader tests and two package tests pass. Required-content archive native
run `47494963872` passed both architectures; absence/source-reader native tests
remain pending. Live recovery and installation are not yet approved or complete.


A bounded Linux worker now wraps recovery-manifest collection, with private-socket
status binding, pipe-only credentials and strict response/inventory validation.
[Worker contract](ha-cloud-implementation-plan.md#bounded-recovery-manifest-worker--source-only).
Nine local recovery cases pass, one requires Linux; package checks pass. Actual
child/socket acceptance is added to native CI and pending. No live invocation.


Recovery layout review identifies actual database paths and WAL/DELETE behavior:
[verified source facts and remaining consistency requirements](cloud-recovery-layout.md).
Required-absence native run `47495212806` passed both architectures; complete log
review found no prior SQLite resource warnings. Collector/worker validation pending.


Selected sidecar-free SQLite backup images now receive bounded in-memory structural
integrity checks after hash verification, with no extracted plaintext database.
[Contract, limits and pending acceptance](ha-cloud-implementation-plan.md#in-memory-sqlite-archive-integrity--source-only).
Local backup/package checks pass; native real SQLite and encrypted-format acceptance
is pending. WAL replay and full restore compatibility remain unverified.


Shared recovery source selection and strict SQLite sidecar-free binding are now
implemented for A/B and gateway; [scope](cloud-recovery-layout.md#implemented-source-selection).
Fourteen local recovery cases pass with one Linux skip, plus two package cases.
Actual source worker acceptance passed both architectures in `47495606721`.
Inventory/SQLite native checks and final recovery/installer composition remain.


Native SQLite functional checks passed before an outdated fixture file-count
assertion failed. Exact expected-name verification and explicit source-fixture
cleanup now replace the old count; [details](ha-cloud-implementation-plan.md#sqlite-native-fixture-final-file-assertion-correction).
Homebrew Python 3.14 also passes both actual local SQLite tests. Fresh native
acceptance remains required. No live access or notification changes.


Backup acquisition now brackets archive verification with matching fresh source
manifests, denying drift and cleaning temporary copies on failure. [Integration
contract](ha-cloud-implementation-plan.md#fresh-source-manifests-around-backup-acquisition--source-only).
Local backup checks pass (27 cases, one skip), plus package checks. Native full
held-source-worker/archive/cleanup composition is pending; this is preparation,
not recovery approval or final installer readiness.


Fixed account-local recovery provider now connects the reviewed inventory to its
owned worker and binds before/after status to the observation cycle digest.
[Provider contract and pending service wiring](ha-cloud-implementation-plan.md#fixed-account-local-recovery-provider--source-only).
Five local provider tests and two package tests pass. Corrected SQLite/archive
native run `47496457868` passed both architectures. No live endpoint activated.


Owned workers now support private cancellation through pipe transfer and child
exit wait; account recovery propagates stop events and discards cancelled results.
[Ownership contract](ha-cloud-implementation-plan.md#worker-cancellation-ownership--source-only).
Local child-process tests pass; native cancellation is pending. Full synthetic
held-source/archive/cleanup integration passed both architectures in `47496685227`.
Asynchronous service wiring and final recovery/installer integration remain open.


Recovery collection now has an asynchronous memory-only owner with one active
worker, bounded retry history, autonomous expiry and joined cancellation/close.
[Lifecycle contract](ha-cloud-implementation-plan.md#owned-asynchronous-recovery-collections--source-only).
Eight local lifecycle and two package tests pass; native checks pending. Private
transport/service wiring and final installer/recovery composition remain unfinished.


Private recovery RPC implemented with dedicated-token, account/profile and strict
request-shape checks; four local tests pass. Prior async owner native run
`47497492438` passed both architectures, as did provider/cancellation runs
`47496952978`/`47497141552`. New protocol native validation pending. Continue TLS
client/server and trusted lifecycle provisioning, then final installer composition.
User reconfirmed: **do not send Home Assistant notifications**. Continue independent
work without requesting input while actionable work remains; do not widen live grants.


### Private recovery TLS/client implementation

Source now includes a dedicated `/internal/recovery-collections` TLS endpoint and
client, using the bounded private HTTP framing and explicitly supplied CA. Only
private literal IP addresses and the fixed path are accepted. Construction does
not activate a listener; nothing has been installed on HA. The client checks
nonce/account/profile/operation/job binding, fixed reviewed inventory, optional
absence rules, size/hash facts, requested maintenance cycle and result age (at
most 300 seconds). This age check is **not** the final 30-second installer
preflight or evidence of current source consistency. Fresh collection keys and
before/after source aggregation remain required in that integration.

No transport retries occur automatically. Reconcile an uncertain begin using the
same explicit request key. Listener shutdown precedes collection-owner cleanup;
failed cleanup retains the owner for a subsequent close. Six local tests cover
actual TLS round trips for all three roles, authentication/account denial before
collection, response tampering, stale/foreign results, path restrictions and
shutdown retry. Package checks pass. Native validation is pending. Credential
provisioning, service startup/shutdown integration, trusted operator aggregation,
backup recovery proof and the final installer are still unfinished. No live
WhatsApp calls, permission changes or Home Assistant notifications occurred.


### Three-service recovery source aggregation — source only

`RecoveryCollection` composes exactly Person A, Person B and gateway private
clients into the existing backup-acquisition `source_manifest` callback contract.
Each invocation starts fresh jobs/keys, observes maintenance cycles before and
after, polls short status calls, requires results collected during that invocation,
and binds sidecar-free SQLite integrity checks. Comparing two returned manifests
remains the backup acquisition layer's responsibility. A changed cycle, old result,
present SQLite sidecar, partial job failure or failed release rejects the collection.
Every known job receives a release attempt on success or failure; an unacknowledged
begin is owned by the server's autonomous expiry. No send or grant is involved.

Collection has a 150-second cooperative deadline plus bounded client-call and
cleanup overhead (up to three release calls). Trusted cycle observation must itself
be bounded. Cancellation is checked between calls; HTTPS calls retain their own
four-second deadline. Concurrent collection on the same owner is rejected.
Seven local aggregation tests pass, including fresh before/after sources, cycle
drift, pre/mid cancellation, partial begin/release failure, stale/WAL rejection
and concurrent admission. Recovery suite: 40 tests, 39 passed, one Linux-only
skip; two packaging tests pass. Native protocol/TLS runs `47497937035` and
`47498094846` were still running when checked; new aggregation native validation
is pending. This is not a deployed service or recovery attestation. Trusted service
provisioning/lifetime, final operator wiring and installer acceptance remain open.
No HA notifications were sent.


### Explicit recovery service ownership and protected material

Added exclusive offline provisioning and explicit root-owned service loading.
Loading validates account, managed-mode requirement, root/private-file ownership,
TLS key/certificate identity, existing observation preservation key and private
status-owner binding. Dedicated recovery tokens must differ from observation,
status and all other supplied service credentials. Existing or partial provisioned
state is never overwritten. No collection starts merely by opening the listener;
the returned server owns cleanup and must be retained by its future parent owner.

Recovery config/certificate/key now participate in protected-file inventory and
backup source selection. The bounded inventory limit grows from 32 to 64 (the
account catalog now has 35 protected entries). This intentionally changes profile
and inventory digests: installation needs newly reviewed matching bindings, never
silent reuse of prior approvals. Existing live deployments are untouched.

Local service boundary and protected-inventory checks pass. Two root/TLS lifecycle
cases are added to native CI and skip on the non-root Mac. Source packaging passes.
Protocol run `47497937035` passed both native architectures. TLS run `47498094846`
failed because its test loop lacked the existing TLS fixture mount and the HA image
has no openssl executable. The workflow now passes the fixture/environment into
that loop; corrected native service/TLS validation is pending. The old aggregation
run `47498262488` uses that same pre-fix workflow and is not success evidence.
Parent entrypoint integration, trusted installer credential provisioning, operator
configuration/wiring and final recovery/production acceptance remain incomplete.
No live service activated, grants changed or HA notifications sent.


### Recovery-aware parent lifecycle hooks

Managed account polling now accepts an explicitly owned recovery service, checks
its listener in active and held states, and closes it before the status owner
exits. Account and gateway shutdown attempt recovery cleanup before observation
and controller cleanup; a failed recovery close suppresses clean-worker
confirmation and resource release while still attempting other owner shutdowns.
The optional argument preserves existing startup behavior. Parent entrypoint
creation/loading of this service is still pending; these hooks alone do not enable
it or claim completed startup integration.

The full local suite at `040337c` passed: 1,026 tests, 75 platform-specific skips
(`/tmp/wa-recovery-service-suite.log`). With these lifecycle changes, 18 managed
runtime tests, seven gateway ownership tests and eight assembled managed-entrypoint
tests pass. Native service validation `47498503176` remains in progress. Continue
explicit startup/configuration composition, then final trusted installer wiring.
No live integrations, recipient permissions, tunnels or HA notifications changed.


### Reviewed private operator recovery bindings

Added exclusive root-private `recovery.json` provisioning/loading for all three
recovery clients. The saved file carries private endpoint/CA/token material;
independently supplied reviewed URLs, features, artifact digests and profile
digests bind the resulting clients. Saved credentials cannot select their own
expected software profile. Duplicate endpoints, reused account/service tokens,
missing roles, changed URLs/profiles and nonprivate files are rejected. Existing
or partial directories are not overwritten. Construction performs no network call.

Two local binding tests and two packaging tests pass; one root-private persistence
case is scheduled in native CI (skipped on Mac). The existing service native run
`47498503176` was still active when checked. Parent automatic startup and trusted
operator composition remain pending; this loader does not enable a service, prove
backup recovery or authorize live WhatsApp access. No HA notifications sent.


### Explicit candidate recovery startup wiring

Account A/B and gateway candidate builders now package the recovery service and
worker dependencies and accept trusted `recovery_tokens` injection into parent
startup. `None` preserves disabled behavior; a supplied validated tuple/list
requires bound observation and existing private recovery configuration. The
listener starts after the status/observation owner, registers fallback cleanup,
is checked during polling and is passed into ordered shutdown. No option, file
presence or environment variable silently enables it. The eventual installer must
provide all existing service tokens for separation checks and reviewed bindings.

Nine assembled account-entrypoint tests pass, including explicit recovery startup
and cleanup for both accounts; five gateway/setup candidate tests also pass.
Native service run `47498503176` passed ARM64 and AMD64. Its logs explicitly show
both root service lifecycle/persistence cases ran and passed (not skipped).
Evidence: `/tmp/wa-recovery-service-native.log`. New parent wiring native validation
is pending; gateway recovery-specific execution still needs dedicated acceptance.
Automatic trusted installer activation, operator composition and final production
acceptance remain incomplete. No live configuration or permissions changed; no
Home Assistant notifications were sent.


### Assembled gateway recovery lifecycle acceptance

Added execution tests against generated gateway entrypoints, with and without the
setup panel. They exercise explicit recovery binding, ordinary termination,
startup failure before route launch, listener loss after routes launch, forwarding
the owned service into ordered shutdown and fallback closure even when the parent
cleanup is mocked. All six setup/candidate tests pass locally. Runtime failures
return the existing failure status; their generic diagnostic now accurately says
startup or runtime failed instead of claiming tunnels never started.

Native lifecycle run `47498670667` passed both architectures. Operator-config and
candidate-startup runs `47498784753`/`47498962089` remain pending. New gateway
acceptance native validation is pending. Trusted installer activation and final
operator/recovery composition remain open. No live deployment, permission change
or HA notification occurred.


### Approved recovery source composition

`ApprovedRecoveryCollection` now supplies the backup source-manifest contract
using the existing typed approved-hold observer and isolated recovery clients.
Account/profile bindings must match before calls. Every collection brackets its
fresh jobs with approval/status observations and retains the exact parent
runtime/intent, maintenance cycle and protected inventory through both passes.
Revoked approval, changed runtime/configuration, missing hold or profile mismatch
rejects the source result. Known jobs still receive release attempts. This creates
no approval and does not claim recovery verification or permission to install.

Four focused composition tests, six real journal/consent/parent observation tests
and two packaging tests pass. The new composition tests use synthetic approved
observations; the separate observer tests exercise real local approval machinery.
Native config run `47498784753` passed both architectures. New approved-source
native validation is pending. Final operator backup/preflight composition,
persistent trusted activation and production acceptance remain unfinished. No
live WhatsApp calls, deployments, permissions or HA notifications changed.


### Backup-wide approved-source continuity

Closed a composition gap: separate pre/post source calls could individually have
valid holds and identical files while the approved parent hold changed between
calls. `ApprovedRecoveryCollection.session()` now retains the same approved
parent/cycle/protected-state evidence across all source passes in one backup
operation. `acquire_approved_backup_review` holds this session around the existing
private download/verify/cleanup flow. Callback reuse after session exit or from a
different thread is denied. Each pass still starts fresh jobs; cached source
results are not reused. Recovery/execution flags remain false until the remaining
provenance, completeness and restore checks establish actual recoverability.

Six approved-source tests pass, including changed-hold rejection between otherwise
matching collections and a backup adapter that performs both fresh passes in one
session. Backup suite: 28 tests, 27 passed and one Linux skip; two package tests
pass. Candidate-startup native run `47498962089` passed both architectures. New
session/acquisition native validation is pending. Final operator/preflight wiring
and trusted production activation remain open. No live changes or HA notifications.


### HA operator recovery ownership composition

The trusted HA operator initializer now optionally loads private recovery clients
or receives already bound clients, requires the matching preservation observer,
and constructs approved source collection using its own exact standby dispatches,
journal and consent owner. Missing/contradictory startup bindings are rejected;
failed initialization closes the journal. Async startup freezes private reviewed
mappings before entering the executor. No recovery job, approval, read or new
public command is created by initialization. The state exposes the source only to
the trusted backup workflow; frontend data cannot supply these providers.

Operator/integration packaging tests pass and fixture syntax compiles. The native
HA lifecycle fixture now checks matched ownership, no startup provider calls,
collection denial without consent and journal release after invalid recovery
initialization. Its actual HA execution is pending; local packaging is not proof
of that runtime behavior. Gateway acceptance run `47499082612` passed both native
architectures. Backup/preflight runtime command composition, persistent trusted
activation and final production acceptance remain unfinished. No live changes or
Home Assistant notifications occurred.


### Backup acquisition cancellation propagation

The approved backup adapter now propagates its stop event through acquisition and
into the owned verifier child. Acquisition checks cancellation before source and
metadata work and between download/verification/post-read phases, retaining the
existing private-stage cleanup on every error. The download transport checks a
pre-set stop before connecting and owns a short-lived watcher that interrupts an
established socket on cancellation; the watcher is joined before returning.
Connection establishment retains the existing deadline, and neither socket abort
nor cooperative checks claim to interrupt a blocked filesystem sink write.

Six HTTP transport tests and twelve acquisition tests pass, including cancellation
while waiting for headers, no connection on pre-cancel, partial-copy cleanup,
skipped verification after cancellation, and event propagation into verification.
Six approved-source and two packaging tests also pass. Native validation is pending;
prior approved-source/session runs remain active. Final operator command/preflight
composition, trusted activation and production acceptance remain unfinished.
No live calls, permission changes or HA notifications occurred.


### Managed journal schema/account verification

Archive SQLite verification now selects maintenance/invocation schema checks by
canonical source-owned paths. The isolated memory copy must have the expected
current tables/columns and exact account binding. No checkpoint, migration or
source mutation is performed. Actual owner-created synthetic journals pass;
wrong-account and missing-table images fail despite structural integrity. Three
SQLite tests pass on Python 3.14; backup suite: 30 tests, 29 passes/one Linux skip;
two packaging tests pass. Native approved-source/session runs `47499229415` and
`47499322967` passed both architectures. New schema native validation is pending.
See `cloud-recovery-layout.md` for the remaining semantic/schema/restore checks.
Final operator/preflight integration and production acceptance remain incomplete.
No live calls, permission changes or HA notifications occurred.


### Media backup compatibility and uncertainty preservation

Canonical media-ledger SQLite verification now requires its current six table and
column sets and rejects foreign-account transfer/dispatch rows. An actual synthetic
ledger containing an uncertain send outcome passes unchanged; wrong accounts and
missing tables fail. This performs no replay, reconciliation, migration or source
mutation. Empty-ledger provenance and complete semantic restore safety remain
separate requirements. Four SQLite checks pass on Python 3.14; backup suite has
29 passes/one Linux skip; two package tests pass. New native schema validation is
pending. HA operator run `47499440632` passed both architectures; logs explicitly
confirm matched owners, unapproved collection denial and failed-init cleanup
(`/tmp/wa-operator-recovery-native.log`). Final preflight/activation/production
acceptance remain incomplete. No live changes or HA notifications occurred.


### Pinned WhatsApp schema evidence fixture

Source review confirms the shared archive/device database is created through
`store.New` GORM migrations and `wa.New` WhatsMeow SQL-store upgrades. Added
`TestRecoveryDatabaseLayout` to the pinned patched-backend native build: it creates
an empty synthetic SQLite database through those actual constructors, checks core
archive/device tables exist, and emits only table/column names for review. It never
calls client Start, connects to WhatsApp or reads personal data. Both native
architectures run the fixture alongside operator-health compilation.

The local host has no Go executable, so execution/compilation remains pending in
native CI; Python packaging tests pass. Do not claim WhatsApp schema compatibility
from this source review or fixture addition. Use actual native output to select
and test the next verifier requirements. Cancellation native run `47499586893`
passed both architectures. Final backup/restore verification, preflight wiring,
trusted activation and production acceptance remain incomplete. No live changes
or Home Assistant notifications occurred.


### Private backup-worker capacity correction

A full current three-component catalog plus an accepted 4,096-character Unicode
backup password exceeds the old 16 KiB worker payload bound. Backup verification
now explicitly uses a 64 KiB anonymous-pipe bound; its child enforces that same
limit before parsing. The generic exchange defaults to 16 KiB, and account source
workers and recovery HTTPS still retain their original 16 KiB bounds. No network
or public MCP limits changed. Payloads exceeding the selected bound fail before
spawn; oversized output still terminates the worker. Resource/time limits remain.

Eight local worker checks pass with one Linux skip, including an actual 64 KiB
child round trip, overflow/default-limit rejection and the full catalog with a
maximum Unicode password. Three recovery-worker checks pass with one Linux skip;
two packaging tests pass. Native managed-schema run `47499764660` passed both
architectures; the pinned WhatsApp schema fixture remains active. New capacity
native validation is pending. Final recovery/preflight/activation acceptance is
unfinished. No live changes or HA notifications occurred.


### Isolated SQLite referential integrity

Added foreign-key validation after structural integrity in the bounded in-memory
verifier. The result is limited to detecting declared constraint violations; no
repair or row deletion occurs, and absent expected constraints still require
schema review. A synthetic orphan that passes `integrity_check` is rejected;
the valid related rows pass and source bytes/rows remain unchanged. Five actual
SQLite tests pass with Python 3.14; backup suite: 32 tests, 31 passed/one Linux skip.
A fresh full local suite is running in `/tmp/wa-recovery-composed-suite.log`.
Pinned backend fixture/compilation steps passed on both architectures in run
`47500025678`, but the overall job and its schema-output review remain pending.
No live changes or HA notifications. Final recovery/preflight/activation and
production acceptance are still incomplete.


### Archive permissions and pinned WhatsApp schema evidence

Required archive entries now reject unsafe private/public mode metadata even when
hashes match; public exceptions exactly match the reviewed TLS certificate/host
source paths. Seven local archive-reader/permission checks and two package checks
pass. Actual encrypted-archive permission negatives were added to native CI; their
execution is pending. UID/GID, directory and actual restore validation remain.
The full local suite at `88ec213` passed 1,048 tests with 79 platform skips
(`/tmp/wa-recovery-composed-suite.log`). Native run `47500025678` passed both
architectures and emitted identical 27-table synthetic WhatsApp layouts. Saved
schema-only evidence: `docs/recovery-whatsapp-schema.json`; raw test log:
`/tmp/wa-whatsapp-schema-native.log`. Use it for the next compatibility checks,
without claiming recovered account identity or production usability. Final
installer/preflight activation and acceptance remain incomplete. No live changes
or Home Assistant notifications occurred.


### Pinned WhatsApp backup schema comparison

Canonical WhatsApp backup SQLite verification now selects the source-owned
27-table/column baseline derived from identical native evidence. A parity test
binds the Python constant to the recorded upstream revision/layout. Structurally
valid unrelated databases fail. The native Go fixture now closes the real
constructor-created empty database, verifies sidecars are absent, and runs the
actual Python verifier; its execution remains pending. No WhatsApp connection,
pairing or private device state is involved. Seven local SQLite tests pass on
Python 3.14; backup suite: 33 tests, 32 passes/one Linux skip; two package tests pass.
Native capacity run `47500150244` passed both architectures. Restored account
identity, semantic recovery/replay safety, final preflight/activation and production
acceptance remain open. No live changes or Home Assistant notifications occurred.


### Canonical managed journals through encrypted archive workers

Extended the pinned SecureTar native fixture with actual owner-created maintenance
journals for all three accounts, each retaining a synthetic unknown work record.
Canonical paths trigger schema/account checks through the archive parser and hard-
limited child across plain/v2/v3 compressed/uncompressed formats. A swapped-account
journal has a recomputed matching hash and is expected to fail both direct and
child verification, isolating the account-binding requirement. Source fixture
directories are removed before archive reads; final fixture cleanup still checks
that no extracted database or unexpected file remains.

Fixture syntax and 32 local backup tests pass (one Linux-only skip). Actual new
SecureTar matrix execution is pending; do not count fixture additions as passes.
Referential-integrity native run `47500229825` passed both architectures. Pending
WhatsApp interoperation and final recovery/preflight/activation requirements remain.
No live calls, permission changes or Home Assistant notifications occurred.


### Explicit persistent recovery activation

Added exclusive root-private `cloud-recovery/activation.json` provisioning and
strict loading. The marker records account, explicit enabled state and other
service tokens for credential-separation checks. It is written only after existing
service/TLS/status material validates; existing markers are not overwritten.
Candidate startup loads this marker only when no trusted in-process recovery
binding was supplied. Missing marker stays disabled; invalid/private-state errors
fail startup. Merely provisioning a TLS listener config never auto-enables it.
The marker participates in protected inventory (36 account entries), so reviewed
profile digests change. No marker has been created on live HA.

Local tests cover absent activation and both direct/persisted account startup;
root-private persistence/exclusivity cases are queued for native CI. Nine assembled
account-entrypoint, six gateway-candidate and four inventory tests pass. The added
inventory entry exposed a maximum-Unicode-password request just above 64 KiB with
ASCII escaping. Backup IPC now uses standard UTF-8 JSON encoding, preserving the
exact password and retaining the 64 KiB bound; eight worker tests pass/one Linux
skip, including round-trip password equality. Installer creation of the marker
still requires the staged owner-approved activation; production remains unchanged.
No Home Assistant notifications occurred.


### Gateway persisted activation and current-status reconciliation

Generated gateway tests now cover saved activation loading and malformed-marker
rejection before route launch, with/without the setup panel; cleanup retains the
same service-owner rules. All six local candidate tests pass. Native run
`47500581273` passed both architectures and explicitly emitted
`RECOVERY_SYNTHETIC_GO_TO_PYTHON=PASS`; evidence saved in
`/tmp/wa-whatsapp-schema-interop.log`. Archive-permission native run `47500453442`
also passed. The current-status summaries now distinguish newer unpublished
recovery source from the older image bundle and record the actual latest full-suite
scope. Final restore/preflight/installer and production acceptance remain open.
No live changes or HA notifications occurred.


### Reviewed source-to-archive owner UID binding

Recovery aggregation now adds expected numeric owner UIDs from each independently
reviewed client inventory after fresh source collection. Required manifests retain
strict numeric bounds and copying. Archive members must match a supplied UID as
well as hash, size, private/public mode and selected SQLite checks. Source worker
ownership checks were already enforced; no live ownership is modified. Optional
absences remain absences. Existing generic content-only verifier callers retain
explicitly weaker evidence when no UID requirement is supplied.

Eight manifest/permission, seven collection and six approved-source tests pass;
eight worker tests pass/one Linux skip, including full inventory+UIDs+maximum
Unicode password fitting the private 64 KiB bound. Two package tests pass. Added
an encrypted matching-hash wrong-UID native negative; execution pending. Managed
archive run `47500698933` passed both architectures and explicitly confirms all
six formats and foreign-account denial (`/tmp/wa-managed-archive-native.log`).
Actual restore/directory identity, final preflight/activation and production
acceptance remain open. No live changes or HA notifications occurred.

### Synthetic journal restore quarantine check

Added generated-fixture restore checks for Person A and Person B maintenance and
invocation journals. Validated bytes are copied into fresh private directories,
then reopened through the actual owners. Wrong-account opens fail without
changing database bytes. Two successive valid opens retain held admission and
unknown supervision, deny release/new supervision, and prevent uncertain
invocation deliveries from replaying even after another signal arrives.
All eight SQLite integrity/restore tests pass locally with Python 3.14.
These tests use the current test user's ownership and generated journal bytes;
they do not establish encrypted archive extraction, production UID restoration,
media-ledger recovery, or a complete HA restore. Those items remain open.
The user has disabled all HA notifications; continue independent work without
sending notifications or expanding live access.

### Media ledger startup privacy and restored outcomes

Media ledger startup now rejects an existing non-private/wrong-owner directory,
or a non-regular, linked, wrong-owner or non-0600 lock/database file before SQLite
opens it. It no longer silently chmods existing state. Tests cover public modes,
hard links, symlinks and FIFOs without changing their bytes, modes or link counts.
An existing unsafe installation will fail closed and needs deliberate operator
review; this is not an automatic migration or permission repair.

Generated A/B media journals also pass schema validation and restore into fresh
private directories: receiving/verified jobs become interrupted, dispatching jobs
remain unknown, completed receipts persist, same-key retries retain job IDs,
foreign-account status is denied, and no retained job can be claimed again.
The checks repeat across two opens. Twelve ledger tests and nine SQLite/restore
tests pass locally. The native workflow now runs both suites as UID/GID 65532;
execution `47501921106` is pending. The full local suite passed: 1,059 tests,
76 skips. These synthetic checks
do not prove production restore, archive extraction or device-session identity.

The full local run exposed two setup presentation readiness failures. A bounded
stack dump traced the delay to `HTTPServer.server_bind` calling `socket.getfqdn`.
Setup ingress now uses the bound address for its unused display-name field and
does not perform reverse DNS. Peer-IP authorization is unchanged. A regression
test makes DNS unavailable during construction, and all 25 setup tests pass.
The full suite rerun passed after this correction; the initial run had two failures
and was not a passing full-suite result. Native UID 65532 coverage
also includes ingress, daemon readiness and supervised shutdown tests.

### Admitted media recovery identity and relationship validation

Added A/B synthetic restore coverage for the v2 admission path, including persisted
planned message IDs and grant expiry. An uncertain send cannot be replaced by a
new key or renewed policy with a different filename/caption; valid retries retain
the original job/identity. Added isolated image relationship checks for orphaned
ledger records and mismatched dispatch identity/account/fingerprint or missing
admission/intent dependencies. Structurally valid corrupt fixtures demonstrate
why SQLite integrity/foreign-key checks alone were insufficient. No repair occurs.

Eleven SQLite/restore tests pass; backup-related checks run 34 tests with 33 passes
and one platform skip (`/tmp/wa-media-recovery-backup-tests.log`). The prior full
suite result still applies to `8e76e10`; these changes have targeted checks.
Native `47501921106` remains in progress and has not been restarted. Production
restore/device identity, trusted preflight/installer composition and actual live
acceptance remain open. No HA notifications or live changes.

### Registered recovery bindings and native runtime evidence

The HA config-entry installer hook now copies recovery client mappings, deeply
copies reviewed recovery profiles/features and freezes the credential list at
registration, matching the manager's startup snapshot. Caller mutation between
registration and a later reload cannot change those stored bindings. Client
objects remain the trusted original instances; this does not serialize secrets
or complete persistent provisioning across HA restarts. The actual HA fixture
now exercises mutations before startup. Two local operator packaging tests pass;
the changed HA lifecycle fixture requires native execution.

Native run `47501921106` passed ARM64/AMD64. Its explicit UID 65532 step ran
12 ledger, 9 integrity/restore, 6 ingress, 5 daemon and 5 supervisor tests per
architecture, all passing without skips (`/tmp/wa-private-startup-native.log`).
That run predates the newer media relationship and registration changes.

### Media recovery sidecars checked before SQLite startup

Restart-path review found that the rollout journal checked recovery sidecars
before opening SQLite, while the media ledger checked only its main files.
Media startup now validates `-journal`, `-wal` and `-shm` ownership, private modes,
regular-file type and single-link status too. It preserves unsafe files for
operator review and never silently removes them. The 20 unsafe-file subcases
assert rejection before `sqlite3.connect`, preserving bytes/modes/link counts.
All 12 ledger and 11 SQLite/restore tests pass locally. Native runs `47502241741`
and `47502415598` were still active when checked; they were not restarted.
Persistent installer reconstruction, trusted preflight and full live acceptance
remain open. No notifications or changes to the installed apps.

### Reconstruct a saved installer plan without reviving authority

`cloud_operator_saved_plan.load_saved_plan` now reads a closed, private existing
rollout journal under its owner lock. It rejects unsafe files, dirty sidecars,
oversized images, wrong host platform, changed files and plans whose derived
artifacts no longer match the reviewed catalog. SQLite reads only a bounded
in-memory copy; the source bytes, consent and operation states remain unchanged.
The result includes plan inputs/fingerprint and false execution/live-scope flags,
never an approval or credentials. Pure plan construction is shared with the
normal journal constructor to keep artifact/fingerprint validation consistent.

The trusted HA initializer can opt into `saved_plan_directory` only when it is
the journal directory and no conflicting snapshot/bindings are supplied. It
still requires separately supplied transport/observation/preflight providers and
an explicit approval object; normal consent/expiry checks remain enforced. The
HA fixture tests a persisted expired consent, inactive execution, conflicting
inputs and no startup provider calls. The operator bundle includes the loader.

Five saved-plan tests, 67 rollout-related tests and two package tests pass locally.
The changed actual-HA fixture needs native execution. Persistent reconstruction
of the remaining trusted providers and the user setup flow remain unfinished;
this does not install, activate or authorize anything on HA.

The prior registration/sidecar runs completed successfully on both architectures:
`47502415598` explicitly logged frozen registration bindings, and `47502574872`
ran all 12 ledger and 11 integrity/restore tests as UID 65532 without skips.
Evidence: `/tmp/wa-entry-registration-native.log` and
`/tmp/wa-media-sidecar-native.log`. These runs predate saved-plan reconstruction.

### Reject lost rollout operation records on restart

Restart review found that losing both binding and operation records could make
an existing database initialize as a fresh rollout. Missing component rows with
a retained binding already fail at status reading; that was not evidence of
false completion. Existing journals now require
the binding and steps tables, exactly one binding and exactly the three component
records before any table recreation. Saved states and job presence must agree;
incomplete/ambiguous state is rejected at startup for review, not initialized anew.
The read-only saved-plan loader shares the operation validation and cannot hide
lost jobs behind valid plan metadata. Partial nonempty initialization also fails
closed. A preexisting truncated database also fails; only a database exclusively
created by the current owner follows normal explicit initialization.
An existing owner record with a missing database is rejected without creating
a replacement database. This preserves evidence of lost history for review.

Eight corrupt-journal subcases verify rejection without changing database bytes
or retaining the owner lock. The rollout-related tests pass (70 tests), and the
full local suite is running. Native saved-plan run `47503006501` remains active;
it predates these operation-preservation checks. No live changes or notifications.

Saved-plan native run `47503006501` has now passed both architectures, explicitly
including actual HA startup with persisted expired consent and inactive execution
(`/tmp/wa-saved-plan-native.log`). An intermediate full local run passed 1,068
tests with 76 skips. After the final truncated/missing-database guards, 70 rollout
and six saved-plan tests pass; the final full-suite rerun is in progress.

### Intermittent shutdown failure and signal-lock correction

The final operation-history run finished with 1,070 tests, 76 skips and one
failure: `test_acknowledged_drain_retains_owner_and_finish_ipc_until_final_stop`
reported an unclean stop (`/tmp/wa-saved-operation-final-suite.log`). It is not
a passing full-suite result. All 16 supervisor tests passed on isolated rerun.
A separate bounded subprocess reproduced the signal-handler deadlock pattern:
`Event.set()` blocks when a signal interrupts the same Event's non-reentrant
condition lock. No stack trace from the failed suite proves this was its cause.

The maintenance daemon now uses private main-thread signal flags with no locks
and a maximum 50 ms wait polling interval. Parent acknowledgements, durable work
tracking and admission rules remain unchanged. A real-signal subprocess test
rejects any Event.set path and verifies bounded and unbounded waits; daemon tests
pass (10 tests, one platform skip), as do all 16 supervisor tests. The full suite
is rerunning after this correction. Native `47503515936` passed both architectures
for the prior saved-operation safeguards; it predates the signal correction.
No HA notifications or live deployment changes occurred.

### Updated image candidate preparation

Prepared [accounts 0.1.35 / gateway 0.0.13](cloud-candidate-0.1.35.md) at frozen
source `ae88c775fe303eead80c7fdbef7de5596d17f2ba`. Anonymous checks found all nine
tags absent. Full native candidate run `47504295627` is active for that exact SHA
with reactions and the local 2 GB synthetic storage fixture enabled. HA native
run `47504099901` is also active. Neither run has been restarted or claimed passed.
Publication has not started and the verified artifact catalog is unchanged.
Stable HA manifests remain 0.1.30 / 0.0.8; the currently published candidate remains
0.1.34 / 0.0.12. The standalone operator is not installed by these image tags.

HA native `47504099901` passed both architectures for frozen source `ae88c77`.
Full candidate validation `47504295627` remains active; both reaction PostgreSQL
jobs passed, while architecture build/integration jobs are still running.
The account-portability guide now labels the old synthetic-only configuration as
historical, preserves complete configuration and durable jobs during rollback,
and gives target Dot a metadata-only first prompt. It no longer instructs a new
account to call the old synthetic tools or restore only four tunnel fields.
Concrete execution still requires the current approved packet; no live migration
or configuration change was performed.

Full candidate native run `47504295627` completed successfully on both
architectures and both reaction PostgreSQL jobs. The synthetic 2 GB fixture
verified the same hash, reservation and cleanup on ARM64 and AMD64; measured
runner results are in [the timing guide](media-transfer-budget.md), explicitly
not cloud/Pi throughput. After rechecking all nine tags absent, publication
`47504888612` was dispatched for the frozen SHA. Its evidence gate passed and
six platform builds are active. No verified catalog entry or HA manifest change
has been made; publication does not constitute live activation.


### Payload audit exclusion correction

The auditor no longer skips the entire media ledger tree. Exact known metadata
(including archive configuration) is retained; unexpected ledger payload files and
open-deleted handles are detected. Reserved socket/type mismatches and metadata
symlinks are inconclusive. Ten local tests pass, one Linux skip. Native runtime-UID
execution passed the expanded real descriptor lifecycle test on both architectures
in `47515969873` at `b1034ac`.
Physical Pi/gateway/HA inspection and final cleanup/preflight binding remain open.


### Current full validation checkpoint

The full local suite at `8e20563` passed: 1,145 tests, 1,065 passes and 80
platform skips. Frozen-source candidate run `47516331028` has reactions and
large-payload checks enabled; all four jobs passed. Publication `47516765091`
passed for accounts 0.1.36 and gateway 0.0.14 at that frozen source after all
nine proposed tags were confirmed absent. Independent anonymous registry
verification passed on all platforms; the reviewed catalog now contains the
actual digests. All five catalog tests passed. Installation and live acceptance
remain separate gates. Initial test-only restoration run `47516671579` failed
on a fixture filename assertion; the pinned SecureTar behavior was reproduced
locally and corrected. Native correction run `47516950742` passed on both architectures, including
the exact restore and composed acquisition markers. All Home Assistant notifications remain disabled.


A further encrypted restore fixture now tests actual maintenance, invocation and
media database reopening, preserving unknown outcomes and successful receipts,
retry identity and account isolation without sending anything. It passed locally
with pinned SecureTar and is added to native CI under UID/GID 65532 on both
architectures. Actual HA restoration and complete production recovery preflight
remain unverified; no live state was accessed or changed.

Native durable-state restoration run: `47517199169` at `4bd1117`, currently active.

Both native durable-state restore steps in `47517199169` passed under UID/GID
65532; remaining workflow steps are still active. Follow the same run to its
terminal result rather than rerunning it because observation pauses.


Native run `47517199169` at `4bd1117` is terminal PASS on both architectures,
including encrypted durable-state restore under UID/GID 65532. The new private
backup continuity API returns a recheckable approved-source binding, rejecting
hold/runtime/layout changes and retaining false recovery/execution authority.
All 42 local dependency tests passed. Native run `47517838405` at `16e372b`
passed both architectures for the continuity API; exact binding tests were
confirmed in both logs. Final preflight composition, trusted activation
and actual Pi/Dot acceptance remain open.


A fresh private backup continuity recheck now brackets the exact two-read backup
metadata query with approved-hold bindings, within one 30-second clock budget.
It rejects changed/missing coverage and never relabels a historical archive hash
as fresh content verification. All 33 local dependency tests passed. This adds
no execution authority, network scope or installed behavior; final production
preflight and activation remain incomplete.


Fresh metadata/hold recheck run `47518117928` at `24474d1` is active. A separate
HA integration gap is now fixed in source: reviewed device identities reach the
recovery collector and are frozen at both entry registration and asynchronous
startup. Fourteen local dependency tests passed; real HA lifecycle fixtures cover
the remaining native validation. No live credentials, scopes or apps changed.

Fresh backup recheck run `47518117928` at `24474d1` passed both architectures.
HA identity startup run `47518408244` at `401a031` remains active. New source adds
version-2 private recovery configuration with reviewed device identities and a
mandatory separately retained exact-file pin. Startup loads that checked mapping
and rejects conflicting explicit input. Local validation: 19 tests, 17 passes,
two root-only persistence skips; native persistence/HA validation is next.

Combined provisioning now supports version 2 with recovery clients, reviewed
profiles and device identities in the same stdin-only command. It rejects token
reuse/profile mismatch before writing, persists the private startup descriptor
and pin, and retains the unchanged disabled review bootstrap. Tests cover offline
validation, changed-file rejection, no overwrite and partial failure before
bootstrap. Local validation: 17 tests, nine passes and eight root-only skips;
native HA/root validation remains required. Earlier frozen operator artifact
hashes describe `b776a76` only and are not hashes of this newer source.

Combined setup provisioning native run `47519582902` at `a475198` is active.
The HA initializer now consumes the saved combined recovery directory directly,
using expected profiles from its typed preservation collector, and rejects
competing direct configuration before loading. This removes a manual startup
wiring gap without enabling execution. Local validation: 21 tests, 19 passes,
two root skips. Native HA fixture validation of the new path is next.
