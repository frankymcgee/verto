# Verto development guidance

## Branch and platform

- Use `develop` by default for new work and target pull requests to `version-16`.
  Before committing or opening a PR, check the diff against `version-16`. If
  `develop` contains unrelated changes or is missing the target's release work,
  use a focused branch from `version-16` and leave unrelated work alone.
- Active support is **Frappe / ERPNext / HRMS v16 only**. Do not introduce v15
  compatibility code or describe v15 as a supported development target.
- Python is 3.14. CI uses Node 24 and Yarn Classic 1.22.22. Read `pyproject.toml`,
  package manifests and `ci/stack.json` for dependency constraints and pinned refs.
- `frappe-ui` is a pinned submodule shared by the three Vue applications. Initialize
  submodules before building; change the pin only for an intentional dependency update.

## Commit requirements

- Every commit must include an incremental increase to `verto.__version__` in
  `verto/__init__.py`. For routine fixes, increment the patch component from the
  latest version on the target branch, unless a different release is requested.
- Include the version increase in the same commit as the change.
- Preserve the mobile About screen's Git commit count version increment in
  `verto/api/mobile/about.py`. A shallow checkout's count may differ from the
  deployed checkout, so do not report a local count as the deployed version.

## Repository map and completed capabilities

| Area | Main locations and responsibilities |
| --- | --- |
| Mobile PWA | `frontend/src/`: native project/tasks, Gantt/maps, forms, profile, notifications, chat, QR scanning, themes and app update handling |
| Employee qualifications | `verto/api/mobile/qualifications.py`, `verto/api/qualifications.py`, Employee Qualification Item and My Profile: own-employee submissions, private evidence, renewal status and authorised verification |
| Mobilisation | Verto Mobilisation Requirement, `verto/api/mobilisation.py` and Planner employee profile / Shift Assignment: customer/site credential requirements and automatic date-range readiness from verified Employee evidence |
| Mobile form saves | `frontend/src/pages/NewDocument.vue`, `EditDocument.vue`, `components/mobile-fields/`: schema visibility, ratings/time controls, row + parent persistence and daily hours confirmation |
| Offline sync | `frontend/src/pwa/`, `frontend/src/verto-sw.ts`, `verto/api/mobile/offline.py`: durable queue, document receipts, attachment retries/progress and reconnection safety |
| Shared photo markup | `frontend/src/components/PhotoAnnotationEditor.vue`, `frontend/src/lib/photoAnnotation.ts`: shared with investigations; preserve original evidence |
| Handover assistance | `frontend/src/components/HandoverDraftPanel.vue`, `verto/api/mobile/handover_draft.py`: selected shift window, readable sources, opt-in shutdown findings and explicitly applied draft rows |
| Timesheets | `verto/verto/doctype/daily_timesheet/`, `verto/api/internal_timesheet_approval.py`, `verto/api/timesheet_exceptions.py`, `verto/api/mobile/timesheet_*.py`: processing, validation, queue, reminders and limits |
| Internal review / client signing | `verto/verto/page/internal_timesheet_approval/`, `verto/api/timesheet_approval.py`, `verto/api/timesheet_signing.py`: separate internal and client approvals, rejection and audit |
| Planner | `planner/`, `verto/api/planner*.py`: rosters, allocations, leave, staffing, task groups, project statuses, annual asset allocations and collaboration |
| Investigations | `investigations/`, `verto/api/investigations.py`, investigation DocTypes: chronological workflow, 5 Whys/ICAM, evidence/actions and PDF reporting |
| PERI and JHA | `verto/api/peri/`, `verto/api/ai_tools.py`, `verto/api/mobile/voice_jha*.py`, related Vue components: dashboards/filters, photo review, voice/paper import, incident learning and lifecycle |
| Site configuration | `verto/install.py`, `verto/hooks.py`, fixtures, custom fields and Verto Mobile Settings: setup, permissions, branding and optional integrations |
| CI | `.github/workflows/`, `ci/`: prepared v16 image, integration/fresh install checks, browser/UI/security regressions |

Use the feature guides linked from `README.md` for behavior and configuration.
Update the relevant guide and the README feature summary when behavior changes.
AGENTS guidance should describe the current implementation, without treating old
feature requests or abandoned approaches as implemented functionality.

## Workflow invariants

- Keep install exports and runtime fallbacks independent of any customer. Do not
  export recipient defaults, Employee/Asset naming choices or customer-hosted
  example images. Omit site-owned custom-field defaults instead of exporting an
  empty value, so migrations preserve existing configuration. Do not rename
  established module/route identifiers merely to change their display branding.
- Authenticate server endpoints and enforce normal role, list and document
  permissions. Navigation visibility is a convenience, never authorization.
  Avoid `get_all` or permission bypasses in user-facing review/AI source APIs.
- SMS preview and delivery enforce the core SMS permission and SMS Center document
  permission before evaluating templates. Personalisation uses only the documented
  scalar fields in an isolated immutable Jinja sandbox, without Frappe helpers.
  Delivery uses POST; preview must never send a message.
- Document generation resolves every input through readable File records and
  canonical containment in the site's file directories. Generated output is
  uniquely named, private and owned by the caller until attached through the form.
