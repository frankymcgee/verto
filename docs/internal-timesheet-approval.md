# Consolidated internal Timesheet approval

Open **Timesheet → Internal Review**, or select records in the list and choose
**Actions → Review & Approve Selected**. The dedicated Desk page is
`/desk/internal-timesheet-approval`. Existing Timesheet list actions are retained.

The page defaults to the last completed Monday–Sunday week. Leave Project blank
to see everyone across projects, choose a project to narrow the view, or include
previously approved records. Each project/week has the familiar daily DS/NS grid,
weekly totals and expandable employee details with start/end times, allocated
shift, recorded shift, current daily comments and weekly comments. Links open the
original Timesheet, Daily Timesheet and Shift Assignment for correction.

## Validation

Checks flag:

- Allocated DS/NS versus both the recorded shift label and actual entered start
  time. Actual DS/NS preserves the existing **16:30 start-time cutoff**; night
  hours remain on the shift's start date when finishing the next morning.
- Claimed hours versus elapsed start/end time, saved daily duration and the
  weekly total; absent, negative or invalid hours/timestamps.
- Project **Max DS Hrs**, **Max NS Hrs** and **Max Fly Hrs**. Split entries for the
  same person, project, date and shift are summed before applying the limit.
- Overlapping periods and duplicated daily sources across reviewed Timesheets.
- Missing, cancelled, unavailable, wrong-employee/project/date and ambiguous
  shift allocations; work dates outside the Timesheet's week.
- Daily start/end times or comments that have changed without reaching the
  weekly Timesheet yet.
- Past allocated days with no positive hours. These become due one hour after
  the configured shift end, use overnight shift timing, and respect the existing
  dated User/Project Timesheet Reminder Exclusions. Approved full-day leave,
  future/not-yet-due days and unavailable shifts do not count as missing hours.

Limits of blank/zero/negative values remain unconfigured. Duration comparisons
allow one minute for rounding; project maximums do not receive that grace.
Unclassifiable labels/allocations require review rather than being silently
treated as correct. Missing-hours checks require usable Shift Type times.

The page checks existing weekly Timesheets; employees with no weekly document
at all continue to receive the separate missing-daily-hours reminders.

## Signing and corrections

Clean pending records start selected. Select/deselect employees individually,
select all pending records, or clear the selection. Already approved records and
records without write permission cannot be selected.

Enter the signatory name and choose **Draw signature** or **Type signature**. One
signature applies to the selected records. Flagged selections require an explicit
confirmation and a review note, allowing a supervisor to approve a justified
exception without hiding the flags. Alternatively exclude the flagged records,
correct the source records and reload the review.

The server locks the reviewed records, checks permissions and recalculates the
review against its exact original group before signing. Changed hours, comments,
allocations, limits or source records require a fresh review. A failed write rolls
back the entire batch and its audit record.

Internal approval sets the existing `internal_approved`, `employee_approved`,
`employee_approval_name` and `approved_signature` fields. The approver User comes
from the authenticated session. Draft/submitted status and client signatures are
preserved. Previously approved internal signatures are preserved on repeat
requests. Editing reviewed hours, comments, shift, employee, project, role or week
later clears the current internal approval and returns the document to review;
the original approval audit remains available.

System Managers can inspect **Verto Internal Timesheet Approval** for each batch's
approver, server approval time, signature method/image, selected records, reviewed
hours/flags and exception note. The audit has no user write permissions.

## Email after signing

After **Approve selected timesheets** succeeds, Verto prepares **one email with
all newly verified Timesheet PDFs from that signing action**. It uses the same
**Verto Mobile Settings → Email Recipients**, BCC list, Reply-To, header and
footer as the scheduled internal verification email. Project client recipient
lists are not used for this internal confirmation.

For example, selecting and signing 25 pending Timesheets produces one email with
25 **Weekly Timesheet** PDFs containing the internal signature. The selection can
span projects or weeks and can contain both Draft and Submitted Timesheets. It
does not submit drafts or change client signatures. Records already internally
approved, records left unselected and cancelled records are excluded. Signing a
later selection produces its own batch; historical approved sheets are not added
again. Repeating a completed signing request creates no new email.

The audit stores the signed document snapshots and email settings in the same
transaction as the approval. PDF preparation starts on the long queue only after
that transaction commits, so the review page does not wait for every PDF. Later
edits cannot change the Timesheet values or internal signatures in the saved
batch. The page reports that the email is **being prepared**, not that delivery
has already completed.

All PDFs must render successfully before the single email is added to **Email
Queue**. A failed PDF or unavailable outgoing account leaves approval intact and
records the preparation failure; no incomplete batch is sent. The stored Email
Queue link prevents a repeated worker or retry from creating another email.

System Managers can open the approval audit to check **Email Status**, recipients,
the Email Queue link and any preparation error. **Pending** means PDF preparation
is waiting or in progress; **Queued** means Email Queue owns delivery, whose status
can be checked using the link. For **Failed** or **Not Configured**, correct the
reported problem and use **Retry Verified Timesheet Email** on the audit. A retry retains the signed
Timesheet snapshots and uses the current internal email settings. Once a queue
entry exists, delivery errors are handled through that existing Email Queue
record instead of creating a duplicate.

If no verification recipients are configured, the Timesheets are still approved
and the review page displays a warning. Configure the recipients and retry the
audit email; there is no need to sign again. A five-minute reconciliation job
recovers pending batches if the initial background enqueue could not run. Old
approval audits default to **Not Requested** and are not emailed retrospectively.

## Access and update

The page/API require **System Manager**, **Accounts Manager**, **HR Manager**,
**Projects Manager** or **Verto Planner Manager**. Normal Timesheet read/write
permissions and User Permissions continue to apply; having a manager role alone
does not grant access to otherwise restricted Timesheets.

The existing per-record `approve_timesheet_with_signature` action remains for
clean records. It uses the same checks, records an audit and uses the session's
approver identity. Flagged records direct the user to the consolidated page.
Neither API explicitly commits midway through approval or sends client approval
requests. Both use the same internal confirmation process for new approvals.

Update Verto normally with migration and a rebuild, then reload Desk. Migration
creates the standard Desk Page and audit DocType, and setup attaches the Verto
manager role after its creation on fresh installations. No Web Page or existing
Timesheet Client Script replacement is required.

The consolidated review was introduced in **16.3.51**; the signed-batch internal
email is available from **16.3.168**. Migration adds the audit's delivery fields
and pending-batch reconciliation job. Ensure the normal long-queue and email
workers are running after the update. CI covers validation, access, typed/drawn
signing, stale data, rollback, source privacy, changed-content invalidation, real
database signature/audit writes, batch email preparation, duplicate prevention,
UI rendering and preservation of list actions.
