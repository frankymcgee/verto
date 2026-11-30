# Verto: Frappe Cloud Marketplace submission

Prepared on 30 November 2026. This file contains listing copy and a release
checklist, not a claim that Frappe has approved or published the app. Use
`version-16` as the release source after the intended PR is merged and the
selected release's checks pass. Do not submit `develop` with unrelated work.

## Listing fields

| Field | Value or required action |
| --- | --- |
| App name | `verto`; confirm availability in the publisher dashboard |
| Title | Verto |
| Publisher | Webwire; the public website identifies Webwire Pty Ltd |
| Summary | Manage projects, field teams, safety workflows and timesheets in ERPNext. |
| Category | Project Management, if available; otherwise the closest project/operations category |
| Repository | https://github.com/frankymcgee/verto |
| Release branch | `version-16` |
| Licence | Apache-2.0, as recorded in `license.txt` and `verto/hooks.py` |
| Contact | support@webwire.com.au |
| Logo | `verto/public/images/marketplace-logo.png` (500 × 500 PNG) |
| Website | https://webwire.com.au/verto-mobile |
| Support | https://webwire.com.au/contact; repository `SUPPORT.md` provides Verto-specific guidance |
| Documentation | https://github.com/frankymcgee/verto/blob/version-16/README.md |
| Terms of Service | https://webwire.com.au/verto/terms |
| Privacy Policy | https://webwire.com.au/verto/privacy |
| Pricing | Existing enabled monthly free plan in the publisher dashboard |
| Screenshots/video | Capture the selected release with synthetic demonstration data; see below |

The summary is 73 characters including spaces and punctuation. The five URLs
above were saved in the publisher listing. The app-specific policy pages are
separate from Webwire's contracted-service MSA and SLA.

## Long description

Copy only this section into the marketplace's long description.

### Connect the office with the work on site

Verto extends ERPNext with a shared workspace for shutdowns, maintenance,
contracting and longer-term projects. Planners coordinate the work and people,
field teams record activity through Verto Mobile, and supervisors review the
resulting records in the same operational environment.

### Plan projects and coordinate crews

Use Verto Planner to organise project rosters, tasks, staffing and allocations.
Review day, night, fly and stand-down shifts, see leave alongside planned work,
and keep project dates and task groups connected. Gantt and map views help teams
locate work and open the forms associated with a task.

### Give field teams a mobile workspace

Verto Mobile provides project and task access, configured forms, shift details,
notifications and profile information in an installable web app. Available
actions follow the user's role and site configuration. Forms can include child
tables, photographs, signatures and a submission checklist that helps users
find missing information before saving.

Supported forms and daily timesheets can be queued during connectivity loss,
with attachment progress, retry information and confirmation when they sync.
Offline availability depends on the workflow and information prepared on the
device; online integrations still need a connection.

### Capture safety records, evidence and handovers

Link field interactions, critical control verifications, inspections and
handover records to the relevant project or task. Annotate photographs while
retaining the original evidence. Native investigations support event timelines,
5 Whys, ICAM factors, corrective actions and report output.

### Bring time recording and approvals together

Record daily project hours and consolidate them into weekly timesheets and
attendance. Internal reviewers can compare day/night hours, investigate missing
or inconsistent records, and sign selected timesheets. Client signing remains a
separate workflow, with weekly approval links, PDF output and rejection reasons.
Configured reminders help teams follow up missing hours and outstanding reviews.

### Keep qualifications visible

Employees can view their qualifications and competencies, check renewal and
verification status, and submit certificates or renewals through My Profile.
Authorised reviewers retain responsibility for verification; submitting a
certificate does not verify it.

### Configure the workspace for your operation

Select the forms, project tools, branding and notifications relevant to your
site. Raven and Gameplan support connected collaboration. Where the required
apps and provider accounts are configured, PERI can assist with handover drafts,
photo review and Insights dashboard analysis. Users review and apply assisted
outputs through the relevant workflow.

Verto requires Frappe, ERPNext and HRMS v16, plus Raven and Gameplan. Insights
analysis requires a compatible Insights app. Flow chat requires a
Frappe build containing native Flow, an enabled agent and the appropriate user
permissions. External AI, messaging and other services can require separate
accounts and charges.

## Technical release gate

- Verify the selected commit and app version after merging the preparation PR.
  Passing checks on a different or earlier commit are not the release result.
- Keep the declared ranges in `pyproject.toml`: Frappe/ERPNext/HRMS
  `>=16.0.0,<17.0.0`, Gameplan `>=0.0.1`, Raven `>=2.6.0,<5.0.0`. These are
  declared compatibility ranges; `ci/stack.json` identifies the actual tested
  upstream revisions. Insights and Flow are optional configured capabilities.
