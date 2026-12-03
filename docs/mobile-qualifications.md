# Mobile qualifications and competencies

My Profile has two tabs: **Profile** for account and employment details, and
**Qualifications & competencies** for the signed-in employee's credentials.
Both qualifications and competencies use the existing `Employee.qualifications`
table and `Employee Qualification Item` records. Competencies are Skills whose
qualification category is **Competency**; no second employee register is created.

## Employee workflow

1. Open **My profile → Qualifications & competencies**.
2. Check the expired, expiring-soon and pending-verification counts. Search by
   qualification, certificate number or issuer, or filter by category, renewal
   status, pending verification or history.
3. Choose **Add new**, select an available qualification or competency, and enter
   the certificate/licence number, issuer, issue date, expiry information and
   optional notes. Attach the certificate or supporting evidence when required.
4. Choose **Submit for verification**. The record appears on the existing Employee
   profile as **Pending Verification**, with no verifier or verification date.

Employees can view their existing records and download the attached evidence,
including evidence previously uploaded by HR. Verification and expiry are separate:
an unverified record with a future expiry date is still pending review. Date badges
use **Within expiry date**, **Expiring Soon**, **Expired**, **Does not expire**, or a
historical/pending-renewal description; they do not imply approval.

The catalogue is maintained in **Skill**. Only entries with **Is Qualification**
enabled are available. The Skill supplies its category, evidence requirement,
expiry behaviour, default validity and warning period. The usual warning period
is 60 days; the view uses the actual configured value and calculates status when
the records are loaded, without waiting for the daily scheduler.

Inactive employees can view their linked records but cannot submit. Accounts
without a linked Employee are shown an explanatory message. Missing catalogue
entries must be added by the site's administrator; the employee cannot create
arbitrary Skill records from this page.

## Renewals and review

**Add renewal** starts a new submission for the selected credential. It retains
the credential type and issuer, and asks for the new dates, certificate details
and supporting evidence. The existing record remains unchanged and current while
the renewal awaits review. Only one pending submission for a credential is allowed.

Authorised reviewers continue to use the standard Employee form in Desk:

1. Open the Employee and the **Qualifications and Competencies** table.
2. Open the pending row and check its dates, certificate details and evidence.
   Notes on this row are also visible to the employee in the mobile view.
3. Set **Verification Status** to **Verified** or **Rejected**, then save.

Verification/rejection requires **HR User**, **HR Manager** or **System Manager**
(or Administrator), normal write permission for that Employee, and a reviewer
other than the employee. The shared Employee validation hook enforces these rules
for Desk, REST and mobile document saves. Mobile self-service never accepts review
fields, even when the submitting user also has a review role.

When a pending renewal is verified, its old record is automatically marked
noncurrent/Superseded and the new record becomes current. The older certificate
and its audit remain in history. If the referenced record is no longer current,
or another current record has replaced it, verification is blocked until the reviewer
reconciles the records. A rejected renewal leaves the existing current record in
place, and the employee can submit another renewal.

The server records the actual reviewer and verification time. Saving other fields
cannot overwrite this audit. Changing a verified credential's certificate, issuer,
dates, expiry flag, type or evidence resets that row to **Pending Verification**
and clears its audit so the revised evidence can be reviewed separately.

## Evidence and connection handling

Supported uploads are PDF, PNG, JPG/JPEG and WebP, intersected with the site's
allowed-extension setting. The site's maximum file-upload size is enforced in
both the picker and the upload endpoint. Evidence is uploaded privately.

The endpoint resolves the employee from the authenticated session; the browser
does not supply a target Employee. It accepts only an explicit set of credential
details, checks that the evidence is an unlinked private file owned by the user,
and attaches it to that same Employee in the submission transaction. Existing
evidence downloads require both the user's own qualification row and an actual
File attachment to that Employee. Responses are not cached, and binary evidence
is returned as a download without text conversion.

Files referenced as qualification evidence cannot be overwritten, detached,
made public or deleted through ordinary File operations. To correct evidence,
staff upload a new file and update the qualification row; changing a verified
row's evidence requires another verification. This also protects older evidence
retained in the employee's history.

Submissions require a connection. Switching Profile tabs preserves an unfinished
form, and automatic PWA updates are deferred while the editor is open. Cancelling
or navigating away from a nonempty form asks whether to keep editing or discard
the entries. Browser refresh also warns about an unfinished submission.

An interrupted request retains the form values and selected file while the page
stays open. Retrying uses the same submission ID and reuses an acknowledged upload.
If a save response is lost, the original submission details are temporarily locked
until **Retry same submission** confirms the result. This prevents later edits
being silently ignored by a replay of an already-saved record. A confirmed
validation error leaves the fields editable so the employee can correct them.
The server locks the Employee during submission and stores an idempotency marker
on the new row, so a lost success response does not create duplicate records.
Evidence upload receipts similarly prevent duplicate files for the same retry.
These submissions are not queued in the general offline Upload queue; closing or
reloading the page discards an unsaved form and its locally selected file.

