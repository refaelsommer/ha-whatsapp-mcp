# Architecture and maintenance review

## Scope and evidence

The baseline is release 0.0.194 at commit 7c99539. The initial inventory contains 699 tracked files, including 69 entries in the production app directory, 235 in tests, 154 in candidates, 119 in operator scripts, and 50 across the three legacy app directories. Inventory counts do not imply manual review.

The maintenance branch was reviewed against release 0.0.196 and installed as 0.0.197 for owner testing on December 12. The tree and bug summary below describe branch code. Deployment, physical-device checks and genuine responder acceptance are separate from offline verification.

## Review coverage

| Area | Completed in branch | Remaining |
| --- | --- | --- |
| Startup and network | Shared account service construction, dashboard and connector listener ports, policy refresh and worker polling intervals, stable worker slot-to-UID/port mapping; corrected a function-local import that could break transient-error handling; lifecycle now closes bound sockets and stops started servers on late startup failures | Scoped worker transport now rejects conflicting JSON and event-stream outcomes. Separate-account recovery and process shutdown are covered in [Worker process recovery](#worker-process-recovery). Production rollout is pending |
| Dashboard | Seven-screen bilingual design review, shared list cells and navigation, account overview/detail and action-history views, consistent assignment snapshot, common form parsing, fenced account and approval forms, generation-bound pairing reads, shared account/backup removal confirmations, member directory and picker | The populated ingress fixture resolved all 51 reachable page URLs per language. Owner accepted the live branch test on December 12. Per-screen physical-device results were not collected |
| Storage and domain services | Whisper transport, decoder and transcript cache are separate. Incomplete frames cannot enter the cache. The finish repository checks leases, fingerprints and receipt consistency before recovery. | Reviewed all five modules that write the action journal. Fixtures cover reserve, finish, administrative closure, occurrence-bound receipt reads and reset under a newer lease. Historical records without evidence still need operator reconciliation. |
| Workers, candidates, operator scripts, legacy apps, clients | Tracked-file inventory, local client, maintenance and observation decoder, and legacy account comparison. The candidate builders share staged publication and explicit inputs; six output manifests were compared | Operator and legacy test boundaries are recorded below. Rollback TLS certificate renewal remains an operational limitation. |
| Documentation and tests | This review record and reference-project survey | Checked the source inventory, fixture entry points, relative links and the six workflow definitions. Production publication and privileged commissioning remain separate release operations. |

## Bug summary for the handoff

| Reproduced problem | Verified correction on the maintenance branch |
| --- | --- |
| A slow poll or Drive reservation on one account stalled a write on the second account. | The peer receives its receipt while the first worker waits. Removal still waits for its own account. |
| A malformed executor token or epoch could terminate a library request without a usable response. | The authenticated listener returns an invalid-arguments error. Subsequent reads work and the original journal and lease survive. |
| Presence cleanup could hide an already confirmed reply from its caller. | The caller receives the recorded receipt, including when it checks the same action again. |
| A stale dashboard form could restore a cross-account permission that had been revoked. | The update checks both current generations and the reviewed role in the database transaction. |
| An incomplete worker response could confirm cancellation or put a partial transcript into the cache. | The respective transport checks the complete declared response before reporting success. |
| A failed Slack activity notification delayed an unrelated invocation by the full 15-second retry interval. | The publisher continues taking invocation signals while the activity retry waits. |
| A failed Drive fetch launch could strand an existing upload. | Both thread-start and journal-write failure fixtures recover the original job and upload session, with one eventual fetch. |
| On a narrow phone the account badge broke across lines and the assignment selector clipped the selected name. | Responsive layout and shared controls were exercised in both English and Hebrew. |
| An interrupted invocation start could leave a lease and reservation blocking its chat. | The lease, reservation and delivery record commit in one transaction. The forced-failure fixture then starts and finishes the original request once. |
| Queue reset could leave a reserved media child blocking the next message, or the dashboard could hide an expired blocker. | Reset and expiry preserve uncertain delivery evidence, release the correct epoch and leave the blocker visible for review. |
| A new schedule text could receive an older post’s receipt. | The stored occurrence and content hash must match before HA returns the receipt. |

**Known open issue.** Both stopped legacy account launchers reuse an expired TLS certificate when the configured IP stays the same. An offline startup fixture supplied each launcher an expired certificate, stubbed the worker and nginx, and verified that neither requested renewal. Before rollback, check the certificate expiry and renew client trust together with the certificate if required. Automatically rotating the pinned identity would change client trust. This finding concerns the optional TLS route on those legacy packages.

**Release acceptance.** The installed branch build reported 0.0.197 and both linked accounts logged in. The tunnel and authenticated connector were checked after startup. On December 12 the owner confirmed the live test worked and approved merging 0.0.197 to main. See the [in-place test record](multi-account.md#architecture-branch-test).

## Current project structure

Selected paths from the maintenance branch. The HA app packages Python modules directly from `whatsapp_mcp/`.

```text
.
├── whatsapp_mcp/                 Home Assistant app
│   ├── run.py                    Startup and shutdown
│   ├── services_provider.py      Shared service construction
│   ├── runtime_config.py         Runtime policy and timings
│   ├── owner_pairing.py          Owner enrollment lifecycle
│   ├── owner_phone_policy.py     Generated SELF-only worker policy
│   ├── account_inventory.py      Generation-bound routing directory
│   ├── context_sync.py           Handoff coordinator and MCP operations
│   ├── context_repository.py     Registry schema, state and switch guards
│   ├── context_transport.py      Private HTTP snapshot transfer
│   ├── context_service.py        Managed history and scoped readers
│   ├── context_readback.py       Fresh-process verification of frozen HA selections
│   ├── member_history.py         Group grant limits, capture and fenced history reads
│   ├── sync_view_model.py        Lock, progress, polling and selection state
│   ├── sync_views.py             Handoff card and responder selector
│   ├── dashboard.py              Ingress request routing
│   ├── dashboard_layout.py       Shared document shell and page direction
│   ├── account_overview.py       Account list view model
│   ├── account_settings_views.py Account settings views
│   ├── dashboard_controls.py     Shared HTML controls and list cells
│   ├── automation_schema.py      Portable tool contracts and input validation
│   ├── member_runtime.py         Member reviewer and executor setup
│   ├── grok_runtime.py           Production responder adapter
│   ├── watch_registry.py         Watch alias validation, persistence and restore
│   ├── http_response.py          Bounded HTTP response reads
│   ├── accounts.py               Account registry
│   ├── dashboard_responder.py    Dot and Grok overview views
│   ├── invocation_feedback.py    Per-chat typing and receipt workers
│   ├── finish_repository.py      Queued reply storage and recovery
│   ├── transcript_cache.py       Voice transcript cache
│   ├── whisper_client.py         Wyoming transcription client
│   └── workers.py                Account worker supervision
├── whatsapp_mcp_gateway/         Legacy gateway
├── whatsapp_mcp_refael/          Legacy account app
├── whatsapp_mcp_ortal/           Legacy account app
├── candidates/                   Worker and integration candidates
├── clients/                      Client-side integration
├── scripts/                      Operator and build tools
│   └── cloud_maintenance_protocol.py  Private participant route and transport limits
├── tests/                        Regression and integration tests
├── .github/workflows/            CI and image builds
└── docs/                         Architecture, operations and acceptance
```

## Hosted responder adapters

Startup builds a member runtime from the account services, configured cloud listener and member settings. It passes the resulting routes, reviewer and executor to the dashboard, publisher and discovery listener. Offline configuration fixtures cover disabled, hosted, dedicated and stateless modes, including the existing hosted override. Only the restricted Grok principal is copied to discovery when a dedicated credential is configured.

The production Grok catalog and the legacy SELF trial now live in separate modules. Both use the same request-scoped caller and verified-source flags. A fixture exercises a failed start followed by a normal read and checks restoration of the original caller. Production dispatch uses the fixed names of the three member tools, so an owner read no longer rebuilds their discovery schemas. Member authorization still runs inside each member operation.

## Automation library validation

The library and its consumers share one definition of the twelve portable automation tool schemas. Previously, some malformed lease tokens, action keys and large epoch values reached hashing or SQLite and raised uncaught exceptions. A negative conditional revision also passed validation. The library now checks argument types and stored counter bounds before opening a transaction. Catalog fixtures verify the original checkpoint and lease survive rejection. An HTTP listener fixture checks the field-level invalid-arguments response, omission of the supplied value and a successful subsequent read.

The queue, signal publisher, approval notices and finish worker now import the same action-key and executor-fence lookup directly. A fixture compares keys from before the extraction for original messages, edits and reactions, including a non-ASCII chat identity. Existing stored keys require no migration.

## Dashboard design and usability

The product-design pass covered navigation, responder selection, account setup, permissions, approvals, queues, backups and administrative confirmations. Shared list cells and controls were rendered in English and Hebrew at desktop and narrow phone widths.

The branch replaces the three status tiles on Accounts with the configured default on the responder link, slot count beside Accounts, and a compact tunnel status. Account setup is expanded on an empty installation. Existing installations can open Add account below their list. Secondary pages share a heading and navigation layout. Dot and Grok have the same tab order and a disclosure for connection details.

Accounts, history, backups, approved members and queues use the same titled cell with optional metadata, state and actions. Search, segmented links, form fields, borders and direction-aware spacing are shared. Reset queue now has distinct destructive styling. The queue list obtains counts and the eligible resend target in one database snapshot. The action still validates the selected event and version on submission.

The account, responder, queue, approvals, settings and confirmation views use one page renderer for the viewport, escaped title, theme and main region. The account pairing page still supplies its refresh interval. Form fragments keep their existing HTML shape. A full-page responder error previously lacked the document type and used browser quirks mode. The error now opens in standards mode. Seven screens matched the pre-extraction screenshots pixel for pixel across both languages and widths. The account and backup dialogs also passed both confirmation stages in all four configurations. The invalid Settings submission displayed its error in English and Hebrew at phone and desktop widths.

Account permission, invocation name/reaction, queue, and webhook confirmation buttons use one native popover control with explicit button type and escaped labels and target IDs. Keyboard opening and dismissal passed for the three signal tabs at both widths and in both languages. The permission fixture preserved its approved tab, search and scroll after grant and revoke. All 28 main-screen captures matched the previous rendering.

Plain form submissions share one escaped button control across account setup, assignments, member rules, permission decisions, booking closures and queue confirmations. Browser checks covered seven routes in English and Hebrew at 320 and 1280 CSS pixels. The Settings renders showed the Save action beside the selector on desktop and below it on a phone, with the arrow inset mirrored for Hebrew.

Acceptance uses disposable data: the seven main views at 320 and 1280 CSS pixels in English and Hebrew, including mixed-direction names, queue counters, the member rule viewer, assignment selector and reset confirmation. The design reviewer inspected the first render. At 320 px, the account badge fragmented and the assignment selector clipped its selected label. Stacking the account actions and assignment rows corrected both issues in the second render. The full seven-view matrix passed again. Cross-account access is now in the Chat permissions tab. Production installation and physical-device acceptance are separate from these browser checks.

The account detail view has a navigation rail at desktop widths and a two-column selector on phones. All five tabs are visible on a signal-enabled account. Identity and connection state appear together. Names, reactions and verified chat IDs use the common list cell, account badge and a shared editor layout. Each list names its Add action, shows its activation timing, and places format guidance inside the entry dialog. The design reviewer inspected English and Hebrew renders of the names list at 320 and 1280 px. Browser checks also opened and dismissed the Add and Delete dialogs on each signal tab at both sizes and in both languages.

## Pairing and context maintenance

In the 0.0.202 candidate, `ServicesProvider` prepares pairing before catalog creation and binds one context coordinator to the account registry and catalog. It injects the same catalog into the managed history service after listener setup. Both private reader principals use that service. Credentials stay outside the view model. Never cache assignment, grant, activation or journal decisions.

Use `context_repository` for the switch and backup summary read inside the caller’s transaction. The view model translates that snapshot into display state. The browser reads the server-rendered lock and uses the polling interval from `runtime_config`. Both cancellation forms use the shared POST control. The transport checks cancellation between blocks and keeps network I/O outside registry write transactions.

## Design decisions

DishApp's Flutter MVVM guide assigns presentation state to view models and persistent entity ownership to repositories. Its contributor guide requires shared controls and a separate network layer. SimplyInfra's mobile guide wires shared services through ServicesProvider, routes network calls through transport services, and treats damaged optional caches as misses. OpenWeb's iOS demo contributor guide groups tuning values by feature, factors independent functions and verifies bug hypotheses before changing behavior.

In this Python app, construct shared services once at startup and pass dependencies to their consumers. Keep HTTP authentication and transport in adapters, SQLite reads and transactions in storage modules, presentation decisions in view models, and HTML in views and controls. Reuse the existing account registry and transcription cache. Add caches only for demonstrated repeated reads with a defined lifetime, invalidation rule and scope. Read grants, leases and journal state from their authoritative sources. Keep protocol field names and intrinsically meaningful numbers readable. Give repeated policy limits, ports and timings names at their owning boundary.

```mermaid
flowchart TD
    Boot["run.py"] --> Services["ServicesProvider"]
    Services --> Accounts["Account registry"]
    Services --> Workers["Workers and worker sessions"]
    Boot --> UI["Ingress dashboard"]
    UI --> Models["Account, history and queue view models"]
    Models --> Views["Views and shared controls"]
    UI --> Actions["Permission and confirmation handlers"]
    Actions --> Accounts
    Boot --> API["Scoped MCP catalog"]
    API --> Named["Named-chat operations"]
    Named --> Accounts
    Named --> Workers
```

### Local translations

In the source tree, `whatsapp_mcp/translation.py` loads [English](../whatsapp_mcp/locales/en.json) and [Hebrew](../whatsapp_mcp/locales/he.json) locally. Use `translate(key, locale, **params)` or the request-bound `tr` for fixed UI text and app-owned notices. Preserve named fields across catalogs and escape plain text at the rendering boundary. Legacy worker statuses keep their wire values and resolve to keys at display time. Keep user content, credentials, identifiers and model responses out of the catalogs. The dashboard selector does not change the language of an existing recipient workflow.

Language preferences live in `dashboard_language.py`. Each HTTP request selects its language once. The language cookie uses the current ingress prefix header and falls back to the older header on earlier installations. Using only the current header previously produced a site-wide cookie path. The seven-screen bilingual render comparison remained pixel-identical at both widths. [Home Assistant ingress migration](https://contributors.home-assistant.io/blog/2026/12/09/ingress-path-deprecation/)

## Named-chat discovery and message limits

The named-chat endpoint delegates tool discovery to `named_chat_catalog.py` and worker payload validation to `chat_payloads.py`. Discovery returns independent schema objects so one consumer can annotate its copy without changing the next response. The 4,096-character message limit is shared by named-chat sends, the Codex sender, invocation finish and scheduled posts. A before/after comparison across twenty combinations of account, connector and granted operations produced identical tool names, ordering, schemas and descriptions.

`named_chat_reads.py` handles standing chat reads of worker data, media and reaction counts. The native group, context and message-list paths previously held the registry writer and supervisor lock while waiting on the worker. Reaction summaries held the registry writer through a separate archive process. The reader now captures authorization before each external read and checks it again before returning data. Worker reads also check the original worker identity. Disposable hosted-tool tests revoke access from a second SQLite connection during each operation. All four operations discard their result and make a single provider call.

`named_chat_writes.py` owns the alias and native dispatch rules, including legacy text grants, quoted replies, forwarding source checks and the destination fields supplied by HA. It verifies the endpoint's original account generation in the registry transaction for each standing write. A fixture against the previous revision reproduced an obsolete endpoint accepting a Drive request after its slot was reassigned. The new service rejects the obsolete binding before transport. Standing writes hold the registry writer through authorization and handoff. The native transport releases it after writing the entire matching tool POST to the account worker. While the worker prepares the receipt the dashboard can record a new permission decision. An isolated HTTP fixture exercises the full initialize, notification and operation sequence for both poll and Drive paths. It verifies a concurrent revocation during the response, receipt return, and refusal of the next call. A separate fixture covers partial writes, a lost response, unrelated RPCs and a different account. A lock per account slot protects worker lifetime and preserves standing-write ordering through receipt handling. The same fixture withholds the first worker’s receipt until a second account returns its own poll receipt. Supervisor polling skips a busy slot. Removal and an actual manifest replacement wait for that slot’s current write. Another fixture verifies removal waits while a peer starts.

A fresh disposable connector assembled the same 89 tool schemas before and after the media and roster refactors. Repeating discovery in separate processes exposed randomized ordering of the cross-account operations. The catalog now sorts those operations within each configured account pair and preserves upstream order for the native tools. Five Python hash seeds returned identical ordered catalogs.

The direct and alias inline-image paths share a MIME/signature check. Previously both accepted PNG data labeled JPEG and JPEG data labeled PNG. The hosted fixture reproduces each mismatch and verifies refusal before any worker request, plus successful dispatch for matching labels and the existing optional MIME field. This compares format signatures and does not decode complete images.

## Account creation and deletion

A retry of the same Add form returns the original active account. During removal the form returns a conflict. On completion the registry records a SHA-256 digest of the creation key in the deletion transaction. Later submissions of that form cannot recreate the deleted generation, including after reopening the registry. A new Add form can reuse the freed slot. The digest stores no account label or chat data. Offline HTTP tests exercise the active, removing, deleted and newly registered cases. The table starts recording retirements when the schema is installed.

The account form handlers now own creation, removal, signal-list edits and approval receipts. Account creation accepts the current display-label field and the legacy name field separately. An HTTP fixture reproduced a successful write for a form with conflicting labels. Both valid formats continue to share one idempotent creation request; repeated or conflicting fields are rejected before any write.

## Dashboard confirmations and permission changes

Account and backup removal now share a two-stage confirmation view, signed ticket validation and exact-field checks. The existing ticket formats and deadlines are preserved. The account title and generation come from the same registry read. Browser checks followed both flows through their final review without submitting a deletion, covering both languages at 320 and 1280 px. Offline HTTP tests still exercise actual removal with disposable data. The regression fixtures include ambiguous stage fields, malformed deadlines, and a language query on the review link.

Dashboard permission actions now use one explicit route-to-decision mapping for shared chats, bounded archive reads and legacy grants. Concurrent attempts to revoke the same existing policy return a conflict to the second form. A second check inside the write transaction prevents recording a revocation for an account already being removed. The tests exercise both conditions. Member approval, grant edits and revocation now use a dedicated HTTP handler. Duplicate or stale decisions return a conflict; the successful revocation returns to the same tab and filter.

An invocation approval now rechecks the account generation and removal state in the same write transaction that issues or activates its receipt. Both operations previously returned success if account retirement began just after the alias check. A regression fixture exercises each interleaving and verifies the journal contents. A malformed alias registry now leaves a previously approved destination inactive instead of interrupting profile loading.

## Responder configuration and assignment views

The two responder overview routes delegate to a shared page in `dashboard_responder.py`. It owns the four tabs, permission return links and connection metrics for each runtime. The HTTP handler owns the response. Live local ingress tests compared both responders, four tabs, English and Hebrew, and 320/1280 px widths. All 32 combinations had identical visible text, action URLs and element geometry after normalizing fixture timestamps. Four narrow English screenshots had a one-pixel raster difference on the selected tab.

The ingress responder handler now validates the selection displayed by the form before changing the default or revoking a connection. Its review stamp uses the current assignment revision, mode and nonsecret connection status. A successful connectivity probe is followed by a second check inside the write transaction. The database write lock is released during network I/O. Tests reproduce an old revoke arriving after the connection was replaced and a pin changing while a webhook probe runs. The browser refreshes the settings panel and assignments together on conflict. The two-tab workflow passed in English and Hebrew at 320 and 1280 CSS pixels using disposable accounts.

The settings page reads the configured responder, switch preview and table of pinned and default-following jobs in one SQLite snapshot. Both panels share the same assignment inventory. A concurrent-switch fixture changes the default between the status read and the inventory read. The response consistently shows the previous selection and the next request shows the new one. Responder dashboard metrics read only the mode, configuration indicator and acceptance ID. The private webhook URL and credential are read only by consumers that need them. Settings render comparisons for the expanded assignment editor matched at 320 and 1280 px in both languages.

The webhook POST is isolated in a transport module that closes the response and connection and owns the eight-second timeout. The assignment notifier names its fifteen-second poll and five-minute reminder intervals. Dashboard presentation, assignment decisions and outbound HTTP no longer share the same module.

The notifier reads each destination's pending revision and effective owner immediately before handing it to the wake transport. A fixture switches the default back to Dot during its Slack wake. Grok now receives the newer standby revision, and the older Slack delivery leaves Dot's newer notice pending. A second fixture acknowledges the current revision before the first poll and verifies that neither transport receives a redundant notice.

## Dashboard request parsing

The ingress form adapter owns the body-size bounds, content type, field-count limits and per-route blank-value behavior. Fourteen sets of mutation checks now share the exact-field, single-value and token validator. A real loopback HTTP fixture sent a valid account form and closed its write stream before the declared content length. Before the change, the server created an account and redirected. It now returns 400 without applying the partial request. The complete form succeeds and a second submission remains idempotent.

## Account detail and pairing

The account detail model selects the account generation, worker state, available tabs and current tab. Its view composes the session, permissions, member and signal panels. The ingress handler checks the account identity again before returning the assembled page. A fixture replaced the account while worker health was being read and reproduced an HTTP 200 with the old account heading and a form for its replacement. The changed account now returns HTTP 409. Accounts already being removed return HTTP 404.

Pairing pages identify the account generation in the QR image URL. The route checks the generation before reading the worker and checks identity again before sending the image. The existing account-only URL still reads the current account. Fixtures exercise repeated and stale generation parameters, deletion during the image read and the previous account-only URL. The authorized users screen matched its prior render in English and Hebrew at 320 and 1280 CSS pixels.

## Verified member-directory behavior

Permission requests, member approvals and bounded archive requests now share the same POST button and hidden-field rendering. The fixtures compared the bilingual lists and member popups at 320 and 1280 px, including pending and approved member operations.

The account, bell and responder screens now load member approvals from the same directory repository. One SQLite statement reads a grant and the exact topic, rule and default-policy revisions used to build its row. Previously the approved list reopened the database for each row; a concurrent revoke could remove the grant before its second read and break rendering. Writes still check the current grant and revisions. Fixtures cover both legacy topics and flat rules. Baseline and branch list/popup screenshots were pixel-identical in English and Hebrew at 320 and 1280 px.

A loopback approval fixture reproduced the connection closing without an HTTP response when the roster lookup timed out. The dashboard now returns HTTP 503 with a localized roster error and creates no grant. The roster adapter checks the returned group, participant records and owner identities before presenting a selection. The existing private-chat and group fixtures exercise both owner address formats; new cases cover missing or malformed roster data.

ServicesProvider supplies one account-bound archive and roster service to the member responder, credential handler and dashboard picker. MemberDirectory owns the pending-request, default-rule and topic reads. The picker and bell share the policy editor and hidden form fields. The picker validates every search result before rendering links. Offline HTTP tests feed a malformed last row after a valid row and verify that the page reports the error without offering a partial result. Both owner address formats remain excluded from group selection. Search results, multi-member selection and a single-member approval rendered identically to the previous revision at 320 and 1280 CSS pixels in English and Hebrew. All twelve dialog comparisons fit the viewport horizontally.

## Signal transport and static checks

The single-app publisher now schedules the next activity retry on the monotonic clock. A simulated timeout previously made the receiver wait 15 seconds before it could accept another invocation. A clock-driven fixture checks that the invocation proceeds at one second and the failed activity is retried at its original deadline. An invalid HTTP status line from a wake destination previously terminated queue polling. A fixture verifies the same publisher processes its next eligible wake.

Slack and account-worker HTTP clients now share the bounded response-body reader. Tests using real HTTP response framing reproduced truncated acknowledgements and a webhook body with extra bytes past the read limit being accepted. The bot adapter also used to accept a string in the boolean success field. A complete acknowledgement with the expected type is now required. A confirmed destination rejection retains its separate outcome.

A static pass over all tracked Python files checked undefined and shadowed names, duplicate keys, illegal control flow and exception-masking returns. Review of a flagged duplicate import in the native signal loop identified two retry-path defects: an empty optional account label produced an invalid marker, and an invalid label could advance a queued wake and stop the publisher. The initial and queued paths now use the same marker formatter; invalid labels skip invocation polling. A disposable-socket regression exercises omitted, invalid and valid labels. Slack HTTP posting is isolated from the durable publisher and account watch registry. This scan supplements the component-by-component review.

WatchRegistry owns the on-disk alias file and its atomic publication. Signal setup, profile import and backup staging use the same watch-map checks. A duplicate JSON alias was previously silently rebound at startup. A renamed manual alias could also hide a conflict with another chat that staging would reject. Both paths now reject ambiguous input before publishing a tag. A valid rename and a newly registered automatic alias survive staging and restart with identical file bytes. Configuration parsing shares the duplicate-field check with worker policy and restore. Both paths use the same 64 KiB worker policy limit.

The worker's reaction trigger list and observation policy share an atomic JSON publisher. File ownership remains root with read access for only the account's group. Observation reads use one SQLite snapshot for the account generation, deletion state, delegated roles and individual grants. A clock-rollback fixture showed a cached scope surviving past the intended 90 seconds on the adjusted clock. Another fixture found a deleting account could still publish a nonempty trigger list. Both cases now publish corrected snapshots.

## Operator distribution and local clients

The maintenance client, server, participant config and account observation protocol share one UTF-8 JSON decoder. Each caller still owns its body size, schema and error handling. The decoder rejects duplicate fields at any depth and invalid JSON constants. Both account candidate builders and the gateway builder now use one manifest for shared observation modules. The operator ZIP discovers its dependencies at build time. Local validation covered the packaged operator, both account candidates, the gateway and the four protocol entry points.

The optional local media client and its guide were reviewed together. Its 16 MiB legacy inline limit belongs to that adapter. The current hosted connector uses a separate transport limit. The four existing client tests passed. Production, offline candidate and rollback add-ons have independent Docker build contexts and version histories. Identical copies of Drive and legacy notifier modules in those contexts cannot be replaced by imports from a sibling checkout.

The running-image and stopped-container collectors now use the same injected clock for their 30-second observation window, monotonic progression and UTC nanosecond bounds. A pass over duplicate Python function bodies identified this repeated clock and separate copies across the independent rollback/candidate build contexts. The running/stopped collection, exit, CLI, installation inspection, rollout review and operator package fixtures pass locally.

The offline panel, operator and integration builders share one reproducible ZIP writer with sorted entries, fixed timestamps, file modes and exclusive output creation. Frontend packaging and installed-asset verification now calculate the revision from the same module manifest. The panel ZIP produced the same SHA-256 before and after extraction of the writer. The seven builder and six installed-asset tests passed.

The candidate maintenance panel now uses its coordinator's fixed command list, read/write classification and plan identity check. The coordinator owns the request timeout, plan window and inspection freshness limits. All 25 JavaScript tests passed. In a disposable browser fixture, reviewing a plan made one read, enabled approval after checking consent and produced identical before/after captures at 320 and 1280 px in both layout directions. This historical candidate has English labels.

## Dashboard and worker boundary

The account RPC client rejects a response containing both a result and an error, or duplicate fields inside the result. A loopback HTTP worker demonstrated that both ambiguities previously returned success in JSON and server-sent events. Each rejection is followed by a valid request to verify transport recovery. Separate Linux identity checks use real worker UIDs and TCP sockets.

The scoped transport decodes JSON and event-stream RPC replies separately from caller argument validation. A malformed result previously appeared as an invalid request, and an incomplete HTTP response could end the client connection without a status. A response truncated exactly after a valid JSON object could also pass despite missing declared bytes. Four fixture responses through the public HTTP listener now produce the existing sanitized account-service error after one operation POST each.

Startup now binds and validates the optional listeners before serving requests, starting delivery monitors or applying the hosted member-routing cutover. Previously an invalid discovery credential could be rejected after the shared listener and assignment notifier started. Disposable startup fixtures verify that late rejection closes the sockets, starts zero threads and leaves the routing migration unapplied. A valid configuration starts both the assignment and member publishers and applies the migration.

`WorkerSessions` owns the dashboard's account health and pairing reads. The startup service provider injects it into the dashboard. Health and QR requests retain the account-bound UID check in `WorkerConnection`, separate timeouts and bounded reads. A dashboard route fixture verifies the credential and worker selection, image content type, upstream failure responses and connection cleanup. The add-on Dockerfile has one explicit list of files for its Python entry point.

The shared page layout now renders direction, navigation, filtered revocation links, toolbars and nonce-bound scripts independently of the ingress HTTP handler. Eight route templates produced byte-identical output in both languages and matching browser captures in all 32 combinations of route, language and desktop/phone width. The onboarding fixture also exercised the real HTTP routes, headers and body handling.

The account overview view model reads the registry and worker health, filters rows by label, reference or translated status, and computes available slots independently of the search filter. Its view renders the list and add form using the same display-name limit as the registry. The full list, filtered list and empty search had matching baseline captures at both widths in English and Hebrew.

The native and TLS account MCP clients now live in a transport module independent of catalog construction. They share the protocol version, timeout, response cap and the derived base64 bound for the inline audio fallback (64 KiB at review, 192 KiB in 0.0.251). The [approved recording reader](message-fidelity.md#retrieve-an-original-recording) uses the private worker stream and a temporary file for large audio. A rejected initialization closes both the response and its connection before another request can run. Catalog, text-route and hosted tool fixtures exercise these boundaries.

Dashboard forms share token comparison and redirect handling, including the original redirect destinations and cache headers. The permission handler previously raised a type error for a non-ASCII token. The ingress fixture now checks it returns HTTP 403. Posted form sizes and the account deletion confirmation lifetime are named at the HTTP boundary.

## Account archive reads

The member picker, owner invocation verifier and named chat tools use one subprocess adapter for archive queries. It selects the account's worker directory, UID and GID, runs the reader in isolated Python with a minimal environment, and applies the caller's existing timeout. Each route retains its own authorization and error response. A catalog fixture also reproduced an exact chat-name lookup failure when another archived chat lacked a display name. Unnamed records now produce no match while Unicode-normalized names and ambiguity checks retain their behavior.

SELF discovery and startup of the legacy trial route now use that adapter for paired-device identity as well. Both require a valid worker result for the account and omit parent-process environment variables from the subprocess. The two-account SELF resolution, device identity and startup fixtures passed.

The bounded-read approval path now uses named limits for the history window, expiry, message budget and pending review queue. A full queue previously prevented renewal under an existing operator approval. A fixture fills all 64 slots, renews the approved chat under its remaining rolling budget and verifies a new unapproved request still waits for capacity. Scoped contact and chat lists now use the same post-read revocation check as ranking. Revoked targets are read together for the account generation. A contact-search fixture changes permission during lookup and verifies that the response contains only the denial. Hosted catalog fixtures and the worker's paired-device probes now close SQLite handles explicitly.

Named-chat resolution, verified owner invocation handling and standing Write binding validation now calculate the same durable HMAC alias in one module. Binding discovery reads aliases, generation and account-wide role in one SQLite snapshot. Permission requests and signal edits use the registry’s current-account check in their write transaction. A regression fixture previously created a pending permission for an account already marked for deletion. Another reproduced an owner approval marker expiring after 20 minutes while its source was eligible for 30. New approval markers use the shared invocation window.

An approved chat attachment or profile-picture read used to hold the database writer and the supervisor lock while waiting for the account worker. A hosted-tool fixture reproduced a concurrent permission change failing with “database is locked.” The media reader now checks the scoped permission and current worker under a short read transaction and releases both locks before I/O. It rechecks before returning data; attachments also require a still-visible source message. Offline tool calls verified revocation during retrieval, source deletion and worker replacement, with one provider call per case.

## Member wake selection

The optional model-based reviewers use the common bounded HTTP reader. A fixture returned valid approval JSON and then closed before its declared body length. Previously both model transports could accept it. The local and xAI review tests now check incomplete framing and duplicate verdict fields, with a normal complete response as the control. These fixtures exercise the model-review configurations only.

A fixture reproduced a cross-account stall on the shared Dot route. The oldest pending member event belonged to an account without a Slack destination. Its repeated selection prevented a second, fully configured account from waking. Selection now takes the oldest eligible event among accounts with configured destinations. The original event becomes eligible when its own account is configured. The fixture verifies both wake references. Assignment, rule revision and membership checks remain in the selection transaction.

Member admission now commits a source before the optional WhatsApp eyes reaction. A second account can write while that call is outstanding. The member publisher and rules reader both honor a bounded feedback deadline. A stalled worker can delay its own wake by up to one minute. A disposable fixture reproduced the original writer lock and verifies reaction timeout, duplicate new envelopes, concurrent grant revocation, and recovery after a stopped publisher and registry upgrade.

The member rules and finish endpoints also read the archived question outside the registry write transaction. After that read, the rules endpoint verifies the current grant before issuing a policy token. Finish checks the latest grant, owner, policy revisions and source digest in the same transaction that reserves dispatch. Offline public-tool fixtures edit the rules during a context read and revoke the grant during the last source read before finish. Both refuse the operation; the successful control sends once.

Both optional model review adapters now share a strict verdict check and a bounded response size. In a mocked hosted-model response, Python previously accepted JSON numbers 1 and 1.0 as approval. A malformed message could also raise an exception outside the member wake loop’s failure handling. Fixtures now exercise the exact JSON boolean, missing or extra fields, malformed messages, role and tool-call handling without contacting a model.

Member tool discovery and runtime validation use the limits in `member_contract.py`. Previously, annotating a returned event-reference schema could change subsequent discovery for both responders and alter the runtime validator. A regression fixture edits a nested discovery result and verifies that the other tool schemas and responder remain independent. The three published schemas match their previous JSON for each responder.

The member policy module owns normalization and length/count limits for both legacy topics and the flat rules list. The default-rules editor previously compared untrimmed input with trimmed stored text. Saving the same policy with surrounding whitespace advanced its revision and expired pending member events. A regression fixture verifies that a whitespace-only save preserves both the policy revision and event expiry, and that a substantive rule change still invalidates pending events.

The hosted member publisher previously claimed a fresh event before opening its HTTPS connection. A refused connection could strand that event without sending its rules. The transport now connects before preparation. A final transaction checks the destination and policy proof after optional worker feedback; a changed destination releases only the publisher’s own unsent claim. A lost response after POST keeps the original claim. Member context and quote validation share one bounded worker reader, including rejection of malformed rosters and cross-chat rows. Fixtures exercise route rotation, grant revocation, competing policy reads, archive timeout and lost webhook responses. These checks are offline on the maintenance branch.

The native worker now compiles derived archive and identity permissions with one checked parent read scope. The identity, attachment and search builders previously treated some malformed chat or result-limit lists as valid. Nine fixture combinations cover invalid parent types, empty bounds and rejection before derived grants are installed. Sixteen combinations of valid attachment, identity, archive and poll configurations produced byte-identical manifests compared with the previous compiler.

## Worker process recovery

Both shared tunnel header modes use one recovery schedule after failed startup or process exit. A monotonic-clock fixture checks backoff through the maximum, recovery after the stable interval, child reaping and the configured process identity. The dashboard reads status from one process reference while the supervisor replaces failed children.

When a native worker exited first, its media coordinator could hold the shared supervisor lock for the entire 35-second drain period. Both children now share a polled recovery path. The surviving child receives its normal shutdown interval while the supervisor continues to poll other accounts. The affected slot starts its restart backoff after both children exit. A two-account fixture starts a peer during the drain and covers graceful media exit and forced termination at the deadline.

Twelve lifecycle tests passed locally for this change at `0a97184`. The [Linux worker and AMD64/ARM64 package checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48814715387) passed.

The dashboard's health and pairing reads, Drive cancellation and scoped MCP transport share bounded HTTP body validation. A complete-looking health token or cancellation JSON could previously fit in a truncated body and be reported as success. The ingress and admin listener fixtures check the declared length before reporting success. A short pairing image receives an upstream-error response. Complete replies with or without a declared length remain supported.

The [worker and packaging checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48815025759) passed at `da70f79`.

Previously, if the media coordinator exited while its native account worker stayed alive, each supervisor poll sent the worker another termination signal. A worker ignoring that signal could keep a broken media pipeline alive indefinitely. The supervisor now gives that process the normal shutdown interval and then kills it if needed. Other accounts continue polling during the interval. A two-account regression verifies one termination signal, escalation, entry into normal restart backoff and continued operation of the healthy peer. Tunnel and media shutdown share the bounded wait/reap helper; the existing media drain and policy reload timeouts are named separately.

The coordinator's ten-second startup deadline now covers delivery of its private configuration and receipt of the complete readiness line. Two child-process fixtures demonstrated that a stalled configuration reader or a partial readiness line could hold the supervisor past that deadline. Startup uses an anonymous socket pair and closes its write direction once the profile has been sent. A timeout kills and reaps the child. Configuration stays on the child's standard input.

Account removal and policy reload now share a termination and reaping routine. Fixtures previously saw both operations time out while retaining the old worker. After the existing grace period the supervisor reaps that worker before completing removal or allowing a new policy to start. During app shutdown all media coordinators receive the drain signal before the supervisor waits for individual exits. Native workers keep running during that media drain, then receive their own shared shutdown interval.

Removal recovery previously deleted a slot's files and released the slot while its native and media workers could still be alive. The supervisor reads slots and removal markers together, stops both children and waits for the signal publisher to exit before removing files. A busy registry at final commit leaves the marker for the next poll. The regression test holds a real SQLite writer lock, observes both disposable children exit before cleanup, and verifies that a peer worker remains alive and its files stay intact. A delayed publisher also retains its slot until it finishes. Other database errors remain visible.

Worker approval compilation now checks attachment, contact/location, explicit reaction and notice windows with the same timezone-aware one-hour maximum. Derived attachment and notice windows must also fit their parent grant. Archive query time filters share timestamp parsing and keep their independent range policy. The compiler fixture checks equivalent offsets, an exactly one-hour approval, a one-millisecond excess, a zero interval and invalid parent timestamps.

## Offline migration and staging

Reviewed the session, WAL snapshot, alias registry, Drive/media ledgers, profile import, policy rebinding, slot registration and combined staging command. The registry, dashboard, supervisor and restore commands now use the same reserved-slot configuration. The staging and registration tools share bounded streaming digests and regular-file reads, including the initial alias and media checksums. The combined CLI fixture stages a disposable account, verifies the two manifest digests and checks that a wrong device publishes nothing and a repeated staging attempt preserves the first result. The WAL, policy and ledger rejection fixtures continue to pass.

The two legacy account folders contain the same 11 native patches, Dockerfile, Slack adapter and guide. Their configuration differs in account identity, image/version and default label. The only launcher difference is that label fallback. Both independent Docker contexts are required by the release workflow. Candidate assembly now shares a list of base inputs between the accounts and keeps a separate gateway list. Generated directories are assembled privately before the output name is claimed. An interrupted validation previously left a partial directory that the next run refused. An empty output created by a concurrent publisher remains intact. Accounts also require a boolean for the optional reactions build.

A file-by-file comparison against the prior builder matched content and permissions for all six outputs: 130 files per default account, 137 per reaction-enabled account, 60 in the default gateway and 65 with the setup panel. The source inventory excludes extra local files. These checks cover assembly of the build context; they do not activate a legacy app.

## Registry upgrade and recovery

Account registry DDL and historical column migrations are in `registry_schema.py`. Opening a registry takes the write transaction before applying any DDL, so a failed migration rolls back as a unit. A legacy database fixture checks rollback, concurrent reopening, account retention and assignment initialization. All 45 SQLite schema objects in a fresh registry matched the previous schema byte-for-byte when sorted by type and name.

## Backup review and chat-lane history

The shared dashboard uses a backup repository for reading definitions and for the conditional deletion transaction. Authorization and confirmation still go through the original ingress routes. The repository commits before the HTTP handler writes a response. A regression through those routes showed that an operator could confirm an obsolete review after an invocation in a child chat had completed. Child action and checkpoint changes now advance the parent backup stamp. The history query resolves per-chat entries to their owning automation, keeping them visible under its public name. The fixture checks the stale confirmation, active child lease, fresh two-step confirmation, redirect and persisted deletion. The deletion fixture also reproduces an admitted queue entry arriving before final confirmation: deletion now waits for that invocation and removes completed queue entries in the same transaction as their journals, preventing pending work from losing its definition and a completed queue entry from outliving its receipt. English/Hebrew backup list fixtures rendered identically at 320 and 1280 px.

Checkpoint reads, backups and restore previews use the same snapshot reader inside the library transaction. A public-API fixture with three active chat records previously traced four journal queries. The reader now uses two for any number of chats. The fixture checks empty chats, separation between responders, unresolved action order, and the digest of the UTF-8 snapshot.

## Queued reply recovery

An offline hosted-API fixture reproduced a consumer exception when an outstanding finish job lost its action journal. A missing delivery row could also leave a job waiting indefinitely. The consumer now places either job in `needs_reconciliation`, discards its pending text and avoids a send attempt. Public status remains scoped to the original account, generation and token. Backup deletion also waits for a queued or processing reply, including the interval between recording delivery and publishing its final status. Two more hosted fixtures reproduce a lost receipt when only the journal disappears and an incorrect cancellation when only the journal is complete. The consumer now retains the recorded receipt for reconciliation and requires agreement between delivery state and journal before returning a terminal send or cancellation. Receipt retention, consumer polling and long-poll limits are named in the invocation timing configuration.

A second consumer can encounter a reply in `processing` while the first is preparing to dispatch. An interleaved hosted-tool test reproduced the second consumer classifying that live reply as failed before dispatch. Consumers now take a nonblocking account-specific file lock across claim, handoff and reconciliation. SQLite transactions remain short, so status reads can observe the active job. Process exit releases the lock. Another fixture verifies recovery of a previously claimed, undispatched reply and its final receipt.

The finish repository owns the queued payload, worker lease and receipt transactions. The outbox worker owns the account lock, dispatch and bounded status wait. A queued job carries the SHA-256 of its payload and the digest of its worker lease holder. Recovery verifies both before it calls the account. A pre-dispatch failure releases only that job’s matching holder and epoch. Legacy jobs lack the stored holder digest and verify against the original credential and current lease; if that credential also changed, the old lease expires normally. Offline hosted-tool checks cover credential rotation, a successor lease, changed reply text, a recorded dispatch fingerprint and conflicting worker/journal receipts. An idle worker can poll while another connection owns the registry write lock.

## Queue recovery and journal ownership

The lease, action reservation, source fence and starting delivery record now commit in one SQLite transaction. A forced delivery insert failure previously left a live lease and reserved action after start failed. The regression verifies that both roll back before the provider is called, and the same source can then start and finish once. A pre-existing reservation with missing delivery evidence still requires reconciliation.

The queue joins each source to the responder journal and its exact account, generation and chat lane. A fixture recorded the same action names in an independent automation. Its completed action used to hide a waiting source and its reservation could prevent reset. Both sources are now counted and the reset preserves the unrelated journal. The two queue modes also share pruning. An expired source with an unresolved global reservation previously disappeared on the next poll while continuing to block the responder. It now remains visible for administrative review.

A queue reset during media preparation could also leave a reserved child blocking every later request in that chat. Reset, expiry and interrupted-dispatch closure share the same executor retirement check. It changes an unresolved child of the retired lease to delivery-unknown and preserves the original evidence. A newer epoch keeps its reservations and lease. Fixtures check the next fresh wake, preserved evidence and independent journal records. All cases use disposable registries.

The scheduled-post API also used to return a previous receipt when an administrator changed the text bound to the same action key, or when the journal entry belonged to an unrelated operation with no recorded occurrence. It now compares the stored occurrence and content digest before returning its receipt. Both regressions passed through the public tool with the real journal. Reopening a matching job still returns the original receipt.

## Operator consent journal

The Python maintenance client and server use `cloud_maintenance_protocol.py` for the participant route, deadlines, body limit and token format. The configuration loader and controller use the same socket name. The candidate builder includes the module in the isolated account package. Oversized integer timeouts now raise the same configuration error as other invalid timeouts.

The [candidate integration workflow](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48815558009) passed on AMD64 and ARM64, including both PostgreSQL reaction jobs. Both generated account packages imported the client, controller, loader and RPC server in isolated Python processes. Local discovery ran 90 maintenance tests and 62 operator tests, with 8 and 9 platform skips respectively. All seven provisioning tests passed.

Standby and resume now use one read-only journal adapter for file identity, kernel owner-lock checks, bounded SQLite snapshots and final deadline verification. Each reader still checks its own exact request, approval and permitted rollout steps. A parent handoff verifies that the replacement reader belongs to the same account, approval and private journal. The operator ZIP includes the adapter through its dependency manifest.

The durable writers share approval-window limits and checks for previously recorded consent. A fixture reproduced a maintenance retry reporting success when the clock moved behind its recorded timestamp. The retry is now refused. Tests exercise both consent stores with incomplete revocation evidence and a timestamp before the approval window. Existing maintenance records keep their integer timestamps and resume records retain subsecond precision.

## Account permission and invocation settings panels

The panels now render from supplied data. The account detail handler captures the account generation together with its name. Permission targets and saved signal values are read for that generation. Signal edits check the account is still present and outside deletion in the write transaction. A fixture deletes and reuses a slot under the same display name and verifies the old settings no longer apply. All six English and Hebrew fixture responses were byte-identical to the baseline. Across 48 browser comparisons at 320 and 1280 px, including permission, add and deletion dialogs, the greatest screenshot difference was one pixel.

The permission decisions and bounded archive request modules no longer render HTML. The permission directory reads shared, named and delegated grants for the views. Delegated rows, account roles and grant targets come from one transaction. The shared approval button is used for both ordinary and bounded-read requests. The account-wide form uses the name and generation captured on page entry. The bell and list, permission cards, account-wide page and confirmation dialog matched their baseline fixtures in English and Hebrew at 320 and 1280 px.

## Invocation presence and receipts

Typing and receipt reactions serialize independently per chat. An offline fixture held one provider's typing call open and observed that the old account-wide lock also stalled a second chat. The second chat can now start and stop typing while the first waits. Feedback and transcript caching share a weakly held per-key lock implementation. Both owner and approval reaction workers use the same bounded launch helper. Failure to start a thread releases its slot for the next source.

The synchronous finish path used to propagate a typing-off timeout after saving a confirmed message receipt and completing its journal action. The public-tool fixture reproduced the lost response. Presence cleanup now logs the failure without chat data and the caller receives the saved receipt. A repeated finish in the fixture reads the same receipt and the worker sees one text dispatch. A superseded refresh loop now checks its own stop event before clearing presence for a replacement loop on the same action. A failed ownership check ends its refresh and clears its own indicator. The two interleavings have deterministic fixtures. A separate fixture verifies that typing-on failure still stops preparation and retains the original error if cleanup also fails. Invocation timing policy now names the typing refresh interval and lifetime, reaction proof lifetime, route activation retry and the ready-reaction gap. The maintenance branch follows the 300 ms release setting from 0.0.196.

## Drive administration

A fetch thread that failed to start previously left the Drive job in `fetching` without a worker until the next process restart. The coordinator now starts the worker behind the existing commit lock and lets it fetch only after the database transition succeeds. Separate fixtures force a thread launch failure and a journal write failure, verify that each retains the same upload session, then commit the existing job twice and observe one fetch. The in-flight progress fixture still records a single final media commit.

The hosted upload, progress and cancellation adapters share a job-ID validator. The admin cancellation listener now validates the entire bounded worker response before recognizing a confirmed cancellation. A valid JSON response with a non-object result previously stopped the stdin listener. A fixture feeds invalid and oversized responses followed by a valid response, verifies the three uncertain outcomes and confirms the fourth command succeeds. Each input command makes exactly one local cancellation call.

The runtime now owns the Supervisor stdin listener as a monitored service. Its descriptor reader observes shutdown even with a partially written command and an open pipe. It checks shutdown between complete commands in the same read. EOF still ends the last valid command without a newline. A cancellation already dispatched to the media worker retains its existing timeout and receipt checks. A real pipe and a multiple-command fixture exercise these boundaries. The services provider now injects approvals and signal lists when constructing the worker supervisor.

A separate subprocess comparison delivered SIGTERM with the input pipe still open. At `55b26f6` the listener was still alive after a 900 ms join. At `fa3736e` it exited within the same interval. The [worker and Linux amd64/arm64 packaging jobs](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48791138959) passed.

The Drive network adapter uses the same redirect-blocking HTTP opener and upload-session validation for creation and cancellation. Previously creation could return a location that cancellation refused. Bounded JSON replies must contain one complete object within the limit. A regression fixture reproduced deletion proceeding after reading only the valid prefix of an oversized metadata response. The shared transfer policy now supplies file size, five-percent progress increments and message receipt validation to the worker and hosted progress tools. A second fixture supplied valid metadata but closed the response one byte before the declared length. The old path attempted deletion. The shared HTTP reader now rejects that response before any delete request. Existing progress step ordinals are preserved. A malformed receipt leaves the staged object intact and the notice reports unconfirmed delivery. All transfer tests use disposable objects or mock transports.

## Media coordinator shutdown

An offline fixture held a Drive download open after a commit through the account's v2 Unix socket. The previous service could release its ledger and payload storage while the fetch still needed them. Shutdown now closes admission, signals the workers to stop, and drains registered fetch threads and the Drive reconciliation thread against the remaining shutdown deadline. An incomplete drain returns false and preserves the handles. Releasing the fixture download and calling close again persisted the full byte count and original job in reconciliation, then released storage. The provider received zero sends. Process termination continues to use the existing restart reconciliation.

A separate startup fixture found that a bound socket survived an activation error. Another found that shutdown waited on a listener thread whose start failed. The listener now unlinks only its own socket on partial initialization and records its thread after a successful start. The provider worker pool also joins only threads that started. Both the shipped image overlay and candidate builders take the coordinator lifecycle from the same source files.

## Go worker maintenance tickets

The candidate worker's MCP middleware and direct HTTP download handler now share ticket admission, nonce generation and bounded outcome recording. Each handler still determines whether its operation completed. The completion call has its own deadline so a disconnected caller cannot cancel it. The download handler records the declared byte count when the response headers are committed. Its regression cases cover changes to the handler's header map after streaming starts, for both truncated and complete responses.

## Standby and resume consent callbacks

The operator’s standby and resume clients share their five-second parent-reply deadline. Both the rollout and resume operations read their 30-second preflight window from the consent policy. Approval lifetime and the separate consent-callback freshness limits keep their own meanings.

The two parent clients share one callback exchange. The operation-specific request validator is injected, with separate server readers, routes and tokens. The client checks the nonce, digest, account, profile, expiry, wall-clock age and elapsed time on each call. The parent build includes the shared client without importing the operator journal. Twenty authorization tests passed, including generated-parent imports. An exact function-body scan of tracked production Python found the other repeated functions of ten or more lines in the separately packaged legacy Slack and ingress apps; those apps are retained for rollback.

## Transcription response integrity

A simulated Whisper connection returned syntactically valid transcript text before the complete Wyoming event had arrived. One fixture cuts off the header before its newline and another omits the last byte promised by the body length. Both previously returned success. The network adapter now requires the complete frame before returning a transcript to the cache. Complete inline and length-prefixed Hebrew transcripts still work. The 25 hosted-catalog and adapter tests passed offline.

The decoder now returns the existing `AUDIO_UNAVAILABLE` result for invalid worker content or non-ASCII base64. Previously these inputs escaped as Python exceptions. A synthetic quarter-second Ogg/Opus fixture passes through the actual ffmpeg executable and produces 4,000 mono PCM samples at 16 kHz for both Hebrew and English requests. Corrupt audio and duration rejection both release the decoder slot. This test substitutes the recognizer after decoding and does not measure speech recognition quality.

## Repository-wide checks

At code revision `63b1ae7` the repository-wide inventory contained 776 tracked paths. All 552 Python-source paths compiled, eight internal symlinks resolved, and 404 relative links and 167 heading references resolved across 69 Markdown files. The POSIX staging script passed shell syntax checking and all 25 JavaScript tests passed. The final README index brings the link checks to 405 relative links and 169 heading references.

The main Python suite and 23 compatible single-app fixture scripts completed on macOS. Together they entered 1,514 of 1,736 named functions in physical Python source files outside the test tree. This measures observed calls. Imports, module-level programs, branch coverage and tests executed in other images need separate interpretation.

| Source area | Functions entered / defined |
| --- | ---: |
| HA app | 609 / 658 |
| Operator scripts | 593 / 668 |
| Candidates | 224 / 291 |
| Clients | 2 / 2 |
| Legacy gateway | 72 / 85 |
| Legacy account apps | 14 / 32 |

The 124 HA Python modules have 340 internal top-level imports with no cycles between them. The Linux worker and both packaged app jobs passed for this revision. They cover worker UID verification, which depends on Linux socket ownership. The native HA bridge and setup panel use the pinned HA container. The desktop Drive authorization and policy-model command require external services to exercise their real success paths. Those commissioning procedures were reviewed offline. The candidate workflows, fixtures and operator guides provide separate validation from the host measurement. [Packaged app and worker tests](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48827909184) · [HA bridge tests](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48824091481) · [HA panel tests](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48824091682)

The complete candidate integration at the same code revision passed on Linux AMD64 and ARM64, including the 2 GB storage round trip, native MCP through a TLS tunnel, both account images, the gateway, and PostgreSQL reaction concurrency. No image publication or live WhatsApp call was part of the run. [Final candidate integration](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48828876314)

The populated two-account fixture also followed internal GET links under a simulated HA ingress prefix, starting at Accounts. All 51 distinct reachable URLs returned HTTP 200 in each language. All 28 distinct form destinations resolved inside ingress. Mutating form behavior is covered separately by the existing submission and confirmation fixtures.

The synthetic pinned MCP reference also regenerated byte-for-byte from its checked-in JSON catalog. At `9772ffc` the real Opus decoder fixture passed inside both packaged images. [Decoder and worker CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48824592207)

The inventory at `beff057` contained 772 tracked paths. All 548 tracked Python sources compiled, all seven internal symlinks resolved and 404 relative document links and 167 anchor references resolved across 69 Markdown files. The complete candidate integration at `b17b347` exercised 2 GB storage, PostgreSQL reactions and native MCP/tunnel integration on AMD64 and ARM64. The shared dashboard popover checks passed in both packages at `e0efbb7`. [Candidate integration](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48822636508) · [Dashboard and add-on packaging](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48823361212)

At `c79cf19`, a temporary Python 3.14 function-entry probe ran the 22 host-compatible single-app test scripts in separate processes. It observed 541 of 633 named function definitions in the app directory execute. Eight modules with functions received zero entries from those specific scripts. Drive, tunnel, transport, transcription and queue rendering also have standalone, packaged or browser checks. This measurement excludes the six Linux identity/container scripts and the separate main test suite. The queue page and its live fragment subsequently gained a regression through the HTTP listener that checks the same cards in both languages. The subsequent Drive and media RPC shutdown checks are recorded in the [coordinator section](#media-coordinator-shutdown). Tunnel recovery is covered by the fake-clock checks in the worker recovery section.

The local discovery run at `2bb0913` ran 1,291 tests with 88 skips and exposed unclosed HTTP error responses in the pilot's loopback transfer fixture. Its 400 and 413 cases now close each response after reading the status. The [worker and add-on packaging checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48796943001) passed on the approval notice change. Seven dashboard routes passed the current desktop/phone and English/Hebrew matrix.

The operator's Supervisor JSON requests and streamed backup downloads share a single private-network connection manager. The operation clients still validate their exact routes, response format and size. A monotonic deadline covers connect, response headers and reads. The connection manager wakes blocked reads on timeout or download cancellation and closes the response before releasing the socket. A loopback regression retained an HTTP response after a rejected redirect. Before extraction its stream remained open until the reference was dropped. The same fixture now observes immediate closure. No live Supervisor or backup request is required by these tests.

At maintenance commit `e672243`, all 488 tracked Python files compiled and the syntax-tree scan found no shadowed top-level definitions or class methods. Relative file targets in standard inline Markdown links outside fenced blocks resolved across all 69 tracked Markdown files. The 11 tracked YAML files parsed, and all 25 JavaScript setup and supervisor adapter tests passed. The full local Python discovery suite ran 1,285 tests with 88 skipped on macOS. A separate scan of 166 local Markdown heading references found a stale direct-client approval link in the legacy media guide. Its corrected target is the historical approval section, with a separate link to current hosted transfer instructions.

At `ac9ae9c` all 520 tracked Python files parsed without repeated declarations in module or class scope. Local discovery ran 1,291 tests with 88 skipped. The [single-app workflow](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48791893805) passed for the receipt-retention change, and the [HA operator bridge workflow](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48792384383) passed on Linux amd64 and arm64 for the shared Supervisor transport.

At `40f304c` the Go maintenance download and call fixtures passed in the candidate workflow on Linux amd64 and arm64. The full optional PostgreSQL reaction job was disabled for that run. Single-app worker and packaging tests passed at `8eb28ae`, `ea81b07` and `69ba865`, including the two real offline Drive coordinators.

The maintenance-gate migration, invocation daemon and standby transport fixtures now explicitly close their SQLite connections after committing or rolling back. All 50 tests across those three fixture files passed locally. The saved-plan verifier, SQLite integrity reader, media review, resume reader and standby consent reader already close their databases in cleanup blocks.

## Verification history

At `a95946c`, all 1,300 tests in local Python discovery completed with 88 macOS skips. The separately run hosted catalog, session and queue suites passed. The [atomic admission CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48827186611) passed on both packaged architectures. The [scheduled dispatch](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48826814461) and [responder overview](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48826989512) changes also passed their worker and packaging checks.

The 14 queue fixtures at `a8f5643` cover a foreign journal entry sharing an action name, an expired global reservation, and an administrative reset across two lease epochs. The worker and both packaged architectures passed. [Queue recovery CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48826005289)

At `8c4e7d8` all 12 Drive delivery tests passed, including premature EOF with otherwise valid metadata. The generated Person A, Person B and gateway candidate directories each imported the Drive adapter and its shared HTTP reader in isolation. The add-on worker suite and both packaged architectures passed. The operator preflight timing change at `beff057` also passed the admin bridge and setup UI workflows. [Drive and add-on packaging](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48824938668) · [Admin bridge](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48824091481) · [Setup UI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48824091682)

At `323e6d7`, the worker suite and both packaged architectures passed the Drive shutdown and listener failure fixtures. At `d05ea14`, both member-model tests rejected truncated approval responses. At `22ada8a`, both tunnel header modes passed the restart schedule checks. The authorized-member and Dot operating guides now distinguish current grant editing, owner and member reactions, receipt confirmation and the chat-lane child-action boundary. [Packaged coordinator checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48821805527) · [Member decision checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48822165327) · [Tunnel checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48822293362)

At `3b4efe8`, the single-app CI passed on AMD64 and ARM64. The seven dashboard screens rendered identically to their pre-extraction baselines across 28 combinations of language and viewport. All four invalid-settings page checks used standards mode. The separate candidate integration run at `bf2387c` exercised the native worker and MCP on both architectures. [Dashboard and package checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48820883837) · [Candidate integration](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48819770595)

The standing-read guide had retained the older 20-message and 24-hour instructions. A disposable account returned 502 distinct archived message IDs across two pages of 500 and two, including records ten days old. The revised instructions use the limits returned by the applicable standing or bounded grant.

At `f657fc8`, the dashboard revocation test exercised both poll and Drive dispatch while the account worker was preparing its receipt. Local discovery ran 1,295 tests with 88 platform skips. The follow-up at `1727af5` covered malformed and truncated worker replies at the public listener. Both commits passed the Linux worker and AMD64/ARM64 package checks. [Dispatch CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48813775191) and [worker reply CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48814027483)

At `307fc7f`, 32 hosted-catalog and adapter fixtures passed, and all 535 tracked Python files compiled. All 89 published tool schemas, including their ordering, matched the pre-extraction fixture at `90f6c8c`. Local Python discovery at the dispatch extraction ran 1,295 tests with 88 macOS platform skips. [Linux worker and dual-architecture package checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48812836224)

An AST comparison across the 535 tracked Python paths excluded symlinks and compared non-test-function bodies spanning at least five lines, ignoring docstrings. Seven identical bodies in the active app also occurred elsewhere, all in the historical Slack publishers. None was duplicated between active app modules under that comparison. Keep the legacy publishers independently buildable for rollback. Partial or structurally similar functions require separate review.

At `97e3163`, all 11 lifecycle fixtures and the [Linux worker and AMD64/ARM64 package checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48810881529) passed. Local Python discovery ran 1,295 tests with 88 platform skips. An additional dashboard HTTP fixture at `757bfa8` confirms that a writer lock during the final account removal form produces a service-unavailable response and preserves the account until the administrator retries. The [worker and both package checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48811129859) passed for this change.

On December 11, the account-form and approval, member roster, archive policy, media read and discovery changes passed the [single-app worker and Linux AMD64/ARM64 package checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48809988357) at `3603afd`. The hosted-tool and adapter suite ran 28 tests. Local Python discovery ran 1,295 tests at `7aa57f4` with 88 platform skips; it excludes the separately run single-app fixtures. All 25 JavaScript tests passed, all 534 tracked Python files compiled, all 111 app modules were present in the Dockerfile and 395 relative file links in 69 Markdown files resolved.

At `a8ee979`, all 530 tracked Python files compiled, the five symlinks resolved, and the app Dockerfile included every app Python module. The working inventory comprised 756 tracked paths. Local Python discovery ran 1,294 tests with 88 skipped. The separate hosted-adapter suite ran 25 tests. [Queue recovery checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48805262417) and [Whisper and packaging checks](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48806477857) passed. The [candidate build and integration run](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48806049417) passed on Linux amd64 and arm64, including PostgreSQL and SQLite reactions, both accounts and both gateway configurations. The optional 2 GB storage measurement was disabled for this run.

The inventory at `7e485e6` contained 754 tracked paths: 113 in the HA app, 236 in tests, 155 in candidates, 126 in scripts, 61 in docs, 51 in the three legacy apps, six workflows, two client files and four root files. All 528 tracked Python files parsed, with no duplicate direct function or class names in module or class scope. All five tracked symlinks resolve. All 106 Python filenames in the HA app appear in its Dockerfile. The full local suite with Python 3.14 ran 1,291 tests with 88 skips and no failures. All 25 JavaScript tests passed. The Linux worker and packaging checks passed on AMD64 and ARM64. [Single-app CI](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48803650055)

The fixed chat-approval notice journal now delegates worker socket I/O to a dedicated client. It checks the worker UID, bounded newline-delimited reply, boolean acknowledgement and notice receipt. Six disposable cases repeated each phase with the same source. An invalid acknowledgement previously counted as accepted or raised an exception. It now stays uncertain and the repeated call observes the saved outcome after one socket write.

Account delegation has one registry query and typed model for the account form, delegated permission list and the fenced MCP `account_permissions` result. Writes check the same model inside the account registry transaction. The public-tool fixture reads all five dashboard selections, checks the exact role and chat scope, and verifies that a retiring target disappears from both views.

MemberDirectory now owns the member invocation status query alongside dashboard grant reads. The ingress handler validates the lookup and formats its HTTP response. A fixture reproduced status remaining visible during account removal. The query now excludes retiring accounts and distinguishes an active grant with no matching event from a missing grant. HTTP tests cover a revoked grant and empty or repeated source IDs.

Cross-account delegation now compares both account generations and the reviewed role within the write transaction. The dashboard and mutation use the same registry query to distinguish approved chats from all chats. The offline HTTP fixture reproduces a stale tab granting Write after a separate revocation. The corrected request returns a conflict and the grant stays revoked. The dialog lists roles vertically and uses the common dismissal button shared with queue, responder and account confirmations. Browser tests granted and revoked delegation at 320 and 1280 CSS pixels in English and Hebrew, including filter and scroll restoration.

The bell and Queues now read bookings, ages and labels from one snapshot and render the booking confirmation with the shared hidden-field control. A legacy fixture reproduced a page failure when the action journal existed before the booking-time table. The same booking is now visible on both screens, has an unknown age and can be closed through its current confirmation.

Queue and booking POST forms now share a dashboard action handler. Recovery on an empty or stale invocation returns a conflict. Storage failure returns a service error. Previously these cases could drop the connection or display an account-creation error. The queue service also records administrative closure independently of its optional terminal reaction. Fixtures force a marker failure after a simulated uncertain send and after a reset. Both retain the committed fence and repeating recovery leaves the provider untouched.

The account-wide permission confirmation includes the role the administrator reviewed. The shared permission service compares it with the current role inside the same transaction as the write. An HTTP fixture opens both Read-to-Write and revoke confirmations, revokes access, then submits the old upgrade. Previously it restored account-wide Write. The stale upgrade now returns a conflict and the account retains individual access. Earlier dashboard forms require a refresh. Browser checks granted and revoked access from a filtered Approved tab in English and Hebrew at 320 and 1280 px and verified the return URL and scroll position.

The hosted finish/status fixture reproduced a missing receipt when one job spent more than seven days in the outbox and a second account queued a reply after the first finished. Retention now starts when the outcome is recorded. The automation library installs its tables and migrates existing receipts in one write transaction. Legacy terminal rows receive a full window on upgrade, pending rows keep their original order, and subsequent starts preserve the timestamps. A forced mid-upgrade exception and a second startup exercise rollback and idempotence. The consumer also drains ready jobs between idle polls, checking shutdown and reacquiring the account lock for each job. An offline fixture recovers an orphan and completes the next reply in one poll cycle.

At commit `250b8e6`, the full local discovery suite again completed 1,285 tests with 88 platform skips, and 25 JavaScript tests passed. At `2f41cd5` the offline HA admin bridge passed on Linux amd64 and arm64. At `c3cf691` the offline hosted-catalog fixture exercised the two missing-evidence cases and the Linux worker and add-on packaging checks passed.

At `92b6689` the full Python discovery ran 1,290 tests with 88 platform skips. Operator validation at `2cc8818` passed on both Linux architectures. The optional PostgreSQL reaction jobs were disabled for that run.

The offline candidate workflow at commits `2ea5e1d` and `a3f93fb` passed on Linux amd64 and arm64, including account and gateway builds and the PostgreSQL/SQLite reaction archive jobs.

The repository has six workflows. The release and candidate-image publication workflows are separate from the four test workflows. The single-app workflow runs all 28 scripts under `tests/single_app` and three test files from the parent directory. Its push filter missed changes confined to `test_drive_delivery.py`; it now covers each of the three files it runs. The HA setup UI matrix passed on both architectures at `af0bcae`, including actual HA config entry setup, panel lifecycle and offline provisioning.

At `329d77d`, the tree contained 724 tracked files. All 499 Python files compiled, all six JavaScript modules and tests parsed, and all tracked symlinks resolved. A graph of direct module-level Python imports found no cycles among production app modules. It excludes imports deferred until a handler or fixture runs. The latest full local Python discovery ran 1,285 tests with 88 platform skips. Single-app fixtures run separately from that discovery suite.

At `e89e947`, full local Python discovery ran 1,290 tests with 88 skipped and no failures. The single-app CI passed on Linux. Focused dashboard fixtures also covered account replacement during page and QR reads, a default-responder switch during Settings rendering, incomplete form submissions and roster lookup failures. The account detail and Settings refactors preserved all four previous English/Hebrew desktop/phone renders per screen.

At `94bece8`, local Python discovery ran 1,290 tests with 88 skipped and no failures. The [single-app CI run](https://github.com/refaelsommer/ha-whatsapp-mcp/actions/runs/48790173445) passed its worker and both Linux packaging jobs. Dashboard checks included 28 desktop and narrow-width renders across the seven screens and 16 account and backup confirmation renders across stages, widths and languages.

At `f4eea60`, full local Python discovery ran 1,291 tests with 88 platform skips and no failures. The member-rule, feedback and model-response fixtures run separately in the single-app checks.

Prefer independently testable changes. Preserve names of public tools, HA ingress routes and durable keys. New production Python modules must be included in the add-on image and tested in CI on both packaged architectures.