- Verify Frappe Cloud can provide the required Python 3.14 / Node 24 toolchain
  and these dependencies. A Pilot deployment or GitHub build alone does not
  prove the selected public bench has the same environment.
- Run the Python correctness lint, integration, frontend/browser and fresh-site
  jobs. Fresh-site assertions check neutral recipient/naming defaults; migration
  tests check existing configuration remains intact. See `docs/ci-test-image.md`.
- Configure a new site's branding, company, users/roles, Project recipients and
  Verto Mobile Settings. The app must not send mail to a recipient from another
  customer's exported configuration.
- Check the marketplace Audit Reports tab and resolve blocking findings. CodeQL
  and unit tests do not replace Frappe's own review. See the
  [audit follow-up](marketplace-audit.md) for the first report and remaining
  manual-review items.
- Use screenshots from the submitted release. Do not advertise unmerged work
  or treat customer-specific dashboards
  as included defaults. The initial listing does not promote JHA workflows.

Existing database module names and legacy route identifiers are retained for
compatibility. Existing configured branding, recipient defaults and naming
series remain site-owned. New sites no longer inherit the removed customer
recipient, naming-series or textual branding defaults. Configure the site's PWA
logo/icons and form reference images before producing listing media; the bundled
legacy PWA fallback images are unchanged by this preparation.

## Screenshots and short demonstration

Use real app screens populated with fictional projects, people and signatures.
Avoid customer records, messages, approval tokens and sensitive incident data.
The publisher dashboard currently accepts at most six screenshots. Keep the
owner's three manually added screenshots; the owner will select the additional
images from the supplied desktop/mobile demonstration set. The following are
possible subjects, not instructions to replace the owner's choices.

| Screen | Caption |
| --- | --- |
| Planner with project, tasks and crew allocations | Coordinate work, people and shifts across the project. |
| Mobile project/tasks with Gantt or map | Bring assigned work and project information into the field. |
| Mobile form with checklist and photo annotation | Capture linked field records and retain original evidence. |
| Internal weekly time review and exceptions | Review weekly hours, investigate exceptions and sign selected records. |
| My Profile qualifications tab | Submit certificates and renewals for authorised verification. |
| Investigation timeline or handover | Keep evidence, actions and shift updates connected to the work. |

Prepare a short walkthrough video in case reviewers request it. For a 2–3 minute
video, follow one demonstration project through
planning, mobile access, a form, daily hours, internal review and handover. Show
the dependency/configuration context for optional features. Keep screenshots
and video in their marketplace media section, outside the long description.

## Submission status and follow-through

The publisher listing was observed **In Review** on 30 November 2026. Release
`5455adacc4735670c9bbb0a2e81fab55cef1e602` (16.3.171) is **Awaiting Approval**.
Its preparation PR and both post-merge GitHub workflows passed, but marketplace
audit `AUD-verto-00001` failed and is being followed up separately. These states
do not establish approval or publication. After the intended audit fixes are
reviewed and merged, submit the new green `version-16` release and inspect its
new audit report.

For subsequent submissions, use the publisher workflow below:

1. Open the correct Frappe Cloud team and its Marketplace publisher profile.
   Check for an existing Verto draft before creating another entry.
2. Select the public repository and `version-16` release source. Confirm the
   detected app name and compatibility.
3. Complete the logo, description, screenshots and all five public URLs:
   Website, Support, Documentation, Terms of Service and Privacy Policy.
4. Choose the commercial model. Paid plans also need payout details. Check the
   dashboard's current agreement; do not reuse old revenue-share assumptions.
5. Inspect Audit Reports, then submit the selected release under Versions →
   Show Releases. Complete Listing → Mark app ready for review is a separate step.
6. Record the actual review status. Publication follows Frappe's approval;
   preparing this file or opening a PR does not publish the listing.

The privacy policy must describe the actual customer/publisher responsibilities,
employee/time/form/evidence data, permissions, device caches and offline queue,
optional AI/push/map services, support access, retention/deletion and contact
process. Do not promise that all data stays on the site when enabled external
services process it. Business-specific commitments must come from the publisher.

## Sources checked

- [Publishing an app](https://docs.frappe.io/cloud/marketplace/publishing-an-app-to-marketplace)
- [Listing guidelines](https://docs.frappe.io/cloud/marketplace/marketplace-guidelines)
- [App authoring and CI](https://docs.frappe.io/cloud/marketplace/app-authoring-guidelines)
- [Compatibility metadata](https://docs.frappe.io/cloud/custom-apps/app-versioning/versioning)
- [Pricing plans](https://docs.frappe.io/cloud/app-plan)
- [Payouts](https://docs.frappe.io/cloud/marketplace/payouts)

The current publishing walkthrough asks for five URLs, although the older
listing-guidelines page names only Support and Privacy. Follow the complete
five-URL checklist shown in the publishing workflow.