Existing verified-qualification expiry notifications continue to use the site's
configured warning period and the existing scheduled reminder workflow.

## Implementation and deployment

- UI: `frontend/src/pages/MyProfile.vue` and
  `frontend/src/components/MyQualifications.vue`.
- Self-service API: `verto/api/mobile/qualifications.py`.
- Shared Employee review/renewal rules: `verto/api/qualifications.py`.
- Referenced-file lifecycle protection: `verto/api/qualification_evidence.py`,
  composed with the existing investigation File mixin in `verto/hooks.py`.
- Schema: the child table adds read-only `renewal_of` and hidden
  `mobile_request_id`; existing records require no backfill.
- `Verto Offline Receipt` stores scoped evidence-upload retry receipts.

Deploy through the normal v16 update: migrate the site, rebuild the app assets and
restart the application. Migration is required for the two child fields and the
File extension hook. No general Employee, Skill or File permissions are added.

## Verification

```bash
python -m unittest discover -s tests -p 'test_mobile_qualifications.py' -v
python -m unittest discover -s tests -p 'test_mobile_profile.py' -v
yarn --cwd frontend test:ui tests/my-profile.test.js tests/my-qualifications.test.js tests/pwa-refresh-safety.test.js
yarn build:frontend
python frontend/tests/qualifications.e2e.py
bench --site test_site run-tests --app verto --module verto.api.mobile.test_qualifications --skip-before-tests
```

The isolated tests check ownership, validation, expiry boundaries, review/audit
rules, renewals, file protection and retry identity. The UI tests cover status
display, history filters, file limits, pending-only payloads, duplicate prevention,
navigation and form retention. Browser checks use production assets at phone and
desktop sizes and inspect multipart bytes at the receiving HTTP server. The
v16 integration tests exercise real Employee, Skill and File documents and real
role/document permissions. CI runs the relevant suites before merge.

## Customer and site mobilisation

1. In Desk, enable **Is Qualification** on a Skill for each distinct induction
   and select **Requires Evidence**. Set the Skill's expiry rules where applicable.
2. Create a **Verto Mobilisation Requirement**. Select the Customer, choose
   **Induction**, and select its Skill. Leave Site location blank for a
   customer-wide induction, or select the **Shift Location** used by Planner for
   the site. Use a distinct induction Skill for each customer or site induction.
3. Add **Qualification** requirements the same way, using existing qualification
   or competency Skills. A qualification can be required at several customers or
   sites. Disable a requirement to retire it while retaining employee history.
4. Employees open **My Profile → Qualifications & inductions → Add new** and
   upload a certificate or other PDF/image evidence for their induction.
   Authorised reviewers verify the submission on the Employee record using
   the existing qualification review workflow.
5. In the monthly or annual Planner, click the employee’s roster cell, open
   **Mobilisation**, and choose the customer, site, and date credentials must
   remain valid through. The check combines customer-wide and selected-site
   requirements. Review each missing, expired, rejected, or pending credential
   before mobilising the employee.

The Planner profile requires Employee read access. Readiness also requires
access to the selected customer and site and the relevant requirements.
A pending renewal does not replace the current verified record. The check is
advisory and does not change shift assignment behaviour.

Enabled induction entries publish their customer and site labels in the tenant's
mobile credential catalogue. Induction evidence remains private and attached to
the employee. Planner remembers the last customer, site and date until reload,
so the same scope can be checked on the next employee's profile.

### Readiness during shift assignment

In the monthly or annual Planner, open a new or existing Shift Assignment and
select the project, shift location and assignment dates. The project's Customer
determines the customer-wide requirements. The shift location adds site
requirements. For dated assignments the selected employee's badge and checklist
update when the scheduling details change. Planner starts a bounded readiness
scan for existing dated shifts when the roster loads. Opening Shift Assignment
checks all employee options automatically once the project and dates are known.
The employee picker and selected employee text use the same colours as the
readiness badges. Choose **Ready only** to narrow the checked employee options.

- **Ready** means the selected site was assessed and the applicable verified
  credentials cover the whole date range.
- **Action pending** means a requirement is awaiting verification or a valid
  credential is approaching expiry.
- **Requirements unmet** means a required credential is missing, invalid,
  rejected, or fails to cover the date range, or the employee is inactive.
- **Not assessed** covers incomplete scope, no applicable requirements and
  employee records the scheduler cannot assess. Open-ended assignments require
  an end date for the Planner to assess the full period.

The badge is advisory and bookings continue to use the existing roster rules.