- Public client signing requires a signed token scoped to the exact Timesheet
  group, even when the group has one member. Never restore bare-name public
  lookup/signing or treat a document name as approval authority.
- Map queries retain normal list and User Permissions with empty or supplied
  filters. Raven thread replies publish to their document room, never site-wide.
- Keep the three owner-scoped safety forms' creator identity immutable on updates;
  preserve named reviewer grants, form-subject fields and site Custom DocPerms.
  Safety Cross source patching/builds require the Bench operator console, not a
  whitelisted settings action. Keep read-only deployment status available.
- Qualification self-service resolves the Employee from the session user and
  accepts only an explicit append-only field set. Mobile submissions remain
  Pending Verification, including submissions from staff with review roles.
  Enforce verification permissions in the shared Employee hook for every save
  path. Preserve verification audit fields and the existing current certificate
  until an authorised reviewer verifies its renewal. Keep evidence private and
  validate its uploader and attachment scope before linking or downloading it.
- The exceptions queue is a live, read-only reconciliation. Keep signing in the
  existing internal approval flow. Do not infer missing hours from truncated or
  unavailable sources; show check coverage and refuse incomplete oversized checks.
  Ignore cancelled weekly records and their orphaned daily sources, while retaining
  daily sources reused by active amendments.
- Reuse internal review shift/hour rules: 16:30 start cutoff, overnight duration,
  day/night/fly project limits, and SD classified using actual entered times.
  Missing hours respect shift end + one hour, full-day leave and dated exclusions.
- Keep daily processing idempotent and weekly updates locked. Maintain stable
  offline operation/attachment IDs through retries and server acknowledgement.
- Confirm a snapshot of the daily form values with the shared Frappe UI dialog.
  Cancellation, Escape, closing or navigation must retain form entries and avoid
  writes; repeat taps must not queue duplicate saves.
- Save Row persists existing parent edits and selected attachments together.
  Preserve linked project/task identity and invalidate stale dependency responses
  before saving; failed saves keep the row editor and draft available.
- Keep the submission checklist shared across new/edit forms and row editors.
  Reuse field/section visibility and conditional mandatory/read-only rules;
  numeric zero is valid, and blank editor markup is empty. Preserve native input
  validity checks when aggregating errors across tabs. Block incomplete saves
  before offline queueing. If another parent item blocks Save Row, offer the
  explicit Keep row and review form action without writing or losing attachments.
  Checklist navigation opens the exact tab/row without submitting the form.
- Keep signatures/client approvals separate from internal approval. Preserve
  immutable internal audits and stale-source/changed-content protection.
- Internal signing freezes only the newly approved batch and its configured
  verification recipients in the approval audit. Prepare all signed PDFs after
  commit, queue one email per audit, and retain the queue link for deduplication.
  A PDF or mail preparation failure must preserve approvals and send no partial
  batch. Keep delivery status separate from the immutable approval facts.
- Preserve original photographs; save annotated copies as separate attachments.
  Investigation copies remain unverified until reviewed.
- Store queued attachment bytes portably before IndexedDB transactions; WebKit
  cannot reliably clone native File/Blob values. Retain legacy queue readability.
- PERI drafts and photo/JHA analysis respect readable evidence and configured bot
  credentials. Do not fabricate counts, signatures or source links. Keep explicit
  human application/review steps required by each workflow.
- Do not reload the PWA during open forms or lose local drafts/queued work.
  Use theme tokens and accessible Frappe UI controls for responsive native pages.
  Sync status uses one updating Frappe toast without a layout bar. Keep persistent
  state in the avatar/Upload queue, suppress duplicate queue-page notices, and
  keep toast actions from navigating away from an open form.
- Generate current-site Desk links with `/desk`. Normalize stored `/app` links
  when opening browser drawers, preserving queries/fragments and unrelated routes.

- Mobile and Planner share the signed-in user's Desk theme. Preserve automatic
  system updates and same-account tab synchronisation. Use semantic colour tokens
  for new Planner surfaces and status badges.

## Verification

- Run `ruff check .` using the version pinned in `ruff.toml`. The Python
  correctness gate excludes only the external Frappe UI submodule; preserve all
  integration, fresh-install, browser and security checks alongside it.
- Marketplace regressions verify neutral fresh-install defaults separately from
  existing-site configuration preservation. The fresh-install assertion must
  never be run as a cleanup or validation command against a customer's site.
- Run tests relevant to changed behavior; add regressions for data integrity,
  permissions, async save/cancellation, offline retries and meaningful UI behavior.
- Mobile tests: `yarn --cwd frontend test:ui`. Planner/investigations have their
  own `test:ui` scripts. The root `yarn build` builds all applications.
- Isolated Python regressions in `tests/` can run without a bench. Database and
  permission integration tests need the v16 bench; `ci/run-tests.sh` lists them.
- Real-browser checks use production assets and Playwright Chromium/WebKit.
  For binary upload assertions, inspect bytes at the HTTP receiver; intercepted
  WebKit request text is not a reliable representation of binary multipart data.
- Wire new critical regressions into the appropriate CI job. If a check fails,
  inspect the failure and fix it before reporting the PR as ready.
- A passing build is not a deployment. Report the PR and validation actually
  completed, and call out any check that could not be run.
